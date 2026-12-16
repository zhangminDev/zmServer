import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

print("=== limit_up_pool 最近交易日 ===")
rows = conn.execute("""
    SELECT trade_date, COUNT(*) FROM limit_up_pool 
    WHERE trade_date >= '20261120' GROUP BY trade_date ORDER BY trade_date
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}只涨停")

print("\n=== dragon_tiger_inst 最近 ===")
rows = conn.execute("""
    SELECT trade_date, COUNT(*) FROM dragon_tiger_inst 
    WHERE trade_date >= '20261201' GROUP BY trade_date ORDER BY trade_date
""").fetchall()
print(f"  12月记录: {rows[:5]}...{rows[-3:] if len(rows)>5 else ''}")

print("\n=== daily_bars 最近 ===")
r = conn.execute("SELECT MAX(trade_date) FROM daily_bars").fetchone()
print(f"  max={r[0]}")

print("\n=== board_runs / board_run_post ===")
r = conn.execute("SELECT MAX(end_date) FROM board_runs").fetchone()
print(f"  board_runs max_end={r[0]}")

print("\n=== sanzu_seats 表 ===")
try:
    n = conn.execute("SELECT COUNT(*) FROM sanzu_seats").fetchone()[0]
    print(f"  三板组席位 {n} 条")
    for r in conn.execute("SELECT * FROM sanzu_seats LIMIT 5").fetchall():
        print(f"    {r}")
except Exception as e:
    print(f"  ERR: {e}")

db.close()
