import pyodbc

server = "nanokernel.com,61457"   # IP/domain + port
database = "eldecogenii"
username = "vinayak"
password = "drc23fjqfmedshfswz352"

# Connection string (SQL Server Authentication)
conn_str = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    f"SERVER={server};"
    f"DATABASE={database};"
    f"UID={username};"
    f"PWD={password};"
)

try:
    conn = pyodbc.connect(conn_str)
    cursor = conn.cursor()

    # Get all tables
    cursor.execute("SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE='BASE TABLE'")
    tables = cursor.fetchall()
    print("Tables in database:")
    for schema, table in tables:
        print(f"{schema}.{table}")

    # Get columns per table
    for schema, table in tables:
        print(f"\nSchema for {schema}.{table}:")
        cursor.execute(f"""
            SELECT COLUMN_NAME, DATA_TYPE, IS_NULLABLE
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = '{schema}' AND TABLE_NAME = '{table}'
        """)
        for col in cursor.fetchall():
            print(col)

    conn.close()

except Exception as e:
    print("Error:", e)