import sys; sys.path.insert(0,'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
for t in ['limit_up_pool','broken_board','stock_holders']:
    cols = db.conn.execute(f"DESCRIBE {t}").fetchall()
    print(f"\n{t}: {[c[0] for c in cols]}")
db.close()
