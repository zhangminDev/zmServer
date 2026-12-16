"""测试 tushare 龙虎榜接口 + 抽查克来机电换手率"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import tushare as ts
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

# 1. 龙虎榜 top_list
print("=== top_list (龙虎榜, 20261127) ===")
try:
    df = pro.top_list(trade_date='20261127')
    print(f"行数: {len(df)}, 列: {list(df.columns)}")
    if not df.empty:
        print(df[['ts_code','name','close_pct','turnover_rate','l_amount','net_amount','reason']].head(5).to_string(index=False))
except Exception as e:
    print(f"top_list 失败: {type(e).__name__}: {e}")

# 2. 龙虎榜机构/营业部明细 top_inst
print("\n=== top_inst (席位明细, 20261127) ===")
try:
    di = pro.top_inst(trade_date='20261127')
    print(f"行数: {len(di)}, 列: {list(di.columns)}")
    if not di.empty:
        print(di.head(5).to_string(index=False))
except Exception as e:
    print(f"top_inst 失败: {type(e).__name__}: {e}")

# 3. 抽查克来机电换手率
print("\n=== 克来机电 换手率抽查 ===")
db = DatabaseManager()
r = db.conn.execute("""
    SELECT trade_date, board_count, turnover_rate, turnover_rate_f, volume_ratio, float_mv
    FROM limit_up_pool WHERE stock_code='603960.SH' ORDER BY trade_date DESC LIMIT 8
""").df()
print(r.to_string(index=False))
db.close()
