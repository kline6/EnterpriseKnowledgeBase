"""Conservative two-fact coverage for opt-in SIMPLE evidence filtering.

Only the already ranked, authorized paragraphs are eligible. Plans specify what
to check; an alias hit by itself is never evidence for either fact.
"""
import re
from typing import NamedTuple

from application.chat_pipeline.evidence import _DATE, _FORMAT, _SPLIT, _URL, _WHEN, _YEAR, _normal, _question
from knowledge.vector.compound_retrieval import comparison_parts, compound_plan, strip_numeric_suffix

_ASK = re.compile(r'哪|几[年月日号]|何时|什么|多少|\b(?:what|where|when|how)\b')
_TWO_SOURCES = re.compile(r'(?:结合|引用|根据)\s*[两二多2](?:个)?[段条篇份]')
_UNKNOWN = re.compile(r'未(?:知|定|公布|提供|找到)|无资料|不详|\b(?:unknown|unavailable|undisclosed|pending)\b')
_WHERE = re.compile(r'哪里|何处|哪[个片座]|地点|\bwhere\b')
_LOCATION_TYPES = {'陨石坑': 'crater', '撞击坑': 'crater', '平原': 'plain', '岛屿': 'island', '城市': 'city'}


class Part(NamedTuple):
    entity: str
    topic: str
    entity_text: str
    topic_text: str


def _exact(word, text):
    # Never treat a substring of a neighbouring technical identifier as a name.
    left = r'(?<!\w)(?<!\w[./+-])' if word[0].isascii() else ''
    right = r'(?!\w|[./+-]\w)' if word[-1].isascii() else ''
    return bool(re.search(left + re.escape(word) + right, text, re.ASCII))


def _parse(raw, query):
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None
    parts = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        part = Part(*(item.get(field) for field in Part._fields))
        if not all(isinstance(value, str) and 0 < len(value) <= 64 for value in part):
            return None
        if not (_exact(part.entity_text, query) and _exact(part.topic_text, query)):
            return None
        parts.append(part)
    if parts[0][:2] == parts[1][:2]:
        return None
    return tuple(parts)


def _parallel_date(part, title, lines):
    """A narrow, same-section parallel construction, not cross-document coreference."""
    series = re.fullmatch(r'([A-Za-z][A-Za-z -]{0,30}[ -])(\d{1,6})', part.entity)
    if not series or not _exact(part.topic, title):
        return False
    targets = [i for i, line in enumerate(lines) if _exact(part.entity, line)]
    if len(targets) != 1 or targets[0] < 2:
        return False
    i = targets[0]
    intro, previous, target = lines[i - 2:i + 1]
    if (not _exact(part.topic, intro) or _DATE.search(intro) or _UNKNOWN.search(intro)
            or re.search(r'\b(?:not|never|no|without)\b', intro, re.I)):
        return False
    # Require a preceding labelled date for a different member of the same
    # numbered series. No extra subjects, dates or free-form event changes.
    prior = re.fullmatch(r'(?:The )?([A-Za-z]+) date for ' + re.escape(series[1])
                         + r'(\d{1,6}) (?:was|is) ' + _DATE.pattern, previous)
    if not prior or prior[2] == series[2]:
        return False
    event = prior[1].casefold()
    if event in {'arrival', 'entry'}:
        if not (re.search(r'\b(?:arrival|entry)\b', title, re.I)
                and re.search(r'\b(?:arrived|entered|reached)\b', intro, re.I)):
            return False
    elif not (_exact(event, _normal(title)) and _exact(event, _normal(intro))):
        return False
    return bool(re.fullmatch(r'For ' + re.escape(part.entity) + r',? it (?:was|is) ' + _DATE.pattern, target))


def _quantity_unit(part, other, body):
    """Require one explicit, subject-bound scalar; do not convert units or infer an answer."""
    mentions = [s.strip() for s in _SPLIT.split(body) if _exact(part.entity, s) and _exact(part.topic, s)]
    if len(mentions) != 1:
        return None
    line = mentions[0]
    if (_UNKNOWN.search(line) or _exact(other.entity, line) or line.count(part.topic) != 1
            or line.index(part.entity) >= line.index(part.topic)):
        return None
    # The numeric value must follow the metric, not an identifier or another
    # attribute. Only explicit, directly comparable lengths are covered here.
    tail = line.split(part.topic, 1)[1]
    match = re.fullmatch(r'\s*(?:约为|约|是|为|:|：|=)?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
                         r'\s*(千米|公里|公尺|米|厘米|毫米|英尺|海里|km|m|cm|mm)', tail)
    return match[1] if match else None


