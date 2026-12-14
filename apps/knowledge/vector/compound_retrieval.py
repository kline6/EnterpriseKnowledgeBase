"""Opt-in, two-anchor-pair coverage within the existing retrieval budget."""

import re

from knowledge.vector.retrieval_aliases import MAX_TOP, _pattern, candidate_limit, validate_aliases

COMPOUND_KEY = "retrieval_compound_v1"
_JOIN = re.compile(r"以及|并且|与|和|及|、|[,，;；?？]|(?:\band\b|\bversus\b|\bvs\b)", re.I)
_EXTRA = re.compile(r"另外|此外|顺便|还有|还请|外加|再问|也请|\b(?:also|additionally|furthermore)\b", re.I)
_NUMERIC_SUFFIX = re.compile(r"[,，;；][ \t]*分别给出数值[。．.!！?？]?[ \t]*\Z")
_PAIR = re.compile(r"以及|与|和|及|、")
_TERM = re.compile(r"[一-鿿A-Za-z0-9_./+-]{2,32}")
_DIRECTION = re.compile(r"更[大小高低长短]")
_COMPARISON = re.compile(
    r"(?:请问)?([^与和，,？?]{2,32})[和与]([^与和，,？?]{2,32})哪个"
    r"([^与和，,？?]{2,32})(更[大小高低长短])(?:[?？](?:[ \t]*请给出两个数值[。．.!！?？]?)?)?"
)
_END = re.compile(r"(?:分别|各自|各)?(?:是|为|有)?(?:多少|什么|哪年|何时|哪一天|哪一年|几号|几天|哪里)$")


def strip_numeric_suffix(query):
    """Ignore only a final numeric-format instruction when counting clauses."""
    suffix = _NUMERIC_SUFFIX.search(query)
    return query[:suffix.start()].rstrip() if suffix else query


def _part(entity, topic, source_entity=None, source_topic=None):
    return {"entity": entity, "topic": topic,
            "entity_text": source_entity or entity, "topic_text": source_topic or topic}


def comparison_parts(query):
    """Parse just two named subjects, a shared quantity and a direction."""
    if not query or len(query) > 512 or _EXTRA.search(query):
        return None
    match = _COMPARISON.fullmatch(query.strip())
    if not match:
        return None
    first, second, topic, direction = match.groups()
    if first == second or any(not _TERM.fullmatch(word) or _JOIN.search(word)
                              or re.search(r"哪个|或者?|并|更[大小高低长短]", word)
                              for word in (first, second, topic)):
        return None
    return first, second, topic, direction


def _comparison_plan(parts, rules):
    first, second, topic, _ = parts
    result = []
    for entity in (first, second):
        matches = {(rule["entity"][0], rule["topic"][0]) for rule in rules
                   if entity in rule["entity"] and topic in rule["topic"]}
        if len(matches) != 1:
            return None
        result.append(_part(*matches.pop(), entity, topic))
    if result[0]["entity"] == result[1]["entity"] or result[0]["topic"] != result[1]["topic"]:
        return None
    return result


def _literal_pairs(query):
    # Deliberately narrow templates: without an owner glossary, require the
    # user's exact entity and attribute in the matching text. No translations.
    text = re.sub(r"^(?:请问|请比较|请对比|比较|对比|请给出)", "", query).strip(" ?？。.")
    english = re.fullmatch(
        r"(?i:compare (?:the )?)([A-Za-z][A-Za-z ]{1,31}) (?i:of|for) "
        r"([a-zA-Z0-9._+-]{2,32}) (?i:and|vs) ([a-zA-Z0-9._+-]{2,32})", text,
    )
    if english:
        topic, first, second = english.groups()
        if first != second:
            return [_part(first, topic), _part(second, topic)]
        return None
    terms = [_END.sub("", s.strip()) for s in re.split(r"[,，;；?？]", text)]
    if len(terms) == 2 and all(s.count("的") == 1 for s in terms):
        pairs = [s.split("的") for s in terms]
    elif len(terms) == 1 and terms[0].count("的") == 1 and (
        re.search("分别|各自|各为|各是", query) or re.match(r"^(?:请)?(?:比较|对比)", query)
    ):
        entities, topics = [_PAIR.split(s) for s in terms[0].split("的")]
        if len(entities) * len(topics) != 2:
            return None
        pairs = [(e, t) for e in entities for t in topics]
    else:
        return None
    result = []
    for entity, topic in pairs:
        entity, topic = entity.strip(), topic.strip()
        if any(not _TERM.fullmatch(s) or _JOIN.search(s) for s in (entity, topic)):
            return None
        result.append(_part(entity, topic))
    return result if result[0] != result[1] else None


