# Backend

Backend handles the api and all the processing: reading PDFs, searching them, and asking questions about documents and extracting details. The API is built using FastAPI.

This README is for when you want to look inside the backend itself.

---

## Prerequisites

Before running the project, ensure you have the following installed:
* [uv](https://docs.astral.sh/uv/) (Python package manager)

You do **not** need to install Python yourself. `uv sync` reads
`backend/.python-version`, sees this project wants Python 3.12, and downloads it
into a folder for this project only — it does not touch any Python you already
have. If you would rather use your own, 3.12 or newer works.

## Run the backend

Install Dependencies:

* Navigate to the `backend` folder and run the following command

  ```bash
  uv sync
  ```

* `uv sync` installs everything, including the right version of Python. This will automatically create virtual environment and install all the required dependencies and dev-dependencies.

Make sure environment variables are set properly.

Start up docker compose to stand up databases - Postgres and Qdrant

- `docker compose up -d` from the repository root

Start the backend server.

- You can use uvicorn too for running the backend.

  ```bash
  uv run fastapi dev
  ```

  OR

  ```bash
  uv run uvicorn app.main:app --reload --port 8000
  ```

Once it is up you should see a text "Application startup complete"

- API documentation you can click through: **http://localhost:8000/docs**
- A health check that tells you what is and is not working:
  **http://localhost:8000/api/health**

That health check is the fastest way to find out whether your settings are right.

---

## How the files are organised

The web layer is split into layers, and each one only calls the one below it:

```
routes (HTTP only)  →  services (business logic)  →  repositories (SQL)  →  db
```

Routes never touch the database, and services never raise `HTTPException` —
they raise the errors in `core/exceptions.py`, which are mapped to status codes
in one place.

```
app/
  main.py            Builds the app: lifespan, middleware, routers. Nothing else.

  core/              Cross-cutting plumbing.
    config.py        Every setting, read from your .env file.
    exceptions.py    Domain errors (NotFound, PayloadTooLarge, ...) and their HTTP mapping.
    middleware.py    Refuses oversized request bodies before they are read.
    sse.py           Server-Sent Events helpers.

  api/
    router.py        Mounts every route module under /api.
    routes/          The URLs the web page calls. Thin: validate input, call a service.
      chat.py        Ask a question, get the answer streamed back word by word.
      documents.py   Upload a PDF, check the processing status.
      extractions.py The FTE and sustainability data pulled out automatically.
      health.py      What is and is not working.

  schemas/           The shape of the data sent to the web page, one file per domain.

  services/          Business logic.
    document_service.py    Streams uploads to disk, queues ingestion.
    chat_service.py        Runs a chat turn and turns it into SSE events.
    chat_engine.py         plan → retrieve → generate for one question.
    extraction_service.py  Extraction queries and on-demand runs.
    health_service.py      Builds the health report.

  repositories/      Every database query, returning schemas.
    document_repository.py
    extraction_repository.py
    chat_repository.py     Chat history.

  models/            Where the LLM service is chosen.
    manager.py       Reads LLM_PROVIDER and picks one of the two below.
    openAi.py        OpenAI, and anything that copies OpenAI's format.
    azureOpenAi.py   Azure OpenAI.
    prefixedEmbeddings.py   Adds a label some embedding models require.

  parsers/              Reads PDFs and parses those documents.
    docling_parser.py   Uses Docling library for processing PDFs.

  ingest/            Ingest pdfs into databases.
    chunker.py       splits the pdfs into passages.
    vectorstore.py   QdrantDB to save and searche those passages and their vectors.
    pipeline.py      Runs the whole upload process end to end.

  extract/           Finding FTEs numbers and sustainability automatically.
    candidates.py    Picks which passages are worth asking the LLM about.
    prompts.py       What the LLM is asked.
    extractor.py     Makes the LLM call.
    validator.py     Checks the LLM's quote really appears in the report.
    runner.py        Runs it all for one document.

  rag/               Answering a question.
    planner.py       Works out which company and year the question is about.
    retriever.py     Searches for relevant passages.
    reranker.py      Optionally re-sorts them (reranker off by default).
    generator.py     Builds the prompt and streams the answer.

  observability/     Optional tracing, so you can see every step.
  db/                Database tables.

  tests/             Tests.
  recipes/           Safe to ignore, this are model configs for running locally on dgx-spark
```

---

## The API

Everything starts with `/api`.

**Documents**

| | |
|---|---|
| `POST /api/documents` | Upload a PDF |
| `GET /api/documents` | List everything uploaded |
| `GET /api/documents/{id}/status` | How far along the processing is |

**Chat**

| | |
|---|---|
| `POST /api/chat/sessions` | Start a conversation |
| `GET /api/chat/sessions` | List conversations |
| `GET /api/chat/sessions/{id}/messages` | Read a conversation |
| `POST /api/chat/sessions/{id}/messages` | Ask a question. Streams the answer back. |

**Extracted data**

| | |
|---|---|
| `GET /api/extractions/fte` | Employee numbers found in every report |
| `GET /api/extractions/sustainability` | Sustainability targets found |
| `GET /api/extractions/rules` | The rules used, so the web page can show them |
| `POST /api/extractions/{id}/run` | Redo the extraction for one document |

---

## Tests

```bash
uv run pytest
```

101 tests, a few seconds. They use a throwaway database, so running them can never touch your real data.

They do not call any AI service, so they cost nothing and work offline.

---

## Number verification

Every figure in a chat answer is checked against the passage cited for it
(`app/rag/verifier.py`). A figure the cited passage does not contain is sent to
the UI in the `validation` event and saved with the message. The UI shows it in
an amber "could not be verified" box. Possible reasons:

| Reason | Meaning |
|---|---|
| `not_in_cited_chunk` | The answer cites a passage, but that passage does not print this number. It may be computed, converted, rounded or invented. |
| `no_citation` | Neither the sentence nor its paragraph cites a passage. |
| `normalisation_failed` | The number could not be parsed. |

The check accepts both English and Dutch number formats (`21,804` = `21.804`),
thin-space grouping, and accounting parentheses. It skips calendar years and
bare single digits.

---

## Evaluation

`app/evaluation/` runs a golden question set through the same pipeline the chat
uses and scores the answers. Every reference answer in
[`golden.jsonl`](app/evaluation/golden.jsonl) was checked against the report
page it cites.

```bash
uv sync --group eval                                        # RAGAS is an optional extra
uv run --group eval python -m app.evaluation.run            # all metrics
uv run --group eval python -m app.evaluation.run --no-ragas # free, deterministic checks only
```

Ingest the reports the questions refer to first (ABN AMRO 2025, ASML 2025).

| Metric | Judged by | What it asks |
|---|---|---|
| `figure_recall` | code | Did the expected figure appear in the answer? |
| `cited_answers` | code | Does the answer cite at least one retrieved passage? |
| `numbers_verified` | code | Did every figure pass the number verifier? |
| `correct_refusals` | code | When the answer is not in the reports, did the model say so? |
| `faithfulness` | RAGAS | Are the answer's claims supported by the retrieved passages? |
| `factual_correctness` | RAGAS | Does the answer agree with the reference answer? |
| `context_precision` | RAGAS | Are the useful passages ranked near the top? |
| `context_recall` | RAGAS | Did retrieval find everything the reference answer needs? |

The judge is `EVAL_JUDGE_MODEL` / `EVAL_JUDGE_HOST_URL` / `EVAL_JUDGE_API_KEY`.
Each falls back to the matching `LLM_*` setting. A different, stronger judge
gives a less biased score than the model grading itself. Results are written to
`eval-results/<timestamp>/`, and `summary.md` there is a table ready to paste.

---

## Switching LLM or LLM providers

`LLM_PROVIDER` in your `.env` picks the service. `openai` and `azure` both work
today. Adding another one means one new file in `app/models/` and one line in
`manager.py` — nothing else in the app changes, because the rest of the code only
ever sees a generic chat model.

Full details on every setting are in `.env.example` at the repository root.
