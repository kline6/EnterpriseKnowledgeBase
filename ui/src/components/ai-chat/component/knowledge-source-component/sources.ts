// Responses can contain metadata as JSON text or as a decoded object.
export function sourceMeta(value: unknown): Record<string, any> {
  if (typeof value === 'string') {
    try {
      value = JSON.parse(value)
    } catch {
      return {}
    }
  }
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {}
}

export function uniqueDocuments(paragraphs: any[]) {
  const seen = new Set<string>()
  const documents: any[] = []
  for (const item of paragraphs || []) {
    const name = typeof item?.document_name === 'string' ? item.document_name.trim() : ''
    if (!name) continue
    const meta = sourceMeta(item.meta)
    // Distinct uploads may legitimately have identical display names.
    const key = JSON.stringify([
      item.knowledge_id || item.knowledge_name,
      item.document_id || meta.source_file_id || meta.source_url || name,
    ])
    if (seen.has(key)) continue
    seen.add(key)
    documents.push({ ...item, document_name: name, meta })
  }
  return documents
}

// Offer a direct link to matching stored excerpts, without editing the answer or inferring a URL.
export function datedEvidence(record: any) {
  if (!Array.isArray(record?.paragraph_list)) return
  const answer =
    (typeof record.answer_text === 'string' ? record.answer_text.trim() : '') ||
    (Array.isArray(record.answer_text_list)
      ? record.answer_text_list
          .flat()
          .map((part: any) => part?.content || '')
          .join('')
          .trim()
      : '')
  const match = /^(\d{4})[-./年](\d{1,2})[-./月](\d{1,2})日?[。.]?$/.exec(answer)
  if (!match) return
  const [, year, month, day] = match
  const date = [year, month.padStart(2, '0'), day.padStart(2, '0')].join('-')
  const parsed = new Date(date)
  if (Number.isNaN(parsed.getTime()) || !parsed.toISOString().startsWith(date)) return
  const pattern = new RegExp(
    '(^|[^0-9])' + year + '[-./年]0?' + Number(month) + '[-./月]0?' + Number(day) + '(?![0-9])',
  )
  const paragraphs = record.paragraph_list.filter(
    (item: any) => pattern.test(item?.content || '') || pattern.test(item?.title || ''),
  )
  if (paragraphs.length) return { date, paragraphs }
}
