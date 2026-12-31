"""
RAG Retrieval Agent
Queries ChromaDB for relevant knowledge chunks to augment the AI response.
"""

from app.core.logging import get_logger
from app.core.config import settings
from app.services.rag_service import RAGService

logger = get_logger(__name__)

RAG_RESULTS_LIMIT = 3
RAG_RELEVANCE_THRESHOLD = settings.RAG_RELEVANCE_THRESHOLD

# Intents that should skip RAG retrieval
SKIP_RAG_INTENTS = {"greeting", "crisis_situation"}


async def rag_retrieval_node(state: dict) -> dict:
    """
    Performs a similarity search in ChromaDB using the user's message.
    Skips retrieval for greetings and crisis situations.
    Appends high-relevance results to rag_context with source citations.
    Sets: rag_context, rag_sources
    """
    intent = state.get("intent", "general_question")
    
    # Skip RAG for greetings and crisis situations
    if intent in SKIP_RAG_INTENTS:
        logger.debug("Skipping RAG retrieval", intent=intent)
        return {**state, "rag_context": "", "rag_sources": []}
    
    rag_service = RAGService()
    results = rag_service.search(query=state["user_message"], n_results=RAG_RESULTS_LIMIT)

    rag_context = ""
    rag_sources = []
    
    if results:
        relevant = [r for r in results if r.score >= RAG_RELEVANCE_THRESHOLD]
        if relevant:
            chunks = []
            seen_sources = set()
            
            for r in relevant:
                chunks.append(
                    f'[Source: "{r.title}" - {r.source}]\n{r.content}'
                )
                
                # Collect unique sources
                source_key = (r.title, r.source)
                if source_key not in seen_sources:
                    seen_sources.add(source_key)
                    rag_sources.append({
                        "title": r.title,
                        "source": r.source,
                    })
            
            rag_context = "Relevant knowledge base excerpts:\n\n" + "\n\n---\n\n".join(chunks)
            rag_context += (
                "\n\nUse these excerpts only as optional coping ideas. Rephrase in your own words "
                "and keep a warm tone. Do not copy long passages. Do not claim any source that "
                "is not listed above. Never give a diagnosis or medication advice. If an "
                "excerpt is not relevant, ignore it."
            )
            
            logger.debug(
                "RAG context retrieved",
                chunks=len(relevant),
                sources=len(rag_sources),
                query=state["user_message"][:50],
            )

    return {**state, "rag_context": rag_context, "rag_sources": rag_sources}