def compound_plan(query, rules=None):
    """Return exactly two explicit pairs, or abstain. Never infer missing names."""
    if not query or len(query) > 512 or _EXTRA.search(query):
        return None
    if "哪个" in query and _DIRECTION.search(query):
        parts = comparison_parts(query)
        if not parts:
            return None
        if not rules:
            return [_part(subject, parts[2]) for subject in parts[:2]]
        try:
            validate_aliases(rules)
        except ValueError:
            return None
        return _comparison_plan(parts, rules)
    query = strip_numeric_suffix(query)
    # Do not treat two known slots as the whole request if a third intent is present.
    if len(_JOIN.findall(query.rstrip(" ?？!！。;；"))) != 1:
        return None
    if not rules:
        return _literal_pairs(query)
    try:
        validate_aliases(rules)
    except ValueError:
        return None
    found = {"entity": {}, "topic": {}}
    allowed = set()
    for rule in rules:
        allowed.add((rule["entity"][0], rule["topic"][0]))
        for key, mapped in found.items():
            for word in sorted(rule[key], key=len, reverse=True):
                match = _pattern(word).search(query)
                if match:
                    mapped.setdefault(rule[key][0], match)
                    break
    entities, topics = found.values()
    if len(entities) > 2 or len(topics) > 2:
        return None
    if not entities or not topics or len(entities) == len(topics) == 1:
        return _literal_pairs(query)

    def ordered(anchors):
        names = sorted(anchors, key=lambda name: anchors[name].start())
        return names * 2 if len(names) == 1 else names

    result, intervals = [], []
    for entity, topic in zip(ordered(entities), ordered(topics)):
        left, right = entities[entity], topics[topic]
        if (entity, topic) not in allowed or max(left.start(), right.start()) < min(left.end(), right.end()):
            return None
        result.append(_part(entity, topic, left.group(), right.group()))
        if len(entities) == len(topics):
            intervals.append((min(left.start(), right.start()), max(left.end(), right.end())))
        else:
            intervals.append((left if len(entities) == 2 else right).span())
    if not _JOIN.search(query[intervals[0][1]:intervals[1][0]]):
        return None
    return result


def select_compound(rows, plans, sources, top, query=""):
    """Retain a complete pair from one authorized KB, without changing raw scores."""
    if not 2 <= top <= MAX_TOP:
        return rows[:top]
    window = rows[:candidate_limit(top)]
    covered, hints = {}, {}
    for idx, row in enumerate(window):
        pid = str(row["paragraph_id"])
        if pid not in plans or pid not in sources:
            continue
        kid, plan = plans[pid]
        owner, title, content = sources[pid]
        if kid != owner or not isinstance(plan, list):
            continue
        text = re.sub(r"https?://\S+", "", f"{title}\n{content}", flags=re.IGNORECASE)
        parts = []
        wording = query
        for n, part in enumerate(plan):
            if not all(_pattern(part[key]).search(text) for key in ("entity", "topic")):
                continue
            covered.setdefault(kid, {}).setdefault(n, idx)
            parts.append(part)
            for key in ("entity", "topic"):
                wording = _pattern(part[key + "_text"]).sub(lambda _: part[key], wording, count=1)
        if parts:
            hints[idx] = {**row, "alias_match": True, "alias_query": wording,
                          "alias_plan": plan, "alias_parts": parts}
    # Each KB has its own vocabulary. Never combine two partial matches from
    # different KBs, or let an unsupported half-question displace a better row.
    complete = {kid: tuple(m.values()) for kid, m in covered.items() if len(m) == 2}
    chosen = (min(complete, key=lambda k: (max(complete[k]), sum(complete[k])))
              if complete else next(iter(covered), None))
    slots = set(complete.get(chosen, ()))
    hints = {i: hint for i, hint in hints.items()
             if plans[str(window[i]["paragraph_id"])][0] == chosen}
    for i in range(len(window)):
        if len(slots) >= top:
            break
        slots.add(i)
    return [hints.get(i, window[i]) for i in sorted(slots)]
