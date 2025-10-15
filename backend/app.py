import os, sys
print("CWD:", os.getcwd())
print("Has backend/rag_engine?", os.path.isdir(os.path.join(os.getcwd(), "backend", "rag_engine")))
print("sys.path[0:3]:", sys.path[0:3])
import os
import json
import pyodbc
import logging
from flask import Flask, request, jsonify
from openai import OpenAI
from rag_engine.sql_schema_rag import schema_collection
from dotenv import load_dotenv
from rag_engine.sql_schema_rag import ingest_schema, get_relevant_schema 
from flask_cors import CORS
# BEFORE (this is what was crashing)
# from rag_engine.sql_schema_rag import schema_collection

# AFTER
from .rag_engine.sql_schema_rag import schema_collection

os.environ["TOKENIZERS_PARALLELISM"] = "false"  # Suppress Hugging Face parallelism warnings

# Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s - %(message)s")

# Good (package-relative):
from .rag_engine.sql_schema_rag import (
    schema_collection,
    ingest_schema,
    get_relevant_schema,
)

# Optional fallback if you sometimes run differently:
try:
    from .rag_engine.sql_schema_rag import schema_collection, ingest_schema, get_relevant_schema
except ImportError:
    from rag_engine.sql_schema_rag import schema_collection, ingest_schema, get_relevant_schema

env_path = os.getenv('ENV_PATH', './.env')
if os.path.exists(env_path):
    load_dotenv(dotenv_path=env_path)

app = Flask(__name__)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
MODEL = "gpt-4o"


CORS(app)  # allow all origins in dev so Vite can call it


# Database connection
#server = "nanokernel.com,61457"
#database = "eldecogenii"
#username = "vinayak"
#password = "drc23fjqfmedshfswz352"
server = os.getenv("server")
database = os.getenv("database")
username = os.getenv("username")
password = os.getenv("password")
conn_str = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    f"SERVER={server};"
    f"DATABASE={database};"
    f"UID={username};"
    f"PWD={password};"
    "TrustServerCertificate=yes;"
)
print("Conn_str ",conn_str)
conn = pyodbc.connect(conn_str)
cursor = conn.cursor()

# SQL tool
def run_sql_tool(sql_query: str):
    app.logger.info(f"Running SQL query: {sql_query}")
    try:
        cursor.execute(sql_query)
        app.logger.info("After cursor.execute")

        if cursor.description is None:
            app.logger.info("No result set returned")
            return {"message": "Query executed successfully, no rows returned"}

        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        result = [dict(zip(columns, row)) for row in rows]
        app.logger.info(f"SQL Query Result = {result}")
        return result
    except Exception as e:
        app.logger.error(f"Error in run_sql_tool: {e}", exc_info=True)
        return {"error": str(e)}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_sql_tool",
            "description": "Executes SQL queries on the connected SQL Server and returns results.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "The SQL query to execute. Make sure the table and column names exist in the schema."
                    }
                },
                "required": ["sql"]
            }
        }
    }
]


SYSTEM_PROMPT = """
You are an SQL assistant. Use the table schema provided in ChromaDB to generate correct SQL queries.
This is a Microsoft SQL server. So please check for Microsoft compliant SQL syntax.
If you need to execute SQL, call the `run_sql_tool` tool with the generated SQL.
"""

import datetime
import decimal


def _jsonable_scalar(x):
    """Make a single value JSON-safe."""
    if isinstance(x, (datetime.datetime, datetime.date, datetime.time)):
        return x.isoformat()
    if isinstance(x, decimal.Decimal):
        # choose float or str depending on your precision needs
        return float(x)
    return x
def serialize_result(obj):
    """
    Recursively convert backend objects (dicts, lists, pyodbc rows, scalars)
    into JSON-safe structures without assuming shapes.
    """
    # Dict -> dict
    if isinstance(obj, dict):
        return {k: serialize_result(v) for k, v in obj.items()}

    # List/Tuple -> list
    if isinstance(obj, (list, tuple)):
        out = []
        for row in obj:
            # row is already a dict
            if isinstance(row, dict):
                out.append({k: serialize_result(v) for k, v in row.items()})
                continue

            # pyodbc.Row sometimes has .keys()
            if hasattr(row, "keys"):
                try:
                    out.append({k: serialize_result(row[k]) for k in row.keys()})
                    continue
                except Exception:
                    pass  # fall through

            # plain tuple/list row
            if isinstance(row, (list, tuple)):
                out.append([serialize_result(v) for v in row])
                continue

            # scalar (str/int/float/etc.)
            out.append(_jsonable_scalar(row))
        return out

    # Scalar
    return _jsonable_scalar(obj)



@app.post("/chat")
def chat():
    app.logger.info("inside chat ")
    user_msg = request.json.get("message","").strip()
    app.logger.info(f"chat {user_msg}")

     # Step 1: Get relevant schema from ChromaDB
    schema_snippet = get_relevant_schema(user_msg)

    # Step 2: Build system prompt including schema
    dynamic_system_prompt = SYSTEM_PROMPT + "\n\nRelevant schema:\n" + schema_snippet


    # First call: let the model decide whether to call run_sql
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role":"system","content": dynamic_system_prompt},
            {"role":"user","content": user_msg}
        ],
        tools=TOOLS,
        tool_choice="auto",
        temperature=0.1
    )

    msg = resp.choices[0].message

    # If tool call exists, execute SQL
    if msg.tool_calls:
        tool_call = msg.tool_calls[0]
        args = json.loads(tool_call.function.arguments or "{}")
        sql = args.get("sql","")
        result = run_sql_tool(sql)
        result = serialize_result(result)

        # Feed results back to LLM for summarization
        follow = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role":"system","content": SYSTEM_PROMPT},
                {"role":"user","content": user_msg},
                msg,  # the model's tool request
                {"role":"tool","tool_call_id": tool_call.id,"name":"run_sql","content": json.dumps(result) }
            ],
            temperature=0.2
        )
        final_text = follow.choices[0].message.content
        return jsonify({"answer": final_text, "sql_executed": sql, "raw": result})

    # Direct response (no SQL)
    return jsonify({"answer": msg.content})

@app.post("/chatt")
def chatt():
    app.logeer.info("inside chatt ")
    return jsonify({"answer": "Hello, world!"})

if __name__ == "__main__":
    # Load JSON file
    with open("rag_engine/sql_server_schema.json", "r") as f:
        schema_dict = json.load(f)

    # Call the ingest function
    ingest_schema(schema_dict)

    app.run(host="0.0.0.0", port=5500, debug=True)

