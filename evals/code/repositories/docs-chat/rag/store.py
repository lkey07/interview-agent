import chromadb
from sentence_transformers import SentenceTransformer

collection = chromadb.PersistentClient("data").get_or_create_collection("manuals")
document_model = SentenceTransformer("all-mpnet-base-v2")
query_model = SentenceTransformer("multi-qa-mpnet-base-dot-v1")


def add_chunks(ids, chunks, source):
    collection.add(
        ids=ids,
        documents=chunks,
        embeddings=document_model.encode(chunks).tolist(),
        metadatas=[{"source": source}] * len(ids),
    )


def search(question, count=3):
    found = collection.query(query_embeddings=query_model.encode([question]).tolist(), n_results=count)
    return [
        {"text": text, "source": meta["source"], "distance": distance}
        for text, meta, distance in zip(found["documents"][0], found["metadatas"][0], found["distances"][0])
    ]
