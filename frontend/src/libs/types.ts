/**
 * Hand-kept mirror of `backend/app/schemas.py`.
 * If a field changes there, change it here too
 */

export type Confidence = 'high' | 'medium' | 'low'

export type IngestStage =
  | 'queued'
  | 'parsing'
  | 'chunking'
  | 'embedding'
  | 'extracting'
  | 'ready'
  | 'failed'

export interface SourceRef {
  chunk_id: string
  document_id: string
  company: string
  fiscal_year: number
  page: number
  bbox: number[] | null
  quote: string
}

export interface DocumentRecord {
  id: string
  content_sha256: string
  filename: string
  company: string
  fiscal_year: number
  page_count: number
  status: IngestStage
  parser_used: string
  pipeline_version: string
  chunk_count: number
  ingested_at: string | null
  error: string | null
}

export interface UploadResponse {
  document: DocumentRecord
  job_id: string | null
  already_ingested: boolean
}

export type FteBasis = 'year_end' | 'average' | 'unknown'
export type FteScope = 'group' | 'segment' | 'region' | 'unknown'
export type EmploymentType = 'internal' | 'external' | 'total' | 'unknown'

export interface FTEDatapoint {
  id: string
  document_id: string
  company: string
  fiscal_year: number
  value_verbatim: string
  value_numeric: number | null
  basis: FteBasis
  scope: FteScope
  segment_label: string | null
  employment_type: EmploymentType
  as_of_date: string | null
  is_primary: boolean
  confidence: Confidence
  verified: boolean
  source: SourceRef
}

export type MetricCategory =
  | 'scope1'
  | 'scope2'
  | 'scope3'
  | 'energy'
  | 'water'
  | 'waste'
  | 'diversity'
  | 'other'

export interface SustainabilityTarget {
  id: string
  document_id: string
  company: string
  fiscal_year: number
  metric: string
  metric_category: MetricCategory
  target_value_verbatim: string | null
  target_value_numeric: number | null
  unit: string | null
  direction: 'reduce' | 'increase' | 'maintain' | 'net_zero'
  baseline_year: number | null
  baseline_value_verbatim: string | null
  target_year: number | null
  scope_boundary: string | null
  status_verbatim: string | null
  confidence: Confidence
  verified: boolean
  source: SourceRef
}

export interface UnverifiedNumber {
  value: string
  reason: 'not_in_cited_chunk' | 'no_citation' | 'normalisation_failed'
}

export interface ChatScope {
  companies: string[]
  fiscal_years: number[]
}

export interface ChatMessage {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  citations: SourceRef[]
  unverified_numbers: UnverifiedNumber[]
  scope?: ChatScope | null
}

export interface ChatSession {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
}

export interface HealthStatus {
  status: string
  version: string
  environment: string
  lllm_provider: string
  llm_model: string
  embedding_model: string
  parser: string
  parser_ready: boolean
  parser_detail: string
  database: string
  vector_store: any
  data_source: string
  retrieval_connected: boolean
}

export interface ExtractionRules {
  primary_fte_rule: string
  primary_fte_note: string
  verbatim_rule: string
}
