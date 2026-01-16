
import pyodbc

server = "nanokernel.com,61457"
database = "eldecogenii"
username = "vinayak"
password = "drc23fjqfmedshfswz352"

# Use msodbcsql18 driver
conn_str = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    f"SERVER={server};"
    f"DATABASE={database};"
    f"UID={username};"
    f"PWD={password};"
    "TrustServerCertificate=yes;"
)

try:
    conn = pyodbc.connect(conn_str)
    cursor = conn.cursor()

    cursor.execute("SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE='BASE TABLE'")
    for row in cursor.fetchall():
        print(row)

except Exception as e:
    print("Error:", e)
