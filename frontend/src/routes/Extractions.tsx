import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { useMemo, useState } from 'react'

import { SourceDrawer } from '../component/SourceDrawer'
import { api } from '../libs/api'
import type {
  FTEDatapoint,
  MetricCategory,
  SourceRef,
  SustainabilityTarget,
} from '../libs/types'

const CATEGORY_LABEL: Record<MetricCategory, string> = {
  scope1: 'Scope 1',
  scope2: 'Scope 2',
  scope3: 'Scope 3',
  energy: 'Energy',
  water: 'Water',
  waste: 'Waste',
  diversity: 'Diversity',
  other: 'Other',
}

export default function Extractions() {
  const [activeCitation, setActiveCitation] = useState<SourceRef | null>(null)
  const [company, setCompany] = useState<string>('all')
  const [year, setYear] = useState<string>('all')

  const { data: fte = [], isLoading: fteLoading } = useQuery({
    queryKey: ['fte'],
    queryFn: () => api.fte(),
  })
  const { data: targets = [], isLoading: targetsLoading } = useQuery({
    queryKey: ['sustainability'],
    queryFn: () => api.sustainability(),
  })
  const { data: rules } = useQuery({
    queryKey: ['extraction-rules'],
    queryFn: api.extractionRules,
  })

  const rows = useMemo(() => [...fte, ...targets], [fte, targets])

  const years = useMemo(
    () => [...new Set(rows.map((r) => r.fiscal_year))].sort((a, b) => b - a),
    [rows],
  )

  const companies = useMemo(
    () =>
      [
        ...new Set(
          rows
            .filter((r) => year === 'all' || r.fiscal_year === Number(year))
            .map((r) => r.company),
        ),
      ].sort(),
    [rows, year],
  )

  const selectYear = (next: string) => {
    setYear(next)
    const stillAvailable =
      company === 'all' ||
      rows.some(
        (r) => r.company === company && (next === 'all' || r.fiscal_year === Number(next)),
      )
    if (!stillAvailable) setCompany('all')
  }

  const matches = (row: { company: string; fiscal_year: number }) =>
    (company === 'all' || row.company === company) &&
    (year === 'all' || row.fiscal_year === Number(year))

  const visibleFte = fte.filter(matches)
  const visibleTargets = targets.filter(matches)

  const groups = useMemo(() => {
    const keys = new Set<string>()
    for (const row of [...visibleFte, ...visibleTargets]) {
      keys.add(`${row.company}__${row.fiscal_year}`)
    }
    return [...keys]
      .map((key) => {
        const [name, fy] = key.split('__')
        return { company: name, fiscalYear: Number(fy) }
      })
      .sort((a, b) =>
        a.company === b.company
          ? b.fiscalYear - a.fiscalYear
          : a.company.localeCompare(b.company),
      )
  }, [visibleFte, visibleTargets])

  const loading = fteLoading || targetsLoading

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl px-6 py-6">
        <header className="mb-5">
          <h1 className="text-lg font-semibold text-ink-900">Pre-extracted data</h1>
          <p className="mt-1 max-w-3xl text-sm text-ink-600">
            Pulled out automatically during ingestion — no need to ask the chatbot. Every value
            keeps the page and the sentence it came from.
          </p>
        </header>

        <div className="mb-5 flex flex-wrap items-center gap-2">
          <Select
            label="Company"
            value={company}
            onChange={setCompany}
            options={[{ value: 'all', label: 'All companies' }].concat(
              companies.map((c) => ({ value: c, label: c })),
            )}
          />
          <Select
            label="Fiscal year"
            value={year}
            onChange={selectYear}
            options={[{ value: 'all', label: 'All years' }].concat(
              years.map((y) => ({ value: String(y), label: `FY${y}` })),
            )}
          />
        </div>

        {loading ? (
          <p className="py-16 text-center text-sm text-ink-500">Loading extractions…</p>
        ) : groups.length === 0 ? (
          <p className="py-16 text-center text-sm text-ink-500">
            Nothing matches the current filter.
          </p>
        ) : (
          <div className="space-y-6">
            {groups.map(({ company: name, fiscalYear }) => (
              <ReportCard
                key={`${name}-${fiscalYear}`}
                company={name}
                fiscalYear={fiscalYear}
                fte={visibleFte.filter(
                  (f) => f.company === name && f.fiscal_year === fiscalYear,
                )}
                targets={visibleTargets.filter(
                  (t) => t.company === name && t.fiscal_year === fiscalYear,
                )}
                primaryRule={rules?.primary_fte_rule ?? ''}
                primaryNote={rules?.primary_fte_note ?? ''}
                verbatimRule={rules?.verbatim_rule ?? ''}
                onSource={setActiveCitation}
              />
            ))}
          </div>
        )}
      </div>

      <SourceDrawer citation={activeCitation} onClose={() => setActiveCitation(null)} />
    </div>
  )
}

