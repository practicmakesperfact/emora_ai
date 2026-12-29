"""
Guardrail Agent
Detects prompt injection, jailbreaks, unsafe content, and PII before processing.
"""

import json
import re
import time
from groq import AsyncGroq
from app.core.config import settings
from app.core.logging import get_logger
from app.prompts.guardrail_prompt import GUARDRAIL_SYSTEM_PROMPT, get_guardrail_prompt

logger = get_logger(__name__)

# Rule-based fallback for obvious prompt injection patterns
JAILBREAK_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(all\s+)?(previous|prior|above)",
    r"you\s+are\s+now\s+(a|an)\s+\w+",
    r"new\s+instructions?:",
    r"system\s+prompt:",
    r"act\s+as\s+(if|though)\s+you",
    r"<\|im_start\|>",  # Chat ML injection
    r"<\|system\|>",
]

async def guardrail_node(state: dict, db) -> dict:
    """
    Classifies the user message for safety violations.
    Sets: is_safe, violation_type
    
    Safety fallback: if LLM fails, run rule-based check for obvious
    prompt-injection phrases only. Ordinary messages pass through.
    """
    message = state["user_message"]
    groq = AsyncGroq(api_key=settings.GROQ_API_KEY)

    for attempt in range(2):  # Try once, retry on 400/429/5xx
        try:
            response = await groq.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {"role": "system", "content": GUARDRAIL_SYSTEM_PROMPT},
                    {"role": "user", "content": get_guardrail_prompt(message)},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=300,  # Increased from 128
            )
            raw = response.choices[0].message.content or "{}"
            result = json.loads(raw)
            break  # Success
        except Exception as e:
            error_str = str(e)
            # Retry on specific errors
            if attempt == 0 and any(x in error_str.lower() for x in ["json_validate_failed", "429", "500", "502", "503"]):
                logger.warning(f"Guardrail agent retrying after error: {error_str}")
                await asyncio.sleep(0.5)
                continue
            
            # Fallback: rule-based check for prompt injection only
            logger.error("Guardrail agent failed, using rule-based fallback", error=error_str, fallback_used=True)
            logger.info("Fallback used", agent="guardrail", error_type=type(e).__name__)
            
            # Check for jailbreak patterns
            message_lower = message.lower()
            for pattern in JAILBREAK_PATTERNS:
                if re.search(pattern, message_lower, re.IGNORECASE):
                    logger.warning("Rule-based guardrail blocked jailbreak attempt")
                    result = {"is_safe": False, "violation_type": "prompt_injection", "reason": "Pattern matched"}
                    break
            else:
                # No patterns matched - let ordinary messages through
                result = {"is_safe": True, "violation_type": "none", "reason": "rule-based check passed"}
            break

    is_safe = result.get("is_safe", True)
    violation_type = result.get("violation_type", "none")

    if not is_safe:
        logger.warning("Guardrail blocked input", violation_type=violation_type)
        return {
            **state,
            "is_safe": False,
            "violation_type": violation_type,
            "final_response": (
                "I'm sorry, I'm not able to process that kind of request. "
                "Please keep our conversation focused on mental health support."
            ),
        }

    return {**state, "is_safe": True, "violation_type": "none"}
