"""Run the golden question set through the full pipeline and score it.

    uv run --group eval python -m app.evaluation.run                 # everything
    uv run --group eval python -m app.evaluation.run --no-ragas      # deterministic checks only
    uv run --group eval python -m app.evaluation.run --only abn-cet1 --only asml-rnd

Every question goes through the same code path as the chat UI — planner,
retriever, reranker, generator, number verifier — against whatever is indexed
in your Postgres and Qdrant. Ingest the reports named in `golden.jsonl` first.

Two kinds of score come out:

* **Deterministic checks** (`checks.py`): did the expected figure appear, was
  the answer cited, did every figure verify against its source, did the model
  decline when the answer is not in the corpus.
* **RAGAS metrics**, judged by an LLM (EVAL_JUDGE_* settings, falling back to
  LLM_*): faithfulness, factual correctness, context precision and recall.

Results land in `eval-results/<timestamp>/` as `results.jsonl` (one row per
question, with the answer and contexts) and `summary.md` (a table you can
paste into a README).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.evaluation import checks
from app.rag.generator import strip_markers
from app.services import chat_engine

logger = logging.getLogger("app.evaluation")

HERE = Path(__file__).resolve().parent
DEFAULT_DATASET = HERE / "golden.jsonl"
DEFAULT_OUT = HERE.parents[1] / "eval-results"

RAGAS_METRICS = ("faithfulness", "factual_correctness", "context_precision", "context_recall")


@dataclass
class Case:
    id: str
    question: str
    reference: str
    figures: list[list[str]] = field(default_factory=list)
    expect_refusal: bool = False
    source: str = ""


@dataclass
class Row:
    id: str
    question: str
    reference: str
    answer: str
    contexts: list[str]
    seconds: float
    retrieved: int
    unverified: list[dict[str, str]]
    figure_recall: float | None
    cited: bool
    numbers_verified: bool
    refusal_correct: bool | None
    ragas: dict[str, float | None] = field(default_factory=dict)
    error: str | None = None


def load_cases(path: Path, only: list[str] | None) -> list[Case]:
    cases = [Case(**json.loads(line)) for line in path.read_text().splitlines() if line.strip()]
    if only:
        cases = [c for c in cases if c.id in set(only)]
    return cases


# --------------------------------------------------------------------------
# Answering
# --------------------------------------------------------------------------
async def answer(case: Case) -> Row:
    result = chat_engine.TurnResult()
    started = time.perf_counter()
    error = None
    try:
        async for _ in chat_engine.stream_turn(case.question, [], None, result):
            pass
    except Exception as exc:  # one broken question must not end the run
        logger.exception("Answering %s failed", case.id)
        error = f"{exc.__class__.__name__}: {exc}"
    seconds = time.perf_counter() - started

    refused = checks.is_refusal(result.answer)
    return Row(
        id=case.id,
        question=case.question,
        reference=case.reference,
        answer=result.answer,
        contexts=result.contexts,
        seconds=round(seconds, 1),
        retrieved=result.retrieved,
        unverified=[u.model_dump() for u in result.unverified],
        figure_recall=checks.figure_recall(result.answer, case.figures),
        cited=checks.has_citation(result.answer, len(result.contexts)),
        numbers_verified=not result.unverified,
        refusal_correct=refused if case.expect_refusal else None,
        error=error,
    )


# --------------------------------------------------------------------------
# RAGAS
# --------------------------------------------------------------------------
def build_metrics() -> dict[str, Any]:
    """RAGAS metrics wired to the judge model. Imported lazily: `ragas` is in
    the optional `eval` dependency group, not the production image."""
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import (
        ContextPrecision,
        ContextRecall,
        FactualCorrectness,
        Faithfulness,
    )

    settings = get_settings()
    client = AsyncOpenAI(
        api_key=settings.eval_judge_api_key or settings.llm_api_key or "not-needed",
        base_url=settings.eval_judge_host_url or settings.llm_host_url,
        timeout=settings.llm_timeout_seconds,
    )
    model = settings.eval_judge_model or settings.llm_model
    llm = llm_factory(model, client=client, temperature=0, max_tokens=4096)
    logger.info("RAGAS judge: %s", model)

    return {
        "faithfulness": Faithfulness(llm=llm),
        "factual_correctness": FactualCorrectness(llm=llm),
        "context_precision": ContextPrecision(llm=llm),
        "context_recall": ContextRecall(llm=llm),
    }


async def score(row: Row, metrics: dict[str, Any]) -> dict[str, float | None]:
    response = strip_markers(row.answer)
    contexts = row.contexts or [""]
    calls = {
        "faithfulness": lambda m: m.ascore(
            user_input=row.question, response=response, retrieved_contexts=contexts
        ),
        "factual_correctness": lambda m: m.ascore(response=response, reference=row.reference),
        "context_precision": lambda m: m.ascore(
            user_input=row.question, reference=row.reference, retrieved_contexts=contexts
        ),
        "context_recall": lambda m: m.ascore(
            user_input=row.question, retrieved_contexts=contexts, reference=row.reference
        ),
    }

    async def one(name: str) -> tuple[str, float | None]:
        try:
            result = await calls[name](metrics[name])
            return name, round(float(result.value), 3)
        except Exception as exc:
            logger.warning("%s failed for %s: %s", name, row.id, exc)
            return name, None

    return dict(await asyncio.gather(*(one(name) for name in metrics)))


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def _mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(statistics.fmean(present), 3) if present else None


def _rate(values: list[bool | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(sum(present) / len(present), 3) if present else None


def summarise(rows: list[Row], with_ragas: bool) -> dict[str, float | None]:
    answerable = [r for r in rows if r.refusal_correct is None]
    summary: dict[str, float | None] = {
        "questions": len(rows),
        "figure_recall": _mean([r.figure_recall for r in answerable]),
        "cited_answers": _rate([r.cited for r in answerable]),
        "numbers_verified": _rate([r.numbers_verified for r in answerable]),
        "correct_refusals": _rate([r.refusal_correct for r in rows]),
        "median_seconds": round(statistics.median(r.seconds for r in rows), 1) if rows else None,
        "errors": sum(1 for r in rows if r.error),
    }
    if with_ragas:
        for name in RAGAS_METRICS:
            summary[name] = _mean([r.ragas.get(name) for r in answerable])
    return summary


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "✓" if value else "✗"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def render_markdown(rows: list[Row], summary: dict[str, Any], with_ragas: bool) -> str:
    settings = get_settings()
    lines = [
        "# Evaluation results",
        "",
        f"- Run: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        f"- Answer model: `{settings.llm_model}`",
        f"- Embeddings: `{settings.embedding_model}` · reranker: "
        f"{'on' if settings.rerank_enabled else 'off'}",
    ]
    if with_ragas:
        lines.append(f"- RAGAS judge: `{settings.eval_judge_model or settings.llm_model}`")
    lines += ["", "## Summary", "", "| Metric | Score |", "|---|---|"]
    lines += [f"| {k} | {_fmt(v)} |" for k, v in summary.items()]

    header = ["id", "figures", "cited", "verified", "refusal", "s"]
    if with_ragas:
        header += ["faith", "factual", "ctx_prec", "ctx_rec"]
    lines += ["", "## Per question", "", "| " + " | ".join(header) + " |"]
    lines.append("|" + "---|" * len(header))
    for r in rows:
        cells = [
            r.id,
            _fmt(r.figure_recall),
            _fmt(r.cited),
            _fmt(r.numbers_verified),
            _fmt(r.refusal_correct),
            _fmt(r.seconds),
        ]
        if with_ragas:
            cells += [_fmt(r.ragas.get(name)) for name in RAGAS_METRICS]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
async def main(args: argparse.Namespace) -> int:
    cases = load_cases(args.dataset, args.only)
    if not cases:
        logger.error("No questions selected from %s", args.dataset)
        return 1

    metrics = build_metrics() if args.ragas else {}

    rows: list[Row] = []
    for index, case in enumerate(cases, start=1):
        row = await answer(case)
        if metrics and not row.error:
            row.ragas = await score(row, metrics)
        rows.append(row)
        logger.info(
            "[%d/%d] %s  figures=%s cited=%s verified=%s %s(%.0fs)",
            index,
            len(cases),
            case.id,
            _fmt(row.figure_recall),
            _fmt(row.cited),
            _fmt(row.numbers_verified),
            " ".join(f"{k}={_fmt(v)}" for k, v in row.ragas.items()) + " " if row.ragas else "",
            row.seconds,
        )

    summary = summarise(rows, with_ragas=bool(metrics))
    out_dir = args.out / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "results.jsonl").open("w") as handle:
        for row in rows:
            handle.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")
    markdown = render_markdown(rows, summary, with_ragas=bool(metrics))
    (out_dir / "summary.md").write_text(markdown)

    print(markdown)
    print(f"Saved to {out_dir}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--only", action="append", help="Run only this question id (repeatable)")
    parser.add_argument(
        "--no-ragas",
        dest="ragas",
        action="store_false",
        help="Skip the LLM-judged RAGAS metrics; run the deterministic checks only",
    )
    return parser.parse_args()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for noisy in ("httpx", "openai", "httpcore", "app.rag", "app.services"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    raise SystemExit(asyncio.run(main(parse_args())))
