"""清理 20210422 PK 脏数据, 然后精确补采该日"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
from datetime import datetime
import tushare as ts
import pandas as pd
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

db = DatabaseManager()
conn = db.conn

# 1) 检查 20210422 是否已在 daily_done
in_done = conn.execute("SELECT * FROM daily_done WHERE trade_date='20210422'").fetchall()
print(f"daily_done 20210422: {in_done}")

# 2) 清理脏数据
deleted = conn.execute("DELETE FROM daily_bars WHERE trade_date='20210422'").fetchone()
bars_before = conn.execute("SELECT COUNT(*) FROM daily_bars WHERE trade_date='20210422'").fetchone()[0]
print(f"DELETE daily_bars 20210422 done, remaining bars: {bars_before}")

# 3) 重拉该日
df = pro.daily(trade_date='20210422', fields='ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount')
print(f"fetched {len(df)} rows for 20210422")

def num(v):
    return None if pd.isna(v) else float(v)

INS = """INSERT INTO daily_bars
    (trade_date, ts_code, open, high, low, close, pre_close, change, pct_chg, vol, amount)
    VALUES (?,?,?,?,?,?,?,?,?,?,?)"""
rows = [('20210422', str(r.ts_code), num(r.open), num(r.high), num(r.low), num(r.close),
         num(r.pre_close), num(r.change), num(r.pct_chg), num(r.vol), num(r.amount))
        for r in df.itertuples()]

conn.execute("BEGIN TRANSACTION")
conn.executemany(INS, rows)
conn.execute("INSERT OR REPLACE INTO daily_done (trade_date, rows, done_at) VALUES (?, ?, ?)",
             ['20210422', len(rows), datetime.now()])
conn.execute("COMMIT")
print(f"OK: 20210422 inserted {len(rows)} rows")

# 最终核对
res = conn.execute("SELECT COUNT(DISTINCT trade_date), COUNT(*) FROM daily_bars").fetchone()
print(f"\n最终: daily_bars {res[0]} 个交易日, {res[1]} 行")
db.close()
