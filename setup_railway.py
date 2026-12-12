import os
import mysql.connector

conn = mysql.connector.connect(
    host=os.environ["RHOST"],
    port=int(os.environ["RPORT"]),
    user="root",
    password=os.environ["RPASS"],
    database="railway",
)
cursor = conn.cursor()

with open("railway_schema.sql", encoding="utf-8") as f:
    statements = f.read().split(";")

for statement in statements:
    if statement.strip():
        cursor.execute(statement)

conn.commit()

cursor.execute("SHOW TABLES")
print("Tables in Railway database:")
for (table,) in cursor.fetchall():
    print(" -", table)

cursor.close()
conn.close()