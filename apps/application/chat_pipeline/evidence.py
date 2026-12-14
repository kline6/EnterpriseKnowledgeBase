"""Narrow default scope checks and opt-in lexical evidence for factual SIMPLE questions.

A matching passage is context, not proof that a generated answer is true. Never
compare embedding, keyword or blend scores here, or fetch additional documents.
"""
import re
import unicodedata
from datetime import date as calendar_date
from typing import NamedTuple

import jieba.posseg

# Handle formatted identifiers as a unit. "AB 7" must not match "AB 70", or
# "AB" in the heading and a stray "7" elsewhere in the document.
# In "the X.420", X belongs to the dotted identifier, not a code "the X".
_CODE = re.compile(r'(?<![a-z0-9])(?:[a-z][a-z0-9]{0,31}[ -](?:\d+[a-z0-9]*|[a-z](?!\.\d)))(?![a-z0-9])')
_VERSION = re.compile(r'(?<!\w)(?<!\w[./+-])[a-z][a-z0-9]{0,31}(?:\.\d+)+(?!\w|[./+-]\w)', re.ASCII)
_LATIN = re.compile(r'[a-z0-9]+')
_WORDS = frozenset(
    'the an is are in on from to with did was were for of and how what where which at when far do does '
    'date year please give tell me only answer this that it its by as about after before who why '.split()
)
_FORMAT = re.compile(r'[?？。!！]\s*(?:请给|只[回复答输]|回答|取[一二三四五两\d]|请结合|please (?:provide|give|respond))')
_WHEN = re.compile(r'哪一?[天年月日]|何时|日期|什么时候|几月|几日|几号|\b(?:when|date|year)\b')
_DATE = re.compile(r'(?<!\d)(?:[12]\d{3}[-./年]\d{1,2}[-./月]\d{1,2}日?|\d{1,2}月\d{1,2}日)(?!\d)')
_MINUTE = re.compile(r'(?<!\d)(?:[01]?\d|2[0-3])(?::[0-5]\d|[时点][0-5]?\d分)(?!\d)')
_HOUR = re.compile(r'(?<!\d)(?:[01]?\d|2[0-3])(?:[时点]|:[0-5]\d)(?!\d)')
_UNRESOLVED = re.compile(r'待(?:定|核实|确认)|未(?:知|定|公布|公开|披露|提供|载明|核实|确定)|不详')
_YEAR = re.compile(r'(?<![a-z0-9-])[12]\d{3}(?!\d)')
_SPLIT = re.compile(r'[。！？!?;；\n]+|\.(?:\s|$)')
_URL = re.compile(r'https?://\S+', re.I)
_CJK_STOP = frozenset('请问 给出 回答 时候 几号 对应 收到 来自 日期 编号 英文名称 英文 英文名 名称 地名 资料 网址'.split())


_ENGLISH_MONTHS = {month.casefold(): number for number, month in enumerate((
    'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December',
), 1)}
_MONTH = '|'.join(_ENGLISH_MONTHS)
_ENGLISH_DATE = re.compile(
    r'(?<!\w)(?<!\w[./+-])(?:(?P<month_first>' + _MONTH + r')[ \t]+(?P<day_second>[0-3]?\d)(?:,[ \t]*|[ \t]+)'
    r'|(?P<day_first>[0-3]?\d)[ \t]+(?P<month_second>' + _MONTH + r')[ \t]+)'
    r'(?P<year>[12]\d{3})(?!\w|[./+-]\w)', re.I | re.ASCII,
)


def _normalize_english_dates(text):
    """Normalize full English dates for validation only; do not rewrite evidence or citations."""
    def replace(match):
        month = match['month_first'] or match['month_second']
        day = match['day_first'] or match['day_second']
        try:
            return calendar_date(int(match['year']), _ENGLISH_MONTHS[month.casefold()], int(day)).isoformat()
        except ValueError:
            return match[0]

    return _ENGLISH_DATE.sub(replace, text)


def _normal(text):
    return unicodedata.normalize('NFKC', text).casefold()


def _codes(text):
    codes = {match.replace('-', ' ') for match in _CODE.findall(text)
             if not (match.endswith(' a') and match[:-2] in _WORDS)}
    return codes | set(_VERSION.findall(text))


class Anchors(NamedTuple):
    codes: set
    latin: set
    numbers: set
    named: set
    nouns: list
    verbs: set
    date: re.Pattern | None
    open_name: bool
    quantity: bool


