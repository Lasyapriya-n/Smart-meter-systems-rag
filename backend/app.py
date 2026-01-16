import os
import json
import time
import re
import logging
import datetime as dt
import decimal
from pathlib import Path

import pyodbc
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from openai import OpenAI

# --- env & logging -----------------------------------------------------------
os.environ["TOKENIZERS_PARALLELISM"] = "false"
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s - %(message)s")

# Load .env from repo root or backend/.env
env_path = os.getenv("ENV_PATH", "./.env")
if os.path.exists(env_path):
    load_dotenv(dotenv_path=env_path)
else:
    load_dotenv()  # fallback

# --- app setup ---------------------------------------------------------------
app = Flask(__name__)
CORS(app)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")

# --- DB connection -----------------------------------------------------------
server = os.getenv("server", os.getenv("DB_SERVER"))
database = os.getenv("database", os.getenv("DB_NAME"))
username = os.getenv("username", os.getenv("DB_USER"))
password = os.getenv("password", os.getenv("DB_PASS"))

conn_str = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    f"SERVER=tcp:{server};"
    f"DATABASE={database};"
    f"UID={username};"
    f"PWD={password};"
    "Encrypt=yes;"
    "TrustServerCertificate=yes;"
    "Connection Timeout=10;"
    "Packet Size=4096;"
)
app.logger.info(
    f"Conn_str  DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={server};DATABASE={database};UID={username};...;Encrypt=yes;TrustServerCertificate=yes;"
)

# --- RAG schema helpers ------------------------------------------------------
from .rag_engine.sql_schema_rag import ingest_schema, get_relevant_schema  # noqa: E402

BASE_DIR = Path(__file__).resolve().parent  # backend/
SCHEMA_PATH = BASE_DIR / "rag_engine" / "sql_server_schema.json"

def load_and_ingest_schema():
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"Schema file not found: {SCHEMA_PATH}")
    with SCHEMA_PATH.open("r", encoding="utf-8") as f:
        schema_dict = json.load(f)
    ingest_schema(schema_dict)

# --- DB execution (fresh connection + retries) -------------------------------
TRANSIENT_ODBC_CODES = ("08S01", "08001")  # link failures / connect issues

def run_sql_tool(sql_query: str):
    app.logger.info(f"Running SQL query: {sql_query}")
    attempts = 3
    delay = 0.6  # seconds

    for i in range(1, attempts + 1):
        try:
            # Fresh connection per call avoids stale/idle sockets
            with pyodbc.connect(conn_str, autocommit=True, timeout=15) as _conn:
                _conn.timeout = 15  # cursor timeout (seconds)
                with _conn.cursor() as _cur:
                    _cur.execute(sql_query)
                    if _cur.description is None:
                        return {"message": "Query executed successfully, no rows returned"}
                    columns = [c[0] for c in _cur.description]
                    rows = _cur.fetchall()
                    return [dict(zip(columns, row)) for row in rows]

        except pyodbc.OperationalError as e:
            msg = str(e)
            if any(code in msg for code in TRANSIENT_ODBC_CODES) and i < attempts:
                app.logger.warning(f"Transient DB error (attempt {i}/{attempts}): {msg}")
                time.sleep(delay)
                delay *= 1.5
                continue
            app.logger.error(f"DB operational error: {msg}")
            return {"error": "DB_OPERROR", "detail": msg}

        except Exception as e:
            app.logger.error(f"Error in run_sql_tool: {e}", exc_info=True)
            return {"error": "GENERIC", "detail": str(e)}

# --- Generic plain-text formatter (works for any table) ----------------------
_NOISE_KEYS = {"_id", "rownum", "rn", "guid", "uuid"}

# Common semantic groups (case-insensitive). We'll pick the first that exists.
_PRIORITIES = [
    ("id",        ("id", "consumerid", "meterid", "readingid", "recordid", "invoiceid")),
    ("name",      ("fullname", "name", "consumername", "customername", "title")),
    ("first",     ("firstname", "first_name", "first")),
    ("last",      ("lastname", "last_name", "last")),
    ("type",      ("type", "consumertype", "consumertypename", "category", "class")),
    ("status",    ("status", "state")),
    ("date",      ("date", "readingdate", "install_dt", "createdat", "created_at", "timestamp")),
    ("amount",    ("amount", "total", "sum", "payment", "kwh", "value", "count")),
    ("city",      ("city", "town")),
    ("loc",       ("location", "address", "site", "plant")),
]

def _norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", k.lower())

def _find_key(keys, *cands):
    norm = {_norm_key(k): k for k in keys}
    for c in cands:
        k = norm.get(_norm_key(c))
        if k:
            return k
    return None

def _fmt_scalar(v):
    if v is None:
        return ""
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat(sep=" ")
    s = str(v).strip()
    if len(s) > 60:
        s = s[:57] + "…"  # truncate long blobs
    return s

