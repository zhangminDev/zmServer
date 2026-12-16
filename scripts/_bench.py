"""
基准测试: 找出 fetch_daily 慢在哪
"""
import sys, time
sys.path.insert(0, 'D:/workspace/zmServer')
import tushare as ts
import pandas as pd
import duckdb
from config import TUSHARE_TOKEN

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

# 1) tushare 网络耗时
print("== tushare pro.daily network timing ==")
for d in ['20210506', '20210507', '20210510']:
    t0 = time.time()
    df = pro.daily(trade_date=d)
    el = time.time() - t0
    print(f"{d}: {el:.2f}s, {len(df)} rows, cols={list(df.columns)[:3]}")

# 2) DuckDB 写入耗时 (临时库)
print("\n== DuckDB write timing (temp db) ==")
tc = duckdb.connect(":memory:")
tc.execute("""
CREATE TABLE bars_repl (trade_date VARCHAR, ts_code VARCHAR, open DOUBLE, high DOUBLE,
 low DOUBLE, close DOUBLE, pre_close DOUBLE, change DOUBLE, pct_chg DOUBLE,
 vol DOUBLE, amount DOUBLE, PRIMARY KEY(trade_date, ts_code))""")
tc.execute("""
CREATE TABLE bars_ins (trade_date VARCHAR, ts_code VARCHAR, open DOUBLE, high DOUBLE,
 low DOUBLE, close DOUBLE, pre_close DOUBLE, change DOUBLE, pct_chg DOUBLE,
 vol DOUBLE, amount DOUBLE, PRIMARY KEY(trade_date, ts_code))""")
tc.execute("""
CREATE TABLE bars_nopk (trade_date VARCHAR, ts_code VARCHAR, open DOUBLE, high DOUBLE,
 low DOUBLE, close DOUBLE, pre_close DOUBLE, change DOUBLE, pct_chg DOUBLE,
 vol DOUBLE, amount DOUBLE)""")

# 造 5000 行样本
def gen(day):
    return [(day, f"{i:06d}.SZ", 10.0, 11.0, 9.0, 10.5, 10.0, 0.5, 5.0, 1e6, 1e7) for i in range(5000)]

INS_REPL = "INSERT OR REPLACE INTO bars_repl VALUES (?,?,?,?,?,?,?,?,?,?,?)"
INS_PLAIN = "INSERT INTO bars_ins VALUES (?,?,?,?,?,?,?,?,?,?,?)"
INS_NOPK = "INSERT INTO bars_nopk VALUES (?,?,?,?,?,?,?,?,?,?,?)"

# 预热一轮让 PK 索引建起来
tc.executemany(INS_REPL, gen('20200101'))
tc.executemany(INS_PLAIN, gen('20200101'))
tc.executemany(INS_NOPK, gen('20200101'))

for i in range(3):
    d = f"2021060{i+1}"
    rows = gen(d)

    t0 = time.time(); tc.executemany(INS_REPL, rows); t_repl = time.time() - t0
    t0 = time.time(); tc.executemany(INS_PLAIN, rows); t_ins = time.time() - t0
    t0 = time.time(); tc.executemany(INS_NOPK, rows); t_nopk = time.time() - t0

    # register + INSERT SELECT from pandas
    df = pd.DataFrame(rows, columns=['trade_date','ts_code','open','high','low','close','pre_close','change','pct_chg','vol','amount'])
    t0 = time.time()
    tc.register('tmpdf', df)
    tc.execute("INSERT INTO bars_nopk SELECT * FROM tmpdf")
    tc.unregister('tmpdf')
    t_reg = time.time() - t0

    print(f"batch{i}: REPL={t_repl:.2f}s  INSERT={t_ins:.2f}s  NOPK={t_nopk:.2f}s  REGISTER={t_reg:.2f}s")

tc.close()

# 3) 检查现有 daily_bars 状态: 305+ 天时单日写入耗时趋势
print("\n== existing daily_bars: recent per-day write pace (from daily_done.done_at) ==")
c = duckdb.connect("D:/workspace/zmServer/data_store/limit_up.duckdb", read_only=True)
r = c.execute("""
    SELECT trade_date, rows, done_at,
           LAG(done_at) OVER (ORDER BY done_at) AS prev_at
    FROM daily_done ORDER BY done_at DESC LIMIT 12
""").fetchall()
for d, n, at, prev in r:
    if prev:
        gap = (at - prev).total_seconds()
        print(f"  {d} rows={n} gap={gap:.1f}s")
c.close()
