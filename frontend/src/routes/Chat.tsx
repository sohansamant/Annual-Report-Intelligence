import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import clsx from 'clsx'
import { Markdown } from '../component/Markdown'
import { SourceDrawer } from '../component/SourceDrawer'
import type { ChatMessage, DocumentRecord, SourceRef, UnverifiedNumber } from '../libs/types'
import { api } from '../libs/api'
import { streamSSE } from '../libs/sse'

/**
 * Suggestions are built from what is actually ingested. Last question is deliberate out of corpus
 */
function suggestionsFor(documents: DocumentRecord[]): string[] {
  const ready = documents.filter((d) => d.status === 'ready')
  if (ready.length === 0) return []

  const company = ready[0].company
  const years = [...new Set(ready.map((d) => d.fiscal_year))].sort((a, b) => b - a)
  const latest = years[0]

  const suggestions = [
    `How many employees did ${company} have at the end of ${latest}?`,
    `What are ${company}'s emissions targets?`,
  ]
  if (years.length > 1) {
    suggestions.push(`Compare employee numbers for ${company} between ${years[1]} and ${latest}`)
  } else {
    suggestions.push(`What does the ${latest} report say about climate risk?`)
  }
  suggestions.push(`What was Shell's revenue in ${latest}?`)
  return suggestions
}

/** Composer grows to this height, then scrolls. Keep in sync with `max-h-40`. */
const MAX_COMPOSER_HEIGHT = 160

/** The in-flight assistant turn, before it becomes a persisted message. */
interface StreamingTurn {
  text: string
  citations: SourceRef[]
  unverified: UnverifiedNumber[]
  done: boolean
}

