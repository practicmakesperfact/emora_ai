"""
Intent Classification Agent
Recognizes the user's intent to route to the correct specialist agent.
"""

import asyncio
import json
from groq import AsyncGroq
from app.core.config import settings
from app.core.logging import get_logger
from app.prompts.intent_prompt import INTENT_SYSTEM_PROMPT

logger = get_logger(__name__)


async def intent_node(state: dict, db) -> dict:
    """
    Classifies user intent.
    Sets: intent
    
    Fallback: defaults to general_question if LLM fails.
    """
    groq = AsyncGroq(api_key=settings.GROQ_API_KEY)
    
    for attempt in range(2):
        try:
            response = await groq.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {"role": "system", "content": INTENT_SYSTEM_PROMPT},
                    {"role": "user", "content": state["user_message"]},
                ],
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=300,  # Increased from 64
            )
            raw = response.choices[0].message.content or "{}"
            result = json.loads(raw)
            break  # Success
        except Exception as e:
            error_str = str(e)
            if attempt == 0 and any(x in error_str.lower() for x in ["json_validate_failed", "429", "500", "502", "503"]):
                logger.warning(f"Intent agent retrying after error: {error_str}")
                await asyncio.sleep(0.5)
                continue
            
            logger.error("Intent agent failed, using fallback", error=error_str, fallback_used=True, intent_fallback=True)
            logger.info("Fallback used", agent="intent", error_type=type(e).__name__)
            result = {"intent": "general_question", "confidence": 0.5}
            break

    intent = result.get("intent", "general_question")
    logger.debug("Intent classified", intent=intent, user_id=state["user_id"])
    return {**state, "intent": intent}
