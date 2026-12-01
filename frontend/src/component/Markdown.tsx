import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

import type { SourceRef } from '../libs/types'

/**
 * Renders assistant prose.
 *
 * The model emits citation markers as `[^c3]`. Those are rewritten into
 * ordinary markdown links (`[3](#cite-3)`) *before* parsing, so remark handles
 * them as inline nodes and we only need a custom `a` renderer to turn them into
 * chips.
 *
 * The caret is optional in the pattern. A model that writes `[c3]` instead is
 * still saying the same thing, and rendering that as literal text in the middle
 * of an answer is a worse failure than accepting the looser form.
 */
export function Markdown({
  content,
  citations,
  onCitationClick,
}: {
  content: string
  citations: SourceRef[]
  onCitationClick?: (citation: SourceRef, index: number) => void
}) {
  const prepared = content.replace(/\[\^?c(\d+)\]/g, (_match, n) => `[${n}](#cite-${n})`)

  return (
    <div className="md text-[0.9375rem] text-ink-800">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a({ href, children, ...props }) {
            const match = /^#cite-(\d+)$/.exec(href ?? '')
            if (!match) {
              return (
                <a href={href} target="_blank" rel="noreferrer noopener" {...props}>
                  {children}
                </a>
              )
            }

            const index = Number(match[1]) - 1
            const citation = citations[index]
            if (!citation) return null

            return (
              <button
                type="button"
                onClick={() => onCitationClick?.(citation, index)}
                title={`${citation.company} FY${citation.fiscal_year}, page ${citation.page}`}
                className="mx-0.5 inline-flex h-[1.15rem] min-w-[1.15rem] items-center justify-center rounded border border-accent-500/40 bg-accent-50 px-1 align-[0.05rem] text-[0.7rem] font-semibold text-accent-700 transition-colors hover:bg-accent-100"
              >
                {match[1]}
              </button>
            )
          },
          table({ children, ...props }) {
            return (
              <div className="table-scroll">
                <table {...props}>{children}</table>
              </div>
            )
          },
        }}
      >
        {prepared}
      </ReactMarkdown>
    </div>
  )
}
