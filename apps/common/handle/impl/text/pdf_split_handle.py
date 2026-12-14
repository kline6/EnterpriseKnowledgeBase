# coding=utf-8
"""
@project: kline
@Author：kline
@file： text_split_handle.py
@date：2024/3/27 18:19
@desc:
"""

import os
import re
import shutil
import tempfile
import time
from bisect import bisect_left, bisect_right
from contextlib import contextmanager
from itertools import accumulate, groupby, pairwise
from typing import List

import uuid_utils.compat as uuid
from pypdf import PdfReader
from pypdf.generic import Destination

from common.handle.base_split_handle import BaseSplitHandle
from common.handle.impl.text.pdf_ocr import read_scans
from common.handle.impl.text.pdf_text import page_text, preview
from common.utils.logger import kline_logger
from common.utils.split_model import SplitModel, filter_special_char, smart_split_paragraph
from knowledge.models import File

default_pattern_list = [
    re.compile("(?<=^)# .*|(?<=\\n)# .*"),
    re.compile("(?<=\\n)(?<!#)## (?!#).*|(?<=^)(?<!#)## (?!#).*"),
    re.compile("(?<=\\n)(?<!#)### (?!#).*|(?<=^)(?<!#)### (?!#).*"),
    re.compile("(?<=\\n)(?<!#)#### (?!#).*|(?<=^)(?<!#)#### (?!#).*"),
    re.compile("(?<=\\n)(?<!#)##### (?!#).*|(?<=^)(?<!#)##### (?!#).*"),
    re.compile("(?<=\\n)(?<!#)###### (?!#).*|(?<=^)(?<!#)###### (?!#).*"),
    re.compile("(?<!\n)\n\n+"),
]


def _page_rows(number, rows, origin="native"):
    # Persist provenance in the existing title field (also passed to the chat prompt).
    # Only the PDF page index counts, never a printed folio or a number in the text.
    for row in rows:
        title = (row.get("title") or "").strip()
        yield {**row, "title": f"PDF p. {number} ({origin}) {title}".rstrip()[:255]}


def _chapter_rows(number, title, text, limit):
    text = text.replace("\0", "").encode("utf-8", "ignore").decode("utf-8")
    if not text.strip():
        return
    parts = smart_split_paragraph(text, limit) if limit > 0 else [text]
    yield from _page_rows(number, ({"title": title, "content": part} for part in parts))


def _keep_table_rows(blocks, rows, limit, with_filter):
    # Keep the splitter's exact prose boundaries unless a cut fell inside a
    # geometry-verified table row (a decimal point can look like a full stop).
    if not rows or len(blocks) < 2:
        return blocks
    protected = {filter_special_char(row) if with_filter else row for row in rows}
    result = []
    for title, group in groupby(blocks, key=lambda block: block["title"]):
        parts = [block["content"] for block in group]
        text = "".join(parts)
        cuts = list(accumulate(map(len, parts), initial=0))
        start = 0
        for line in text.splitlines(keepends=True):
            row = line.rstrip("\r\n")
            end = start + len(row)
            if len(row) <= limit and row in protected:
                left, right = bisect_right(cuts, start), bisect_left(cuts, end)
                if left < right:
                    # Prefer an adjacent paragraph. If neither has room, the
                    # row gets its own paragraph rather than exceeding limit.
                    if end - cuts[left - 1] <= limit:
                        cuts[left:right] = [end]
                    elif cuts[right] - start <= limit:
                        cuts[left:right] = [start]
                    else:
                        cuts[left:right] = [start, end]
            start += len(line)
        result.extend({"title": title, "content": text[a:b]} for a, b in pairwise(cuts) if text[a:b].strip())
    return result


def check_links_in_pdf(doc):
    # Same-page footnotes alone are not a table of contents. Treating them
    # as chapters discards the text before the first note on each page.
    for index, page in enumerate(doc.pages):
        if any(link["page"] != index for link in PdfSplitHandle.get_internal_links(doc, page)):
            return True
    return False


def get_pdf_object(value):
    if hasattr(value, "get_object"):
        return value.get_object()
    return value


@contextmanager
def _local_pdf(upload):
    # Include the upload copy itself in cleanup, including failed or interrupted chunk reads.
    # Close the writer before rendering and all handles before Windows directory removal.
    with tempfile.TemporaryDirectory(prefix="kline-pdf-") as directory:
        path = os.path.join(directory, "input.pdf")
        with open(path, "wb") as destination:
            if hasattr(upload, "chunks"):
                for chunk in upload.chunks():
                    destination.write(chunk)
            else:
                shutil.copyfileobj(upload, destination)
        with open(path, "rb") as source:
            yield PdfReader(source), path