export default function Chat() {
  const queryClient = useQueryClient()

  const [sessionId, setSessionId] = useState<string | null>(null)
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState<StreamingTurn | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [activeCitation, setActiveCitation] = useState<SourceRef | null>(null)
  const [scopeCompanies, setScopeCompanies] = useState<string[]>([])
  const [scopeYears, setScopeYears] = useState<number[]>([])
  const abortRef = useRef<AbortController | null>(null)

  const { data: sessions = [] } = useQuery({ queryKey: ['sessions'], queryFn: api.sessions })
  const { data: documents = [] } = useQuery({ queryKey: ['documents'], queryFn: api.documents })

  const { data: messages = [] } = useQuery({
    queryKey: ['messages', sessionId],
    queryFn: () => api.messages(sessionId!),
    enabled: Boolean(sessionId),
  })

  const createSession = useMutation({
    mutationFn: api.createSession,
    onSuccess: (session) => {
      setSessionId(session.id)
      queryClient.invalidateQueries({ queryKey: ['sessions'] })
    },
  })

  // Abort any in-flight stream when the component unmounts, so navigating away mid-answer does not leak a reader.
  useEffect(() => () => abortRef.current?.abort(), [])

  const send = useCallback(
    async (question: string) => {
      const trimmed = question.trim()
      if (!trimmed || streaming) return

      setError(null)
      setInput('')

      let activeSession = sessionId
      if (!activeSession) {
        activeSession = (await createSession.mutateAsync()).id
      }

      // show the user turn so the UI responds immediately.
      queryClient.setQueryData<ChatMessage[]>(['messages', activeSession], (prev = []) => [
        ...prev,
        {
          id: `optimistic_${Date.now()}`,
          session_id: activeSession!,
          role: 'user',
          content: trimmed,
          created_at: new Date().toISOString(),
          citations: [],
          unverified_numbers: [],
        },
      ])

      setStreaming({ text: '', citations: [], unverified: [], done: false })

      const controller = new AbortController()
      abortRef.current = controller

      try {
        await streamSSE(
          `/api/chat/sessions/${activeSession}/messages`,
          {
            content: trimmed,
            // Only sent when something is selected. An empty scope must stay
            // null rather than an empty filter, so the backend can still read
            // the year out of the question itself.
            scope:
              scopeCompanies.length || scopeYears.length
                ? { companies: scopeCompanies, fiscal_years: scopeYears }
                : null,
          },
          {
            signal: controller.signal,
            onFrame: ({ event, data }) => {
              const payload = data as Record<string, never>
              if (event === 'token') {
                setStreaming((prev) =>
                  prev ? { ...prev, text: prev.text + String(payload.text ?? '') } : prev,
                )
              } else if (event === 'citations') {
                setStreaming((prev) =>
                  prev ? { ...prev, citations: (payload.citations ?? []) as SourceRef[] } : prev,
                )
              } else if (event === 'validation') {
                setStreaming((prev) =>
                  prev
                    ? {
                        ...prev,
                        unverified: (payload.unverified_numbers ?? []) as UnverifiedNumber[],
                      }
                    : prev,
                )
              } else if (event === 'done') {
                setStreaming((prev) => (prev ? { ...prev, done: true } : prev))
              } else if (event === 'error') {
                setError(String(payload.detail ?? 'The stream failed'))
              }
            },
          },
        )
      } catch (err) {
        if ((err as Error).name !== 'AbortError') {
          setError(err instanceof Error ? err.message : 'Something went wrong')
        }
      } finally {
        abortRef.current = null
        setStreaming(null)
        // Refetch so the rendered turn comes from the persisted record, which is what a page reload would show.
        await queryClient.invalidateQueries({ queryKey: ['messages', activeSession] })
        queryClient.invalidateQueries({ queryKey: ['sessions'] })
      }
    },
    [createSession, queryClient, scopeCompanies, sessionId, scopeYears, streaming]
  )

  const isBusy = streaming !== null

  return (
    <div className="flex h-full">
      <SessionSidebar
        sessions={sessions}
        activeId={sessionId}
        disabled={isBusy}
        onSelect={setSessionId}
        onNew={() => {
          setSessionId(null)
          setError(null)
          queryClient.removeQueries({ queryKey: ['messages'] })
        }}
      />
      <section className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl px-6 py-6">
            
            {messages.length === 0 && !streaming ? (
              <EmptyState documents={documents} onPick={send} />
            ) : (
              <div className="space-y-6">
                {messages.map((message) => (
                  <MessageBubble
                    key={message.id}
                    message={message}
                    onCitationClick={setActiveCitation}
                  />
                ))}

                {streaming && (
                  <article>
                    <RoleLabel role="assistant" />
                    <div className="rounded-lg border border-ink-200 bg-white px-4 py-3.5">
                      {streaming.text ? (
                        <Markdown
                          content={streaming.text}
                          citations={streaming.citations}
                          onCitationClick={setActiveCitation}
                        />
                      ) : (
                        <p className="text-sm text-ink-400">Searching the reports…</p>
                      )}
                      {!streaming.done && <span className="streaming-caret" />}
                    </div>
                  </article>
                )}
              </div>
            )}

            {error && (
              <div className="mt-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
                {error}
              </div>
            )}
          </div>
        </div>
        <ScopeBar
          documents={documents}
          companies={scopeCompanies}
          years={scopeYears}
          onToggleCompany={(name) =>
            setScopeCompanies((prev) =>
              prev.includes(name) ? prev.filter((c) => c !== name) : [...prev, name],
            )
          }
          onToggleYear={(year) =>
            setScopeYears((prev) =>
              prev.includes(year) ? prev.filter((y) => y !== year) : [...prev, year],
            )
          }
          onClear={() => {
            setScopeCompanies([])
            setScopeYears([])
          }}
        />

        <Composer
        value={input}
        onChange={setInput}
        onSubmit={() => send(input)}
        onStop={() => abortRef.current?.abort()}
        busy={isBusy}
        />

        <SourceDrawer citation={activeCitation} onClose={() => setActiveCitation(null)} />
      </section>
    </div>
  )
}

// --------------------------------------------------------------------------
// Indiviual components, usually these will be hoisted into "components" folder but keeping it here for quick access

function RoleLabel({ role }: { role: string }) {
  return (
    <div className="mb-1.5 text-xs font-medium capitalize text-ink-500">
      {role === 'assistant' ? 'Assistant' : role}
    </div>
  )
}

