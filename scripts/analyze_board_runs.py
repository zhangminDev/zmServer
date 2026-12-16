"""
连板后走势分析（三板组识别的关键下半场）
依赖: daily_bars(fetch_daily), limit_up_pool
产出:
  board_runs      每段连板序列(股票,起止,最大板数)
  board_run_post  连板结束后的走势分类
                  - std:    窗口 = ceil(X/2) 个交易日
                  - lead30: 龙头(高标 X>=LEAD_BOARD 或在 focus_stocks) 窗口=30 交易日
分类: A杀 / 震荡横盘 / 趋势向上
"""
import sys
import math
from datetime import datetime
sys.path.insert(0, 'D:/workspace/zmServer')
import pandas as pd
from loguru import logger
from src.data.db import DatabaseManager

# ===== 可调阈值 =====
LEAD_BOARD = 6          # 达此连板高度视作潜在龙头, 额外算30日窗口
A_KILL_RETRACE = 0.40   # 回撤掉本波涨幅的40% → A杀 (回撤/本波涨幅)
UP_RET = 8.0            # 板顶后续再净涨 >= +8% 且回撤小 → 趋势向上
UP_RETRACE = 0.20       # 趋势向上要求回撤 <= 本波涨幅20%
WIN_MIN = 2             # std 窗口最小天数

db = DatabaseManager()
conn = db.conn

conn.execute("""
    CREATE TABLE IF NOT EXISTS focus_stocks (
        stock_code VARCHAR(10) PRIMARY KEY,
        stock_name VARCHAR(50),
        note VARCHAR(200),
        added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
""")
conn.execute("""
    CREATE TABLE IF NOT EXISTS board_runs (
        run_id INTEGER PRIMARY KEY,
        stock_code VARCHAR(10), stock_name VARCHAR(50),
        start_date VARCHAR(10), end_date VARCHAR(10),
        max_board INTEGER, days INTEGER, end_close DOUBLE
    )
""")
conn.execute("""
    CREATE TABLE IF NOT EXISTS board_run_post (
        id INTEGER PRIMARY KEY,
        run_id INTEGER, stock_code VARCHAR(10), stock_name VARCHAR(50),
        end_date VARCHAR(10), max_board INTEGER,
        mode VARCHAR(10), window_days INTEGER,
        base_price DOUBLE, run_top DOUBLE, post_high DOUBLE, post_low DOUBLE, last_close DOUBLE,
        wave_gain_pct DOUBLE, retrace_ratio DOUBLE, drawdown_pct DOUBLE, net_ret_pct DOUBLE,
        down_days INTEGER,
        pattern VARCHAR(20),
        computed_at TIMESTAMP
    )
""")
conn.execute("DELETE FROM board_runs")
conn.execute("DELETE FROM board_run_post")

# 全局交易日序列(用于判断连板相邻 & 后续N日)
date_list = [r[0] for r in conn.execute(
    "SELECT DISTINCT trade_date FROM daily_bars ORDER BY trade_date").fetchall()]
if not date_list:
    print("daily_bars 为空，请先运行 fetch_daily.py")
    sys.exit(1)
date_idx = {d: i for i, d in enumerate(date_list)}

focus = set(r[0] for r in conn.execute("SELECT stock_code FROM focus_stocks").fetchall())
print(f"全市场交易日 {len(date_list)} 个 ({date_list[0]}~{date_list[-1]}), focus龙头 {len(focus)} 只")

# 读涨停数据构建连板序列
lu = conn.execute("""
    SELECT stock_code, stock_name, trade_date, board_count
    FROM limit_up_pool ORDER BY stock_code, trade_date
""").df()

next_id = 1
runs = []  # (run_id, code, name, start, end, max_board, days, end_close)
for code, grp in lu.groupby('stock_code', sort=False):
    cur = []
    def emit(run):
        global next_id
        if not run:
            return None
        rid = next_id; next_id += 1
        end_close = conn.execute(
            "SELECT close FROM daily_bars WHERE ts_code=? AND trade_date=?",
            [code, run[-1]['trade_date']]).fetchone()
        rec = (rid, code, run[-1]['stock_name'], run[0]['trade_date'],
               run[-1]['trade_date'], run[-1]['board_count'], len(run),
               end_close[0] if end_close else None)
        runs.append(rec)
        return rec
    for _, r in grp.iterrows():
        row = {'trade_date': r['trade_date'], 'board_count': int(r['board_count']),
               'stock_name': r['stock_name']}
        if not cur:
            cur = [row]
            continue
        prev = cur[-1]
        adjacent = (date_idx.get(row['trade_date'], -1) == date_idx.get(prev['trade_date'], -2) + 1)
        if row['board_count'] == prev['board_count'] + 1 and adjacent:
            cur.append(row)
        else:
            emit(cur)
            cur = [row]
    emit(cur)

conn.executemany(
    "INSERT INTO board_runs (run_id,stock_code,stock_name,start_date,end_date,max_board,days,end_close) VALUES (?,?,?,?,?,?,?,?)",
    runs)
