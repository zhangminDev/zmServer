import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
# limit_up_pool columns
cols = db.conn.execute("DESCRIBE limit_up_pool").fetchall()
print("=== limit_up_pool ===")
for c in cols:
    print(f"  {c[0]}  {c[1]}")
# stock_info columns
cols2 = db.conn.execute("DESCRIBE stock_info").fetchall()
print("\n=== stock_info ===")
for c in cols2:
    print(f"  {c[0]}  {c[1]}")
db.close()