function MessageBubble({ 
  message, 
  onCitationClick
}: {
  message: ChatMessage,
  onCitationClick: (citation: SourceRef) => void
}) {
  if(message.role === 'user') {
    return(
      <article className="flex justify-end">
        <div className="max-w-[85%] rounded-lg bg-accent-600 px-4 py-2.5 text-[0.9375rem] text-white">
          {message.content}
        </div>
      </article>
    )
  }

  return (
    <article>
      <RoleLabel role="assistant" />
      <div className="rounded-lg border border-ink-200 bg-white px-4 py-3.5">
        <Markdown
          content={message.content}
          citations={message.citations}
          onCitationClick={onCitationClick}
        />

        {message.unverified_numbers.length > 0 && (
          <div className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <strong className="font-semibold">
              {message.unverified_numbers.length} figure
              {message.unverified_numbers.length === 1 ? '' : 's'} could not be verified
            </strong>{' '}
            against the cited source:{' '}
            {message.unverified_numbers.map((u) => u.value).join(', ')}
          </div>
        )}

        {message.citations.length > 0 && (
          <footer className="mt-3.5 flex flex-wrap items-center gap-1.5 border-t border-ink-100 pt-3">
            <span className="mr-0.5 text-xs text-ink-500">Sources</span>
            {message.citations.map((citation, index) => (
              <button
                key={citation.chunk_id}
                type="button"
                onClick={() => onCitationClick(citation)}
                className="inline-flex items-center gap-1.5 rounded-full border border-ink-200 bg-ink-50 py-1 pl-1.5 pr-2.5 text-xs text-ink-700 transition-colors hover:border-accent-500/40 hover:bg-accent-50"
              >
                <span className="grid size-4 place-items-center rounded-full bg-accent-600 text-[0.6rem] font-semibold text-white">
                  {index + 1}
                </span>
                {citation.company} · p.{citation.page}
              </button>
            ))}
          </footer>
        )}
      </div>
    </article>
  )
}

function SessionSidebar({
  sessions,
  activeId,
  disabled,
  onSelect,
  onNew,
}: {
  sessions: { id: string; title: string; message_count: number }[]
  activeId: string | null
  disabled: boolean
  onSelect: (id: string) => void
  onNew: () => void
}) {
  return (
    <aside className="hidden w-60 shrink-0 flex-col border-r border-ink-200 bg-white md:flex">
      <div className="p-3">
        <button
          type="button"
          onClick={onNew}
          disabled={disabled}
          className="w-full rounded-md border border-ink-200 px-3 py-2 text-sm font-medium text-ink-700 transition-colors hover:bg-ink-50 disabled:opacity-50"
        >
          + New conversation
        </button>
      </div>
      <nav className="min-h-0 flex-1 overflow-y-auto px-2 pb-3">
        {sessions.length === 0 ? (
          <p className="px-2 py-3 text-xs text-ink-400">No conversations yet.</p>
        ) : (
          sessions.map((session) => (
            <button
              key={session.id}
              type="button"
              onClick={() => onSelect(session.id)}
              disabled={disabled}
              className={clsx(
                'mb-0.5 w-full truncate rounded-md px-2.5 py-2 text-left text-sm transition-colors disabled:opacity-50',
                session.id === activeId
                  ? 'bg-accent-50 font-medium text-accent-700'
                  : 'text-ink-600 hover:bg-ink-50',
              )}
              title={session.title}
            >
              {session.title}
            </button>
          ))
        )}
      </nav>
    </aside>
  )
}

/**
 * Narrows retrieval to particular reports.
 */
function ScopeBar({
  documents,
  companies,
  years,
  onToggleCompany,
  onToggleYear,
  onClear,
}: {
  documents: DocumentRecord[]
  companies: string[]
  years: number[]
  onToggleCompany: (name: string) => void
  onToggleYear: (year: number) => void
  onClear: () => void
}) {
  const ready = documents.filter((d) => d.status === 'ready')
  const allCompanies = [...new Set(ready.map((d) => d.company))].sort()
  const allYears = [...new Set(ready.map((d) => d.fiscal_year))].sort((a, b) => b - a)

  // Nothing to filter by until more than one report is ingested.
  if (allCompanies.length + allYears.length <= 2) return null

  const active = companies.length > 0 || years.length > 0

  return (
    <div className="border-t border-ink-200 bg-ink-50/50 px-6 py-2">
      <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-1.5">
        <span
          className="mr-1 text-xs font-medium text-ink-500"
          title="Filters by which report to search. A report carries the prior year's comparatives, so FY2025 also contains 2024 figures."
        >
          Report
        </span>

        {allCompanies.length > 1 &&
          allCompanies.map((name) => (
            <Chip
              key={name}
              active={companies.includes(name)}
              onClick={() => onToggleCompany(name)}
            >
              {name}
            </Chip>
          ))}

        {allYears.length > 1 &&
          allYears.map((year) => (
            <Chip key={year} active={years.includes(year)} onClick={() => onToggleYear(year)}>
              FY{year}
            </Chip>
          ))}

        {active ? (
          <button
            type="button"
            onClick={onClear}
            className="ml-1 text-xs text-ink-500 underline underline-offset-2 hover:text-ink-800"
          >
            clear
          </button>
        ) : (
          <span className="ml-1 text-xs text-ink-400">
            all reports — or just name a year in your question
          </span>
        )}
        {years.length > 0 && (
          <span className="ml-1 text-xs text-ink-400">
            filtering by report, not by the year a figure refers to
          </span>
        )}
      </div>
    </div>
  )
}

