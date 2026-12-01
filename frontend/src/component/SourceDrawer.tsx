import { useEffect } from 'react'

import type { SourceRef } from '../libs/types'

/**
 * The provenance panel: given any surfaced value, show the exact sentence that
 * produced it and where it sits in the PDF.
 */
export function SourceDrawer({
  citation,
  onClose,
}: {
  citation: SourceRef | null
  onClose: () => void
}) {
  useEffect(() => {
    if (!citation) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [citation, onClose])

  if (!citation) return null

  return (
    <>
      <div
        className="fixed inset-0 z-40 bg-ink-950/20"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        role="dialog"
        aria-label="Source"
        className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l border-ink-200 bg-white shadow-xl"
      >
        <header className="flex items-start justify-between gap-3 border-b border-ink-200 px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-ink-900">Source</h2>
            <p className="mt-0.5 text-xs text-ink-500">
              {citation.company} · FY{citation.fiscal_year} · page {citation.page}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md px-2 py-1 text-sm text-ink-500 transition-colors hover:bg-ink-100 hover:text-ink-900"
            aria-label="Close source panel"
          >
            ✕
          </button>
        </header>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">
          <section>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-500">
              Verbatim quote
            </h3>
            <blockquote className="rounded-md border-l-[3px] border-accent-500 bg-accent-50/60 px-3.5 py-3 text-sm leading-relaxed text-ink-800">
              {citation.quote}
            </blockquote>
            <p className="mt-2 text-xs text-ink-500">
              Any figure in the answer is copied character-for-character from text like this.
              Nothing is recomputed or rounded.
            </p>
          </section>

          <section>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-500">
              Locator
            </h3>
            <dl className="space-y-1.5 text-xs">
              <Row label="Document" value={citation.document_id} mono />
              <Row label="Chunk" value={citation.chunk_id} mono />
              <Row label="Page" value={String(citation.page)} />
              <Row
                label="Bounding box"
                value={
                  citation.bbox
                    ? citation.bbox.map((n) => n.toFixed(1)).join(', ')
                    : 'not available'
                }
                mono
              />
            </dl>
          </section>
        </div>
      </aside>
    </>
  )
}

function Row({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex gap-3">
      <dt className="w-28 shrink-0 text-ink-500">{label}</dt>
      <dd className={`min-w-0 break-all text-ink-800 ${mono ? 'font-mono text-[0.7rem]' : ''}`}>
        {value}
      </dd>
    </div>
  )
}
