import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
for c in db.conn.execute("DESCRIBE sanzu_seats").fetchall():
    print(c)
print("---")
for r in db.conn.execute("SELECT * FROM sanzu_seats LIMIT 3").fetchall():
    print(r)
db.close()