def _compose_name(row, k_first, k_last, k_name):
    if k_name:
        return _fmt_scalar(row.get(k_name))
    parts = []
    if k_first:
        parts.append(_fmt_scalar(row.get(k_first)))
    if k_last:
        parts.append(_fmt_scalar(row.get(k_last)))
    return " ".join([p for p in parts if p]).strip()

def format_rows_generic(rows, limit=5, max_cols=3, numbered=True, bullet="•"):
    """
    Turn list[dict] (any schema) into tidy lines:
      <id> — <name or first+last> — <type|status|date|amount|city|loc>
    Falls back to first N meaningful columns if unknown.

    numbered=True -> "1. <line>", else bullet "• <line>"
    """
    if not rows:
        return ""

    out_lines = []
    for idx, r in enumerate(rows[:limit], start=1):
        keys = list(r.keys())

        # map semantic keys
        chosen = {}
        for tag, cands in _PRIORITIES:
            k = _find_key(keys, *cands)
            if k:
                chosen[tag] = k

        # build preferred parts
        parts = []

        # id
        if "id" in chosen:
            parts.append(_fmt_scalar(r.get(chosen["id"])))

        # name (prefer Name else First+Last)
        name = _compose_name(
            r,
            chosen.get("first"),
            chosen.get("last"),
            chosen.get("name"),
        )
        if name:
            parts.append(name)

        # pick a couple of helpful attributes
        for tag in ("type", "status", "date", "amount", "city", "loc"):
            if tag in chosen and len(parts) < max_cols:
                parts.append(_fmt_scalar(r.get(chosen[tag])))

        # fallback columns
        if len(parts) < max_cols:
            used = set(chosen.values())
            for k in keys:
                if _norm_key(k) in _NOISE_KEYS:
                    continue
                if k in used:
                    continue
                val = _fmt_scalar(r.get(k))
                if not val or len(val) >= 100:
                    continue
                parts.append(val)
                if len(parts) >= max_cols:
                    break

        line = " — ".join([p for p in parts if p])
        if line:
            prefix = f"{idx}. " if numbered else f"{bullet} "
            out_lines.append(prefix + line)

    return "\n".join(out_lines)


#------Next best action-----------------------

import re

# Pull table names from SQL (simple, fast heuristic)
_TABLE_RE = re.compile(r"\bfrom\s+([^\s;]+)|\bjoin\s+([^\s;]+)", re.IGNORECASE)

def detect_tables_from_sql(sql: str) -> set[str]:
    found = set()
    if not sql:
        return found
    for m in _TABLE_RE.finditer(sql):
        for g in m.groups():
            if g:
                # strip aliases like "dbo.Table t"
                found.add(g.split()[0].strip("[]"))
    return found

def _has_cols(rows, *names) -> bool:
    if not rows:
        return False
    keys = {k.lower() for k in rows[0].keys()}
    for n in names:
        if any(n.lower() in k for k in keys):
            return True
    return False

def suggest_next_actions(user_msg: str, rows, tables: set[str]) -> list[str]:
    """
    Heuristics: keep it short (<=3). Order by usefulness.
    """
    actions: list[str] = []
    msg = (user_msg or "").lower()

    # 0) Errors / empties
    if isinstance(rows, dict) and rows.get("error"):
        return ["Retry query", "Check DB connectivity", "Open logs"]
    if isinstance(rows, list) and len(rows) == 0:
        return ["Broaden filters", "Try a longer date range", "Open in SQL Client"]

    # 1) Domain-specific nudges by table
    tstr = " ".join(tables).lower()
    if "consumer" in tstr:
        actions += ["Open consumer in CRM", "Create follow-up query"]
    if "message" in tstr:
        actions += ["View delivery logs", "Resend message"]
    if "reading" in tstr or "meter" in tstr:
        actions += ["Plot usage trend", "Export results as CSV"]

    # 2) Column-driven nudges
    if _has_cols(rows, "email", "phone", "mobile"):
        actions.append("Contact consumer")
    if _has_cols(rows, "amount", "total", "revenue", "cost", "price"):
        actions.append("Export results as CSV")
    if _has_cols(rows, "kwh", "reading", "value"):
        actions.append("Create time-series chart")
    if _has_cols(rows, "status", "state", "isdeleted"):
        actions.append("Filter by status")

    # 3) Query-intent nudges
    if any(w in msg for w in ["top", "latest", "recent"]):
        actions.append("See full list")

    # Deduplicate and cap
    seen = set()
    deduped = []
    for a in actions:
        if a not in seen:
            seen.add(a)
            deduped.append(a)
    return deduped[:3] or ["Export results as CSV"]

# --- Tools & prompts ---------------------------------------------------------
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "run_sql_tool",
            "description": "Executes SQL queries on the connected SQL Server and returns results.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "The SQL query to execute."}
                },
                "required": ["sql"]
            }
        }
    }
]

