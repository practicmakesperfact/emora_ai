"""
Sentiment Analysis Agent
Detects the primary emotion from the user's message and logs it to the DB.
"""

import asyncio
import json
from groq import AsyncGroq
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.logging import get_logger
from app.models.sentiment import SentimentLog
from app.prompts.sentiment_prompt import SENTIMENT_SYSTEM_PROMPT

logger = get_logger(__name__)


async def sentiment_node(state: dict, db: AsyncSession) -> dict:
    """
    Detects sentiment and logs it to the database.
    Sets: sentiment, sentiment_confidence
    
    Fallback: returns Neutral and SKIPS database insert (don't save unreliable data).
    """
    groq = AsyncGroq(api_key=settings.GROQ_API_KEY)
    fallback_used = False
    
    for attempt in range(2):
        try:
            response = await groq.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {"role": "system", "content": SENTIMENT_SYSTEM_PROMPT},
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
                logger.warning(f"Sentiment agent retrying after error: {error_str}")
                await asyncio.sleep(0.5)
                continue
            
            logger.error("Sentiment agent failed, using fallback", error=error_str, fallback_used=True)
            logger.info("Fallback used", agent="sentiment", error_type=type(e).__name__)
            result = {"sentiment": "Neutral", "confidence": 0.5}
            fallback_used = True
            break

    sentiment = result.get("sentiment", "Neutral")
    confidence = float(result.get("confidence", 0.5))

    # Log to database ONLY if LLM succeeded (don't save unreliable data)
    if not fallback_used:
        try:
            log = SentimentLog(
                user_id=state["user_id"],
                conversation_id=state["conversation_id"],
                sentiment=sentiment,
                confidence_score=confidence,
            )
            db.add(log)
            await db.flush()
        except Exception as e:
            logger.error("Failed to log sentiment to DB", error=str(e))

    logger.debug("Sentiment detected", sentiment=sentiment, confidence=confidence, fallback=fallback_used)
    return {**state, "sentiment": sentiment, "sentiment_confidence": confidence}
