"""检查数据采集状态"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from src.data.db import DatabaseManager

db = DatabaseManager()
stats = db.get_stats()
print("=== 数据库统计 ===")
for k, v in stats.items():
    print(f"  {k}: {v}")

# 日期范围
import duckdb
conn = db.conn
r = conn.execute("SELECT MIN(trade_date), MAX(trade_date), COUNT(DISTINCT trade_date) FROM limit_up_pool").fetchone()
print(f"\n涨停池日期范围: {r[0]} ~ {r[1]}, 共 {r[2]} 个交易日")

r2 = conn.execute("SELECT COUNT(*) FROM broken_board").fetchone()
print(f"断板记录总数: {r2[0]}")

# 最近5天数据量
print("\n最近5个交易日的涨停数:")
recent = conn.execute("""
    SELECT trade_date, COUNT(*) as cnt, MAX(board_count) as max_board
    FROM limit_up_pool 
    GROUP BY trade_date 
    ORDER BY trade_date DESC 
    LIMIT 5
""").df()
print(recent.to_string(index=False))

# 高位连板统计
print("\n8连板以上案例:")
high = conn.execute("""
    SELECT trade_date, stock_name, board_count, initials
    FROM limit_up_pool 
    WHERE board_count >= 8 
    ORDER BY board_count DESC, trade_date DESC
    LIMIT 15
""").df()
print(high.to_string(index=False))

db.close()
