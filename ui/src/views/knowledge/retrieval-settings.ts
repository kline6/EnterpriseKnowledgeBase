// Match knowledge/vector/retrieval_aliases.py. Keep spelling, punctuation and case literal.
export const MAX_ALIAS_PAIRS = 32
const anchors = ['entity', 'topic'] as const
type Anchor = (typeof anchors)[number]
type Rule = Record<Anchor, string[]>
type Meta = Record<string, unknown>
export type RetrievalDraft = { pairs: Record<Anchor, string>[]; compound: boolean }

function checkRules(rules: Rule[]) {
  if (!Array.isArray(rules) || rules.length > MAX_ALIAS_PAIRS) return { reason: 'limit' }
  const known = new Map<string, { anchor: Anchor; source: string }>()
  for (const [index, rule] of rules.entries()) {
    if (!rule || Object.keys(rule).length !== 2) return { reason: 'invalid' }
    for (const anchor of anchors) {
      const terms = rule[anchor]
      const at = { row: index + 1, anchor }
      if (!Array.isArray(terms) || terms.length < 1 || terms.length > 6)
        return { ...at, reason: 'count' }
      if (new Set(terms).size !== terms.length) return { ...at, reason: 'duplicate' }
      for (const term of terms) {
        if (
          typeof term !== 'string' ||
          !/^.{2,64}$/u.test(term) ||
          !/[\p{L}\p{N}]/u.test(term) ||
          /[\p{Z}\p{C}]/u.test(term.replaceAll(' ', '')) ||
          /^ | $|  /.test(term)
        )
          return { ...at, reason: 'spelling' }
        const bound = known.get(term)
        if (bound && (bound.anchor !== anchor || bound.source !== terms[0]))
          return { ...at, reason: 'conflict' }
        known.set(term, { anchor, source: terms[0] })
      }
    }
  }
}

export function readRetrieval(meta: Meta): RetrievalDraft | null {
  const { retrieval_aliases_v1: rules = [], retrieval_compound_v1: compound = false } = meta
  // Never turn unsupported or malformed imported settings into an empty glossary on save.
  if (typeof compound !== 'boolean' || checkRules(rules as Rule[])) return null
  return {
    compound,
    pairs: (rules as Rule[]).map(({ entity, topic }) => ({
      entity: entity.join('\n'),
      topic: topic.join('\n'),
    })),
  }
}

export function prepareRetrieval(draft: RetrievalDraft, original: Meta) {
  const lines = (text: string) => text.split(/\r\n?|\n/).filter(Boolean)
  const rules = draft.pairs.map(({ entity, topic }) => ({
    entity: lines(entity),
    topic: lines(topic),
  }))
  const error = checkRules(rules)
  if (error) return { error }
  // The edit API replaces meta. Preserve unrelated settings and missing optional keys.
  const meta = { ...original }
  if (rules.length || 'retrieval_aliases_v1' in meta) meta.retrieval_aliases_v1 = rules
  if (draft.compound || 'retrieval_compound_v1' in meta) meta.retrieval_compound_v1 = draft.compound
  return { meta }
}
