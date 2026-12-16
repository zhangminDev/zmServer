import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
for t in db.conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='main' ORDER BY table_name").fetchall():
    cols = db.conn.execute(f'PRAGMA table_info("{t[0]}")').fetchall()
    print(f"{t[0]}: {', '.join(c[1] for c in cols)}")
db.close()
