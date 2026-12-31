"""
Emora Backend - RAG Service
Implements a local Retrieval-Augmented Generation pipeline using:
  - LangChain RecursiveCharacterTextSplitter for chunking
  - Ollama nomic-embed-text for embeddings (local, offline)
  - ChromaDB as the vector store
  - Metadata filtering and source citations

NOTE: Ollama must be running locally (`ollama serve`) for RAG to work.
If Ollama is unavailable, the service degrades gracefully — chat still works,
but without knowledge-base context.
"""

from typing import List, Optional
from pathlib import Path

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.document import RAGSearchResult

logger = get_logger(__name__)

CHROMA_COLLECTION_NAME = "emora_knowledge_base"


def _get_chroma_client():
    """Lazy-initialize ChromaDB persistent client."""
    import chromadb
    return chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIR)


def _get_embedding_function():
    """Return local Ollama embedding function using nomic-embed-text."""
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction
    
    return OllamaEmbeddingFunction(
        url=f"{settings.OLLAMA_BASE_URL}/api/embeddings",
        model_name=settings.EMBEDDING_MODEL,
    )


class RAGService:
    """Service for indexing documents into ChromaDB and running similarity searches."""

    def __init__(self) -> None:
        self._available = False
        self._collection = None
        try:
            self._client = _get_chroma_client()
            self._ef = _get_embedding_function()
            self._collection = self._client.get_or_create_collection(
                name=CHROMA_COLLECTION_NAME,
                embedding_function=self._ef,
                metadata={"hnsw:space": "cosine"},  # Use cosine distance (default is L2)
            )
            self._available = True
        except Exception as e:
            logger.warning(
                "RAG service unavailable — Ollama may not be running. "
                "Chat will work without knowledge-base context.",
                error=str(e),
            )

    def index_document(
        self,
        document_id: int,
        title: str,
        source: str | None,
        content: str,
        chunk_size: int = 500,
        chunk_overlap: int = 50,
    ) -> int:
        """
        Chunk content using RecursiveCharacterTextSplitter and upsert into ChromaDB.
        Returns the number of chunks indexed.
        """
        if not self._available or self._collection is None:
            logger.warning("RAG service unavailable — skipping document indexing", doc_id=document_id)
            return 0

        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            length_function=len,
        )
        chunks = splitter.split_text(content)

        if not chunks:
            logger.warning("No chunks produced for document", doc_id=document_id)
            return 0

        ids = [f"doc_{document_id}_chunk_{i}" for i in range(len(chunks))]
        metadatas = [
            {
                "document_id": str(document_id),
                "title": title,
                "source": source or "Unknown",
                "chunk_index": i,
            }
            for i in range(len(chunks))
        ]

        # Process in batches to avoid timeout with large documents
        batch_size = 10  # Process 10 chunks at a time
        total_chunks = len(chunks)
        
        for i in range(0, total_chunks, batch_size):
            batch_end = min(i + batch_size, total_chunks)
            batch_chunks = chunks[i:batch_end]
            batch_ids = ids[i:batch_end]
            batch_metadatas = metadatas[i:batch_end]
            
            try:
                self._collection.upsert(
                    documents=batch_chunks,
                    ids=batch_ids,
                    metadatas=batch_metadatas,
                )
                logger.info(
                    "Batch indexed",
                    doc_id=document_id,
                    batch=f"{i+1}-{batch_end}/{total_chunks}",
                )
            except Exception as e:
                logger.error(
                    "Batch indexing failed",
                    doc_id=document_id,
                    batch=f"{i+1}-{batch_end}",
                    error=str(e),
                )
                raise
        
        logger.info(
            "Document fully indexed in ChromaDB",
            doc_id=document_id,
            total_chunks=len(chunks),
        )
        return len(chunks)

    def search(self, query: str, n_results: int = 5) -> List[RAGSearchResult]:
        """
        Perform a similarity search in ChromaDB.
        Fetches n_results * 2, filters out crisis_reference category, returns top n_results.
        Returns a list of RAGSearchResult with content, source, title, category, topic, and score.
        """
        if not self._available or self._collection is None:
            return []

        try:
            # Request 2x results to allow for filtering
            results = self._collection.query(
                query_texts=[query],
                n_results=n_results * 2,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            logger.error("ChromaDB search failed", error=str(e))
            return []

        search_results: List[RAGSearchResult] = []
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]

        for doc, meta, dist in zip(documents, metadatas, distances):
            # Skip crisis_reference documents
            if meta.get("category") == "crisis_reference":
                continue
            
            # Convert distance to similarity score (lower distance = higher score)
            similarity = round(1 - dist, 4) if dist is not None else 0.0
            search_results.append(
                RAGSearchResult(
                    content=doc,
                    source=meta.get("source", "Unknown"),
                    title=meta.get("title", "Unknown"),
                    category=meta.get("category"),
                    topic=meta.get("topic"),
                    score=similarity,
                )
            )
            
            # Stop once we have enough results
            if len(search_results) >= n_results:
                break

        logger.info(
            "RAG search completed",
            query=query,
            results_count=len(search_results),
        )
        return search_results

    def delete_document_chunks(self, document_id: int) -> None:
        """Remove all ChromaDB chunks associated with a document_id."""
        if not self._available or self._collection is None:
            logger.warning("RAG service unavailable — skipping chunk deletion", doc_id=document_id)
            return

        try:
            results = self._collection.get(
                where={"document_id": str(document_id)},
            )
            ids_to_delete = results.get("ids", [])
            if ids_to_delete:
                self._collection.delete(ids=ids_to_delete)
                logger.info(
                    "Document chunks removed from ChromaDB",
                    doc_id=document_id,
                    chunks_removed=len(ids_to_delete),
                )
        except Exception as e:
            logger.error("Failed to delete document chunks from ChromaDB", error=str(e))

    def status(self) -> dict:
        """
        Return the current status of the RAG service.
        
        Returns:
            dict with keys:
                - available (bool): Whether the service is operational
                - collection (str): Collection name
                - count (int): Number of chunks in the collection
                - metric (str): Distance metric used (e.g., "cosine", "l2")
        """
        status_data = {
            "available": self._available,
            "collection": CHROMA_COLLECTION_NAME,
            "count": 0,
            "metric": "unknown",
        }
        
        if self._available and self._collection is not None:
            try:
                # Get document count
                status_data["count"] = self._collection.count()
                
                # Get distance metric from collection metadata
                collection_metadata = self._collection.metadata
                if collection_metadata and "hnsw:space" in collection_metadata:
                    status_data["metric"] = collection_metadata["hnsw:space"]
                else:
                    status_data["metric"] = "l2"  # ChromaDB default
                    
            except Exception as e:
                logger.error("Failed to retrieve RAG status", error=str(e))
        
        return status_data
