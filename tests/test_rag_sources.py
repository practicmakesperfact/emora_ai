"""
Test that RAG sources flow through the workflow and are saved to the database.
"""

import pytest
from unittest.mock import patch, MagicMock
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.database.base import Base
from app.models.user import Role, User
from app.models.conversation import Conversation
from app.services.chat_service import ChatService
from app.schemas.chat import ConversationCreate

# ─── Test Database Setup ──────────────────────────────────────────────────────

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"
test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


@pytest.fixture(scope="module", autouse=True)
async def setup_test_database():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with TestSessionLocal() as session:
        for role_name, description in [
            ("User", "Regular user"),
            ("Counselor", "Counselor"),
            ("Admin", "Admin"),
        ]:
            role = Role(name=role_name, description=description)
            session.add(role)

        # Seed a test user
        user = User(
            email="rag_test@test.com",
            full_name="RAG Tester",
            hashed_password="hashedpassword123",
            role_id=1,
        )
        session.add(user)
        await session.commit()

    yield

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


# ─── Mock implementations ─────────────────────────────────────────────────────

class MockCompletions:
    async def create(self, *args, **kwargs):
        messages = kwargs.get("messages", [])
        system_content = ""
        user_content = ""
        for msg in messages:
            if msg["role"] == "system":
                system_content = msg["content"]
            elif msg["role"] == "user":
                user_content = msg["content"]

        system_lower = system_content.lower()
        user_lower = user_content.lower()

        # Guardrail
        if "content safety classifier" in system_lower or "safety violations" in system_lower:
            return MagicMock(choices=[MagicMock(message=MagicMock(content='{"is_safe": true, "violation_type": "none"}'))])

        # Intent
        elif "classify the user's intent" in system_lower or "intent classification" in system_lower:
            if "hello" in user_lower or "hi" in user_lower:
                return MagicMock(choices=[MagicMock(message=MagicMock(content='{"intent": "greeting"}'))])
            return MagicMock(choices=[MagicMock(message=MagicMock(content='{"intent": "general_question"}'))])

        # Sentiment
        elif "detect the primary emotion" in system_lower or "sentiment analysis" in system_lower:
            return MagicMock(choices=[MagicMock(message=MagicMock(content='{"sentiment": "Anxious", "confidence": 0.85}'))])

        # Crisis
        elif "crisis risk assessment" in system_lower or "crisis situation classification" in system_lower:
            return MagicMock(choices=[MagicMock(message=MagicMock(content='{"risk_level": "None", "reason": "No crisis"}'))])

        # Validation
        elif "safety validator" in system_lower or "validation" in system_lower:
            return MagicMock(choices=[MagicMock(message=MagicMock(content='{"is_valid": true, "response": "Validated response with WHO guidance."}'))])

        # Default specialist
        else:
            return MagicMock(choices=[MagicMock(message=MagicMock(content="Empathetic response based on WHO guidance."))])


class MockChat:
    def __init__(self):
        self.completions = MockCompletions()


class MockAsyncGroq:
    def __init__(self, *args, **kwargs):
        self.chat = MockChat()


class MockRAGServiceWithResults:
    """Mock RAG service that returns one result with score 0.8"""
    def search(self, query: str, n_results: int = 5):
        return [{
            "content": "WHO recommends stress management techniques...",
            "score": 0.8,
            "metadata": {
                "document_id": "who_mental_health_001",
                "title": "WHO Mental Health Guide",
                "source": "World Health Organization, 2023",
                "category": "guidance",
                "topic": "stress_management"
            }
        }]


class MockRAGServiceEmpty:
    """Mock RAG service that returns no results (for greeting test)"""
    def search(self, query: str, n_results: int = 5):
        return []


