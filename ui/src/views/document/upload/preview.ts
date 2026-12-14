const warningKeys = new Map([
  ['ocr_mixed_review', 'ocrMixedReview'],
  ['pdf_parse_failed', 'parseFailed'],
  ['pdf_layout_review', 'layoutReview'],
  ['pdf_numeric_review', 'numericReview'],
])
const ocrReasons = new Map([
  ['ocr_unavailable', 'ocrUnavailable'],
  ['ocr_limit', 'ocrLimit'],
  ['ocr_failed', 'ocrFailed'],
])
const ocrCodes = new Set(['ocr_required', 'ocr_applied', 'ocr_partial', ...ocrReasons.keys()])

export type PreviewNotice = {
  name: string
  key: string
  blocking: boolean
  ocr?: {
    pages: string
    skipped: string
    review?: string
    hybrid?: string
    variants?: string[]
    languages: string[]
    reasons: string[]
  }
}

// The parser reports one-based source PDF pages. Preserve gaps instead of implying full coverage.
function pageNumbers(value: unknown): number[] {
  if (!Array.isArray(value)) return []
  return [...new Set<number>(value.filter((n) => Number.isSafeInteger(n) && n > 0))]
}

function pageRanges(pages: number[]) {
  pages.sort((a, b) => a - b)
  const ranges = []
  for (let i = 0; i < pages.length; i++) {
    const first = pages[i]
    while (pages[i + 1] === pages[i] + 1) i++
    ranges.push(first === pages[i] ? String(first) : first + '–' + pages[i])
  }
  return ranges.join(', ')
}

// Show near-identical OCR phrases side by side; never decide which name is correct.
// Only compare text from the same physical page, not digits, punctuation or native text.
function ocrVariants(paragraphs: any[], pages: number[]) {
  const seen = new Map<string, string>()
  const variants = new Set<string>()
  let remaining = 32768
  for (const paragraph of paragraphs) {
    const page = Number(/^PDF p\. (\d+) \(OCR\)/.exec(paragraph?.title)?.[1])
    if (!pages.includes(page) || typeof paragraph?.content !== 'string') continue
    const text = paragraph.content.slice(0, remaining)
    remaining -= text.length
    for (const [run] of text.matchAll(/[\u3400-\u9fff]{7,}/g)) {
      for (let i = 0; i <= run.length - 7; i++) {
        const phrase = run.slice(i, i + 7)
        const key = page + ':' + phrase.slice(0, 3) + phrase.slice(4)
        const prior = seen.get(key)
        if (!prior) seen.set(key, phrase)
        else if (prior !== phrase) variants.add(`${page}: ${prior} / ${phrase}`)
        if (variants.size >= 3) return [...variants]
      }
    }
    if (!remaining) break
  }
  return [...variants]
}

export function previewNotices(documents: any[]): PreviewNotice[] {
  if (!documents.length) return [{ name: '', key: 'emptyPreview', blocking: true }]
  return documents.flatMap((file) => {
    const codes = new Set<string>(Array.isArray(file.warnings) ? file.warnings : [])
    const skippedPages = pageNumbers(file.ocr?.skipped_pages)
    const reviewPages = pageNumbers(file.ocr?.review_pages)
    const unconfirmed = new Set([...skippedPages, ...reviewPages])
    const applied = pageNumbers(file.ocr?.pages).filter((page) => !unconfirmed.has(page))
    const pages = pageRanges(applied)
    const skipped = pageRanges(skippedPages)
    const review = pageRanges(reviewPages)
    const numericReview = pageRanges(pageNumbers(file.ocr?.numeric_review_pages))
    const hasOcr = pages || skipped || [...codes].some((code) => ocrCodes.has(code))
    const blocking = !file.content.some((p: any) => {
      if (typeof p?.content !== 'string') return false
      return hasOcr || review
        ? p.content.replace(/!\[[^\]]*\]\([^)]*\)/g, '').trim()
        : p.content.trim()
    })
    const keys = new Set<string>()
    for (const code of codes) {
      if (!ocrCodes.has(code)) keys.add(warningKeys.get(code) || 'partialPreview')
    }
    if (review) keys.add('ocrMixedReview')
    if (numericReview) keys.add('numericReview')
    const notices: PreviewNotice[] = [...keys].map((key) => {
      const needsReview =
        key === 'ocrMixedReview' ? review : key === 'numericReview' ? numericReview : ''
      return {
        name: file.name,
        key,
        blocking,
        ocr: needsReview
          ? { pages: '', skipped: '', review: needsReview, languages: [], reasons: [] }
          : undefined,
      }
    })
    if (hasOcr && !(blocking && pages && !skipped && codes.has('ocr_applied'))) {
      const variants = applied.length ? ocrVariants(file.content, applied) : []
      if (variants.length) {
        notices.push({
          name: file.name, key: 'ocrVariants', blocking: false,
          ocr: { pages: '', skipped: '', languages: [], reasons: [], variants },
        })
      }
      const reasons = [...ocrReasons].filter(([code]) => codes.has(code)).map(([, key]) => key)
      const languages =
        typeof file.ocr?.language === 'string'
          ? file.ocr.language.split('+').filter((item: string) => /^[a-z0-9_]{2,24}$/i.test(item))
          : []
      // A successful engine call alone is not proof of usable OCR text.
      const key = blocking
        ? 'ocrRequired'
        : skipped || codes.has('ocr_partial') || reasons.length
          ? 'ocrPartial'
          : pages && codes.has('ocr_applied')
            ? 'ocrApplied'
            : 'ocrRequired'
      // Only label a hybrid page when the parser also confirmed usable OCR on that page.
      const hybridPages = new Set(pageNumbers(file.ocr?.hybrid_pages))
      const hybrid =
        !blocking && codes.has('ocr_applied')
          ? pageRanges(applied.filter((page) => hybridPages.has(page)))
          : ''
      notices.push({
        name: file.name,
        key,
        blocking,
        ocr: { pages: blocking ? '' : pages, skipped, hybrid, languages, reasons },
      })
    } else if (blocking && !keys.has('parseFailed')) {
      notices.push({ name: file.name, key: 'emptyPreview', blocking: true })
    }
    return notices
  })
}

