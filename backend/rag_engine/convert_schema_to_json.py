import json
import pyodbc

server = "nanokernel.com,61457"
database = "eldecogenii"
username = "vinayak"
password = "drc23fjqfmedshfswz352"

conn_str = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    f"SERVER={server};"
    f"DATABASE={database};"
    f"UID={username};"
    f"PWD={password};"
    "TrustServerCertificate=yes;"
)

conn = pyodbc.connect(conn_str)
cursor = conn.cursor()

schema_dict = {}
# Step 1: Get all schema/table pairs
cursor.execute("""
    SELECT TABLE_SCHEMA, TABLE_NAME
    FROM INFORMATION_SCHEMA.TABLES
    WHERE TABLE_TYPE = 'BASE TABLE'
    ORDER BY TABLE_SCHEMA, TABLE_NAME
""")
tables = cursor.fetchall()

for schema, table in tables:
    cursor.execute(f"""
        SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE, CHARACTER_MAXIMUM_LENGTH
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = '{schema}' AND TABLE_NAME = '{table}'
    """)
    cols = cursor.fetchall()
    schema_dict[f"{schema}.{table}"] = [
        {
            "column": col[0],
            "type": col[1],
            "nullable": col[2],
            "max_length": col[3]
        }
        for col in cols
    ]

with open("sql_server_schema.json", "w") as f:
    json.dump(schema_dict, f, indent=4)

print("Schema exported to sql_server_schema.json")