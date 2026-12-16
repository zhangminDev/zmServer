import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

for t in ['assoc_stats', 'assoc_edges', 'board_runs', 'board_run_post']:
    print(f"\n=== {t} ===")
    try:
        for c in conn.execute(f"DESCRIBE {t}").fetchall():
            print(f"  {c[0]:20s} {c[1]}")
        n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  rows: {n}")
        r = conn.execute(f"SELECT * FROM {t} LIMIT 1").fetchone()
        print(f"  sample: {r}")
    except Exception as e:
        print(f"  ERR: {e}")

db.close()
