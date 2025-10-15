# backend/rag_engine/sql_schema_rag.py
"""
Minimal schema loader for the RAG pipeline.

It tries to find a schema.sql (either backend/schema.sql or ./schema.sql)
and parses CREATE TABLE statements into a simple structure:
{
  "tables": [
      {"name": "schema.Table", "columns": [{"name": "Col1", "type": "int"}, ...]},
      ...
  ]
}
"""

from __future__ import annotations
import os
import re
from typing import Dict, List

CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:\[?(\w+)\]?\.)?\[?(\w+)\]?\s*\((.*?)\);",
    re.IGNORECASE | re.DOTALL,
)

COLUMN_RE = re.compile(
    r"^\s*\[?(\w+)\]?\s+([A-Za-z0-9\(\)]+)",
    re.IGNORECASE,
)

def _find_schema_sql(explicit: str | None = None) -> str | None:
    candidates = [explicit, "backend/schema.sql", "schema.sql"]
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return None

def _parse_schema(sql_text: str) -> Dict[str, List[Dict[str, str]]]:
    tables = []
    for m in CREATE_TABLE_RE.finditer(sql_text):
        schema, table, cols_block = m.groups()
        fq_name = f"{schema}.{table}" if schema else table

        cols = []
        for raw in cols_block.splitlines():
            line = raw.strip().rstrip(",")
            if not line:
                continue
            # skip constraints & closing line
            if line.upper().startswith(("CONSTRAINT", "PRIMARY KEY", "FOREIGN KEY", "UNIQUE", "CHECK")):
                continue
            colm = COLUMN_RE.match(line)
            if colm:
                col_name, col_type = colm.groups()
                cols.append({"name": col_name, "type": col_type})

        tables.append({"name": fq_name, "columns": cols})
    return {"tables": tables}

def schema_collection(schema_path: str | None = None) -> Dict[str, List[Dict[str, str]]]:
    """
    Return {"tables": [...]} describing tables & columns.

    If no schema.sql is found, returns {"tables": []} so the app can still run.
    """
    path = _find_schema_sql(schema_path)
    if not path:
        return {"tables": []}

    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    return _parse_schema(text)
