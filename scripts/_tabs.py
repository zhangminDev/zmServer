import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
tables = db.conn.execute("SHOW TABLES").fetchall()
for t in tables:
    print(t[0])
db.close()