def _question(text):
    # Ignore trailing format instructions, not the requested entity or fact.
    text = _normal(text)
    core = _FORMAT.split(text, 1)[0]
    codes = _codes(core)
    rest = _CODE.sub(' ', core)
    latin = {word for word in _LATIN.findall(rest) if len(word) > 1 and word not in _WORDS}
    quantity = '多少' in core
    nouns, verbs, named = [], set(), set()
    for word, flag in jieba.posseg.cut(rest, HMM=False):
        if len(word) < 2 or word.isascii() or word in _CJK_STOP:
            continue
        if word.endswith('号') or word + '号' in core:
            named.add(word)
        # A version modifier is part of a quantity request, not a filler word.
        if quantity and word in {'初步', '最终'}:
            nouns.append(word)
        elif flag.startswith('n') or flag == 'j':
            nouns.append(word)
        elif flag.startswith('v'):
            verbs.add(word)
    # Explicit numbered names must not be satisfied by an unrelated date.
    numbers = set(re.findall(r'(\d+)\s*号', core))
    # In "which [type] ..." / "English name" questions, a location or
    # category can be expressed in another language in the source.
    open_name = bool(re.search(r'哪一?[个片座处家]|英文名', core))
    date = _YEAR if re.search(r'哪一?年|\byear\b', text) else _DATE
    if re.search(r'几[时点]几分', core):
        date = _MINUTE
    elif re.search(r'几点(?:钟|[?。]|$)', core):
        date = _HOUR
    elif not _WHEN.search(core):
        date = None
    return Anchors(codes, latin, numbers, named, nouns, verbs, date, open_name, quantity)


def _contains(tokens, word):
    # Inflected words are common in English dates ("launch" / "launched").
    # Never extend an identifier or a number with another character.
    return word in tokens or (word.isalpha() and len(word) > 3 and
                              any(word + suffix in tokens for suffix in ('s', 'd', 'ed')))


def _version_terms(wording, source):
    # Accept edition qualifiers only when the administrator's alias resolved
    # the entity and topic, and the requested qualification is itself visible.
    for phrase, term in (('第一版', 'first edition'), ('首版', 'first edition'),
                         ('版本', 'edition'), ('标准', 'standard')):
        if phrase in wording and phrase not in source:
            if not re.search(r'\b' + term + r'\b', source, re.ASCII):
                return None
            wording = wording.replace(phrase, ' ')
    return wording


def _alias_date_wording(wording):
    # Normalize question forms only on a verified pair; keep all fact qualifiers.
    wording = re.sub(r'年份(?=是|为|[?？。]|$)', '哪年', wording)
    wording = re.sub(r'时间(?=是|为|[?？。]|$)', '日期', wording)
    if _WHEN.search(_normal(wording)):
        wording = re.sub(r'^(?:can|could|would) you (?:please )?(?:give|tell|provide) (?:me )?', '', wording, flags=re.I)
    return wording


def _alias_date_supported(pair, wording, title, visible, date):
    """Recheck a dated alias against one visible event, never an unrelated date in the row."""
    from application.chat_pipeline.compound_evidence import Part, _exact, _parallel_date, _UNKNOWN

    entity, topic = pair
    if not all(_exact(term, wording) for term in pair):
        return False
    heading, body = _URL.sub('', title), _normalize_english_dates(_URL.sub('', visible))
    # Some Markdown imports keep the heading as a separate first block.
    if not heading:
        block = re.match(r'^([^\r\n]{1,200})\r?\n[ \t]*\r?\n', body)
        if block:
            heading, body = block[1], body[block.end():]
    lines = [line.strip() for line in _SPLIT.split(body) if line.strip()]
    events = [line for line in lines if _exact(entity, line) and _exact(topic, line)]
    if events:
        if len(events) != 1 or len(set(date.findall(events[0]))) != 1:
            return False
        # A date attached to an adjacent launch, inspection, etc. does not
        # establish when the requested event occurred.
        # A trailing, explicitly labelled date alone is part of that event.
        line = re.sub(r'[,，]\s*(?=(?:日期[为是:：]|dated\s+)\s*' + date.pattern + r'\s*$)',
                      ' ', events[0], flags=re.I)
        clauses = re.split(r'[,，]|\b(?:and|but|while|before|after|then|until|following)\b|随后|之后|之前',
                           line, flags=re.I)
        event = next((clause for clause in clauses if _exact(entity, clause) and _exact(topic, clause)
                      and date.search(clause)), None)
        if not event:
            return False
        series = re.fullmatch(r'([A-Za-z][A-Za-z -]{0,30}[. -])(\d{1,6})', entity)
        if series and any(n != series[2] for n in re.findall(re.escape(series[1]) + r'(\d+)', event)):
            return False
    elif _parallel_date(Part(entity, topic, entity, topic), heading, lines):
        target = next(i for i, line in enumerate(lines) if _exact(entity, line))
        event = lines[target - 2]  # The corresponding event, not the sibling's date.
    else:
        return False
    if _UNKNOWN.search(event) or re.search(
        r'\b(?:not|never|no|without|planned|scheduled|expected|tentative|predicted|simulated|simulation|might)\b'
        r'|并非|并未|尚未|预计|计划|暂定|预定|模拟', event, re.I,
    ):
        return False

    # The glossary supplies the two anchors, not any additional predicate.
    extra = _question(wording.replace(entity, ' ').replace(topic, ' '))
    tokens = set(_LATIN.findall(_normal(event)))
    if any(not _contains(tokens, word) for word in extra.latin) or any(w not in event for w in extra.nouns):
        return False
    for verb in extra.verbs - {'列出', '记载'}:
        if verb in event:
            continue
        if verb in {'到达', '抵达', '进入', '飞入'} and re.search(r'\b(?:arrived|entered|reached)\b', event, re.I):
            continue
        if verb in {'列入', '登记', '成为'} and re.search(r'\b(?:inscription|inscribed|listed|registered)\b', event, re.I):
            continue
        return False
    return True