def _supports(part, other, question, title, body, require_value=False):
    # Look only in the source, never URL paths or metadata. Headings help map a
    # synonym but are not themselves a fact. Dated claims require a dated clause.
    if not _exact(part.entity, body) or not _exact(part.topic, title + '\n' + body):
        return False
    ambiguous = part.entity != other.entity and _exact(other.entity, body)
    # A date or location qualifier on one explicit attribute does not also
    # apply to its sibling. Keep any unassigned modifiers: an extra price or
    # provenance request must not silently disappear when splitting.
    scope = _FORMAT.split(question, 1)[0]
    if other.topic != part.topic:
        clauses = re.split(r'[，,;；。?!？！、]|以及|和|与|\band\b', scope)
        scope = ' '.join(s for s in clauses if other.topic_text not in s or part.topic_text in s)
    if not _qualified(scope, (part, other), title + '\n' + body):
        return False
    date = _YEAR if re.search(r'哪一?年|年份|\byear\b', scope) else _DATE if _WHEN.search(scope) else None
    lines = [line.strip() for line in _SPLIT.split(body) if line.strip()]
    numbered = bool(re.search(r'\d', part.entity))
    for line in lines:
        if not (_exact(part.topic, line) or _exact(part.topic_text, line)) or _UNKNOWN.search(line):
            continue
        if (ambiguous or (date and numbered)) and not _exact(part.entity, line):
            continue
        if date and len(date.findall(line)) != 1:
            continue
        if require_value:
            # A model number, a URL or a number in a neighbouring sentence
            # cannot supply the requested measurement.
            value = line
            for term in sorted(set(part + other), key=len, reverse=True):
                value = value.replace(term, ' ')
            if not re.search(r'\d', value) or (ambiguous and _exact(other.entity, line)):
                continue
        if not date and '多少' in scope and not re.search(r'\d', line.replace(part.entity, '')):
            continue
        if _WHERE.search(scope) and not re.search(r'(?:在|是|于|为)\s*[\u3400-\u9fffA-Za-z]{2,}', line):
            continue
        return True
    return date is _DATE and _parallel_date(part, title, lines)


def _qualified(query, plan, text):
    # Check modifiers not covered by the plan, e.g. asking for the price as
    # well as a date. Normalization is limited to question words and categories.
    remainder = re.sub(r"^(?:请)?(?:比较|对比|给出|compare\s+)", "", query, flags=re.I)
    for term in sorted({s for p in plan for s in p[2:]}, key=len, reverse=True):
        remainder = remainder.replace(term, ' ')
    extras = _question(remainder)
    if extras.codes or extras.numbers or extras.latin:
        return False
    for word in extras.nouns:
        if word not in text and not (word in _LOCATION_TYPES and _exact(_LOCATION_TYPES[word], _normal(text))):
            return False
    return True


def compound_rows(query, rows, hits, limit, report):
    """None means a non-compound query. [] means do not answer."""
    comparison = comparison_parts(query)
    if not comparison and re.search(r'[和与].+哪个[^?？。]{1,64}更[大小高低长短]', query):
        return []  # A third request may not disappear into a formatting suffix.
    wording = strip_numeric_suffix(query)
    hints = {str(h['paragraph_id']): h for h in hits if h.get('alias_plan') is not None}
    literal = _parse(compound_plan(query), query) if not hints else None
    if not hints and not literal:
        core = _FORMAT.split(query, 1)[0]
        clauses = re.split(r'[,，;；?？]', core)
        ambiguous = '分别' in core and len(re.findall(r'和|与|、', core)) >= 2
        # Never fall back to single-fact selection for a comparison
        # followed by an unresolved additional request.
        if len(clauses) > 1 and re.match(r'^(?:请)?(?:比较|对比)', core) and re.search(r'和|与|、', clauses[0]):
            ambiguous = True
        if not ambiguous and sum(bool(_ASK.search(part)) for part in clauses) < 2:
            return None
    progress = {'required': 2, 'matched': 0, 'state': 'insufficient'}
    if report is not None:
        report['coverage'] = progress
    options = {}
    multiple = _TWO_SOURCES.search(query)
    for row in rows[:32]:
        hint = hints.get(str(row['id']), {})
        plan = literal or _parse(hint.get('alias_plan'), query)
        owner = row.get('knowledge_id')
        if not plan or not owner or row.get('is_active') is False:
            continue
        title, content = row.get('title') or '', row.get('content') or ''
        size = len(title) + 1 + len(content)
        if size > limit:
            continue  # A clipped clause or broken citation cannot certify a fact.
        body = _URL.sub('', content)
        heading = _URL.sub('', title)
        if row.get('title') is None:
            row = {**row, 'title': ''}
        matched, unit = [], None
        if comparison and ((plan[0].entity_text, plan[1].entity_text, plan[0].topic_text) != comparison[:3]
                           or plan[1].topic_text != comparison[2] or plan[0].topic != plan[1].topic):
            continue
        for i, part in enumerate(plan):
            if not literal and part._asdict() not in (hint.get('alias_parts') or []):
                continue
            if comparison:
                current = _quantity_unit(part, plan[1 - i], body)
                if not current or (unit and unit != current):
                    continue
                unit = current
            elif not _supports(part, plan[1 - i], wording, heading, body, require_value=wording != query):
                continue
            matched.append(i)
        if not matched:
            continue
        progress['matched'] = 1
        if len(matched) == 2 and not multiple:
            progress.update(matched=2, state='complete', source_positions=[1, 1])
            return [row]
        if row.get('hit_handling_method') == 'directly_return':
            continue  # Would collapse a pair to a single partial direct reply.
        previous = options.setdefault((str(owner), plan, unit), [[], []])
        for i in matched:
            for old_size, old in previous[1 - i]:
                if (old_size + size <= limit and str(old['id']) != str(row['id'])
                        and old.get('content') != content):
                    progress.update(matched=2, state='complete', source_positions=[1, 2] if i else [2, 1])
                    return [old, row]
        for i in matched:
            previous[i].append((size, row))
    return []
