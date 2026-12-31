"""Test ChromaDB directly"""
import chromadb
from chromadb.utils.embedding_functions import OllamaEmbeddingFunction

# Initialize ChromaDB
print("🔍 Connecting to ChromaDB...")
client = chromadb.PersistentClient(path="./data/chroma")

# Create embedding function
print("🔍 Creating embedding function...")
ef = OllamaEmbeddingFunction(
    url="http://localhost:11434/api/embeddings",
    model_name="nomic-embed-text",
)

# Get or create collection
print("🔍 Getting collection...")
try:
    collection = client.get_or_create_collection(
        name="emora_knowledge_base",
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )
    
    count = collection.count()
    print(f"✅ Collection found!")
    print(f"📊 Total chunks: {count}")
    
    if count > 0:
        # Get sample
        results = collection.get(limit=3, include=["metadatas"])
        print(f"\n📝 Sample IDs:")
        for i, (id, meta) in enumerate(zip(results['ids'], results['metadatas'])):
            print(f"  {i+1}. {id} - {meta}")
    else:
        print("⚠️  Collection is empty!")
        
except Exception as e:
    print(f"❌ Error: {e}")
    import traceback
    traceback.print_exc()
