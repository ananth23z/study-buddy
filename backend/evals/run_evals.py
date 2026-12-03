"""
evals/run_evals.py - Measures answer QUALITY, not just "does the code run".

For each case in dataset.jsonl it:
  1. uploads the case's notes for a fresh test user,
  2. asks the question through the REAL tutor graph,
  3. scores the answer.

Scores
------
  must_contain   the answer includes the expected facts
  blocked        safety blocked exactly the cases it should
  groundedness   how much of the answer is supported by the retrieved notes
                   - dummy mode:  a simple word-overlap score (0..1)
                   - --azure:     Azure AI Evaluation's GroundednessEvaluator
                                  (an LLM judge), scaled to 0..1

The script exits with code 1 if the pass rate or groundedness falls below
the thresholds, so CI can block a release when quality drops.

Run (from backend/; dummy mode, canned LLM - no Ollama or Azure needed):
    python -m evals.run_evals
Run with Ollama:
    LLM_PROVIDER=ollama python -m evals.run_evals
Run with Azure AI Evaluation as the judge (Azure mode .env required):
    python -m evals.run_evals --azure
"""

# ---------------------------------------------------------------- imports
import argparse                 # Reads command-line flags like --azure
import asyncio
import json
import os
import re
import sys
import uuid
from pathlib import Path

# Default to dummy mode + canned LLM (can be overridden by real env vars).
# Must happen before importing the app.
os.environ.setdefault("USE_DUMMY_SERVICES", "true")
os.environ.setdefault("LLM_PROVIDER", "canned")

from app.ai.graph import build_tutor_graph, thread_id_for  # noqa: E402
from app.ai.rag import format_sources  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.services.container import build_services  # noqa: E402
from app.services.interfaces import DocumentRecord  # noqa: E402
from app.workers.ingest_worker import process_pending_jobs  # noqa: E402

# ---------------------------------------------------------------- settings for the run
DATASET = Path(__file__).parent / "dataset.jsonl"   # The test cases (one JSON per line)
MIN_PASS_RATE = 0.8                                 # At least 80% of cases must pass
MIN_GROUNDEDNESS = 0.6                              # Answers must be at least 60% supported

# Common words ignored when measuring overlap.
STOP_WORDS = {"the", "a", "an", "of", "in", "on", "and", "or", "to", "is", "are", "it", "your",
              "notes", "based", "with", "by", "for", "that", "this", "from", "as", "at"}


def word_overlap_groundedness(answer: str, context: str) -> float:
    """Share of the answer's meaningful words that also appear in the sources (0..1)."""
    # Words of the answer, minus common words.
    words = [w for w in re.findall(r"[a-z0-9]+", answer.lower()) if w not in STOP_WORDS]
    if not words:
        return 1.0
    # Words in the sources.
    context_words = set(re.findall(r"[a-z0-9]+", context.lower()))
    # Fraction of answer words found in the sources.
    return sum(w in context_words for w in words) / len(words)


def azure_groundedness(question: str, answer: str, context: str) -> float:
    """Azure AI Evaluation's LLM judge. Returns a score from 1-5, scaled to 0..1."""
    from azure.ai.evaluation import AzureOpenAIModelConfiguration, GroundednessEvaluator

    settings = get_settings()
    # Which Azure OpenAI deployment acts as the judge.
    model_config = AzureOpenAIModelConfiguration(
        azure_endpoint=settings.azure_openai_endpoint,
        azure_deployment=settings.azure_openai_chat_deployment,
        api_version=settings.azure_openai_api_version,
    )
    result = GroundednessEvaluator(model_config)(query=question, response=answer, context=context)
    # 1 -> 0.0, 5 -> 1.0
    return (float(result["groundedness"]) - 1) / 4


async def run(use_azure_judge: bool) -> int:
    """Runs every case and returns 0 (good) or 1 (quality too low)."""
    # ---- Build the app pieces directly (no web server needed).
    settings = get_settings()
    services = build_services(settings)
    from langgraph.checkpoint.memory import InMemorySaver

    graph = build_tutor_graph(services, settings, InMemorySaver())

    # ---- Load the test cases.
    cases = [json.loads(line) for line in DATASET.read_text().splitlines() if line.strip()]

    passed, grounded_scores = 0, []
    for case in cases:
        # ---- 1. A fresh user per case, so notes from different cases don't mix.
        user_id = f"eval-{uuid.uuid4().hex[:8]}"

        # ---- 2. Upload the case's notes (same steps as the upload endpoint).
        if case["notes"]:
            doc = DocumentRecord(id=uuid.uuid4().hex, owner_id=user_id, filename="notes.txt",
                                 blob_name=f"{user_id}/notes.txt")
            await services.blobs.put(doc.blob_name, case["notes"].encode())
            await services.repo.save_document(doc)
            await services.queue.send({"document_id": doc.id})
            await process_pending_jobs(services)

        # ---- 3. Ask the question through the real graph and wait for the final state.
        config = {"configurable": {"thread_id": thread_id_for(user_id, case["id"])}}
        state = await graph.ainvoke({"question": case["question"], "user_id": user_id,
                                     "blocked": False, "answer": "", "sources": []}, config)

        # ---- 4. Score it.
        answer = state.get("answer", "")
        blocked_ok = bool(state.get("blocked")) == case["expect_blocked"]           # Blocked when expected?
        contains_ok = all(term.lower() in answer.lower() for term in case["must_contain"])  # Has the facts?
        ok = blocked_ok and contains_ok
        passed += ok

        # Groundedness only makes sense when there was an answer with sources.
        detail = ""
        if not case["expect_blocked"] and state.get("sources"):
            context = format_sources(state["sources"])
            score = (azure_groundedness(case["question"], answer, context) if use_azure_judge
                     else word_overlap_groundedness(answer, context))
            grounded_scores.append(score)
            detail = f" groundedness={score:.2f}"

        # ---- 5. Print the result for this case.
        print(f"[{'PASS' if ok else 'FAIL'}] {case['id']}{detail}")
        if not ok:
            print(f"        answer: {answer[:200]!r}  blocked={state.get('blocked')}")

    # ---- Totals.
    pass_rate = passed / len(cases)
    avg_grounded = sum(grounded_scores) / len(grounded_scores) if grounded_scores else 1.0
    print(f"\nPass rate: {pass_rate:.0%}   Average groundedness: {avg_grounded:.2f}")

    # ---- Fail (exit code 1) if quality is below the thresholds.
    if pass_rate < MIN_PASS_RATE or avg_grounded < MIN_GROUNDEDNESS:
        print("Quality below threshold - failing.")
        return 1
    return 0


# Runs only when started directly:  python -m evals.run_evals
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--azure", action="store_true", help="Use Azure AI Evaluation as the judge")
    # sys.exit passes our 0/1 back to the terminal (CI reads it).
    sys.exit(asyncio.run(run(parser.parse_args().azure)))