class PdfSplitHandle(BaseSplitHandle):
    def handle(
        self,
        file,
        pattern_list: List,
        with_filter: bool,
        limit: int,
        get_buffer,
        save_image,
    ):
        try:
            with _local_pdf(file) as (pdf_document, temp_file_path):
                scan = read_scans(pdf_document, temp_file_path, self.get_page_image_count)
                if not scan.native and not any(scan.pages.values()):
                    return scan.annotate({"name": file.name, "content": []})
                if isinstance(limit, str):
                    limit = int(limit)
                if isinstance(with_filter, str):
                    with_filter = with_filter.lower() == "true"

                if not scan.pages:
                    # Native PDF: keep the original position-aware bookmark and link paths.
                    result = self.handle_toc(pdf_document, limit)
                    if result is None:
                        result = self.handle_links(pdf_document, pattern_list, with_filter, limit)
                    if result:
                        return scan.annotate(preview(file.name, pdf_document, result))

                model = SplitModel(pattern_list or default_pattern_list, with_filter, limit)
                # Split before combining pages: even a short paragraph must have just
                # one physical source. OCR and selectable overlays keep separate origins.
                paragraphs = []
                for number, text, origin in self._page_contents(file, pdf_document, save_image, scan):
                    if not text.strip():
                        continue
                    if origin == "native" and number in scan.hybrid:
                        # Keep a hybrid page's selectable header/footer verbatim.
                        blocks = [{"title": "", "content": part} for part in smart_split_paragraph(text, model.limit)]
                    elif origin == "OCR" and not pattern_list and len(scan.pages[number]) <= model.limit:
                        # Tesseract separates text regions with blank lines. On a short scan
                        # these can isolate a reference number or signature from its context.
                        # Keep the heading rules but not the default blank-line separator.
                        headings = SplitModel(default_pattern_list[:-1], with_filter, model.limit)
                        blocks = headings.parse(scan.pages[number]) or model.parse(text)
                    else:
                        blocks = model.parse(text)
                        if origin == "native":
                            rows = page_text(pdf_document.pages[number - 1]).table_rows
                            blocks = _keep_table_rows(blocks, rows, model.limit, with_filter)
                    paragraphs.extend(_page_rows(number, blocks, origin))
                return scan.annotate(preview(file.name, pdf_document, paragraphs))
        except Exception as exc:
            kline_logger.warning("PDF split failed (%s)", type(exc).__name__)
            return {"name": file.name, "content": [], "warnings": ["pdf_parse_failed"]}

    @staticmethod
    def handle_pdf_content(file, pdf_document, save_image, scan=None):
        pages = PdfSplitHandle._page_contents(file, pdf_document, save_image, scan)
        return "".join(text for _, text, _ in pages)

    @staticmethod
    def _page_contents(file, pdf_document, save_image, scan):
        name = getattr(file, "name", "PDF")
        # 第一步:收集所有字体大小
        font_sizes = []
        page_lines = []
        for page in pdf_document.pages:
            lines = PdfSplitHandle.extract_page_lines(page)
            page_lines.append(lines)
            for line_text, font_size in lines:
                if line_text and font_size > 0:
                    font_sizes.append(font_size)

        # 计算正文字体大小(众数)
        if not font_sizes:
            body_font_size = 12
        else:
            from collections import Counter

            body_font_size = Counter(font_sizes).most_common(1)[0][0]

        # 第二步:提取内容
        image_list = []
        for page_num, page in enumerate(pdf_document.pages):
            number = page_num + 1
            if scan and number in scan.pages:
                body = scan.hybrid.get(number)
                if body and body.header:
                    yield number, body.header + "\n", "native"
                text = scan.pages[number]
                if text:
                    yield number, text + "\n\n", "OCR"
                if body and body.footer:
                    yield number, body.footer + "\n", "native"
                continue
            content = ""
            start_time = time.time()

            for text, font_size in page_lines[page_num]:
                if not text:
                    continue

                # 根据与正文字体的差值判断
                size_diff = font_size - body_font_size

                if size_diff > 2:  # 明显大于正文
                    content += f"## {text}\n\n"
                elif size_diff > 0.5:  # 略大于正文
                    content += f"### {text}\n\n"
                else:  # 正文
                    content += f"{text}\n"

            for image_index in range(PdfSplitHandle.get_page_image_count(page)):
                try:
                    image = page.images[image_index]
                except Exception as e:
                    kline_logger.warning(f"File: {name}, Page: {page_num + 1}, Image: {image_index}, error: {e}")
                    continue
                image_id = uuid.uuid7()
                image_list.append(File(id=image_id, file_name=image.name, meta={"debug": False, "content": image.data}))
                content += f"![image](./oss/file/{image_id})\n\n"

            content = content.replace("\0", "")

            elapsed_time = time.time() - start_time
            kline_logger.debug(f"File: {name}, Page: {page_num + 1}, Time: {elapsed_time:.3f}s")
            yield number, content, "native"

        if image_list:
            save_image(image_list)

    @staticmethod
    def extract_page_lines(page):
        lines = []
        current_text = []
        current_sizes = []

        def flush_line():
            text = "".join(current_text).strip()
            if text:
                font_size = current_sizes[0] if current_sizes else 0
                lines.append((text, font_size))
            current_text.clear()
            current_sizes.clear()

        for run in page_text(page).runs:
            parts = run.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            for index, part in enumerate(parts):
                current_text.append(part)
                if part.strip() and run.size:
                    current_sizes.append(run.size)
                if index < len(parts) - 1:
                    flush_line()
        flush_line()
        return lines

    @staticmethod
    def get_page_image_count(page):
        try:
            return len(page.images)
        except BaseException:
            return 0

    @staticmethod
    def extract_page_text(page):
        return page_text(page).plain()

    @staticmethod
    def get_toc(doc):
        try:
            outline = doc.outline
        except BaseException:
            return []

        toc = []
        PdfSplitHandle.collect_toc(doc, outline, 1, toc)
        return toc

    @staticmethod
    def collect_toc(doc, outline, level, toc):
        for item in outline:
            if isinstance(item, list):
                PdfSplitHandle.collect_toc(doc, item, level + 1, toc)
                continue

            page_number = PdfSplitHandle.get_destination_page_number(doc, item)
            if page_number is None:
                continue

            title = getattr(item, "title", None)
            if title is None and hasattr(item, "get"):
                title = item.get("/Title")
            if title is None:
                title = str(item)
            toc.append(
                (
                    level,
                    str(title).replace("\0", ""),
                    page_number,
                    PdfSplitHandle.get_destination_top(item),
                )
            )

    @staticmethod
    def get_destination_top(destination):
        top = getattr(destination, "top", None)
        try:
            return float(top)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def extract_page_text_by_position(page, top=None, bottom=None):
        parsed = page_text(page)
        if len(parsed.runs) == 1 and parsed.runs[0].size == 0:
            # No usable placement: keep the text instead of clipping at y=0.
            return parsed.plain()
        return parsed.plain(top, bottom)

    @staticmethod
    def remove_leading_title(text, *titles):
        for title in titles:
            title = title.strip()
            if not title:
                continue
            pattern = r"^\s*" + r"\s*".join(re.escape(char) for char in title)
            stripped_text, count = re.subn(pattern, "", text, count=1)
            if count:
                return stripped_text
        return text

    @staticmethod
    def discard_ambiguous_destination_tops(toc):
        position_counts = {}
        for _level, _title, page_number, top in toc:
            if top is not None:
                position = (page_number, top)
                position_counts[position] = position_counts.get(position, 0) + 1

        ambiguous_tops = {top for (_page_number, top), count in position_counts.items() if count > 1}

        return [
            (level, title, page_number, None if top in ambiguous_tops else top)
            for level, title, page_number, top in toc
        ]

    @staticmethod
    def handle_toc(doc, limit):
        # 找到目录
        toc = PdfSplitHandle.get_toc(doc)
        if toc is None or len(toc) == 0:
            return None
        # Some PDF generators assign the same default position to every bookmark
        # on a page. Such coordinates cannot define chapter boundaries, so preserve
        # the title-based behavior for those entries.
        toc = PdfSplitHandle.discard_ambiguous_destination_tops(toc)

        # 创建存储章节内容的数组
        chapters = []

        # 遍历目录并按章节提取文本
        for i, entry in enumerate(toc):
            level, title, start_page, start_top = entry
            chapter_title = title
            # 确定结束页码，如果是最后一个章节则到文档末尾
            if i + 1 < len(toc):
                _next_level, next_title, next_start_page, next_top = toc[i + 1]
                # A positioned bookmark can start partway down a page. Include that
                # page and keep only the text above the next bookmark for this chapter.
                end_page = next_start_page if next_top is not None else next_start_page - 1
            else:
                end_page = len(doc.pages) - 1
                next_title = None
                next_start_page = None
                next_top = None
            end_page = max(start_page, end_page)

            # 去掉标题中的符号
            title = PdfSplitHandle.handle_chapter_title(title)

            # 提取该章节的文本内容
            first_row = len(chapters)
            for page_num in range(start_page, end_page + 1):
                page_top = start_top if page_num == start_page else None
                page_bottom = next_top if page_num == next_start_page else None
                text = PdfSplitHandle.extract_page_text_by_position(doc.pages[page_num], page_top, page_bottom)
                text = re.sub(r"(?<!。)\n+", "", text)
                text = re.sub(r"(?<!.)\n+", "", text)

                if page_num == start_page:
                    if start_top is not None:
                        text = PdfSplitHandle.remove_leading_title(text, chapter_title, title)
                    else:
                        idx = text.find(title)
                        if idx > -1:
                            text = text[idx + len(title) :]

                if next_title is not None and next_top is None:
                    handled_next_title = PdfSplitHandle.handle_chapter_title(next_title)
                    idx = text.find(handled_next_title)
                    if idx > -1:
                        text = text[:idx]

                chapters.extend(_chapter_rows(page_num + 1, chapter_title, text, limit))

            # Preserve the existing title-only bookmark fallback once per chapter.
            if len(chapters) == first_row:
                chapters.extend(_chapter_rows(start_page + 1, chapter_title, chapter_title[:256], limit))
        return chapters

    @staticmethod
    def handle_links(doc, pattern_list, with_filter, limit):
        # 检查文档是否包含内部链接
        if not check_links_in_pdf(doc):
            return
        # 创建存储章节内容的数组
        chapters = []
        toc_start_page = -1
        handle_pre_toc = True
        # 遍历 PDF 的每一页，查找带有目录链接的页
        for page_num, page in enumerate(doc.pages):
            links = PdfSplitHandle.get_internal_links(doc, page)
            # 如果目录开始页码未设置，则设置为当前页码
            if len(links) > 0 and toc_start_page < 0:
                toc_start_page = page_num
            # 检查该页是否包含内部链接（即指向文档内部的页面）
            for num in range(len(links)):
                link = links[num]
                # 获取链接目标的页面
                dest_page = link["page"]
                rect = link["from"]  # 获取链接的矩形区域
                # 如果目录开始页码包括前言部分，则不处理前言部分
                if dest_page < toc_start_page:
                    handle_pre_toc = False

                # 提取链接区域的文本作为标题
                link_title = PdfSplitHandle.extract_link_title(page, rect)
                if not link_title:
                    link_title = PdfSplitHandle.extract_first_line(doc.pages[dest_page])
                # 提取目标页面内容作为章节开始
                start_page = dest_page
                end_page = dest_page
                # 下一个link
                next_link = links[num + 1] if num + 1 < len(links) else None
                next_link_title = None
                if next_link is not None:
                    next_link_title = PdfSplitHandle.extract_link_title(page, next_link["from"])
                    if not next_link_title:
                        next_link_title = PdfSplitHandle.extract_first_line(doc.pages[next_link["page"]])
                    end_page = next_link["page"]

                # 提取章节内容
                for p_num in range(start_page, min(end_page, len(doc.pages) - 1) + 1):
                    text = PdfSplitHandle.extract_page_text(doc.pages[p_num])
                    text = re.sub(r"(?<!。)\n+", "", text)
                    text = re.sub(r"(?<!.)\n+", "", text)

                    idx = text.find(link_title)
                    if idx > -1:
                        text = text[idx + len(link_title) :]

                    if next_link_title is not None:
                        idx = text.find(next_link_title)
                        if idx > -1:
                            text = text[:idx]
                    chapters.extend(_chapter_rows(p_num + 1, link_title, text, limit))

        # A preface may span several physical pages before the linked contents.
        if handle_pre_toc and toc_start_page > 0:
            pre_toc = []
            split_model = SplitModel(pattern_list or default_pattern_list, with_filter, limit)
            foreword = SplitModel([re.compile(r"(?m)^前[ \t]*言[^\n]*")], with_filter, limit)
            for page_num in range(toc_start_page):
                text = PdfSplitHandle.extract_page_text(doc.pages[page_num]).strip()
                if re.match(r"^前[ \t]*言", text):
                    blocks = foreword.parse(text)
                else:
                    text = re.sub(r"(?<!。)\n+", "", text)
                    blocks = split_model.parse(re.sub(r"(?<!.)\n+", "", text))
                pre_toc.extend(_page_rows(page_num + 1, blocks))
            chapters = pre_toc + chapters
        return chapters

    @staticmethod
    def get_internal_links(doc, page):
        links = []
        annotations = getattr(page, "annotations", None) or []
        for annotation in annotations:
            annotation = get_pdf_object(annotation)
            if not hasattr(annotation, "get"):
                continue
            if annotation.get("/Subtype") != "/Link":
                continue
            dest_page = PdfSplitHandle.get_annotation_destination_page_number(doc, annotation)
            if dest_page is None or dest_page < 0 or dest_page >= len(doc.pages):
                continue
            rect = annotation.get("/Rect")
            links.append({"page": dest_page, "from": PdfSplitHandle.normalize_rect(rect)})
        return links

    @staticmethod
    def get_annotation_destination_page_number(doc, annotation):
        destination = annotation.get("/Dest")
        if destination is None:
            action = get_pdf_object(annotation.get("/A"))
            if hasattr(action, "get") and action.get("/S") == "/GoTo":
                destination = action.get("/D")
        return PdfSplitHandle.get_destination_page_number(doc, destination)

    @staticmethod
    def get_destination_page_number(doc, destination):
        if destination is None:
            return None

        destination = get_pdf_object(destination)

        if isinstance(destination, bytes):
            destination = destination.decode(errors="ignore")

        if isinstance(destination, str):
            destination = doc.named_destinations.get(destination)
            if destination is None:
                return None

        if isinstance(destination, Destination):
            try:
                page_number = doc.get_destination_page_number(destination)
                return page_number if page_number >= 0 else None
            except BaseException:
                return None

        if isinstance(destination, (list, tuple)) and len(destination) > 0:
            return PdfSplitHandle.get_page_number_by_reference(doc, destination[0])

        if hasattr(destination, "get") and destination.get("/D") is not None:
            return PdfSplitHandle.get_destination_page_number(doc, destination.get("/D"))

        return None

    @staticmethod
    def get_page_number_by_reference(doc, page_reference):
        try:
            page_number = int(page_reference)
            if 0 <= page_number < len(doc.pages):
                return page_number
        except BaseException:
            pass

        try:
            page = get_pdf_object(page_reference)
            page_number = doc.get_page_number(page)
            return page_number if page_number >= 0 else None
        except BaseException:
            return None

    @staticmethod
    def normalize_rect(rect):
        if rect is None or len(rect) < 4:
            return None
        left, bottom, right, top = [float(value) for value in rect[:4]]
        return min(left, right), min(bottom, top), max(left, right), max(bottom, top)

    @staticmethod
    def extract_link_title(page, rect):
        if rect is None:
            return ""

        left, bottom, right, top = rect
        tolerance = 2
        text_parts = []

        def visitor_text(text, cm, tm, font_dict, font_size):
            if not text:
                return
            x = tm[4] if len(tm) > 4 else 0
            y = tm[5] if len(tm) > 5 else 0
            text_top = y + (float(font_size) if font_size else 0)
            in_horizontal_range = left - tolerance <= x <= right + tolerance
            in_vertical_range = (
                bottom - tolerance <= y <= top + tolerance or bottom - tolerance <= text_top <= top + tolerance
            )
            if in_horizontal_range and in_vertical_range:
                text_parts.append(text)

        try:
            page.extract_text(visitor_text=visitor_text)
        except BaseException:
            return ""

        return "".join(text_parts).replace("\0", "").strip().split("\n")[0].replace(".", "").strip()

    @staticmethod
    def extract_first_line(page):
        text = PdfSplitHandle.extract_page_text(page).strip()
        return text.split("\n")[0].replace(".", "").strip() if text else ""

    @staticmethod
    def handle_chapter_title(title):
        title = title.replace("\0", "")
        title = re.sub(r"[一二三四五六七八九十\s*]、\s*", "", title)
        title = re.sub(r"第[一二三四五六七八九十]章\s*", "", title)
        return title

    def support(self, file, get_buffer):
        file_name: str = file.name.lower()
        if file_name.endswith(".pdf") or file_name.endswith(".PDF"):
            return True
        return False

    def get_content(self, file, save_image):
        with _local_pdf(file) as (pdf_document, temp_file_path):
            scan = read_scans(pdf_document, temp_file_path, self.get_page_image_count, review_names=False)
            return self.handle_pdf_content(file, pdf_document, save_image, scan)
