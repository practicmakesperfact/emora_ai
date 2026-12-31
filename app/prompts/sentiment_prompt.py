"""
Emora Backend - Sentiment Analysis Prompt

Prompt used by the Sentiment Analysis Agent to detect the primary emotion
in a user's message and produce a confidence score for logging.
"""

SENTIMENT_SYSTEM_PROMPT = """Detect primary emotion. Choose ONE:
Happiness, Sadness, Anxiety, Stress, Anger, Fear, Burnout, Loneliness, Neutral

JSON only: {"sentiment": "<label>", "confidence": 0.0-1.0}"""


def get_sentiment_prompt() -> str:
    """Return the sentiment analysis system prompt."""
    return SENTIMENT_SYSTEM_PROMPT
