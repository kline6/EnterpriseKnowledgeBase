"""Optional, per-knowledge-base aliases. No translation, vector mutation or score boost."""

import re
from typing import NamedTuple

META_KEY = "retrieval_aliases_v1"
MAX_TOP = 20


def candidate_limit(top):
    # Share the same verification budget across all lanes and all KBs.
    return min(10 * top, 32)


def lexical_limit(top):
    # Leave room for at least the original K neighbours, including at K=20.
    return min(top, candidate_limit(top) - top)


def blend_candidates(rows, lexical, top):
    """Reserve bounded verification slots for lexical matches outside the ANN window."""
    limit = candidate_limit(top)
    chosen = {}
    for row in [*lexical[:lexical_limit(top)], *rows[:limit]]:
        pid = str(row["paragraph_id"])
        previous = chosen.get(pid)
        if previous is None and len(chosen) >= limit:
            continue
        if previous is None or row["comprehensive_score"] > previous["comprehensive_score"]:
            chosen[pid] = row
    return sorted(chosen.values(), key=lambda row: row["comprehensive_score"], reverse=True)


class Match(NamedTuple):
    entity: str
    topic: str
    query: str


def validate_aliases(rules):
    """Each list starts with a literal spelling present in trusted paragraphs."""
    if not isinstance(rules, list) or len(rules) > 32:
        raise ValueError("Expected at most 32 alias pairs.")
    known = {}
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"entity", "topic"}:
            raise ValueError("Each alias pair requires just entity and topic.")
        for key in ("entity", "topic"):
            forms = rule[key]
            if not isinstance(forms, list) or not 1 <= len(forms) <= 6:
                raise ValueError("Expected 1 to 6 terms for each anchor.")
            for term in forms:
                if (not isinstance(term, str) or not 2 <= len(term) <= 64 or not term.isprintable()
                        or term != " ".join(term.split()) or not any(c.isalnum() for c in term)):
                    raise ValueError("Terms must contain 2 to 64 printable characters and a letter or digit.")
                binding = key, forms[0]
                if known.setdefault(term, binding) != binding:
                    raise ValueError("Each term must map to a single anchor.")
            if len(set(forms)) != len(forms):
                raise ValueError("Duplicate terms within an anchor.")


def _pattern(term):
    # ASCII identifiers can touch CJK prose, but H.265 must not match H.2650 or H.265.1.
    left = r"(?<![\w])(?<!\w[./+-])" if term[0].isascii() else ""
    right = r"(?!\w|[./+-]\w)" if term[-1].isascii() else ""
    return re.compile(left + re.escape(term) + right, re.ASCII)


def match_alias(query, rules, *, include_canonical=False):
    if not rules or not query or len(query) > 2048:
        return None
    try:
        validate_aliases(rules)
    except ValueError:
        return None  # Malformed legacy/imported metadata never changes retrieval.
    matched = None
    for rule in rules:
        entity, topic = rule["entity"], rule["topic"]
        spans = []
        for forms in (entity, topic):
            for term in sorted(forms, key=len, reverse=True):
                found = _pattern(term).search(query)
                if found:
                    spans.append((*found.span(), forms[0]))
                    break
        if len(spans) != 2:
            continue
        spans.sort()
        if matched or spans[0][1] > spans[1][0]:
            return None  # Multi-entity or overlapping requests need the regular retriever.
        canonical = query
        for start, end, replacement in reversed(spans):
            # Adjacent CJK anchors may translate to two separate Latin words.
            if (end == spans[1][0] and replacement[-1].isascii() and canonical[end].isascii()):
                replacement += " "
            canonical = canonical[:start] + replacement + canonical[end:]
        matched = Match(entity[0], topic[0], canonical)
    return matched if matched and (include_canonical or matched.query != query) else None


def select_hits(rows, plans, sources, top, *, blend_candidates=None, verify_blend_alias=None):
    """Blend leads with one verified pair; vector-only keeps its existing last-slot policy."""
    blend = blend_candidates is not None
    if not plans or not (1 if blend else 2) <= top <= MAX_TOP:
        return rows[:top]
    window = (blend_candidates if blend else rows)[:candidate_limit(top)]
    verified_owners = set()
    leader = None
    for i, row in enumerate(window):
        pid = str(row["paragraph_id"])
        if pid not in plans or pid not in sources:
            continue
        kid, plan = plans[pid]
        owner, title, content = sources[pid]
        if kid != owner:
            continue
        text = re.sub(r"https?://\S+", "", f"{title or ''}\n{content or ''}", flags=re.IGNORECASE)
        if _pattern(plan.entity).search(text) and _pattern(plan.topic).search(text):
            if blend and verify_blend_alias is not None and not verify_blend_alias(plan, title, content):
                continue
            window[i] = {**row, "alias_match": True, "alias_query": plan.query}
            if blend:
                verified_owners.add(kid)
                if leader is None:
                    leader = {**window[i], "alias_pair": (plan.entity, plan.topic)}
                continue
            if i >= top:
                return window[:top - 1] + [window[i]]
            return window[:top]
    if blend:
        # Never substitute another event from a planned KB when no authorized,
        # above-threshold source in its window confirms both anchors. Other KBs
        # retain their independent vocabulary and normal retrieval policy.
        result = [leader] if leader else []
        for row in rows:
            if len(result) >= top:
                break
            pid = str(row["paragraph_id"])
            if leader and pid == str(leader["paragraph_id"]):
                continue
            if pid not in plans or plans[pid][0] in verified_owners:
                result.append(row)
        return result
    return rows[:top]