SYSTEM_PROMPT = """You are an SQL assistant. Use the table schema provided in ChromaDB to generate correct SQL queries.
This is a Microsoft SQL Server. Ensure T-SQL syntax. If SQL is needed, call the `run_sql_tool` tool with the SQL.
When presenting results, avoid markdown tables; prefer concise, one-line-per-row output with “ — ” separators, no headers.
"""

# --- JSON serialization ------------------------------------------------------
def json_safe(v):
    if isinstance(v, (dt.datetime, dt.date, dt.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v

def serialize_result(result):
    # If the tool returns an error dict, pass it through
    if isinstance(result, dict) and "error" in result:
        return result
    out = []
    for row in result:
        out.append({k: json_safe(v) for k, v in row.items()})
    return out

# --- routes ------------------------------------------------------------------
@app.get("/health")
def health():
    try:
        with pyodbc.connect(conn_str, autocommit=True, timeout=5) as _conn:
            with _conn.cursor() as _cur:
                _cur.execute("SELECT 1")
                _cur.fetchone()
        return {"status": "ok"}, 200
    except Exception as e:
        return {"status": "db_error", "detail": str(e)}, 500

@app.post("/chat")
def chat():
    user_msg = (request.json or {}).get("message", "").strip()
    app.logger.info(f"/chat prompt: {user_msg}")

    # 1) fetch relevant schema and build system prompt
    schema_snippet = get_relevant_schema(user_msg)
    dynamic_system_prompt = SYSTEM_PROMPT + "\n\nRelevant schema:\n" + schema_snippet

    # 2) first turn: let the model decide to call tools
    first = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": dynamic_system_prompt},
            {"role": "user", "content": user_msg},
        ],
        tools=TOOLS,
        tool_choice="auto",
        temperature=0.1,
    )
    assistant_msg = first.choices[0].message

    # 3) if no tool calls, just return the text (UI expects sql_executed as a string)
    if not assistant_msg.tool_calls:
        return jsonify({
            "answer": assistant_msg.content,
            "sql_executed": "",
            "next_actions": ["Create follow-up query"]  # safe default
        })

    # 4) Execute ALL tool calls (early-return on the first good result)
    tool_messages = []
    executed_sql: list[str] = []
    for tc in assistant_msg.tool_calls:
        try:
            args = json.loads(tc.function.arguments or "{}")
        except Exception:
            args = {}
        sql = (args.get("sql") or "").strip()
        executed_sql.append(sql)

        result = run_sql_tool(sql)
        result = serialize_result(result)

        # If tool returned rows, format them for the UI; if it returned an error dict, show the error text.
        if isinstance(result, dict) and "error" in result:
            formatted_text = f"SQL error: {result.get('error')}"
            rows_for_actions = []
        else:
            formatted_text = format_rows_generic(result, limit=5, max_cols=3)
            rows_for_actions = result if isinstance(result, list) else []

        if formatted_text:
            # Add a short preface sentence before the lines to improve readability
            n = len(rows_for_actions) if isinstance(rows_for_actions, list) else 0
            shown = min(n, 5) if n else None
            preface = (
                f"Here are the top {shown} results for your request:" if shown
                else "Here’s what I found:"
            )
            sql_str = "; ".join(s for s in executed_sql if s)

            # Dynamic Next Best Actions
            tables = detect_tables_from_sql(sql)
            next_actions = suggest_next_actions(user_msg, rows_for_actions, {tables} if isinstance(tables, str) else tables)

            return jsonify({
                "answer": f"{preface}\n{formatted_text}",
                "sql_executed": sql_str,     # STRING for the frontend
                "raw": result,               # optional
                "next_actions": next_actions # dynamic actions
            })

        # If we didn't early-return, we fall back to LLM follow-up summarization:
        tool_messages.append({
            "role": "tool",
            "tool_call_id": tc.id,
            "name": tc.function.name,        # "run_sql_tool"
            "content": json.dumps(result),   # must be a string
        })

    # 5) second turn: send original assistant tool request + ALL tool responses
    follow = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
            assistant_msg,
            *tool_messages,
        ],
        temperature=0.2,
    )

    final_text = follow.choices[0].message.content
    sql_str = "; ".join(s for s in executed_sql if s)

    # Build dynamic next actions from whatever SQL we executed and first tool payload (if any)
    tables = set()
    for s in executed_sql:
        tables |= detect_tables_from_sql(s or "")

    tool_rows = []
    for m in tool_messages:
        try:
            payload = json.loads(m["content"])
            if isinstance(payload, list):
                tool_rows = payload
                break
        except Exception:
            pass

    next_actions = suggest_next_actions(user_msg, tool_rows, tables)

    return jsonify({
        "answer": final_text,
        "sql_executed": sql_str,   # string for frontend `.matchAll`
        "sql_all": executed_sql,   # optional: keep the full list for debugging
        "next_actions": next_actions
    })


@app.post("/chatt")
def chatt():
    app.logger.info("inside chatt")
    return jsonify({"answer": "Hello, world!"})

# --- main --------------------------------------------------------------------
if __name__ == "__main__":
    load_and_ingest_schema()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5500)), debug=True)
