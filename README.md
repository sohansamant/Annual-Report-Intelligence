# Annual Report Intelligence

**Ask questions about company annual reports and get answers that come only from the reports, with a page number and the source sentence behind every figure.**

![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Qdrant](https://img.shields.io/badge/Qdrant-vector%20search-DC244C)
![Docker Compose](https://img.shields.io/badge/docker%20compose-one%20command-2496ED?logo=docker&logoColor=white)
![RAGAS](https://img.shields.io/badge/eval-RAGAS-8A2BE2)

Upload an annual report PDF and ask things like *"What was the CET1 ratio at
the end of 2025?"* or *"By how many FTEs does the bank plan to shrink its
workforce?"*. The answer streams in word by word. Every claim carries a
clickable citation chip that opens the exact passage and page. **Every number
in the answer is checked against the passage it cites.** If the reports don't
contain the answer, the app says so instead of guessing.

It also reads each report on its own and extracts employee numbers (FTEs) and
sustainability targets into a table. Each row is kept only if its quote appears
in the PDF word for word.
---

## Why it is built this way

Financial documents punish the usual RAG failure: a plausible number with no
source. So the design treats an answer with an unchecked figure as a bug.

| | |
|---|---|
| 🔢 **Number verification** | After each answer, every figure is matched against the passage cited *for that sentence*. English and Dutch formats (`21,804` = `21.804`), thin-space grouping and accounting parentheses all compare correctly. A figure the source doesn't print is flagged in the UI.|
| 📎 **Citations, not vibes** | The model answers only from numbered passages and cites each claim as `[^c1]`. The UI turns these into chips that open the source page. |
| 🧾 **Exact-quote extraction** | FTE and climate-target rows are kept only when the model's quote appears character for character in the parsed PDF. |
| 🧭 **Scope-aware retrieval** | A planner reads the company and year out of the question ("ASML in 2025") and applies them as vector-store filters before ranking. |
| 🛡️ **Safe uploads at any size** | Uploads are streamed to disk in 1 MB chunks and hashed as they arrive. A 1 TB upload is refused before a single byte is read. |
| ♻️ **Idempotent ingestion** | A document's identity is the SHA-256 of its bytes. Chunk IDs are deterministic, so re-uploading updates the same rows instead of duplicating them. |
| 📊 **Measured, not assumed** | A golden question set, with every answer checked against its source page, scored with RAGAS plus checks that need no judge model.|
| 🔌 **Any model provider** | OpenAI, Azure OpenAI, or your own vLLM / LM Studio server for the LLM, embeddings and reranker. Switching is a `.env` change. |

---

### Overall Flow

<img src="./Annual-Report-RAG.png" alt="Architecture diagram" width="800">

---

## Quick start

You need [Docker](https://www.docker.com/products/docker-desktop/) and access to
an LLM plus an embedding model (OpenAI, Azure OpenAI, or a self-hosted
OpenAI-compatible server).

```bash
git clone https://github.com/sohansamant/Annual-Report-Intelligence.git
cd Annual-Report-Intelligence
cp .env.example .env          # fill in the three lines for your provider
docker compose up -d --build
```

Open **http://localhost:8080**. That one command starts Postgres, Qdrant, the
FastAPI backend and the React UI (served by nginx).

- The first build takes a while. Docling brings PyTorch with it, so the backend image is about 6 GB.
- Docling's layout models download on the first upload and are cached in a volume.
- Model servers are not part of compose. Hostnames like `my-gpu-box.local` work from inside the containers; for a server on your own machine use `host.docker.internal`.

Then:

1. **Documents** → drag in an annual report PDF from any company's investor-relations site. No reports are included in this repo.
2. Wait until it shows **ready**. A 300-page report takes several minutes on a laptop CPU.
3. **Chat** → ask about it. Click a citation chip to see the source passage.
4. **Extracted Data** → browse the FTE figures and sustainability targets.

---

## How it works

**① Ingest a report** (`POST /api/documents`)

1. **Stream to disk.** The upload is written in 1 MB chunks while a SHA-256 is computed. Oversized bodies are cut off at the ASGI layer, and identical bytes are recognised and skipped.
2. **Parse.** [Docling](https://github.com/docling-project/docling) recovers layout, reading order, headings and tables.
3. **Chunk.** Text is split on section boundaries. Tables stay whole and are split by row only when they exceed the size limit, with the header repeated on each part.
4. **Embed and index.** Vectors go to Qdrant with company and year metadata; chunks and documents go to Postgres.
5. **Extract.** An LLM pulls FTE figures and climate targets from candidate passages. Every finding needs a word-for-word quote.

**② Ask a question** (`POST /api/chat/sessions/{id}/messages`, Server-Sent Events)

1. **Plan.** Detect which companies and fiscal years the question is about.
2. **Retrieve.** Dense vector search in Qdrant, filtered by that scope.
3. **Rerank.** An optional cross-encoder re-orders the candidates and keeps the best few.
4. **Generate.** The LLM answers only from the numbered passages, citing each claim.
5. **Verify.** Every figure is checked against its cited passage.
6. **Stream.** The answer goes back over SSE as `token` events, then `citations`, then `validation`.

The backend is layered **routes → services → repositories → db**. Routes only
handle HTTP, services hold the logic, and every SQL query lives in a repository.

---

## Evaluation

Evaluation runs a golden question set through exactly the pipeline the chat uses and scores the answers:

```bash
cd backend
uv sync --group eval
uv run --group eval python -m app.evaluation.run            # RAGAS + deterministic checks
uv run --group eval python -m app.evaluation.run --no-ragas # free, repeatable checks only
```

| Metric | Judged by | Question it answers |
|---|---|---|
| `figure_recall` | code | Did the expected figure appear in the answer? |
| `cited_answers` | code | Does the answer cite a retrieved passage? |
| `numbers_verified` | code | Did every figure pass the number verifier? |
| `correct_refusals` | code | When the answer isn't in the reports, did the model say so? |
| `faithfulness` | RAGAS | Are the claims supported by the retrieved passages? |
| `factual_correctness` | RAGAS | Does the answer agree with the reference? |
| `context_precision` / `context_recall` | RAGAS | Did retrieval rank the right passages first, and find all of them? |

Results are written to `backend/eval-results/<timestamp>/summary.md` as a table
you can paste in. The judge model is set with `EVAL_JUDGE_*` and falls back to
your `LLM_*` settings.

---

## Tech stack

| Layer | Choice |
|---|---|
| API | FastAPI, Pydantic v2, SQLAlchemy 2 (async), Server-Sent Events |
| Parsing | Docling (layout, reading order, tables) |
| Retrieval | Qdrant (dense vectors + payload filters), optional cross-encoder reranker |
| LLM access | LangChain chat and embedding models: OpenAI, Azure OpenAI, or any OpenAI-compatible server |
| Storage | PostgreSQL 17 |
| Frontend | React 19, Vite, TanStack Query, Tailwind CSS v4 |
| Evaluation | RAGAS 0.4 + deterministic checks |
| Observability | Langfuse (optional) |
| Ops | Docker Compose, nginx, uv |

---

## Project layout

```
backend/              FastAPI app: API, ingestion, RAG, extraction, evaluation → backend/README.md
  app/api/routes/     HTTP endpoints (thin)
  app/services/       Business logic
  app/repositories/   All SQL
  app/rag/            Planner, retriever, reranker, generator, number verifier
  app/ingest/         Parse → chunk → embed → index
  app/extract/        FTE and sustainability extraction
  app/evaluation/     Golden set + RAGAS runner
frontend/             React UI, served by nginx in Docker → frontend/README.md
docs/                 Architecture diagram (and the script that draws it)
docker-compose.yml    Postgres, Qdrant, backend, frontend (+ optional Langfuse)
.env.example          Every setting, explained
```

---

## Local development

Run the databases in Docker and the app on your machine, with hot reload.

```bash
cp .env.example .env
docker compose up -d postgres qdrant
```

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend && npm install && npm run dev
```

Open **http://localhost:5173**. The Vite dev server proxies `/api` to the backend.

```bash
cd backend && uv run pytest     # 101 tests, a few seconds, offline: no model calls
```

<details>
<summary><b>Installing the prerequisites (uv, Node.js, Docker)</b></summary>

| | Why |
|---|---|
| **[uv](https://docs.astral.sh/uv/)** | Runs the Python backend and downloads Python 3.12 for this project by itself. |
| **[Node.js](https://nodejs.org/) 20+** | Runs the frontend dev server. |
| **[Docker Desktop](https://www.docker.com/products/docker-desktop/)** | Runs the databases (or the whole app). |

Check what you already have:

```bash
uv --version && node --version && docker compose version
```

**macOS**

```bash
brew install uv node && brew install --cask docker
```

**Linux (Ubuntu / Debian)**

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

```bash
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt-get install -y nodejs
```

```bash
curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER
```

**Windows:** use WSL2 (`wsl --install`), follow the Linux steps inside Ubuntu,
and turn on Docker Desktop's WSL integration.

</details>

<details>
<summary><b>Tracing with Langfuse</b></summary>

Langfuse shows every step of a question: the plan, the retrieved passages, the
reranker scores, the prompt and the answer. It is optional: with the Langfuse
keys blank, the app behaves the same.

```bash
docker compose --profile tracing up -d
```

Uncomment the two Langfuse keys in `.env`, restart the backend, and open
**http://localhost:3100** (`local@example.com` / `local_dev_password`).

</details>

<details>
<summary><b>Speeding up ingestion</b></summary>

- The first upload downloads Docling's models and can look frozen for a few minutes. This happens once.
- Extraction is the slow part (about 20 minutes for a 450-page report on local models). Lower `EXTRACT_MAX_CANDIDATES` to examine fewer passages, or set `EXTRACT_ON_INGEST=false` to skip extraction and chat right away.

</details>

---

## Troubleshooting

| Symptom | Check |
|---|---|
| The UI loads but nothing works | `http://localhost:8000/api/health` reports which part (parser, Qdrant, reranker, model) is unhappy. |
| Upload seems stuck | On the first upload, Docling is downloading its models. Give it a few minutes. |
| Upload rejected with 413 | The limit is `MAX_UPLOAD_BYTES` (200 MB by default). |
| Chat finds nothing | Check that the document is **ready** on the Documents page, and check the year/company filter above the chat box. |
| Containers can't reach your model server | Use `host.docker.internal` instead of `localhost` for servers on your own machine. |

---

## Known limitations

- **Charts and pictures are ignored.** Only text and tables are indexed, so a figure that appears only in an infographic won't be found.
- **A report's year is the filing year.** A 2025 report also contains 2024 comparison figures, and both are stored under 2025.
- **Ingestion runs in-process.** One document at a time, and jobs queued during a restart are lost. A durable job queue is the next step.

---

## Disclaimer

This is a personal project. It is not affiliated with, endorsed by, or connected
to any company whose public reports are used to test it. No reports are
included in the repository.