print(f"连板序列: {len(runs)} 段 (含首板)")


def bars_after(code, end_date, window):
    """取连板结束后 window 个交易日的日线"""
    i = date_idx.get(end_date)
    if i is None:
        return None
    lo = i + 1
    hi = min(i + window, len(date_list) - 1)
    if lo > hi:
        return None
    ds = date_list[lo:hi + 1]
    q = ",".join(["?"] * len(ds))
    df = conn.execute(
        f"SELECT trade_date,high,low,close,pct_chg FROM daily_bars "
        f"WHERE ts_code=? AND trade_date IN ({q}) ORDER BY trade_date",
        [code] + ds).df()
    return df if not df.empty else None


def classify(base, run_top, post):
    highs = post['high'].dropna().tolist()
    lows = post['low'].dropna().tolist()
    closes = post['close'].dropna().tolist()
    if run_top is None or run_top <= 0 or not closes:
        return None
    post_high = max(highs) if highs else closes[-1]
    post_low = min(lows) if lows else closes[-1]
    last = closes[-1]
    gain = run_top - base                       # 本波涨幅(绝对价差)
    wave_gain_pct = (gain / base * 100) if base and base > 0 else None
    # 回撤占本波涨幅的比例: (板顶-窗口最低) / (板顶-起涨前)
    retrace_ratio = ((run_top - post_low) / gain) if gain and gain > 0 else 0.0
    dd = (run_top - post_low) / run_top * 100   # 相对板顶的绝对回撤
    net = (last - run_top) / run_top * 100       # 相对板顶的净涨跌
    down_days = int((post['pct_chg'] < 0).sum())
    if retrace_ratio >= A_KILL_RETRACE:
        pat = 'A杀'
    elif net >= UP_RET and retrace_ratio <= UP_RETRACE:
        pat = '趋势向上'
    else:
        pat = '震荡横盘'
    return (base, post_high, post_low, last,
            round(wave_gain_pct, 2) if wave_gain_pct is not None else None,
            round(retrace_ratio, 3), round(dd, 2), round(net, 2), down_days, pat)

now = datetime.now()
post_rows = []
pid = 1
for (rid, code, name, s0, e0, X, days, end_close) in runs:
    if X < 1:
        continue
    # 连板期最高点(优先用日线high)
    idxs = [i for i, d in enumerate(date_list) if s0 <= d <= e0]
    if not idxs:
        continue
    ds = date_list[idxs[0]:idxs[-1] + 1]
    q = ",".join(["?"] * len(ds))
    runbars = conn.execute(
        f"SELECT MAX(high) h FROM daily_bars WHERE ts_code=? AND trade_date IN ({q})",
        [code] + ds).fetchone()
    run_top = runbars[0] if runbars and runbars[0] else end_close

    # 起涨前价 = 首板当日 pre_close; 缺失则用每板+10%反推
    b = conn.execute(
        "SELECT pre_close FROM daily_bars WHERE ts_code=? AND trade_date=?",
        [code, s0]).fetchone()
    base = b[0] if (b and b[0]) else (run_top / (1.1 ** X) if run_top else None)

    modes = [('std', max(math.ceil(X / 2), WIN_MIN))]
    if X >= LEAD_BOARD or code in focus:
        modes.append(('lead30', 30))
    for mode, W in modes:
        post = bars_after(code, e0, W)
        if post is None:
            continue
        res = classify(base, run_top, post)
        if not res:
            continue
        base_v, ph, pl, lc, wgp, rr, dd, net, ddown, pat = res
        post_rows.append((pid, rid, code, name, e0, X, mode, len(post),
                          base_v, run_top, ph, pl, lc, wgp, rr, dd, net, ddown, pat, now))
        pid += 1

conn.executemany(
    "INSERT INTO board_run_post (id,run_id,stock_code,stock_name,end_date,max_board,mode,"
    "window_days,base_price,run_top,post_high,post_low,last_close,"
    "wave_gain_pct,retrace_ratio,drawdown_pct,net_ret_pct,down_days,pattern,computed_at) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", post_rows)

# 汇总
print("\n=== 连板后走势分布 (std 窗口) ===")
for _, r in conn.execute("""
    SELECT pattern, COUNT(*) c FROM board_run_post
    WHERE mode='std' AND max_board>=3 GROUP BY pattern ORDER BY c DESC
""").df().iterrows():
    print(f"  {r['pattern']}: {r['c']} 段")

print("\n=== 高标(>=6板)后30日走势 ===")
for _, r in conn.execute("""
    SELECT pattern, COUNT(*) c FROM board_run_post
    WHERE mode='lead30' GROUP BY pattern ORDER BY c DESC
""").df().iterrows():
    print(f"  {r['pattern']}: {r['c']} 段")

print(f"\nboard_runs={len(runs)}, board_run_post={len(post_rows)}")
db.close()