function Chip({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={
        active
          ? 'rounded-full border border-accent-500 bg-accent-600 px-2.5 py-0.5 text-xs font-medium text-white'
          : 'rounded-full border border-ink-200 bg-white px-2.5 py-0.5 text-xs text-ink-600 transition-colors hover:border-ink-300 hover:bg-ink-50'
      }
    >
      {children}
    </button>
  )
}

function Composer({
  value,
  onChange,
  onSubmit,
  onStop,
  busy,
}: {
  value: string
  onChange: (value: string) => void
  onSubmit: () => void
  onStop: () => void
  busy: boolean
}) {
  const ref = useRef<HTMLTextAreaElement>(null)

  // useLayoutEffect and not useEffect so the resize happens before paint and the
  // field doesn't visibly jump on first render.

  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = '0px'
    void el.offsetHeight // force synchronous reflow against the collapsed box
    el.style.height = `${Math.min(el.scrollHeight, MAX_COMPOSER_HEIGHT)}px`
  }, [value])

  return (
    <div className="border-t border-ink-200 bg-white px-6 py-3.5">
      <div className="mx-auto flex max-w-3xl items-end gap-2">
        <textarea
          ref={ref}
          rows={1}
          value={value}
          disabled={busy}
          placeholder="Ask about FTE, sustainability targets, or compare across companies…"
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            // Enter sends; Shift+Enter adds a newline.
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault()
              onSubmit()
            }
          }}
          className="max-h-40 min-h-[2.6rem] flex-1 resize-none rounded-lg border border-ink-200 px-3.5 py-2.5 text-[0.9375rem] outline-none transition-colors placeholder:text-ink-400 focus:border-accent-500 disabled:bg-ink-50"
        />
        {busy ? (
          <button
            type="button"
            onClick={onStop}
            className="h-[2.6rem] rounded-lg border border-ink-300 px-4 text-sm font-medium text-ink-700 transition-colors hover:bg-ink-50"
          >
            Stop
          </button>
        ) : (
          <button
            type="button"
            onClick={onSubmit}
            disabled={!value.trim()}
            className="h-[2.6rem] rounded-lg bg-accent-600 px-4 text-sm font-medium text-white transition-colors hover:bg-accent-700 disabled:opacity-40"
          >
            Send
          </button>
        )}
      </div>
    </div>
  )
}

function EmptyState({
  documents,
  onPick,
}: {
  documents: DocumentRecord[]
  onPick: (question: string) => void
}) {
  const suggestions = suggestionsFor(documents)
  const ready = documents.filter((d) => d.status === 'ready')

  return (
    <div className="py-10">
      <h1 className="text-lg font-semibold text-ink-900">Ask about the annual reports</h1>
      <p className="mt-1.5 max-w-xl text-sm text-ink-600">
        {ready.length === 0 ? (
          <>No reports ingested yet — upload one on the Documents tab and questions will be
          answered from it.</>
        ) : (
          <>
            Answers come only from the {ready.length} ingested report
            {ready.length === 1 ? '' : 's'}, and every claim carries a citation you can click
            through to the exact page. Ask for something the reports don&apos;t cover and it will
            say so rather than invent a figure.
          </>
        )}
      </p>
      <div className="mt-5 grid gap-2 sm:grid-cols-2">
        {suggestions.map((suggestion) => (
          <button
            key={suggestion}
            type="button"
            onClick={() => onPick(suggestion)}
            className="rounded-lg border border-ink-200 bg-white px-3.5 py-3 text-left text-sm text-ink-700 transition-colors hover:border-accent-500/40 hover:bg-accent-50"
          >
            {suggestion}
          </button>
        ))}
      </div>
      {suggestions.length > 0 && (
        <p className="mt-3 text-xs text-ink-400">
          The last one asks about a company that isn&apos;t ingested — the model should decline
          rather than answer from memory.
        </p>
      )}
    </div>
  )
}