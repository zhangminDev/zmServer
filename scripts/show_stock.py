"""查看某只股票在当前数据库中的全部属性"""
import sys; sys.path.insert(0,'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
conn = db.conn

CODE = '603960.SH'
NAME = '克来机电'

print("="*70)
print(f"  {NAME} ({CODE}) 当前已采集的全部属性")
print("="*70)

# 1. stock_info 基本信息
print("\n【1】stock_info 表（静态属性）")
row = conn.execute("SELECT * FROM stock_info WHERE stock_code=?", [CODE]).df()
if not row.empty:
    for col in row.columns:
        val = row.iloc[0][col]
        print(f"  {col:20s}: {val}")
else:
    print("  (无记录)")

# 2. 上市日期
print("\n【2】stock_list_dates 表")
r2 = conn.execute("SELECT * FROM stock_list_dates WHERE stock_code=?", [CODE]).df()
print(r2.to_string(index=False) if not r2.empty else "  (无)")

# 3. 涨停历史
print("\n【3】limit_up_pool 涨停历史（最近15条）")
r3 = conn.execute("""
    SELECT trade_date, board_count, first_seal_time, open_times, seal_amount, float_mv, up_stat, reason
    FROM limit_up_pool WHERE stock_code=? ORDER BY trade_date DESC LIMIT 15
""", [CODE]).df()
print(r3.to_string(index=False) if not r3.empty else "  (无)")

# 涨停总次数 & 最高连板
r3b = conn.execute("""
    SELECT COUNT(*) as zt_times, MAX(board_count) as max_board,
           MIN(trade_date) as first_dt, MAX(trade_date) as last_dt
    FROM limit_up_pool WHERE stock_code=?
""", [CODE]).df()
print(f"\n  涨停总次数: {r3b.iloc[0]['zt_times']}, 历史最高连板: {r3b.iloc[0]['max_board']}")
print(f"  时间跨度: {r3b.iloc[0]['first_dt']} ~ {r3b.iloc[0]['last_dt']}")

# 4. 断板历史
print("\n【4】broken_board 炸板/断板记录（最近10条）")
r4 = conn.execute("SELECT * FROM broken_board WHERE stock_code=? ORDER BY trade_date DESC LIMIT 10", [CODE]).df()
print(r4.to_string(index=False) if not r4.empty else "  (无)")

# 5. 十大股东
print("\n【5】stock_holders 十大股东")
r5 = conn.execute("""
    SELECT holder_name, hold_ratio, hold_share_type, rank, end_date
    FROM stock_holders WHERE stock_code=? ORDER BY end_date DESC, rank LIMIT 15
""", [CODE]).df()
print(r5.to_string(index=False) if not r5.empty else "  (尚未采集到)")

db.close()
