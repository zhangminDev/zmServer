"""探测 tushare 接口字段: limit_reason? turnover_rate_f? + 炸板现有覆盖"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import tushare as ts
import pandas as pd
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

# 1. limit_list_d 真实返回列
print("=== limit_list_d (U, 20261127) 全部列 ===")
df = pro.limit_list_d(trade_date='20261127', limit_type='U')
print(f"列: {list(df.columns)}")
print(f"行数: {len(df)}")
if 'limit_reason' in df.columns:
    print("有 limit_reason!")
    print(df[['name','limit_reason']].head().to_string(index=False))
else:
    print("❌ limit_list_d 不含 limit_reason 字段")

# 2. daily_basic 是否含 turnover_rate_f, 能否按trade_date拉全市场
print("\n=== daily_basic (20261127) ===")
db1 = pro.daily_basic(trade_date='20261127', fields='ts_code,trade_date,turnover_rate,turnover_rate_f,volume_ratio,fre_share,total_share')
print(f"行数: {len(db1)}, 列: {list(db1.columns)}")
print(db1.head(3).to_string(index=False))

# 3. 现有炸板覆盖
print("\n=== 现有 broken_board 覆盖 ===")
db = DatabaseManager()
conn = db.conn
r = conn.execute("SELECT MIN(trade_date), MAX(trade_date), COUNT(DISTINCT trade_date), COUNT(*) FROM broken_board").fetchone()
print(f"炸板: {r[0]} ~ {r[1]}, {r[2]} 个交易日, 共 {r[3]} 条")
# 每月炸板记录数(看是否连续)
m = conn.execute("""
    SELECT substr(trade_date,1,6) ym, COUNT(*) c, COUNT(DISTINCT trade_date) d
    FROM broken_board GROUP BY ym ORDER BY ym LIMIT 8
""").df()
print("前几个月:")
print(m.to_string(index=False))
db.close()