def _matches(question, title, content, alias):
    codes, latin, numbers, named, nouns, verbs, when, open_name, quantity = question
    body = _URL.sub('', _normal(content))
    text = _URL.sub('', _normal(title)) + '\n' + body
    if not body.strip() or not codes <= _codes(text):
        return False
    tokens = set(_LATIN.findall(text))
    if any(not _contains(tokens, w) for w in latin):
        return False
    if not numbers <= set(re.findall(r'(\d+)\s*号', text)):
        return False
    # Nouns identify objects / requested attributes. A date elsewhere in the
    # paragraph is not enough for a question about a different person or event.
    if any(word not in text for word in named):
        return False
    # Bare numbers constrain a match; they do not identify its subject.
    # In particular, a year and a shared metric must not bypass a crop name.
    has_latin_subject = any(not word.isdecimal() for word in latin)
    identity = bool(codes or named or has_latin_subject)
    event = any(word in text for word in verbs)
    if not (identity or nouns or verbs):
        return False
    if nouns and nouns[-1] not in text and not (open_name and identity and event):
        return False
    # An acronym cannot stand in for a requested region, version or metric.
    if (not identity or (quantity and not alias)) and any(word not in text for word in nouns):
        return False
    if quantity and any(_UNRESOLVED.search(line) and (not nouns or nouns[-1] in line)
                        for line in _SPLIT.split(body)):
        return False
    mixed_name = bool((codes or has_latin_subject) and nouns)
    if verbs and not event and not (alias or mixed_name):
        return False
    if when:
        dated_body = _normalize_english_dates(body) if alias and when in (_DATE, _YEAR) else body
        return any(when.search(line)
                   and (not nouns or nouns[-1] in line)
                   and (not latin or nouns or alias or
                        any(_contains(set(_LATIN.findall(line)), word) for word in latin))
                   and numbers <= set(re.findall(r'(\d+)\s*号', line))
                   and (not codes or bool(codes & _codes(line)) or (nouns and nouns[-1] in line))
                   and (not verbs or any(word in line for word in verbs) or alias or mixed_name)
                   for line in _SPLIT.split(dated_body))
    return True


_REPORT_YEAR = re.compile(r'(?<!\d)([12]\d{3})年')
_STAGE = re.compile(r'(?:初步|最终)(?=核实|核算|估算|测算|统计)')
_NUMBERED = re.compile(r'[一二三四五六七八九十百零〇两\d]+号')