// --------------------------------------------------------------------------

function ReportCard({
  company,
  fiscalYear,
  fte,
  targets,
  primaryRule,
  primaryNote,
  verbatimRule,
  onSource,
}: {
  company: string
  fiscalYear: number
  fte: FTEDatapoint[]
  targets: SustainabilityTarget[]
  primaryRule: string
  primaryNote: string
  verbatimRule: string
  onSource: (source: SourceRef) => void
}) {
  const primary = fte.find((f) => f.is_primary)

  return (
    <section className="overflow-hidden rounded-lg border border-ink-200 bg-white">
      <header className="border-b border-ink-200 bg-ink-50/60 px-5 py-3">
        <div className="flex items-baseline gap-2.5">
          <h2 className="text-sm font-semibold text-ink-900">{company}</h2>
          <span className="text-xs text-ink-500">FY{fiscalYear}</span>
        </div>
        {verbatimRule && <p className="mt-1 text-xs text-ink-500">{verbatimRule}</p>}
      </header>

      <div className="grid gap-6 p-5 lg:grid-cols-2">
        <div>
          <SectionHeading
            title="Employees / FTE"
            count={fte.length}
            hint={`Primary basis: ${primaryRule}`}
          />

          {fte.length === 0 ? (
            <Empty>No employee figures extracted.</Empty>
          ) : (
            <>
              {primary ? (
                <div className="mb-3 rounded-lg border border-accent-500/30 bg-accent-50/60 px-4 py-3">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-accent-600 px-1.5 py-0.5 text-[0.65rem] font-semibold uppercase tracking-wide text-white">
                      Primary
                    </span>
                    <span className="text-xs text-ink-500">{primaryRule}</span>
                  </div>
                  <div className="mt-1.5 font-mono text-2xl font-semibold text-ink-950">
                    {primary.value_verbatim}
                  </div>
                  <SourceLink source={primary.source} onClick={onSource} />
                </div>
              ) : (
                <div className="mb-3 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-xs text-amber-900">
                  <strong className="font-semibold">No primary figure.</strong> This report does
                  not disclose a value on the {primaryRule} basis, so none is promoted.{' '}
                  {primaryNote}
                </div>
              )}

              <ul className="space-y-1.5">
                {fte
                  .filter((f) => !f.is_primary)
                  .map((row) => (
                    <li
                      key={row.id}
                      className="flex flex-wrap items-center gap-2 rounded-md border border-ink-200 px-3 py-2"
                    >
                      <span className="font-mono text-sm font-semibold text-ink-900">
                        {row.value_verbatim}
                      </span>
                      <Badge tone="neutral">{row.basis.replace('_', '-')}</Badge>
                      <Badge tone="neutral">{row.scope}</Badge>
                      {row.segment_label && <Badge tone="info">{row.segment_label}</Badge>}
                      {row.employment_type !== 'unknown' && (
                        <Badge tone="neutral">{row.employment_type}</Badge>
                      )}
                      {!row.verified && <Badge tone="warn">unverified</Badge>}
                      <span className="ml-auto">
                        <SourceLink source={row.source} onClick={onSource} compact />
                      </span>
                    </li>
                  ))}
              </ul>
            </>
          )}
        </div>

        <div>
          <SectionHeading title="Sustainability targets" count={targets.length} />

          {targets.length === 0 ? (
            <Empty>No targets extracted.</Empty>
          ) : (
            <ul className="space-y-2">
              {targets.map((target) => (
                <li key={target.id} className="rounded-md border border-ink-200 px-3 py-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="info">{CATEGORY_LABEL[target.metric_category]}</Badge>
                    <span className="text-sm font-medium text-ink-900">{target.metric}</span>
                    {!target.verified && <Badge tone="warn">unverified</Badge>}
                  </div>

                  <dl className="mt-2 grid grid-cols-3 gap-2 text-xs">
                    <Cell label="Target">
                      <span className="font-mono font-semibold text-ink-900">
                        {target.target_value_verbatim ?? '—'}
                      </span>
                    </Cell>
                    <Cell label="By">{target.target_year ?? '—'}</Cell>
                    <Cell label="Baseline">
                      {target.baseline_year
                        ? `${target.baseline_year}${
                            target.baseline_value_verbatim
                              ? ` (${target.baseline_value_verbatim})`
                              : ''
                          }`
                        : '—'}
                    </Cell>
                  </dl>

                  {target.status_verbatim && (
                    <p className="mt-1.5 text-xs text-ink-600">
                      Progress: {target.status_verbatim}
                    </p>
                  )}

                  <SourceLink source={target.source} onClick={onSource} compact />
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  )
}

function SectionHeading({
  title,
  count,
  hint,
}: {
  title: string
  count: number
  hint?: string
}) {
  return (
    <div className="mb-2.5">
      <div className="flex items-baseline gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-500">{title}</h3>
        <span className="text-xs text-ink-400">{count}</span>
      </div>
      {hint && <p className="mt-0.5 text-xs text-ink-400">{hint}</p>}
    </div>
  )
}

function SourceLink({
  source,
  onClick,
  compact,
}: {
  source: SourceRef
  onClick: (source: SourceRef) => void
  compact?: boolean
}) {
  return (
    <button
      type="button"
      onClick={() => onClick(source)}
      className={clsx(
        'text-xs text-accent-600 underline underline-offset-2 transition-colors hover:text-accent-700',
        !compact && 'mt-1.5 block',
      )}
    >
      Source · page {source.page}
    </button>
  )
}

function Badge({
  children,
  tone,
}: {
  children: React.ReactNode
  tone: 'neutral' | 'info' | 'warn'
}) {
  return (
    <span
      className={clsx(
        'rounded px-1.5 py-0.5 text-[0.65rem] font-medium',
        tone === 'neutral' && 'bg-ink-100 text-ink-600',
        tone === 'info' && 'bg-accent-50 text-accent-700',
        tone === 'warn' && 'bg-amber-100 text-amber-800',
      )}
    >
      {children}
    </span>
  )
}

function Cell({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-ink-400">{label}</dt>
      <dd className="mt-0.5 text-ink-800">{children}</dd>
    </div>
  )
}

function Empty({ children }: { children: React.ReactNode }) {
  return (
    <p className="rounded-md border border-dashed border-ink-200 px-3 py-4 text-center text-xs text-ink-400">
      {children}
    </p>
  )
}

function Select({
  label,
  value,
  onChange,
  options,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
}) {
  return (
    <label className="flex items-center gap-1.5 text-xs text-ink-500">
      {label}
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="rounded-md border border-ink-200 bg-white px-2 py-1.5 text-sm text-ink-800 outline-none focus:border-accent-500"
      >
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}
