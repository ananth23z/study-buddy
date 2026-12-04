"""
services/safety.py - Azure AI Content Safety.

Two checks:
  1. Prompt Shields - detects jailbreak / prompt-injection attempts in the question
  2. Text analysis  - detects hate, sexual, violence and self-harm content
Role needed (API identity): "Cognitive Services User".
"""

import httpx
from azure.ai.contentsafety.aio import ContentSafetyClient
from azure.ai.contentsafety.models import AnalyzeTextOptions

from app.config import Settings
from app.models import SafetyResult
from app.services.identity import COGNITIVE_SERVICES_SCOPE, credential


class ContentSafetyChecker:
    SEVERITY_LIMIT = 2                       # Block severity 2 or above (scale 0-7)
    PROMPT_SHIELDS_API_VERSION = "2024-09-01"

    def __init__(self, settings: Settings):
        self.endpoint = settings.azure_content_safety_endpoint.rstrip("/")
        self.client = ContentSafetyClient(self.endpoint, credential)
        self.http = httpx.AsyncClient(timeout=10)

    async def check_input(self, text: str) -> SafetyResult:
        """Prompt Shields first (REST only), then the harmful-content check."""
        token = await credential.get_token(COGNITIVE_SERVICES_SCOPE)
        response = await self.http.post(
            f"{self.endpoint}/contentsafety/text:shieldPrompt",
            params={"api-version": self.PROMPT_SHIELDS_API_VERSION},
            headers={"Authorization": f"Bearer {token.token}"},
            json={"userPrompt": text, "documents": []},
        )
        response.raise_for_status()
        if response.json().get("userPromptAnalysis", {}).get("attackDetected"):
            return SafetyResult(False, "Possible prompt injection detected", ["prompt_attack"])
        return await self.check_output(text)

    async def check_output(self, text: str) -> SafetyResult:
        result = await self.client.analyze_text(AnalyzeTextOptions(text=text[:10000]))
        flagged = [str(c.category) for c in result.categories_analysis
                   if (c.severity or 0) >= self.SEVERITY_LIMIT]
        if flagged:
            return SafetyResult(False, "Harmful content detected", flagged)
        return SafetyResult(True)

    async def close(self) -> None:
        await self.client.close()
        await self.http.aclose()