def default_rows(query, rows, hits, char_limit):
    """Remove explicit scope conflicts, not evidence gaps, from ordinary SIMPLE retrieval."""
    if (not rows or not 0 < len(query) <= 512 or not char_limit
            or any(row.get('hit_handling_method') == 'directly_return' for row in rows)
            or any(hit.get('alias_match') or hit.get('alias_plan') for hit in hits)):
        return rows
    wording = _normal(query)
    if '多少' not in wording and '哪个' not in wording:
        return rows

    # A complete bounded, same-source statistic needs no alternate release.
    # An incomplete request keeps potentially helpful material, unlike anchored mode.
    if '统计公报' in wording or '公告' in wording:
        from application.chat_pipeline.stat_annual_evidence import annual_rows
        from application.chat_pipeline.stat_edition_evidence import stat_edition_rows

        for select in (annual_rows, stat_edition_rows):
            matches = select(query, rows, char_limit)
            if matches:
                keep = {str(r['id']) for r in matches}
                return [r for r in rows if str(r['id']) in keep]

    years = set(_REPORT_YEAR.findall(wording)) if '统计公报' in wording else set()
    stages = set(_STAGE.findall(wording))
    series, numbers = _NUMBERED, set()
    if '哪个' in wording:
        from knowledge.vector.compound_retrieval import comparison_parts

        parts = comparison_parts(wording)
        if parts:
            left, right = (_NUMBERED.split(term) for term in parts[:2])
            if left == right and len(left) == 2 and any(left):
                # A file number elsewhere in the row is not another member of this series.
                series = re.compile(re.escape(left[0]) + _NUMBERED.pattern + re.escape(left[1]))
                numbers = set(parts[:2])
    scopes = [(pattern, wanted) for pattern, wanted in (
        (_REPORT_YEAR, years if len(years) == 1 else set()),
        (_STAGE, stages if len(stages) == 1 else set()),
        (series, numbers),
    ) if wanted]
    if not scopes:
        return rows
    result = []
    for row in rows:
        text = _URL.sub('', _normal((row.get('title') or '') + '\n' + (row.get('content') or '')))
        if not any((found := set(pattern.findall(text))) and found.isdisjoint(wanted)
                   for pattern, wanted in scopes):
            result.append(row)
    return result


def alias_date_verifier(char_limit):
    """Check a dated blend candidate before it consumes the strict TopK slot."""
    parsed = {}

    def verify(plan, title, content):
        wording = _alias_date_wording(plan.query)
        if not _WHEN.search(_normal(wording)):
            return True
        title, content = title or '', content or ''
        room = char_limit - len(title) - 1
        if room <= 0:
            return False
        visible = content[:room]
        wording = _version_terms(wording, _URL.sub('', _normal(title + '\n' + visible)))
        if not wording:
            return False
        if wording not in parsed:
            parsed[wording] = _question(wording)
        anchors = parsed[wording]
        return anchors.date not in (_DATE, _YEAR) or (
            _alias_date_supported((plan.entity, plan.topic), wording, title, visible, anchors.date)
            and _matches(anchors, title, visible, True)
        )

    return verify


def anchored_rows(query, rows, hits, char_limit, report=None):
    """Keep rank and process only authorized visible source text, within prompt budget."""
    # No partial lexical check on arbitrarily long prompts. Long or unresolved
    # questions use the configured answer instead of forwarding unchecked context.
    if not rows or not 0 < len(query) <= 2048:
        return []
    from application.chat_pipeline.compound_evidence import compound_rows
    from application.chat_pipeline.stat_annual_evidence import annual_rows
    from application.chat_pipeline.stat_edition_evidence import stat_edition_rows

    # Recognize bounded same-source statistical requests before they are
    # interpreted as unrelated compound asks. None means not this shape.
    # An empty match is final: do not loosen the accepted evidence set.
    for select in (annual_rows, stat_edition_rows):
        result = select(query, rows, char_limit)
        if result is not None:
            return result

    combined = compound_rows(query, rows, hits, char_limit, report)
    if combined is not None:
        return combined

    aliases = {str(hit['paragraph_id']): hit for hit in hits
               if hit.get('alias_match') is True}
    prepared = {query: _question(query)}
    remaining = char_limit
    selected = []
    for row in rows:
        if remaining <= 0:
            break
        # Only apply a KB owner's canonical spelling to the matching row.
        hint = aliases.get(str(row['id']), {})
        pair = hint.get('alias_pair')
        wording = hint.get('alias_query') or query
        title, content = row.get('title') or '', row.get('content') or ''
        room = remaining - len(title) - 1
        if room <= 0 or (len(content) > room and row.get('hit_handling_method') == 'directly_return'):
            continue
        visible = content[:room]
        if pair:
            wording = _alias_date_wording(wording)
        if wording != query or pair:
            wording = _version_terms(wording, _URL.sub('', _normal(title + '\n' + visible)))
            if not wording:
                continue
        if wording not in prepared:
            if len(wording) > 2048 or len(prepared) >= 32:
                continue
            prepared[wording] = _question(wording)
        if _WHEN.search(wording) and not prepared[wording].date and not _DATE.search(_URL.sub('', visible)):
            continue
        dated_pair = pair and prepared[wording].date in (_DATE, _YEAR)
        if dated_pair and not _alias_date_supported(pair, wording, title, visible, prepared[wording].date):
            continue
        if _matches(prepared[wording], title, visible, wording != query or dated_pair):
            selected.append({**row, 'title': title, 'content': visible})
            remaining = room - len(visible)
    if len(selected) < 2 and re.search(r'(?:结合|引用|根据)\s*[两二多2](?:个)?[段条篇份]', query):
        return []
    return selected
