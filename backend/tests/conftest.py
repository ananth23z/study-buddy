"""
tests/conftest.py - Shared test setup (pytest loads this file automatically).

Tests always run in DUMMY mode with the CANNED LLM, so they need no Azure,
no Ollama and no internet.
"""

import json
import os

# ---- Force dummy mode + canned LLM. Must happen BEFORE the app is imported,
#      because the app reads its settings when it is imported.
os.environ["USE_DUMMY_SERVICES"] = "true"
os.environ["LLM_PROVIDER"] = "canned"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402

# Forget any settings that were already built, so the values above are used.
get_settings.cache_clear()

from app.main import app  # noqa: E402


@pytest.fixture
def client():
    """
    A test "browser". Any test that has a `client` parameter receives this.
    Using TestClient with `with` runs the app's startup (lifespan), so every
    test gets FRESH dummy services with empty data.
    """
    with TestClient(app) as test_client:
        yield test_client


def read_sse_events(response) -> list[dict]:
    """Turns an SSE response body into a list of event dicts.
    Keeps only lines starting with 'data: ' and parses the JSON after it."""
    return [json.loads(line[len("data: "):]) for line in response.text.splitlines() if line.startswith("data: ")]
