"""
Quick script to check ChromaDB contents
"""
import chromadb

# Connect to ChromaDB
client = chromadb.PersistentClient(path="./data/chroma")

# Get collection
try:
    collection = client.get_collection(name="emora_knowledge_base")
    count = collection.count()
    print(f"✅ Collection 'emora_knowledge_base' found")
    print(f"📊 Total chunks: {count}")
    
    if count > 0:
        # Sample a few chunks
        results = collection.get(limit=3, include=["documents", "metadatas"])
        print(f"\n📝 Sample chunks:")
        for i, (doc, meta) in enumerate(zip(results['documents'], results['metadatas'])):
            print(f"\nChunk {i+1}:")
            print(f"  ID: {results['ids'][i]}")
            print(f"  Text: {doc[:100]}...")
            print(f"  Metadata: {meta}")
except Exception as e:
    print(f"❌ Error: {e}")
