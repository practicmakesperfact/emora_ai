"""
Emora Backend - Chat Service

Responsibilities:
  - Orchestrate all Chat Module business logic.
  - Manage conversation lifecycle (create, list, delete).
  - Retrieve and paginate message history.
  - Stream AI responses from Groq LLM.
  - Generate conversation summaries via Groq.
  - Search messages across user conversations.
  - Enforce session-length limits (message count + duration).

This service sits between the API layer and the repository layer, following
the Service Layer Pattern. It has no direct SQL queries — those belong in
ConversationRepository.
"""

from typing import AsyncGenerator, List, Optional, Sequence
from datetime import datetime, timezone

from groq import AsyncGroq
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import (
    AppException,
    NotFoundException,
    AuthorizationException,
    SessionLimitException,
)
from app.core.logging import get_logger
from app.models.conversation import Conversation, Message
from app.agents.workflow import build_workflow
from app.prompts.summary_prompt import format_messages_for_summary, get_summary_prompt
from app.repositories.conversation import ConversationRepository
from app.schemas.chat import (
    ConversationCreate,
    SearchResult,
    SessionStatusOut,
)

logger = get_logger(__name__)


class ChatService:
    """
    Service layer for all Chat Module operations.

    Args:
        db: The async SQLAlchemy database session injected per request.
    """

    def __init__(self, db: AsyncSession) -> None:
        self._db = db
        self._repo = ConversationRepository(db)
        self._groq = AsyncGroq(api_key=settings.GROQ_API_KEY)

    # ─── Conversation Management ───────────────────────────────────────────────

    async def start_conversation(
        self, user_id: int, payload: ConversationCreate
    ) -> Conversation:
        """
        Create a new conversation for a user.

        Args:
            user_id: ID of the authenticated user.
            payload: The creation payload containing an optional title.

        Returns:
            The newly created Conversation ORM instance.
        """
        title = payload.title or "New Conversation"
        conversation = await self._repo.create_conversation(
            user_id=user_id, title=title
        )
        logger.info("Conversation started", user_id=user_id, conversation_id=conversation.id)
        return conversation

    async def generate_conversation_title(
        self, conversation_id: int, user_id: int, first_message: str
    ) -> str:
        """
        Generate a concise conversation title from the first user message.
        Uses Groq LLM to create a 3-6 word title.

        Args:
            conversation_id: The conversation ID.
            user_id: The authenticated user ID (for ownership check).
            first_message: The first user message content.

        Returns:
            A short, descriptive title (max 40 characters).
        """
        # Verify ownership
        conv = await self.get_conversation(conversation_id, user_id)

        # Generate title via Groq
        try:
            response = await self._groq.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a title generator. Create a concise 3-6 word title "
                            "for a mental health support conversation based on the user's first message. "
                            "The title should be empathetic and descriptive. "
                            "Examples: 'Dealing with exam anxiety', 'Struggling to sleep', 'Need someone to talk'"
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Generate a title for this message:\n\n{first_message[:200]}",
                    },
                ],
                temperature=0.7,
                max_tokens=20,
            )
            generated_title = response.choices[0].message.content or "Conversation"
            # Truncate to 40 characters
            title = generated_title.strip()[:40].strip()
            
            # Update the conversation title
            await self._repo.update_conversation(conv, title=title)
            await self._db.commit()
            
            logger.info(
                "Auto-generated conversation title",
                conversation_id=conversation_id,
                title=title,
            )
            return title
        except Exception as e:
            logger.error("Failed to generate conversation title", error=str(e))
            # Fallback: use first 40 chars of the message
            fallback = first_message[:40].strip()
            await self._repo.update_conversation(conv, title=fallback)
            await self._db.commit()
            return fallback

    async def list_conversations(
        self,
        user_id: int,
        skip: int = 0,
        limit: int = 50,
    ) -> Sequence[Conversation]:
        """
        Return all conversations for the given user, newest first.

        Args:
            user_id: ID of the authenticated user.
            skip: Offset for pagination.
            limit: Maximum number of conversations to return.

        Returns:
            List of Conversation ORM instances.
        """
        return await self._repo.get_conversations_by_user(
            user_id=user_id, skip=skip, limit=limit
        )

    async def get_conversation(
        self, conversation_id: int, user_id: int
    ) -> Conversation:
        """
        Fetch a single conversation, enforcing ownership.

        Args:
            conversation_id: Primary key of the conversation.
            user_id: ID of the currently authenticated user.

        Raises:
            NotFoundException: If the conversation does not exist.
            AuthorizationException: If the conversation belongs to another user.

        Returns:
            The Conversation ORM instance.
        """
        conversation = await self._repo.get_conversation_by_id(conversation_id)
        if not conversation:
            raise NotFoundException(f"Conversation {conversation_id} not found.")
        if conversation.user_id != user_id:
            raise AuthorizationException("You do not have access to this conversation.")
        return conversation

    async def rename_conversation(
        self, conversation_id: int, user_id: int, new_title: str
    ) -> Conversation:
        """
        Rename a conversation title.

        Args:
            conversation_id: Primary key of the conversation.
            user_id: ID of the currently authenticated user.
            new_title: New title string (max 100 chars, already validated by schema).

        Returns:
            The updated Conversation ORM instance.
        """
        conversation = await self.get_conversation(conversation_id, user_id)
        conversation = await self._repo.update_conversation(
            conversation, title=new_title.strip()
        )
        logger.info(
            "Conversation renamed",
            conversation_id=conversation_id,
            new_title=new_title,
        )
        return conversation

    async def delete_conversation(
        self, conversation_id: int, user_id: int
    ) -> None:
        """
        Delete a conversation and all its messages.

        Args:
            conversation_id: Primary key of the conversation.
            user_id: ID of the currently authenticated user.

        Raises:
            NotFoundException: If the conversation does not exist.
            AuthorizationException: If the conversation belongs to another user.
        """
        conversation = await self.get_conversation(conversation_id, user_id)
        await self._repo.delete_conversation(conversation.id)
        logger.info(
            "Conversation deleted",
            conversation_id=conversation_id,
            user_id=user_id,
        )

    # ─── Message History ───────────────────────────────────────────────────────

    async def get_messages(
        self,
        conversation_id: int,
        user_id: int,
        skip: int = 0,
        limit: int = 100,
    ) -> Sequence[Message]:
        """
        Retrieve paginated message history for a conversation.

        Verifies that the conversation belongs to the requesting user.

        Args:
            conversation_id: Primary key of the conversation.
            user_id: ID of the currently authenticated user.
            skip: Offset for pagination.
            limit: Maximum number of messages to return.

        Returns:
            List of Message ORM instances in chronological order.
        """
        await self.get_conversation(conversation_id, user_id)  # Enforces ownership
        return await self._repo.get_messages_by_conversation(
            conversation_id=conversation_id, skip=skip, limit=limit
        )

    # ─── AI Response Streaming (Agentic Workflow) ──────────────────────────────

    async def stream_response(
        self,
        conversation_id: int,
        user_id: int,
        user_message: str,
        client_message_id: Optional[str] = None,
        preferred_language: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        """
        Agentic AI response pipeline via LangGraph workflow:
          1. Verify conversation ownership.
          2. Check for existing message with client_message_id (idempotency).
          3. If exists and has assistant reply: return cached reply.
          4. If exists but no reply: continue processing (interrupted retry).
          5. Otherwise: persist user message, check limits, process.
          6. Persist the assistant response.
          7. Update the conversation's updated_at timestamp.

        Yields:
            Individual text tokens from the final response.
        """
        from app.core.emergency_contacts import get_crisis_contact_text
        
        # Initialize final_state before try block
        final_state = {}
        
        # 1 — Verify conversation ownership
        conversation = await self.get_conversation(conversation_id, user_id)

        # 2 — Check for existing message (idempotency)
        existing_user_msg = None
        if client_message_id:
            existing_user_msg = await self._repo.get_message_by_client_id(
                conversation_id, client_message_id
            )
            
            if existing_user_msg:
                # Message already exists - check if we have an assistant reply
                existing_reply = await self._repo.get_assistant_reply_for_user_message(
                    existing_user_msg.id
                )
                
                if existing_reply:
                    # Return cached response (stream it word by word)
                    logger.info(
                        "Returning cached response for retry",
                        conversation_id=conversation_id,
                        client_message_id=client_message_id,
                        user_message_id=existing_user_msg.id,
                        assistant_message_id=existing_reply.id,
                    )
                    words = existing_reply.content.split(" ")
                    for i, word in enumerate(words):
                        token = word if i == 0 else f" {word}"
                        yield token
                    return
                else:
                    # User message exists but no reply yet (interrupted request)
                    logger.info(
                        "Continuing interrupted request",
                        conversation_id=conversation_id,
                        client_message_id=client_message_id,
                        user_message_id=existing_user_msg.id,
                    )

        # 3 — If no existing message, persist user message FIRST (for safety and audit)
        if not existing_user_msg:
            existing_user_msg = await self._repo.create_message(
                conversation_id=conversation_id,
                role="user",
                content=user_message,
                client_message_id=client_message_id,
            )

        # 3b — Auto-title: if still "New Conversation", derive title from first message
        if conversation.title in ("New Conversation", "", None):
            auto_title = user_message.strip()[:40]
            if len(user_message.strip()) > 40:
                auto_title += "…"
            await self._repo.update_conversation(conversation, title=auto_title)

        logger.info(
            "Running agentic workflow",
            conversation_id=conversation_id,
            user_id=user_id,
            client_message_id=client_message_id,
        )

        # 4 — Check session limits FIRST (DB + time only, no LLM)
        # Note: count BEFORE saving the new user message would give us the OLD count.
        # Since we saved above, we need to exclude the just-saved message from the limit check.
        # The 50th message should be answered, the 51st gets the break message.
        limit_reached, limit_message = await self._check_session_limits(
            conversation, exclude_latest=True
        )

        # 5 — Initialize state
        initial_state = {
            "user_id": user_id,
            "conversation_id": conversation_id,
            "user_message": user_message,
            "is_safe": True,
            "violation_type": "none",
            "intent": "general_question",
            "sentiment": "Neutral",
            "sentiment_confidence": 0.5,
            "risk_level": "None",
            "is_crisis": False,
            "crisis_response": None,
            "memory_context": "",
            "rag_context": "",
            "rag_sources": [],
            "final_response": "",
            "response_tokens": [],
            "target_language": preferred_language or "en",
            "language_locked": bool(preferred_language),
        }

        # 6 — Branch based on limit status
        if not limit_reached:
            # NO LIMIT: run full workflow (includes guardrail, sentiment, crisis)
            try:
                workflow = build_workflow(self._db)
                final_state = await workflow.ainvoke(initial_state)
                full_response = final_state.get("final_response", "")
                is_crisis = final_state.get("is_crisis", False)
            except Exception as exc:
                logger.error(
                    "Agentic workflow failed",
                    conversation_id=conversation_id,
                    error=str(exc),
                )
                full_response = (
                    "I'm sorry, I'm having trouble connecting right now. "
                    "Please try again in a moment."
                )
                is_crisis = False
        else:
            # LIMIT REACHED: run ONLY guardrail + crisis (not sentiment)
            from app.agents.guardrail import guardrail_node
            from app.agents.crisis import crisis_node

            safety_state = await guardrail_node(initial_state, self._db)
            crisis_state = await crisis_node(safety_state, self._db)
            
            is_crisis = crisis_state.get("is_crisis", False)
            
            if is_crisis:
                # Crisis detected: use crisis response
                full_response = crisis_state.get("final_response") or crisis_state.get("crisis_response") or (
                    f"I'm concerned about what you've shared. {get_crisis_contact_text()}"
                )
                logger.warning(
                    "Crisis detected at session limit",
                    conversation_id=conversation_id,
                    user_id=user_id,
                )
            else:
                # Non-crisis at limit: return break message
                full_response = limit_message
                logger.info(
                    "Session limit reached (non-crisis)",
                    conversation_id=conversation_id,
                    user_id=user_id,
                )

        # 7 — Persist assistant response with source citations
        source_citations = None
        if not limit_reached and final_state.get("rag_sources"):
            source_citations = {"sources": final_state["rag_sources"]}
        
        # Debug log: check if sources are present
        logger.debug(
            "Saving assistant message",
            conversation_id=conversation_id,
            rag_sources_count=len(final_state.get("rag_sources", [])),
            state_keys=list(final_state.keys()),
            has_source_citations=source_citations is not None,
        )
        
        await self._repo.create_message(
            conversation_id=conversation_id,
            role="assistant",
            content=full_response,
            is_crisis_triggered=is_crisis if not limit_reached else crisis_state.get("is_crisis", False),
            source_citations=source_citations,
        )

        # 8 — Touch the conversation's updated_at
        await self._repo.update_conversation(conversation)
        logger.info(
            "Agentic response persisted",
            conversation_id=conversation_id,
            response_length=len(full_response),
            limit_reached=limit_reached,
            client_message_id=client_message_id,
        )

        # 9 — Stream the response token-by-token
        words = full_response.split(" ")
        for i, word in enumerate(words):
            token = word if i == 0 else f" {word}"
            yield token

    # ─── Session Limit Checking (Non-Blocking) ─────────────────────────────────

    async def _check_session_limits(
        self, conversation: Conversation, exclude_latest: bool = False
    ) -> tuple[bool, str]:
        """
        Check if session limits are reached. Does NOT raise exceptions.
        
        Args:
            conversation: The conversation to check.
            exclude_latest: If True, exclude the most recent message from the count.
                           Used when checking limits after saving the current user message.
        
        Returns:
            tuple[bool, str]: (limit_reached, break_message)
        
        Limits:
          - SESSION_MAX_MESSAGES: max user messages in conversation
          - SESSION_MAX_DURATION_MINUTES: max active time in current segment
          - SESSION_SEGMENT_GAP_MINUTES: inactivity gap that starts a new segment
        
        A "segment" is a continuous period of activity. If 30+ minutes pass between
        messages, a new segment starts and the timer resets.
        
        The 50th message is answered normally. The 51st gets the break message.
        """
        max_msgs = settings.SESSION_MAX_MESSAGES
        max_minutes = settings.SESSION_MAX_DURATION_MINUTES
        segment_gap = getattr(settings, "SESSION_SEGMENT_GAP_MINUTES", 30)

        # Check message count
        user_msg_count = await self._repo.count_user_messages_in_conversation(
            conversation.id
        )
        
        # Exclude the just-saved message if requested
        if exclude_latest:
            user_msg_count = max(0, user_msg_count - 1)
        
        # The 50th message is answered (count=50), the 51st gets break (count=51)
        if user_msg_count > max_msgs:
            logger.info(
                "Session message limit reached",
                conversation_id=conversation.id,
                user_msg_count=user_msg_count,
                limit=max_msgs,
            )
            return (
                True,
                "We've been talking for a while. It may help to take a short break. "
                "You can start a new chat anytime. If you are struggling right now, "
                "'Get help now' is always available."
            )

        # Check segment duration (active time only)
        messages = await self._repo.get_messages_by_conversation(
            conversation_id=conversation.id,
            skip=0,
            limit=1000,  # Get all messages for segment calculation
        )
        
        if not messages:
            return (False, "")
        
        # Calculate current segment duration
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        segment_start = messages[0].created_at  # Start of conversation
        
        # Find the start of the current segment (after last 30+ minute gap)
        for i in range(len(messages) - 1):
            gap_minutes = (messages[i + 1].created_at - messages[i].created_at).total_seconds() / 60
            if gap_minutes >= segment_gap:
                # New segment starts at this message
                segment_start = messages[i + 1].created_at
        
        # Segment duration = time from segment start to now
        segment_minutes = (now_utc - segment_start).total_seconds() / 60
        
        if segment_minutes >= max_minutes:
            logger.info(
                "Session segment duration limit reached",
                conversation_id=conversation.id,
                segment_minutes=round(segment_minutes),
                limit=max_minutes,
            )
            return (
                True,
                "We've been talking for a while. It may help to take a short break. "
                "You can start a new chat anytime. If you are struggling right now, "
                "'Get help now' is always available."
            )

        return (False, "")

    # ─── Session Status ─────────────────────────────────────────────────────────

    async def get_session_status(
        self, conversation_id: int, user_id: int
    ) -> SessionStatusOut:
        """
        Return current session usage vs configured limits.
        Called by GET /chat/{id}/session-status so the frontend can
        show a warning banner before the limit is hit.
        
        Uses segment-based duration (active time only, excluding gaps of 30+ minutes).
        Message count excludes the current (not-yet-sent) message.
        """
        conversation = await self.get_conversation(conversation_id, user_id)
        max_msgs = settings.SESSION_MAX_MESSAGES
        max_minutes = settings.SESSION_MAX_DURATION_MINUTES
        segment_gap = getattr(settings, "SESSION_SEGMENT_GAP_MINUTES", 30)

        user_msg_count = await self._repo.count_user_messages_in_conversation(conversation_id)
        
        # Calculate current segment duration
        messages = await self._repo.get_messages_by_conversation(
            conversation_id=conversation_id,
            skip=0,
            limit=1000,
        )
        
        if messages:
            now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
            segment_start = messages[0].created_at
            
            # Find start of current segment (after last 30+ minute gap)
            for i in range(len(messages) - 1):
                gap_minutes = (messages[i + 1].created_at - messages[i].created_at).total_seconds() / 60
                if gap_minutes >= segment_gap:
                    segment_start = messages[i + 1].created_at
            
            age_minutes = int((now_utc - segment_start).total_seconds() / 60)
        else:
            age_minutes = 0

        # The 50th message is allowed, limit kicks in at 51
        msgs_remaining = max(0, max_msgs - user_msg_count)
        mins_remaining = max(0, max_minutes - age_minutes)

        return SessionStatusOut(
            conversation_id=conversation_id,
            user_message_count=user_msg_count,
            max_messages=max_msgs,
            session_age_minutes=age_minutes,
            max_duration_minutes=max_minutes,
            messages_remaining=msgs_remaining,
            minutes_remaining=mins_remaining,
            is_message_limit_reached=user_msg_count > max_msgs,
            is_duration_limit_reached=age_minutes >= max_minutes,
            is_limit_reached=user_msg_count > max_msgs or age_minutes >= max_minutes,
        )

    async def get_daily_usage(self, user_id: int) -> "DailyUsageOut":
        """
        Return how many messages the user has sent today (UTC) across all
        conversations. Used by the frontend chat-list page as a soft
        transparency indicator — it is NOT enforced server-side.
        """
        from app.schemas.chat import DailyUsageOut

        daily_limit = settings.SESSION_DAILY_SOFT_LIMIT
        messages_today = await self._repo.count_user_messages_today(user_id)
        pct = min(100.0, round((messages_today / daily_limit) * 100, 1))

        return DailyUsageOut(
            messages_today=messages_today,
            daily_soft_limit=daily_limit,
            usage_percent=pct,
            is_approaching_limit=pct >= 80.0,
        )

    # ─── Conversation Summary ──────────────────────────────────────────────────

    async def summarize_conversation(
        self, conversation_id: int, user_id: int
    ) -> str:
        """
        Generate and persist a natural-language summary of the conversation.

        Sends all messages to the Groq LLM with a summarization prompt,
        stores the result in conversation.summary, and returns it.

        Args:
            conversation_id: Primary key of the conversation.
            user_id: ID of the currently authenticated user.

        Returns:
            The generated summary string.
        """
        conversation = await self.get_conversation(conversation_id, user_id)
        messages = await self._repo.get_messages_by_conversation(conversation_id)

        if not messages:
            raise AppException(
                status_code=400,
                message="Cannot summarize an empty conversation.",
            )

        # Build the summary prompt
        history_text = format_messages_for_summary(list(messages))
        prompt = get_summary_prompt(history_text)

        # Call Groq (non-streaming for summary)
        logger.info("Generating conversation summary", conversation_id=conversation_id)
        try:
            response = await self._groq.chat.completions.create(
                model=settings.GROQ_MODEL,
                messages=[
                    {"role": "system", "content": "You are a clinical summary assistant."},
                    {"role": "user", "content": prompt},
                ],
                stream=False,
                temperature=0.3,
                max_tokens=256,
            )
            summary = response.choices[0].message.content or ""
        except Exception as exc:
            logger.error(
                "Groq summarization failed",
                conversation_id=conversation_id,
                error=str(exc),
            )
            raise AppException(
                status_code=503,
                message="AI summarization service is temporarily unavailable.",
            )

        # Persist the summary
        await self._repo.update_conversation(conversation, summary=summary)

        # Also store the summary in the memories table for long-term agent access
        from app.models.memory import Memory
        memory_record = Memory(
            conversation_id=conversation_id,
            memory_type="summary",
            content=summary,
        )
        self._db.add(memory_record)
        await self._db.flush()

        logger.info(
            "Conversation summary saved to conversation and memories tables",
            conversation_id=conversation_id,
            summary_length=len(summary),
        )
        return summary

    # ─── Search ────────────────────────────────────────────────────────────────

    async def search_conversations(
        self, user_id: int, query: str, limit: int = 20
    ) -> List[SearchResult]:
        """
        Full-text search across all of the user's messages.

        Args:
            user_id: ID of the currently authenticated user.
            query: The search string.
            limit: Maximum number of results to return.

        Returns:
            List of SearchResult schema instances with message context.
        """
        if not query or len(query.strip()) < 2:
            raise AppException(
                status_code=400,
                message="Search query must be at least 2 characters.",
            )

        messages = await self._repo.search_messages(
            user_id=user_id, query=query.strip(), limit=limit
        )

        results: List[SearchResult] = []
        for msg in messages:
            # Lazy load the conversation title for each result
            conv = await self._repo.get_conversation_by_id(msg.conversation_id)
            if conv:
                results.append(
                    SearchResult(
                        message_id=msg.id,
                        conversation_id=msg.conversation_id,
                        conversation_title=conv.title,
                        role=msg.role,
                        content=msg.content,
                        created_at=msg.created_at,
                    )
                )

        logger.info(
            "Search completed",
            user_id=user_id,
            query=query,
            results_count=len(results),
        )
        return results