type PreviewPair = { source_file_id: string; preview_id: string }
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i

// Only server-issued pairs from this split are eligible. Never derive IDs from links or filenames.
export function previewPairs(documents: any[]) {
  const pairs = new Map<string, PreviewPair>()
  for (const { source_file_id, preview_id } of documents) {
    if (
      typeof source_file_id === 'string' &&
      uuid.test(source_file_id) &&
      typeof preview_id === 'string' &&
      uuid.test(preview_id)
    ) {
      pairs.set(source_file_id + ':' + preview_id, { source_file_id, preview_id })
    }
  }
  return [...pairs.values()]
}

export type OcrNameHit = {
  page: number
  row: number
  start: number
  source: string
  candidate: string
  text: string
}

const hanName = /^[\u3400-\u9fff]{3,32}$/

function oneCharacterApart(a: string, b: string) {
  if (a.length !== b.length) return false
  let diff = 0
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i] && ++diff > 1) return false
  }
  return diff === 1
}

// A hint is not a correction. Locate it again after splitting/editing; page offsets are not
// paragraph offsets. A reviewer's spelling takes precedence over the parser for this preview.
export function ocrNameHits(file: any, term: string): OcrNameHit[] {
  const hits: OcrNameHit[] = []
  if (!Array.isArray(file.warnings) || !file.warnings.includes('ocr_applied')) return hits
  if (term && !hanName.test(term)) return hits
  const pages = new Set(pageNumbers(file.ocr?.pages))
  for (const key of ['review_pages', 'skipped_pages']) {
    for (const page of pageNumbers(file.ocr?.[key])) pages.delete(page)
  }
  const checks: Pick<OcrNameHit, 'page' | 'source' | 'candidate'>[] =
    !term && Array.isArray(file.ocr?.name_checks)
      ? file.ocr.name_checks
          .filter(
            (v: any) =>
              pages.has(v?.page) &&
              typeof v.source === 'string' &&
              typeof v.candidate === 'string' &&
              hanName.test(v.source) &&
              hanName.test(v.candidate) &&
              oneCharacterApart(v.source, v.candidate),
          )
          .sort((a: any, b: any) => b.source.length - a.source.length)
      : []
  if (!term && !checks.length) return hits
  for (const [row, paragraph] of file.content.entries()) {
    const page = Number(/^PDF p\. ([1-9]\d*) \(OCR\)(?: |$)/.exec(paragraph?.title)?.[1])
    const text = paragraph?.content
    if (!pages.has(page) || typeof text !== 'string') continue
    const local = checks.filter((check) => check.page === page)
    if (!term && !local.length) continue
    for (let start = 0; start <= text.length - 3; start++) {
      if (term) {
        const source = text.slice(start, start + term.length)
        if (oneCharacterApart(source, term) && hanName.test(source)) {
          hits.push({ page, row, start, source, candidate: term, text })
        }
      } else {
        const match = local.find((check) => text.startsWith(check.source, start))
        if (!match) continue
        // Two readings for the same text must not silently select whichever arrived first.
        if (local.some((v) => v.source === match.source && v.candidate !== match.candidate)) continue
        hits.push({ page, row, start, source: match.source, candidate: match.candidate, text })
      }
      if (hits.length === 9) return hits // The ninth signals that the visible list is truncated.
    }
  }
  return hits
}
