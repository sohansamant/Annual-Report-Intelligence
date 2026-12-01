import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { useRef, useState } from 'react'

import { api } from '../libs/api'
import type { DocumentRecord, IngestStage, UploadResponse } from '../libs/types'

const STAGES: IngestStage[] = ['queued', 'parsing', 'chunking', 'embedding', 'extracting', 'ready']

export default function Documents() {
  const queryClient = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [notice, setNotice] = useState<{ tone: 'ok' | 'info' | 'error'; text: string } | null>(
    null,
  )

  const { data: documents = [], isLoading } = useQuery({
    queryKey: ['documents'],
    queryFn: api.documents,
  })

  const upload = useMutation({
    mutationFn: api.uploadDocument,
    onSuccess: (result: UploadResponse) => {
      setNotice(
        result.already_ingested
          ? {
              tone: 'info',
              text: `${result.document.filename} was already ingested (identical SHA-256). No duplicate created.`,
            }
          : {
              tone: 'ok',
              text: `${result.document.filename} accepted. Ingestion runs in Phase 2.`,
            },
      )
      queryClient.invalidateQueries({ queryKey: ['documents'] })
    },
    onError: (error: Error) => setNotice({ tone: 'error', text: error.message }),
  })

  const handleFiles = (files: FileList | null) => {
    if (!files?.length) return
    setNotice(null)
    for (const file of Array.from(files)) upload.mutate(file)
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-5xl px-6 py-6">
        <header className="mb-5">
          <h1 className="text-lg font-semibold text-ink-900">Documents</h1>
          <p className="mt-1 text-sm text-ink-600">
            Upload an annual report to add it to the index. Re-uploading the same file will not ingest it again.
          </p>
        </header>

        <div
          onDragOver={(event) => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault()
            setDragging(false)
            handleFiles(event.dataTransfer.files)
          }}
          className={clsx(
            'rounded-lg border-2 border-dashed px-6 py-9 text-center transition-colors',
            dragging ? 'border-accent-500 bg-accent-50' : 'border-ink-300 bg-white',
          )}
        >
          <p className="text-sm text-ink-700">
            Drop a PDF here, or{' '}
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="font-medium text-accent-600 underline underline-offset-2 hover:text-accent-700"
            >
              browse
            </button>
          </p>
          <p className="mt-1 text-xs text-ink-400">PDF only · up to 200 MB</p>
          <input
            ref={inputRef}
            type="file"
            accept="application/pdf,.pdf"
            multiple
            hidden
            onChange={(event) => {
              handleFiles(event.target.files)
              event.target.value = ''
            }}
          />
          {upload.isPending && (
            <p className="mt-3 text-xs text-ink-500">Uploading and hashing…</p>
          )}
        </div>

        {notice && (
          <div
            className={clsx(
              'mt-3 rounded-md border px-4 py-2.5 text-sm',
              notice.tone === 'ok' && 'border-emerald-200 bg-emerald-50 text-emerald-900',
              notice.tone === 'info' && 'border-accent-500/30 bg-accent-50 text-accent-700',
              notice.tone === 'error' && 'border-red-200 bg-red-50 text-red-800',
            )}
          >
            {notice.text}
          </div>
        )}

        <section className="mt-7">
          <h2 className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-ink-500">
            Indexed reports · {documents.length}
          </h2>

          {isLoading ? (
            <p className="py-10 text-center text-sm text-ink-500">Loading…</p>
          ) : (
            <ul className="space-y-2">
              {documents.map((doc) => (
                <DocumentRow key={doc.id} doc={doc} />
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}

function DocumentRow({ doc }: { doc: DocumentRecord }) {
  return (
    <li className="rounded-lg border border-ink-200 bg-white px-4 py-3">
      <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-1">
        <span className="text-sm font-medium text-ink-900">{doc.company}</span>
        <span className="text-xs text-ink-500">FY{doc.fiscal_year}</span>
        <StageChip stage={doc.status} />
        <span className="ml-auto font-mono text-[0.7rem] text-ink-400">
          {doc.content_sha256.slice(0, 12)}…
        </span>
      </div>

      <p className="mt-0.5 truncate text-xs text-ink-500" title={doc.filename}>
        {doc.filename}
      </p>

      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[0.7rem] text-ink-500">
        <span>{doc.page_count || '—'} pages</span>
        <span>{doc.chunk_count || '—'} chunks</span>
        <span>parser: {doc.parser_used}</span>
        <span>pipeline: {doc.pipeline_version}</span>
      </div>

      {doc.status !== 'ready' && doc.status !== 'failed' && <StageBar stage={doc.status} />}

      {doc.error && (
        <p className="mt-2 rounded border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs text-red-800">
          {doc.error}
        </p>
      )}
    </li>
  )
}

function StageBar({ stage }: { stage: IngestStage }) {
  const current = STAGES.indexOf(stage)
  return (
    <div className="mt-2.5 flex items-center gap-1">
      {STAGES.slice(0, -1).map((name, index) => (
        <div key={name} className="flex-1">
          <div
            className={clsx(
              'h-1 rounded-full',
              index < current ? 'bg-accent-600' : index === current ? 'bg-accent-500/40' : 'bg-ink-200',
            )}
          />
          <span
            className={clsx(
              'mt-1 block text-[0.65rem]',
              index === current ? 'font-medium text-accent-700' : 'text-ink-400',
            )}
          >
            {name}
          </span>
        </div>
      ))}
    </div>
  )
}

function StageChip({ stage }: { stage: IngestStage }) {
  return (
    <span
      className={clsx(
        'rounded px-1.5 py-0.5 text-[0.65rem] font-medium',
        stage === 'ready' && 'bg-emerald-100 text-emerald-800',
        stage === 'failed' && 'bg-red-100 text-red-800',
        stage !== 'ready' && stage !== 'failed' && 'bg-amber-100 text-amber-800',
      )}
    >
      {stage}
    </span>
  )
}
