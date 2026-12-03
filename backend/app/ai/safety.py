"""
ai/safety.py - Runtime safety checks around the model.

Layers:
  1. Content Safety / Prompt Shields  -> services.safety (Azure or dummy)
  2. LLM Guard (optional, local)      -> extra scanners for prompt injection, secrets, etc.

Input is checked BEFORE the model runs; output is checked AFTER.
"""

# ---------------------------------------------------------------- imports
import logging

from app.config import Settings
from app.services.interfaces import SafetyChecker, SafetyResult

logger = logging.getLogger(__name__)


def _llm_guard_scan_input(text: str) -> SafetyResult:
    """
    LLM Guard (https://github.com/protectai/llm-guard) runs open-source scanners
    locally. It downloads ML models on first use, so it's OFF by default.
    Turn on with LLM_GUARD_ENABLED=true after `pip install llm-guard`.
    """
    # Imported here so the app works without llm-guard installed.
    from llm_guard import scan_prompt
    from llm_guard.input_scanners import PromptInjection, Secrets

    # Run two scanners. results_valid = {scanner name: passed?}
    _sanitized, results_valid, _scores = scan_prompt([PromptInjection(), Secrets()], text)

    # Names of the scanners that failed.
    failed = [name for name, ok in results_valid.items() if not ok]
    if failed:
        return SafetyResult(False, "Blocked by LLM Guard", failed)
    return SafetyResult(True)


async def check_user_input(text: str, checker: SafetyChecker, settings: Settings) -> SafetyResult:
    """Checks the student's question. Called by the graph's first step."""
    # Layer 1: Content Safety / Prompt Shields (or the dummy checker).
    result = await checker.check_input(text)
    if not result.allowed:
        logger.warning("Input blocked: %s %s", result.reason, result.categories)
        return result

    # Layer 2: LLM Guard, only if switched on.
    if settings.llm_guard_enabled:
        result = _llm_guard_scan_input(text)
    return result


async def check_model_output(text: str, checker: SafetyChecker) -> SafetyResult:
    """Checks the AI's finished answer."""
    result = await checker.check_output(text)
    if not result.allowed:
        logger.warning("Output blocked: %s %s", result.reason, result.categories)
    return result
