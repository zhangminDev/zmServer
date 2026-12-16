"""精确验证: 克来机电DNA在关键日期的匹配详情"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

# 查克来机电本轮何时启动
print("=== 克来机电 2026年11-12月涨停记录 ===")
rows = conn.execute("""
    SELECT trade_date, board_count, stock_name, initials_core
    FROM limit_up_pool 
    WHERE stock_name = '克来机电' AND trade_date >= '20261101'
    ORDER BY trade_date
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}板 (ic={r[3]})")

# 真视通 高标日
print("\n=== 真视通 vs 中京电子 同日高标(>=3板) ===")
rows = conn.execute("""
    SELECT a.trade_date, a.board_count AS zs_bc, b.board_count AS zj_bc
    FROM limit_up_pool a
    JOIN limit_up_pool b ON a.trade_date = b.trade_date
    WHERE a.stock_name = '真视通' AND b.stock_name = '中京电子'
      AND a.board_count >= 3 AND b.board_count >= 3
      AND a.trade_date >= '20261101'
""").fetchall()
for d, zs, zj in rows:
    print(f"  {d}: 真视通{zs}板 + 中京电子{zj}板")

# 卡莱特
print("\n=== 卡莱特涨停 ===")
rows = conn.execute("""
    SELECT trade_date, board_count FROM limit_up_pool 
    WHERE stock_name = '卡莱特' AND trade_date >= '20261101'
""").fetchall()
print(f"  {rows}")

# 关键问题: 在克来机电启动前(11/17之前), ZJ+ZS高标已经出现的日子
# 查11/14-16
print("\n=== 11/17前3天高标(≥3板)的声母 ===")
for d in ['20261113', '20261114', '20261117']:
    rows = conn.execute("""
        SELECT stock_name, initials_core, board_count
        FROM limit_up_pool 
        WHERE trade_date = ? AND board_count >= 3
        ORDER BY board_count DESC LIMIT 10
    """, [d]).fetchall()
    print(f"\n  {d} TOP高标:")
    for nm, ic, bc in rows:
        print(f"    {nm}({ic}) {bc}板")

db.close()
