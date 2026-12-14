"""Local-only OCR of image pages. Never treat a page's bitmap as searchable text."""
import io
import math
import os
import re
import shutil
import subprocess
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import BoundedSemaphore

from common.handle.impl.text.pdf_text import page_text


# The API is threaded. A request shares its allowance across multipart files and ZIP members,
# and only one OCR pipeline per worker may hold the CPU/memory slot at any given time.
_batch = ContextVar("kline_pdf_ocr_budget", default=None)
_slot = BoundedSemaphore(1)
_EDGE = 2400
OCR_LANGUAGES = {"auto": None, "zh-Hans": "eng+chi_sim", "zh-Hant": "eng+chi_tra", "en": "eng"}


def _limit(name, default, maximum):
    try:
        return max(1, min(maximum, int(os.environ.get(name, default))))
    except ValueError:
        return default


@contextmanager
def ocr_batch(language="auto"):
    if _batch.get() is not None:
        yield
        return
    token = _batch.set(_Budget(language))
    try:
        yield
    finally:
        _batch.reset(token)


def _run(args, deadline, data=None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    env = {key: os.environ[key] for key in (
        "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "TESSDATA_PREFIX", "LD_LIBRARY_PATH",
    ) if key in os.environ}
    env["OMP_THREAD_LIMIT"] = "1"
    return subprocess.run(
        args, input=data, stdin=subprocess.DEVNULL if data is None else None, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=remaining,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def _suppress_red_seal(gray, render, deadline, pdf_data=None):
    '''Keep Poppler's grayscale except under a round red overprint containing dark ink.'''
    now = time.monotonic()
    header = re.match(rb"P5\n(\d{1,4}) (\d{1,4})\n255\n", gray)
    if not header or deadline - now < 3:
        return gray
    width, height = map(int, header.groups())
    offset = header.end()
    if (min(width, height) < 160 or max(width, height) > _EDGE
            or len(gray) != offset + width * height):
        return gray
    # Never decode embedded (possibly enormous or unpainted) images. Request the same
    # bounded page in color, retaining the original on timeout or a format mismatch.
    try:
        color = _run(render, min(deadline, now + 1), pdf_data)
    except (OSError, subprocess.SubprocessError, TimeoutError):
        return gray
    if len(color) != offset + 3 * width * height or not color.startswith(b"P6" + gray[2:offset]):
        return gray

    import numpy as np

    rgb = np.frombuffer(color, np.uint8, offset=offset).reshape(height, width, 3)
    # Look for a ring on a subsample. Red letterheads, rules, boxes and unmarked
    # logos must not be erased by applying the red channel to the whole document.
    sample = rgb[::4, ::4]
    red = np.subtract(sample[:, :, 0], sample[:, :, 1:].max(axis=2), dtype=np.int16) > 35
    rows = np.flatnonzero(red.sum(axis=1) >= 2)
    for band in np.split(rows, np.flatnonzero(np.diff(rows) > 3) + 1):
        if len(band) < 16:
            continue
        top, bottom = band[0], band[-1] + 1
        cols = np.flatnonzero(red[top:bottom].sum(axis=0) >= 2)
        if len(cols) < 16:
            continue
        left, right = cols[0], cols[-1] + 1
        h, w = bottom - top, right - left
        if not (0.8 <= h / w <= 1.25 and max(h, w) <= min(sample.shape[:2]) * 0.35):
            continue
        mask = red[top:bottom, left:right]
        y, x = np.ogrid[-1:1:complex(h), -1:1:complex(w)]
        radius2 = x * x + y * y
        if (mask[(radius2 > 0.85) & (radius2 < 1.05)].mean() < 0.2
                or mask[radius2 > 1.15].mean() > 0.04 or mask.mean() > 0.4):
            continue
        dark = sample[top:bottom, left:right].max(axis=2) < 140
        if dark[radius2 < 0.8].mean() < 0.005:
            continue
        # One correction per page; leave original PDF, grayscale margins and text
        # from other pages untouched. Seal removal itself adds no OCR pass.
        output = bytearray(gray)
        pixels = np.frombuffer(output, np.uint8, offset=offset).reshape(height, width)
        area = np.s_[top * 4:bottom * 4, left * 4:right * 4]
        pixels[area] = rgb[area][:, :, 0]
        return bytes(output)
    return gray


def _direction(tsv, midpoint):
    """Use the paired line samples for orientation only, never as recognized document text."""
    mass = [0, 0]
    weighted = [0.0, 0.0]
    for row in tsv.splitlines():
        cells = row.split("\t", 11)
        if len(cells) != 12 or cells[0] != "5":
            continue
        try:
            top, height, score = int(cells[7]), int(cells[9]), float(cells[10])
        except ValueError:
            return 0
        if (top < 0 or height <= 0 or top + height > 2 * midpoint or not 0 <= score <= 100
                or top < midpoint < top + height):
            return 0
        side = int(top >= midpoint)
        weight = sum(c.isalnum() for c in cells[11])
        mass[side] += weight
        weighted[side] += score * weight
    means = [value / max(1, count) for value, count in zip(weighted, mass)]
    best = int(means[1] > means[0])
    if mass[best] < 8 or means[best] < 70 or means[best] - means[1 - best] < 25:
        return 0
    return -1 if best else 1


def _orient_scan(gray, engine, language, deadline):
    """Without osd, compare one bounded raster strip in both directions. Never trust PDF /Rotate."""
    now = time.monotonic()
    header = re.match(rb"P5\n(\d{1,4}) (\d{1,4})\n255\n", gray)
    if not header or deadline - now < 4:
        return 0, gray
    w, h = map(int, header.groups())
    if min(w, h) < 256 or max(w, h) > _EDGE or len(gray) != header.end() + w * h:
        return 0, gray

    import numpy as np

    pixels = np.frombuffer(gray, np.uint8, offset=header.end()).reshape(h, w)
    ink = pixels < 150
    rows, columns = ink.mean(axis=1), ink.mean(axis=0)
    sideways = columns.std() > 1.5 * rows.std()
    if sideways:
        pixels, rows = np.rot90(pixels), columns[::-1]
    elif rows.std() <= 1.5 * columns.std():
        return 0, gray  # No clear text axis: photos, grids, blank or ambiguous scans.
    filled = np.flatnonzero(rows > 0.012)
    if not len(filled):
        return 0, gray
    choices = []
    for band in np.split(filled, np.flatnonzero(np.diff(filled) > 5) + 1):
        height = band[-1] - band[0] + 1
        if not 14 <= height <= 116 or rows[band].mean() > 0.38:
            continue
        crop = pixels[max(0, band[0] - 8):band[-1] + 9]
        ink_columns = np.flatnonzero((crop < 150).mean(axis=0) > 0.05)
        if len(ink_columns) >= 75 and ink_columns[-1] - ink_columns[0] >= 8 * height:
            choices.append(((ink_columns[-1] - ink_columns[0]) / height, crop))
    if not choices:
        return 0, gray
    strip = max(choices, key=lambda choice: choice[0])[1]
    sample = np.vstack((strip, np.full((42, strip.shape[1]), 255, np.uint8), strip[::-1, ::-1]))
    data = f"P5\n{sample.shape[1]} {sample.shape[0]}\n255\n".encode() + sample.tobytes()
    # In a bilingual strip, trying English first can mistake Chinese strokes for individual Latin letters.
    if language == "eng+chi_sim":
        language = "chi_sim+eng"
    args = [engine, "stdin", "stdout", "-l", language, "--dpi", "250", "--psm", "6", "tsv"]
    try:
        result = _run(args, min(deadline, now + 2), data)
        direction = _direction(result.decode("utf8"), sample.shape[0] // 2)
    except (OSError, subprocess.SubprocessError, UnicodeError, TimeoutError):
        return 0, gray
    if not direction or (not sideways and direction > 0):
        return 0, gray
    if direction < 0:
        pixels = pixels[::-1, ::-1]
    turns = int(sideways) + (2 if direction < 0 else 0)
    return turns, f"P5\n{pixels.shape[1]} {pixels.shape[0]}\n255\n".encode() + pixels.tobytes()


def _repaint_color_scan(path, source_page, turns, renderer, deadline):
    """Apply a verified turn *before* Poppler samples colored seals; never rewrite the upload."""
    now = time.monotonic()
    if source_page is None or deadline - now < 4:
        return None
    try:
        # Keep the original raster for complex or large documents. A copied page
        # must not change visibility of layers or annotations.
        if (os.path.getsize(path) > 4 * 1024 * 1024 or source_page.get("/Annots")
                or source_page.pdf.root_object.get("/OCProperties")):
            return None
        from pypdf import PdfWriter

        writer = PdfWriter()
        copy = writer.add_page(source_page, excluded_keys=("/B", "/AA", "/Metadata"))
        copy.rotate(-90 * turns)
        with io.BytesIO() as buf:
            writer.write(buf)
            if buf.tell() > 4 * 1024 * 1024:
                return None
            data = buf.getvalue()
        args = [renderer, "-singlefile", "-scale-to", str(_EDGE), "-f", "1", "-l", "1"]
        gray = _run([*args, "-gray", "-"], min(deadline, now + 1), data)
        if not gray.startswith(b"P5") or len(gray) > _EDGE * _EDGE + 256:
            return None
        cleaned = _suppress_red_seal(gray, [*args, "-"], deadline, data)
        return cleaned, cleaned is not gray
    except Exception:
        # If copying or rendering fails, use the already oriented bitmap.
        return None


_HAN = r"[\u3400-\u9fff]"
_NAME_WINDOW = re.compile(rf"(?=({_HAN}{{3}}){_HAN}({_HAN}{{3}}))")


def _name_pair(text):
    """A single, unambiguous one-glyph discrepancy on different lines of the same page."""
    if len(text) > 4096:
        return None
    windows = {}
    for match in _NAME_WINDOW.finditer(text):
        windows.setdefault(match.groups(), []).append(match.start())
    found = None
    for (prefix, _), offsets in windows.items():
        if len(offsets) != 2:
            continue
        a, b = offsets
        if text[a + 3] == text[b + 3] or "\n" not in text[a:b]:
            continue
        # Multiple conflicting windows or a third spelling: no suggestion.
        variants = set(re.findall(prefix + f"({_HAN})", text))
        if found or len(variants) != 2:
            return None
        length = 7
        while (length < 32 and b + length < len(text) and text[a + length] == text[b + length]
               and re.fullmatch(_HAN, text[b + length])):
            length += 1
        found = a, b, length
    return found


def _name_checks(text, pair, page, hocr):
    """Show alternatives for review only. Never patch the first reading or its indexed text."""
    from xml.etree import ElementTree

    if len(hocr) > 1024 * 1024:
        return []
    try:
        root = ElementTree.fromstring(hocr)
    except (ElementTree.ParseError, LookupError, ValueError):
        return []
    lines = []
    for line in root.findall(".//*[@class='ocr_line']"):
        words = line.findall(".//*[@class='ocrx_word']")
        line_text, alternatives = "", {}
        for word in words:
            value = (word.text or "").strip()
            if len(value) == 1 and len(word) == 1 and len(word[0]) >= 2 and word[0][0].text == value:
                alternatives[len(line_text)] = word[0][1].text
            line_text += value
        lines.append((line_text, alternatives))

    first, second, length = pair
    # The new image pass must independently read BOTH complete phrases identically.
    # Frequency, the heading alone, and a runner-up glyph cannot justify the long match.
    for offset, reference in ((second, first), (first, second)):
        source, candidate = text[offset:offset + length], text[reference:reference + length]
        if (sum(candidate in line for line, _ in lines) != 2
                or any(source in line for line, _ in lines)):
            continue
        checks = [dict(page=page, offset=offset, source=source, candidate=candidate)]
        # An abbreviated form needs its own image evidence at a unique local context.
        # A runner-up is merely a review hint, never confidence or a replacement rule.
        for match in re.finditer(rf"({_HAN}{{3}})({source[:4]})(?!{_HAN})", text):
            before, short = match.groups()
            if text.count(match.group()) != 1:
                continue
            context = before + short[:3]
            hits = [(line, choices) for line, choices in lines if context in line]
            if len(hits) != 1:
                continue
            line, choices = hits[0]
            index = line.index(context) + len(context)
            if line.count(context) != 1 or index >= len(line) or re.match(_HAN, line[index + 1:]):
                continue
            if line[index] == candidate[3] or (line[index] == source[3] and choices.get(index) == candidate[3]):
                checks.append(dict(page=page, offset=match.start(2), source=short, candidate=candidate[:4]))
        return sorted(checks, key=lambda check: check["offset"])[:4]
    return []


def _recheck_names(text, pair, page, raster, engine, deadline):
    """One optional Chinese contrast pass on a copy of the painted page, within the OCR budget."""
    header = re.match(rb"P5\n(\d{1,4}) (\d{1,4})\n255\n", raster)
    if not header:
        return []
    w, h = map(int, header.groups())
    if min(w, h) < 256 or max(w, h) > _EDGE or len(raster) != header.end() + w * h:
        return []
    # Retain faint strokes at two-thirds of white. The normal grayscale pass stays authoritative.
    probe = raster[:header.end()] + raster[header.end():].translate(bytes(171) + b"\xff" * 85)
    args = [engine, "stdin", "stdout", "-l", "chi_sim", "--dpi", "250", "--psm", "6",
            "-c", "lstm_choice_mode=2", "-c", "tessedit_create_hocr=1"]
    try:
        result = _run(args, min(deadline, time.monotonic() + 4), probe)
        return _name_checks(text, pair, page, result)
    except (OSError, subprocess.SubprocessError, UnicodeError, TimeoutError):
        return []


class _Budget:
    def __init__(self, language="auto"):
        self.requested = OCR_LANGUAGES[language]
        self.remaining = _limit("KLINE_PDF_OCR_MAX_PAGES", 8, 20)
        self.seconds = _limit("KLINE_PDF_OCR_TIMEOUT_SECONDS", 25, 60)
        self.deadline = None
        self.osd = False
        self.reviewed_names = False
        self.language = ""
        self.unavailable = os.environ.get("KLINE_PDF_OCR_ENABLED", "true").strip().lower() not in {
            "1", "on", "true", "yes",
        }

    def _prepare(self, deadline):
        self.renderer = shutil.which("pdftoppm")
        self.engine = shutil.which("tesseract")
        if not self.renderer or not self.engine:
            return
        requested = (self.requested or os.environ.get("KLINE_PDF_OCR_LANGUAGES", "eng+chi_sim")).split("+")
        langs = _run([self.engine, "--list-langs"], min(deadline, time.monotonic() + 3))
        installed = set(langs.decode("utf8", "replace").splitlines())
        if self.requested and not set(requested).issubset(installed):
            return
        self.osd = "osd" in installed
        chosen = [lang for lang in requested if re.fullmatch(r"[a-zA-Z_]{2,24}", lang) and lang in installed]
        self.language = "+".join(list(dict.fromkeys(chosen))[:3])

    def review(self, pending):
        # At most one extra pass per request, and only after the primary pages in this
        # document. Never retain pixels or suggestions on a budget shared by ZIP members.
        if (not pending or self.reviewed_names or self.deadline - time.monotonic() < 4
                or not _slot.acquire(blocking=False)):
            return []
        try:
            self.reviewed_names = True
            return _recheck_names(*pending[0], self.engine, self.deadline)
        finally:
            _slot.release()

    def read(self, path, page, body=None, *, color_scan=False, source_page=None, pending=None):
        if self.unavailable:
            return "", "ocr_unavailable"
        now = time.monotonic()
        if self.deadline is None:
            self.deadline = now + self.seconds
        if self.remaining <= 0 or now >= self.deadline or not _slot.acquire(blocking=False):
            return "", "ocr_limit"
        self.remaining -= 1
        try:
            deadline = min(self.deadline, now + 10)
            if not self.language:
                self._prepare(deadline)
                if not self.language:
                    self.unavailable = True
                    return "", "ocr_unavailable"
            # Poppler sees a generated temporary path or single-page buffer. Only
            # rendered pixels go to Tesseract; no user-supplied filename is used.
            render = [self.renderer, "-singlefile", "-scale-to", str(_EDGE),
                      "-f", str(page), "-l", str(page)]
            if body:
                for flag, value in zip(("-x", "-y", "-W", "-H"), body.region):
                    render.extend([flag, str(value)])
            raster = _run([*render, "-gray", path], deadline)
            if not raster.startswith(b"P5") or len(raster) > _EDGE * _EDGE + 256:
                return "", "ocr_failed"
            mode = "1" if self.osd else "3"
            turns = 0
            if not self.osd and not body:
                turns, raster = _orient_scan(raster, self.engine, self.language, deadline)
            if color_scan and not body:
                if turns:
                    painted = _repaint_color_scan(path, source_page, turns, self.renderer, deadline)
                    raster, sealed = painted or (raster, False)
                else:
                    original = raster
                    raster = _suppress_red_seal(raster, [*render, path], deadline)
                    sealed = raster is not original
                # Keep the heading and the addressee in the same text block for
                # sealed Chinese letters; never override OSD, mixed pages or ordinary scans.
                if not self.osd and sealed and "chi_sim" in self.language.split("+"):
                    mode = "6"
            args = [self.engine, "stdin", "stdout", "-l", self.language, "--dpi", "250",
                    "--psm", mode]
            if body:
                args.append("tsv")
            data = _run(args, deadline, raster)
            if len(data) > 256 * 1024:
                return "", "ocr_limit"
            text = data.decode("utf8").replace("\0", "").strip()
            if body:
                text = _body_text(text, body)
            # Tesseract inserts spaces between individual Asian glyphs. Preserve all
            # punctuation, decimals, symbols and Latin word boundaries as recognized.
            text = re.sub(r"(?<=[\u3400-\u9fff])[ \t]+(?=[\u3400-\u9fff])", "", text)
            if (pending is not None and not pending and not self.reviewed_names and not body
                    and "chi_sim" in self.language.split("+") and self.deadline - time.monotonic() >= 4):
                # Offsets refer to the same normalized line endings as the split preview.
                normalized = text.replace("\r\n", "\n").replace("\r", "\n")
                pair = _name_pair(normalized)
                if pair:
                    pending.append((normalized, pair, page, raster))
            return (text, "") if any(c.isalnum() for c in text) else ("", "ocr_failed")
        except (TimeoutError, subprocess.TimeoutExpired):
            return "", "ocr_limit"
        except (FileNotFoundError, PermissionError):
            self.unavailable = True
            return "", "ocr_unavailable"
        except (OSError, subprocess.CalledProcessError, UnicodeError):
            return "", "ocr_failed"
        finally:
            _slot.release()


@dataclass(frozen=True)
class _Image:
    box: tuple
    dpi: float
    simple: bool
    rgb: bool = False


def _dominant_image(page):
    """Measure direct images in rendered PDF coordinates, not in the source's pixel space."""
    try:
        media = page.mediabox
        width, height = float(media.width), float(media.height)
        objects = page["/Resources"]["/XObject"]
        found = []

        def visit(operator, args, cm, _tm):
            if operator != b"Do" or not args:
                return
            a, b, c, d, x, y = map(float, cm)
            if abs(a * d - b * c) < width * height * 0.55:
                return
            image = objects[args[0]]
            if image.get("/Subtype") != "/Image":
                return
            left, bottom = x - float(media.left), y - float(media.bottom)
            px, py = int(image["/Width"]), int(image["/Height"])
            dpi = min(px / math.hypot(a, b), py / math.hypot(c, d)) * 72 / float(page.user_unit)
            simple = (a > 0 and d > 0 and not b and not c and min(px, py) >= 128
                      and not page.rotation and page.cropbox == media)
            rgb = image.get("/ColorSpace") == "/DeviceRGB"
            found.append(_Image((left, bottom, left + a, bottom + d), dpi, simple, rgb))

        page.extract_text(visitor_operand_before=visit)
        return found[0] if found else None
    except Exception:
        # Optional geometry must not discard usable native text.
        return None


@dataclass(frozen=True)
class _Body:
    region: tuple
    header: str
    footer: str


def _body_region(page, image, count):
    """Crop only an unambiguous visible band; never extract a hidden or unpainted object."""
    if not image.simple or count != 1:
        return None
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    left, bottom, right, top = image.box
    if min(left, bottom) < -1 or right > width + 1 or top > height + 1:
        return None
    header, footer = [], []
    for run in page_text(page).runs:
        if not run.text.strip():
            continue
        y = run.y - float(page.mediabox.bottom)
        if not 0 < run.height < height * 0.08 or len(run.text.strip().splitlines()) != 1:
            return None
        if height * 0.8 <= y <= height:
            header.append(run.text)
            top = min(top, y - run.height * 0.5)
        elif 0 <= y <= height * 0.2:
            footer.append(run.text)
            bottom = max(bottom, y + run.height * 1.25)
        else:
            return None
    if not (header or footer) or (top - bottom) * (right - left) < width * height * 0.45:
        return None
    # pdftoppm crops the actual painted page from the top left, after -scale-to.
    scale = _EDGE / max(width, height)
    x, y = math.ceil(max(left, 0) * scale), math.ceil(max(height - top, 0) * scale)
    w = math.floor(min(width, right) * scale) - x
    h = math.floor(min(height - max(bottom, 0), height) * scale) - y
    if min(w, h) < 64:
        return None
    return _Body((x, y, w, h), "".join(header).strip(), "".join(footer).strip())


def _body_text(tsv, body):
    """Accept additional full lines only. Confidence is a rejection gate, never a correction."""
    lines = {}
    for row in tsv.splitlines():
        cols = row.split("\t", 11)
        if len(cols) != 12 or cols[0] != "5" or not cols[11].strip():
            continue
        try:
            score = float(cols[10])
        except ValueError:
            return ""
        if not 0 <= score <= 100:
            return ""
        lines.setdefault(tuple(cols[1:5]), []).append((cols[11], score))
    originals = {"".join(line.split()) for line in (body.header + "\n" + body.footer).splitlines()}
    result = []
    weighted = total = 0
    for words in lines.values():
        text = " ".join(word for word, _ in words)
        if "".join(text.split()) in originals:
            continue
        result.append(text)
        for word, score in words:
            count = sum(c.isalnum() for c in word)
            weighted += count * score
            total += count
    return "\n".join(result) if total >= 4 and weighted / total >= 50 else ""


def _numeric_review(text, image):
    """Review uncertain typography without inferring signs, powers or replacement digits."""
    digits = re.findall(r"\d+", text)
    return bool(digits and ((image and image.dpi < 150) or len(digits) >= 8
                            or re.search(r"\d[\^~±°º⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻‘’“”*]|(?:\d\s*)[×≈≤≥]", text)))


@dataclass
class ScanResult:
    # Entries with no text still identify scan images that must not be saved as extra attachments.
    pages: dict[int, str] = field(default_factory=dict)
    review: list[int] = field(default_factory=list)
    hybrid: dict[int, _Body] = field(default_factory=dict)
    numeric_review: list[int] = field(default_factory=list)
    reasons: set[str] = field(default_factory=set)
    language: str = ""
    native: bool = False
    name_checks: list[dict] = field(default_factory=list)

    def annotate(self, result):
        if not self.pages and not self.review:
            return result
        applied = [n for n, text in self.pages.items() if text]
        skipped = [n for n, text in self.pages.items() if not text]
        flags = set(result.get("warnings", [])) | self.reasons
        if applied:
            flags.add("ocr_applied")
        if skipped:
            flags.add("ocr_partial" if result["content"] else "ocr_required")
        if self.review:
            flags.add("ocr_mixed_review")
        if self.numeric_review:
            flags.add("pdf_numeric_review")
        result["warnings"] = sorted(flags)
        result["ocr"] = {"pages": applied, "skipped_pages": skipped, "review_pages": self.review,
                         "hybrid_pages": list(self.hybrid), "numeric_review_pages": self.numeric_review,
                         "language": self.language}
        if self.name_checks:
            result["ocr"]["name_checks"] = self.name_checks
        return result


def read_scans(document, path, image_count, *, review_names=True):
    budget = _batch.get() or _Budget()
    result = ScanResult()
    pending = [] if review_names else None
    for number, page in enumerate(document.pages, 1):
        text = page_text(page).plain().strip()
        if text:
            result.native = True
            if len(text) > 160 or len("".join(text.split())) > 80:
                continue
        count = image_count(page)
        if not count:
            continue
        image = _dominant_image(page)
        body = None
        if text:
            if not image:
                continue
            body = _body_region(page, image, count)
            if body is None:
                result.review.append(number)
                continue
        color_scan = bool(count == 1 and image and image.rgb and not text)
        recognized, reason = budget.read(path, number, body, color_scan=color_scan, source_page=page, pending=pending)
        result.language = budget.language
        if reason:
            result.reasons.add(reason)
        elif not budget.osd and getattr(page, "rotation", 0):
            result.reasons.add("pdf_layout_review")
        if body:
            if not recognized:
                result.review.append(number)
                continue
            result.hybrid[number] = body
        result.pages[number] = recognized
        if _numeric_review(recognized, image):
            result.numeric_review.append(number)
    result.name_checks = budget.review(pending)
    return result
