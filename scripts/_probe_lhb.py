import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

print("=== dragon_tiger_inst 表结构 ===")
cols = conn.execute("DESCRIBE dragon_tiger_inst").fetchall()
for c in cols:
    print(f"  {c[0]:20s} {c[1]}")

print("\n=== 样本(3行) ===")
rows = conn.execute("SELECT * FROM dragon_tiger_inst LIMIT 3").fetchall()
for r in rows:
    print(f"  {r}")

print("\n=== 数据规模 ===")
n = conn.execute("SELECT COUNT(*) FROM dragon_tiger_inst").fetchone()[0]
days = conn.execute("SELECT COUNT(DISTINCT trade_date) FROM dragon_tiger_inst").fetchone()[0]
seats = conn.execute("SELECT COUNT(DISTINCT exalter) FROM dragon_tiger_inst").fetchone()[0]
print(f"  总记录 {n} | 交易日 {days} | 席位 {seats}")

print("\n=== side字段分布 ===")
for r in conn.execute("SELECT side, COUNT(*) FROM dragon_tiger_inst GROUP BY side ORDER BY 2 DESC LIMIT 10").fetchall():
    print(f"  side={r[0]} : {r[1]}")

print("\n=== 三板组席位样本(核心席位) ===")
rows = conn.execute("""
    SELECT exalter, COUNT(DISTINCT trade_date), COUNT(DISTINCT ts_code)
    FROM dragon_tiger_inst 
    WHERE exalter LIKE '%开源%' OR exalter LIKE '%华鑫%' OR exalter LIKE '%桑田%'
    GROUP BY exalter ORDER BY 3 DESC LIMIT 8
""").fetchall()
for r in rows:
    print(f"  {r[0]} | 交易日={r[1]} | 票=({r[2]})")

db.close()
