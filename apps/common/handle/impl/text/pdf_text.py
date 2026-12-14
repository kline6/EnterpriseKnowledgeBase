"""Conservative PDF text reconstruction from pypdf's public visitor API.

Preserve stream order outside validated table blocks. The painted text matrix is important:
several drawing operations (even different scales) can share a text callback.
No change is based on a run of plain digits alone.
"""

import re
from dataclasses import dataclass
from math import hypot

_LAYOUT = "pdf_layout_review"
_NUMERIC = "pdf_numeric_review"
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?$")
_SCRIPT = re.compile(r"^([+\-−–]?)([0-9]+)(?=$|[\s.,;:!?)}\]，。；：])")
_SIGNS = ("-", "+", "−", "–")
_RAISED = str.maketrans("0123456789+-−–", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁻")


@dataclass(slots=True)
class Run:
    text: str
    x: float
    y: float
    height: float
    size: float


@dataclass(slots=True)
class PageText:
    runs: list[Run]
    warnings: set[str]
    table_rows: tuple[str, ...] = ()

    def plain(self, top=None, bottom=None):
        return "".join(
            run.text for run in self.runs
            if (top is None or run.y <= top) and (bottom is None or run.y > bottom)
        ).replace("\0", "")


def _placement(cm, tm):
    # Compose text and current transformation matrices in PDF user space.
    a, b, c, d, e, f = cm
    i, j, k, l, x, y = tm
    return (x * a + y * c + e, x * b + y * d + f,
            hypot(k * a + l * c, k * b + l * d), abs(i * b + j * d))


def _restore_scripts(runs, warnings):
    for index in range(1, len(runs)):
        base, raised = runs[index - 1], runs[index]
        if not base.text or base.text[-1].isspace() or not base.height:
            continue
        glyphs = raised.text
        split_sign = glyphs in _SIGNS and index + 1 < len(runs)
        if split_sign:
            following = runs[index + 1]
            glyphs += following.text
        match = _SCRIPT.match(glyphs)
        if not match:
            continue
        rise = (raised.y - base.y) / base.height
        scale = raised.height / base.height
        if not (0.16 <= rise <= 0.70 and 0.4 <= scale <= 0.87):
            continue
        # A separate column or a heading is not an exponent. Reject large
        # horizontal gaps and signs painted on a different baseline.
        distance = (raised.x - base.x) / base.height
        if not (0 < distance <= 0.9 * len(base.text) + 0.35):
            if base.text[-1].isdigit():
                warnings.add(_NUMERIC)
            continue
        if split_sign and (abs(following.y - raised.y) > 0.12 * base.height
                           or abs(following.height - raised.height) > 0.15 * base.height
                           or not 0 <= following.x - raised.x <= base.height):
            warnings.add(_NUMERIC)
            continue
        sign, digits = match.groups()
        number = _NUMBER.search(base.text)
        if number and (sign or (len(digits) > 1 and len(number[0]) <= 3)):
            # Normalize a typographic minus only when it is part of the
            # raised number. A single digit might instead be a note marker.
            prefix = "^" + ("-" if sign and sign != "+" else sign)
            raised.text = prefix + raised.text[len(sign):]
        else:
            # Preserve e.g. m² and raised note numbers without inferring a
            # mathematical operation. Never concatenate a note with a year.
            if split_sign:
                following.text = digits.translate(_RAISED) + following.text[len(digits):]
            count = min(match.end(), len(raised.text))
            raised.text = raised.text[:count].translate(_RAISED) + raised.text[count:]
            if number:
                warnings.add(_NUMERIC)


def _align_paint(text, pending, size):
    """Match ASCII glyphs exactly while retaining any spaces inserted by pypdf."""
    result = []
    cursor = 0
    for raw, x, y, scale in pending:
        if not raw:
            continue
        if not raw.isascii():
            return []
        start = text.find(raw.decode("ascii"), cursor)
        if start < 0 or text[cursor:start].strip():
            return []
        part = text[cursor:start + len(raw)]
        cursor = start + len(raw)
        # Tj advances glyphs, but the callback may still report the origin
        # of the previous Tm. Group numeric fragments at a common height.
        prior = result[-1] if result else None
        height = size * scale
        if (prior and abs(y - prior.y) < 0.05 and abs(height - prior.height) < 0.05
                and (x == prior.x or (part.isdigit() and prior.text.isdigit() and 0 <= x - prior.x <= height))):
            prior.text += part
        else:
            result.append(Run(part, x, y, height, size))
    if not result or text[cursor:].strip():
        return []
    result[-1].text += text[cursor:]
    return result


_CAPTION = re.compile(r"^\s*(?:表\s*|Table\s+)\d+", re.IGNORECASE)
_CELL_VALUE = re.compile(r"\s*[+\-−]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?%?\s*")
_CELL_UNIT = re.compile(r"\s*(?:\([^()\n]{1,32}\)|（[^（）\n]{1,32}）)\s*")
# Preserve a space when the optional text filter removes tabs.
_CELL_SEP = " \t"


def _cell(parts):
    """Only a complete single-baseline line can be a cell; retain fragmented digits verbatim."""
    if not parts or not (first := parts[0]).height:
        return None
    for left, right in zip(parts, parts[1:]):
        if not 0 <= right.x - left.x <= (len(left.text) + 1) * first.height:
            return None
    for part in parts:
        if ("\n" in part.text or "\r" in part.text or "\t" in part.text
                or abs(part.y - first.y) > first.height * 0.1
                or abs(part.height - first.height) > first.height * 0.1):
            return None
    text = "".join(part.text for part in parts)
    if not text.strip() or len(text) > 128:
        return None
    return Run(text, first.x, first.y, first.height, first.size)


def _column_table(lines, end):
    """Recognize labels + parallel (heading, unit, values) columns painted before their caption."""
    caption = lines[end]
    cursor = end
    columns = []
    h = lines[end - 1].height
    while cursor and lines[cursor - 1] and _CELL_VALUE.fullmatch(lines[cursor - 1].text):
        stop = cursor
        while cursor and lines[cursor - 1] and _CELL_VALUE.fullmatch(lines[cursor - 1].text):
            cursor -= 1
        if stop - cursor < 3 or cursor < 2:
            return None
        cursor -= 2
        block = lines[cursor:stop]
        heading, unit = block[:2]
        if not heading or not unit or not _CELL_UNIT.fullmatch(unit.text) or not any(map(str.isalpha, heading.text)):
            return None
        if any(abs(cell.height - h) > 0.1 * h or abs(cell.x - heading.x) > 4.5 * h for cell in block):
            return None
        if any(not 0.85 * h < a.y - b.y < 6 * h for a, b in zip(block, block[1:])):
            return None
        if columns:
            right = columns[-1]
            if len(block) != len(right) or max(c.x for c in block) + h >= min(c.x for c in right):
                return None
            if any(abs(a.y - b.y) > 0.15 * h for a, b in zip(block, right)):
                return None
        columns.append(block)

    if len(columns) < 2:
        return None
    columns.reverse()
    first = columns[0]
    if not 0 < caption.y - first[0].y < 5 * h:
        return None

    # Match each numeric baseline to one nearby label. A small but consistent
    # font baseline offset is common. Never zip by ordinal or borrow from a neighbouring table.
    rows = []
    index = len(first) - 1
    offset = None
    while index >= 2:
        if not cursor or not (label := lines[cursor - 1]):
            return None
        if (not any(map(str.isalpha, label.text)) or not 2 * h < first[0].x - label.x < 20 * h
                or abs(label.height - h) > 0.1 * h or (rows and label.y - rows[-1].y < 0.85 * h)):
            return None
        delta = label.y - first[index].y
        if all(abs(label.y - column[index].y) <= 0.42 * h for column in columns):
            if offset is not None and abs(delta - offset) > 0.15 * h:
                return None
            offset = delta if offset is None else offset
            text = _CELL_SEP.join([label.text, *(column[index].text for column in columns)])
            index -= 1
        elif delta < 0 and re.match(r"\s*(?:[一二三四五六七八九十]+、|(?:Group|Section)\s+)", label.text, re.I):
            text = label.text
        else:
            return None
        # Keep a complete row together even on the position-clipped bookmark path.
        rows.append(Run(text + "\n", label.x, label.y, label.height, label.size))
        cursor -= 1
    if cursor and (above := lines[cursor - 1]) and abs(above.y - rows[-1].y) <= 0.42 * h:
        return None
    if not min(row.x for row in rows) - h <= caption.x <= columns[-1][0].x + h:
        return None
    titles = _CELL_SEP.join(col[0].text + col[1].text for col in columns)
    heading = first[0]
    return cursor, [
        Run(caption.text + "\n", caption.x, caption.y, caption.height, caption.size),
        Run(titles + "\n", heading.x, heading.y, heading.height, heading.size),
        *reversed(rows),
    ]


def _recover_tables(spans, warnings):
    # Restrict replacement to a fully bounded block of independently painted lines.
    # No page-wide sorting: columns of prose and uncertain tables retain stream order.
    if not any(run.text.lstrip().lower().startswith(("表", "table")) for run in spans):
        return PageText(spans, warnings)
    starts = [0]
    lines = []
    output = []
    table_rows = []
    copied = 0
    for i, run in enumerate(spans):
        if run.text != "\n":
            continue
        line = _cell(spans[starts[-1]:i])
        starts.append(i + 1)
        lines.append(line)
        if (not line or not _CAPTION.match(line.text) or len(lines) < 2
                or not lines[-2] or not _CELL_VALUE.fullmatch(lines[-2].text)):
            continue
        table = _column_table(lines, len(lines) - 1)
        if not table or starts[table[0]] < copied:
            warnings.add(_LAYOUT)
            continue
        start, rows = table
        output.extend(spans[copied:starts[start]])
        output.extend(rows)
        table_rows.extend(row.text.strip() for row in rows[2:] if _CELL_SEP in row.text)
        copied = i + 1
    return PageText(output + spans[copied:] if copied else spans, warnings, tuple(table_rows))


def _extract(page):
    spans = []
    pending = []
    warnings = set()
    width = float(page.mediabox.width)

    def before(op, args, cm, tm):
        if op == b"Ts" and args and float(args[0]) != 0:
            # Explicit text rise is not included in pypdf's text matrix.
            warnings.add(_NUMERIC)
        if op not in (b"Tj", b"TJ") or not args:
            return
        values = args[0] if op == b"TJ" else args
        raw = b"".join(s for s in values if isinstance(s, bytes))
        x, y, scale, rotation = _placement(cm, tm)
        pending.append((raw, x, y, scale))
        if not raw.strip():
            return
        if rotation > 0.15 * scale:
            warnings.add(_LAYOUT)

    def visit(text, cm, tm, font, size):
        if not text:
            return
        x, y, scale, _ = _placement(cm, tm)
        size = float(size)
        # Only split a merged callback if its decoded text agrees byte for
        # byte with the ASCII paint operations. Otherwise retain pypdf's
        # Unicode (especially CID-encoded signs and non-Latin text).
        if len(pending) > 1 and any(abs(p[3] - pending[0][3]) > 0.01 for p in pending):
            aligned = _align_paint(text, pending, size)
            if aligned:
                spans.extend(aligned)
                pending.clear()
                return
            if any(ch.isdigit() for ch in text):
                warnings.add(_NUMERIC)
        spans.append(Run(text, x, y, scale * size, size))
        pending.clear()

    original = page.extract_text(visitor_operand_before=before, visitor_text=visit) or ""
    if "".join(r.text for r in spans) != original:
        return PageText([Run(original, 0, 0, 0, 0)], {_LAYOUT})
    # Flag repeated gutters, not normal word spacing within a long line.
    row_ends = {}
    gutters = set()
    for span in spans:
        text = span.text.strip()
        if not text or not span.height:
            continue
        row = round(span.y / 5)
        if row in row_ends and span.x - row_ends[row] > width * 0.12:
            gutters.add(row)
        # An estimate used solely to surface a warning, never to move text.
        edge = span.x + len(text) * span.height * 0.45
        row_ends[row] = max(edge, row_ends.get(row, edge))
    rotated = _LAYOUT in warnings
    if len(gutters) >= 4:
        warnings.add(_LAYOUT)
    _restore_scripts(spans, warnings)
    if not rotated:
        return _recover_tables(spans, warnings)
    return PageText(spans, warnings)


def page_text(page):
    # Each PdfReader is request-local. Reuse one extraction for text checks,
    # multiple bookmarks on the same page and the eventual content pass.
    cached = getattr(page, "_kline_text", None)
    if not isinstance(cached, PageText):
        try:
            cached = _extract(page)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            cached = PageText([Run(page.extract_text() or "", 0, 0, 0, 0)], {_LAYOUT})
        try:
            page._kline_text = cached
        except AttributeError:
            pass
    return cached


def preview(name, doc, paragraphs):
    result = {"name": name, "content": paragraphs}
    flags = set()
    for page in doc.pages:
        parsed = getattr(page, "_kline_text", None)
        if isinstance(parsed, PageText):
            flags.update(parsed.warnings)
    if flags:
        result["warnings"] = sorted(flags)
    return result
