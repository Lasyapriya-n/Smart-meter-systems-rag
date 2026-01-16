import json
from chromadb import Client
from chromadb.config import Settings

from chromadb import Client
from chromadb import PersistentClient

# This will store your ChromaDB data in a folder named ".chromadb"
client = PersistentClient(path=".chromadb")

#client = Client(persist_directory=".chromadb")
schema_collection = client.get_or_create_collection("sql_schema")


def ingest_schema(schema: dict):
    """
    Ingest table schema into ChromaDB.
    Each table becomes a document with its columns described.
    """
    for table, columns in schema.items():
        description = f"Table: {table}, Columns: {', '.join([col['column'] for col in columns])}"
        schema_collection.upsert(
            documents=[description],
            metadatas=[{"table": table}],
            ids=[table]
        )
    print("✅ Schema stored in ChromaDB.")

def get_relevant_schema(user_msg: str, top_k: int = 3):
    """
    Retrieve relevant table schema snippets from ChromaDB
    for a given user query.
    """
    query_results = schema_collection.query(
        query_texts=[user_msg],
        n_results=top_k
    )
    
    # Chroma returns 'documents' per result
    relevant_schema = "\n".join(query_results['documents'][0])
    return relevant_schema