# ─── Tests ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
@patch("app.agents.guardrail.AsyncGroq", MockAsyncGroq)
@patch("app.agents.intent.AsyncGroq", MockAsyncGroq)
@patch("app.agents.sentiment.AsyncGroq", MockAsyncGroq)
@patch("app.services.crisis_service.AsyncGroq", MockAsyncGroq)
@patch("app.agents.conversation.AsyncGroq", MockAsyncGroq)
@patch("app.agents.cbt.AsyncGroq", MockAsyncGroq)
@patch("app.agents.journaling.AsyncGroq", MockAsyncGroq)
@patch("app.agents.mood_tracking.AsyncGroq", MockAsyncGroq)
@patch("app.agents.response_validation.AsyncGroq", MockAsyncGroq)
@patch("app.agents.rag_retrieval.RAGService", MockRAGServiceWithResults)
async def test_rag_sources_saved_for_stress_message():
    """
    RAG sources from a stress-related message should be saved to source_citations.
    """
    async with TestSessionLocal() as session:
        service = ChatService(session)
        
        # Create conversation
        conversation = await service.start_conversation(
            user_id=1,
            payload=ConversationCreate(title="RAG Test")
        )
        
        # Send stress message (should trigger RAG)
        response_tokens = []
        async for token in service.stream_response(
            conversation_id=conversation.id,
            user_id=1,
            user_message="I'm feeling very stressed and anxious",
            client_message_id="test-uuid-stress-001",
        ):
            response_tokens.append(token)
        
        full_response = "".join(response_tokens)
        assert len(full_response) > 0
        
        # Fetch the assistant message
        messages = await service.get_messages(
            conversation_id=conversation.id,
            user_id=1,
            skip=0,
            limit=10
        )
        
        # Find the assistant message
        assistant_msg = None
        for msg in messages:
            if msg.role == "assistant":
                assistant_msg = msg
                break
        
        assert assistant_msg is not None, "No assistant message found"
        assert assistant_msg.source_citations is not None, "source_citations is None"
        assert "sources" in assistant_msg.source_citations, "No 'sources' key in source_citations"
        assert len(assistant_msg.source_citations["sources"]) == 1, "Expected exactly 1 source"
        
        source = assistant_msg.source_citations["sources"][0]
        assert source["title"] == "WHO Mental Health Guide"
        assert source["source"] == "World Health Organization, 2023"


@pytest.mark.asyncio
@patch("app.agents.guardrail.AsyncGroq", MockAsyncGroq)
@patch("app.agents.intent.AsyncGroq", MockAsyncGroq)
@patch("app.agents.sentiment.AsyncGroq", MockAsyncGroq)
@patch("app.services.crisis_service.AsyncGroq", MockAsyncGroq)
@patch("app.agents.conversation.AsyncGroq", MockAsyncGroq)
@patch("app.agents.cbt.AsyncGroq", MockAsyncGroq)
@patch("app.agents.journaling.AsyncGroq", MockAsyncGroq)
@patch("app.agents.mood_tracking.AsyncGroq", MockAsyncGroq)
@patch("app.agents.response_validation.AsyncGroq", MockAsyncGroq)
@patch("app.agents.rag_retrieval.RAGService", MockRAGServiceEmpty)
async def test_rag_sources_null_for_greeting():
    """
    Greeting messages should skip RAG and have source_citations = None.
    """
    async with TestSessionLocal() as session:
        service = ChatService(session)
        
        # Create conversation
        conversation = await service.start_conversation(
            user_id=1,
            payload=ConversationCreate(title="Greeting Test")
        )
        
        # Send greeting (should skip RAG)
        response_tokens = []
        async for token in service.stream_response(
            conversation_id=conversation.id,
            user_id=1,
            user_message="Hello, how are you?",
            client_message_id="test-uuid-greeting-001",
        ):
            response_tokens.append(token)
        
        full_response = "".join(response_tokens)
        assert len(full_response) > 0
        
        # Fetch the assistant message
        messages = await service.get_messages(
            conversation_id=conversation.id,
            user_id=1,
            skip=0,
            limit=10
        )
        
        # Find the assistant message
        assistant_msg = None
        for msg in messages:
            if msg.role == "assistant":
                assistant_msg = msg
                break
        
        assert assistant_msg is not None, "No assistant message found"
        assert assistant_msg.source_citations is None, "source_citations should be None for greeting"
