import json
from neo4j import GraphDatabase, basic_auth
import re
import os
from dotenv import load_dotenv
import time
from openai import OpenAI, RateLimitError

env_path = os.getenv('ENV_PATH', './.env')
if os.path.exists(env_path):
    load_dotenv(dotenv_path=env_path)

# ---------------- Config ----------------
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
#MODEL = "gpt-3.5-turbo"  # Cost-effective
MODEL = "gpt-4o"
NEO4J_URI = "bolt://localhost:7689"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "Test123$"

# Test mode toggle
TEST_MODE = os.getenv("TEST_MODE", "false").lower() == "true"

# OpenAI client
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Neo4j driver
driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))


MAX_CHUNK_SIZE = 8000  # characters per chunk, adjust as needed
SLEEP_SECONDS_ON_RATE_LIMIT = 10

def chunk_schema(schema_json: dict, max_chunk_size: int = MAX_CHUNK_SIZE):
    tables = list(schema_json.items())
    chunks = []
    current_chunk = {}
    current_size = 0

    for table, columns in tables:
        table_json = json.dumps({table: columns})
        if current_size + len(table_json) > max_chunk_size and current_chunk:
            chunks.append(current_chunk)
            current_chunk = {}
            current_size = 0
        current_chunk[table] = columns
        current_size += len(table_json)

    if current_chunk:
        chunks.append(current_chunk)

    return chunks

def generate_graph_cypher(schema_json: dict) -> str:
    cypher_results = []

    chunks = chunk_schema(schema_json)
    print(f"Generated {len(chunks)} chunks ...")

    for i, chunk in enumerate(chunks):
        print(f"Generating Cypher commands for chunk {i+1} of {len(chunks)} ...")
        prompt = f"""
        You are a database modeling assistant.

        Given a SQL schema in JSON, output Neo4j Cypher commands to create:
        1. Table nodes with label 'Table' and property 'name'
        2. Column nodes with label 'Column' and properties: name, type, pk (boolean)
        3. Relationships: (Table)-[:HAS_COLUMN]->(Column)
        4. Foreign keys: (Column)-[:FK_RELATION]->(Column)
        5. Ensure Cypher is syntactically correct and ready to run in Neo4j.

        Schema JSON:
        {json.dumps(chunk, indent=2)}

        Output ONLY the Cypher commands, one per line.
        """

        while True:
            try:
                response = client.chat.completions.create(
                    model=MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0
                )
                cypher_chunk = response.choices[0].message.content
                cypher_results.append(cypher_chunk)
                break
            except RateLimitError:
                print(f"⚠️ Rate limit hit. Sleeping for {SLEEP_SECONDS_ON_RATE_LIMIT}s...")
                time.sleep(SLEEP_SECONDS_ON_RATE_LIMIT)

    return "\n".join(cypher_results)

# -------------------------------
# Helper to clean Cypher from LLM
# -------------------------------
def clean_cypher(query: str) -> str:
    """Remove markdown fences and language tags from LLM output."""
    query = query.strip()
    if query.startswith("```"):
        # Remove fences
        parts = query.split("```")
        if len(parts) >= 2:
            query = parts[1]
    # Remove optional 'cypher' tag
    query = query.replace("cypher", "").strip("` \n")
    return query


def execute_cypher_safe(cypher_commands: str):
    with driver.session() as session:
        for cmd in cypher_commands.split("\n"):
            cmd = cmd.strip()
            if not cmd:
                continue
            try:
                session.run(cmd)
            except Exception as e:
                print(f"⚠️ Error executing Cypher:\n{cmd}\n{e}")

def infer_foreign_key_relationships(schema_json: dict) -> list:
    fks = []
    for table, columns in schema_json.items():
        for col in columns:
            if "fk" in col and col["fk"]:
                fks.append((f"{table}.{col['column']}", col["fk"]))
    return fks

def check_neo4j_connection(uri: str, user: str, password: str) -> bool:
    try:
        driver = GraphDatabase.driver(uri, auth=basic_auth(user, password))
        with driver.session() as session:
            result = session.run("RETURN 1 AS test")
            value = result.single()["test"]
            print(f"✅ Neo4j connection successful! Test query returned: {value}")
        driver.close()
        return True
    except Exception as e:
        print(f"❌ Neo4j connection failed: {e}")
        return False


if __name__ == "__main__":
    print("Reading schema from json file ...")
    with open("sql_server_schema.json", "r") as f:
        schema_dict = json.load(f)

    # ✅ Test mode: use only first 2 tables
    if TEST_MODE:
        schema_dict = dict(list(schema_dict.items())[:2])
        print("⚡ Running in TEST mode (only first 2 tables)")

    print("Generating Cypher commands ...")

    print("Checking Neo4j connection ...")
    if not check_neo4j_connection(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD):
        print("Neo4j connection failed. Exiting ...")
        exit(1)

    cypher_commands = generate_graph_cypher(schema_dict)
    print("Executing Cypher commands ...")
    cypher_commands_clean = clean_cypher(cypher_commands)
    print(cypher_commands_clean)
    execute_cypher_safe(cypher_commands_clean)
    #exit(0)

    print("Inferring foreign key relationships ...")
    fks = infer_foreign_key_relationships(schema_dict)
    print("Executing Cypher commands for foreign key relationships ...")
    with driver.session() as session:
        for source, target in fks:
            src_table, src_col = source.split(".")
            tgt_table, tgt_col = target.split(".")
            cmd = f"""
MATCH (c1:Column {{name: '{src_col}'}}), (c2:Column {{name: '{tgt_col}'}})
MERGE (c1)-[:FK_RELATION]->(c2)
"""
            session.run(cmd)
    print(fks)