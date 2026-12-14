type SearchSettings = { search_mode: string; similarity: number }

// One history per open dialog. Store the outgoing value before the number input
// clamps a hybrid cutoff (>1) to the next mode's range.
export function searchThresholds() {
  const saved = new Map<string, number>()
  return {
    reset: () => saved.clear(),
    select(form: SearchSettings, next: string) {
      if (next === form.search_mode) return
      if (Number.isFinite(form.similarity)) saved.set(form.search_mode, form.similarity)
      const related = next === 'blend' ? 'embedding' : 'blend'
      const fallback = next === 'keywords' ? 0 : Math.min(1, saved.get(related) ?? 0.6)
      form.search_mode = next
      form.similarity = saved.get(next) ?? fallback
    },
  }
}
