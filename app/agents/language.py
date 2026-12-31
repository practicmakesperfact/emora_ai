"""
Emora Backend - Language Agent (REMOVED - English Only)

This agent has been disabled. The system now only supports English.
All language detection and switching functionality has been removed.
"""

from app.core.logging import get_logger

logger = get_logger(__name__)


async def language_node(state: dict, db=None) -> dict:
    """
    Language detection disabled - English only.
    Always sets target_language to 'en'.
    """
    logger.debug("Language node (disabled) - defaulting to English")
    
    return {
        **state,
        "target_language": "en",
        "language_locked": False
    }
