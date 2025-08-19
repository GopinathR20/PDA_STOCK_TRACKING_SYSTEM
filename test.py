import psycopg2

def get_connection():
    return psycopg2.connect(
        host="localhost",
        database="postgres",
        user="postgres",
        password="123"
    )

try:
    conn = get_connection()
    print("✅ Connected successfully.")
    conn.close()
except psycopg2.OperationalError as e:
    print("❌ Connection failed:", e)
