"""
tests/conftest.py - Test setup (pytest loads it automatically).

- Example settings are put in the environment BEFORE the app is imported,
  because the app refuses to start without its required settings.
- The app is created with FAKE services and an in-memory checkpointer, so no
  Azure resource is touched.
- Sign-in is replaced by a fixed test user (real token checks are tested
  separately in test_security.py).
"""

import json
import os

# ---- Example settings (none of these are contacted; all services are faked).
EXAMPLE_ENV = {
    "AZURE_TENANT_ID": "00000000-0000-0000-0000-000000000000",
    "AZURE_API_CLIENT_ID": "11111111-1111-1111-1111-111111111111",
    "AZURE_OPENAI_ENDPOINT": "https://example-apim.azure-api.net/",
    "AZURE_OPENAI_CHAT_DEPLOYMENT": "chat",
    "AZURE_OPENAI_EMBEDDING_DEPLOYMENT": "embed",
    "AZURE_SEARCH_ENDPOINT": "https://example-search.search.windows.net",
    "AZURE_BLOB_ACCOUNT_URL": "https://examplestorage.blob.core.windows.net",
    "AZURE_SERVICEBUS_NAMESPACE": "example-bus.servicebus.windows.net",
    "REDIS_URL": "redis://localhost:6379/0",
    "POSTGRES_DSN": "postgresql://user:pass@localhost:5432/test",
    "AZURE_CONTENT_SAFETY_ENDPOINT": "https://example-safety.cognitiveservices.azure.com",
    "CORS_ALLOWED_ORIGINS": "http://localhost:4200",
}
os.environ.update(EXAMPLE_ENV)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from app.auth.entra import CurrentUser, get_current_user  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.container import Services  # noqa: E402
from tests import fakes  # noqa: E402

TEST_USER = CurrentUser(object_id="user-a", name="Test User", roles=["Admin"])
OTHER_USER = CurrentUser(object_id="user-b", name="Other User", roles=[])


def make_services(**overrides) -> Services:
    """Fresh fakes for every test. Optional tools stay None unless a test passes one."""
    values = dict(llm=fakes.FakeLLM(), search=fakes.FakeSearch(), blobs=fakes.FakeBlobs(), bus=fakes.FakeBus(),
                  cache=fakes.FakeCache(), repo=fakes.FakeRepo(), safety=fakes.FakeSafety())
    values.update(overrides)
    return Services(**values)


@pytest.fixture
def services() -> Services:
    return make_services()


@pytest.fixture
def make_client(services):
    """Builds a TestClient signed in as `user` (None = real Entra token checks)."""
    clients = []

    def _make(user: CurrentUser | None = TEST_USER) -> TestClient:
        app = create_app(services=services, checkpointer=InMemorySaver())
        if user is not None:
            app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)
        client.__enter__()          # Runs the app's startup (lifespan)
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


def read_sse_events(response) -> list[dict]:
    """SSE body -> list of event dicts (lines starting with 'data: ')."""
    return [json.loads(line[len("data: "):]) for line in response.text.splitlines() if line.startswith("data: ")]
