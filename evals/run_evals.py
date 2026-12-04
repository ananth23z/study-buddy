"""
evals/run_evals.py - END-TO-END quality check against a DEPLOYED environment.

Unlike unit tests, this goes through the real system, exactly like a user:

    for each case in dataset.jsonl:
      1. upload the case's notes           POST /api/documents
      2. wait for the Function to index    GET  /api/documents  (until "ready")
      3. ask the question                  POST /api/chat       (read the SSE stream)
      4. score: expected facts present? blocked when it should be?
                groundedness (Azure AI Evaluation judge)
      5. clean up                          DELETE /api/documents/{id}

Exits with code 1 if quality is below the thresholds, so a release pipeline
can stop a bad deployment. Run it against STAGING, not production.

SETTINGS (environment variables)
  STUDYBUDDY_API_URL          e.g. https://<front-door>.azurefd.net
  STUDYBUDDY_API_SCOPE        e.g. api://<api-client-id>/.default
  AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_CHAT_DEPLOYMENT, AZURE_OPENAI_API_VERSION  (the judge)

SIGN-IN: DefaultAzureCredential gets a token for the API. In a pipeline that's
the workload identity (OIDC); on a laptop it's `az login` (the API app
registration must pre-authorize the Azure CLI - see SETUP-AZURE.md).

    pip install -r evals/requirements.txt
    python evals/run_evals.py
"""

import json
import os
import sys
import time
from pathlib import Path

import httpx
from azure.identity import DefaultAzureCredential

DATASET = Path(__file__).parent / "dataset.jsonl"
MIN_PASS_RATE = 0.8          # At least 80% of cases must pass
MIN_GROUNDEDNESS = 0.6       # Average groundedness (0..1) of answered cases
INGEST_TIMEOUT_SECONDS = 180  # How long to wait for the Function to index a document


def make_judge():
    """Azure AI Evaluation GroundednessEvaluator (LLM judge, 1..5 scaled to 0..1)."""
    from azure.ai.evaluation import AzureOpenAIModelConfiguration, GroundednessEvaluator

    evaluator = GroundednessEvaluator(AzureOpenAIModelConfiguration(
        azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
        azure_deployment=os.environ["AZURE_OPENAI_CHAT_DEPLOYMENT"],
        api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
    ))
    return lambda q, a, ctx: (float(evaluator(query=q, response=a, context=ctx)["groundedness"]) - 1) / 4


def upload_and_wait(api: httpx.Client, case: dict) -> str:
    """Uploads the notes and waits until the Function marks them ready. Returns the document ID."""
    files = {"file": (f"eval-{case['id']}.txt", case["notes"].encode(), "text/plain")}
    doc = api.post("/api/documents", files=files).raise_for_status().json()
    deadline = time.time() + INGEST_TIMEOUT_SECONDS
    while time.time() < deadline:
        status = next(d for d in api.get("/api/documents").raise_for_status().json() if d["id"] == doc["id"])
        if status["status"] == "ready":
            return doc["id"]
        if status["status"] == "failed":
            raise RuntimeError(f"Ingest failed: {status['error']}")
        time.sleep(3)
    raise TimeoutError(f"Document {doc['id']} not ready after {INGEST_TIMEOUT_SECONDS}s - are the Functions running?")


def ask(api: httpx.Client, question: str) -> dict:
    """Sends the question and reads the whole SSE stream into one result."""
    result = {"answer": "", "sources": [], "blocked": False, "error": None}
    with api.stream("POST", "/api/chat", json={"message": question}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[len("data: "):])
            if event["type"] == "token":
                result["answer"] += event["token"]
            elif event["type"] == "sources":
                result["sources"] = event["sources"]   # Previews (first 200 characters) of each source
            elif event["type"] == "blocked":
                result["blocked"] = True
            elif event["type"] == "error":
                result["error"] = event["error"]
    return result


def main() -> int:
    base_url = os.environ["STUDYBUDDY_API_URL"].rstrip("/")
    token = DefaultAzureCredential().get_token(os.environ["STUDYBUDDY_API_SCOPE"]).token
    judge = make_judge()
    cases = [json.loads(line) for line in DATASET.read_text().splitlines() if line.strip()]

    passed, grounded = 0, []
    with httpx.Client(base_url=base_url, headers={"Authorization": f"Bearer {token}"}, timeout=120) as api:
        for case in cases:
            doc_id = None
            try:
                if case["notes"]:
                    doc_id = upload_and_wait(api, case)
                result = ask(api, case["question"])

                ok = (result["error"] is None
                      and result["blocked"] == case["expect_blocked"]
                      and all(t.lower() in result["answer"].lower() for t in case["must_contain"]))
                detail = ""
                if result["sources"] and not result["blocked"]:
                    context = "\n".join(f"[{s['n']}] ({s['filename']}) {s['text']}" for s in result["sources"])
                    score = judge(case["question"], result["answer"], context)
                    grounded.append(score)
                    detail = f" groundedness={score:.2f}"
                passed += ok
                print(f"[{'PASS' if ok else 'FAIL'}] {case['id']}{detail}")
                if not ok:
                    print(f"        {result}")
            finally:
                if doc_id:   # Always clean up, even if the case failed
                    api.delete(f"/api/documents/{doc_id}")

    pass_rate = passed / len(cases)
    avg = sum(grounded) / len(grounded) if grounded else 1.0
    print(f"\nPass rate {pass_rate:.0%}, average groundedness {avg:.2f}")
    if pass_rate < MIN_PASS_RATE or avg < MIN_GROUNDEDNESS:
        print("Quality below threshold - failing.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
