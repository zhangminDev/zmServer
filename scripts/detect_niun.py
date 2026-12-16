"""
N+N 妖股结构识别 → monster_stocks 名单
逻辑:
  1. 从 limit_up_pool 重建每只股票的连板段(board_runs 式切分)
  2. 把"断板1~2个交易日"后重新起板的相邻段, 串成一个妖股波段
  3. 满足 [首段N1>=4 且 段数>=2 且 各段板数合计>8] → 妖股
只依赖 limit_up_pool(已采完), 不需要 daily_bars
"""
import sys
from datetime import datetime
sys.path.insert(0, 'D:/workspace/zmServer')
import pandas as pd
from src.data.db import DatabaseManager

# ===== 可调阈值 =====
MIN_FIRST_BOARD = 4    # 首段最少连板数
MIN_TOTAL_BOARD = 8    # N1+N2(+..) 大于此
MAX_BREAK_DAYS = 2     # 允许的最大断板间隔(交易日)
MIN_SEGMENTS = 2       # 至少两段

db = DatabaseManager()
conn = db.conn

conn.execute("""
    CREATE TABLE IF NOT EXISTS monster_stocks (
        id INTEGER PRIMARY KEY,
        stock_code VARCHAR(10), stock_name VARCHAR(50),
        structure VARCHAR(50),        -- 如 '5+4' / '6+3+4'
        total_n INTEGER,
        seg_count INTEGER,
        first_n INTEGER,
        gap_days INTEGER,             -- 首段与次段间断板天数
        wave_start VARCHAR(10), wave_end VARCHAR(10),
        seg1_end VARCHAR(10), seg2_start VARCHAR(10),
        max_board INTEGER,            -- 全程单日最高连板
        float_mv DOUBLE,              -- 首板流通市值
        concepts VARCHAR(500),
        created_at TIMESTAMP
    )
""")
conn.execute("DELETE FROM monster_stocks")

# 交易日历(用涨停池出现过的日期近似全市场交易日)
dates = [r[0] for r in conn.execute(
    "SELECT DISTINCT trade_date FROM limit_up_pool ORDER BY trade_date").fetchall()]
didx = {d: i for i, d in enumerate(dates)}

lu = conn.execute("""
    SELECT stock_code, stock_name, trade_date, board_count, float_mv, concepts
    FROM limit_up_pool ORDER BY stock_code, trade_date
""").df()


def split_runs(g):
    """按 board_count 连续+1 且交易日相邻 切段"""
    runs, cur = [], []
    for _, r in g.iterrows():
        row = dict(code=r['stock_code'], name=r['stock_name'], d=r['trade_date'],
                   b=int(r['board_count']), mv=r['float_mv'], cp=r['concepts'])
        if not cur:
            cur = [row]; continue
        prev = cur[-1]
        adj = didx.get(row['d'], -1) == didx.get(prev['d'], -2) + 1
        if row['b'] == prev['b'] + 1 and adj:
            cur.append(row)
        else:
            runs.append(cur); cur = [row]
    if cur:
        runs.append(cur)
    return runs


now = datetime.now()
mid = 1
rows = []
for code, g in lu.groupby('stock_code', sort=False):
    runs = split_runs(g)
    if len(runs) < MIN_SEGMENTS:
        continue
    # 串段: 从前往后, 只要与下一段断板<=MAX_BREAK_DAYS 就并入当前波段
    chain = [runs[0]]
    def flush(chain):
        global mid
        if len(chain) < MIN_SEGMENTS:
            return
        n_list = [r[-1]['b'] for r in chain]        # 各段最高板
        total = sum(n_list)
        first_n = chain[0][-1]['b']
        # 首段与次段断板天数
        gap = didx[chain[1][0]['d']] - didx[chain[0][-1]['d']] - 1
        if first_n >= MIN_FIRST_BOARD and total > MIN_TOTAL_BOARD and gap <= MAX_BREAK_DAYS:
            seg1_end = chain[0][-1]['d']
            seg2_start = chain[1][0]['d']
            rows.append((
                mid, code, chain[0][0]['name'],
                '+'.join(map(str, n_list)), total, len(chain), first_n,
                gap, chain[0][0]['d'], chain[-1][-1]['d'],
                seg1_end, seg2_start, max(n_list),
                chain[0][0]['mv'], chain[0][0]['cp'], now))
            mid += 1
    for r in runs[1:]:
        gap = didx[r[0]['d']] - didx[chain[-1][-1]['d']] - 1
        if 0 <= gap <= MAX_BREAK_DAYS:
            chain.append(r)
        else:
            flush(chain)
            chain = [r]
    flush(chain)

conn.executemany(
    "INSERT INTO monster_stocks (id,stock_code,stock_name,structure,total_n,seg_count,first_n,"
    "gap_days,wave_start,wave_end,seg1_end,seg2_start,max_board,float_mv,concepts,created_at) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)

print(f"识别出 N+N 妖股结构: {len(rows)} 个波段")
print("\n=== 板数最高 TOP15 ===")
top = conn.execute("""
    SELECT stock_name, structure, total_n, seg_count, gap_days, wave_start, wave_end, max_board
    FROM monster_stocks ORDER BY total_n DESC, max_board DESC LIMIT 15
""").df()
print(top.to_string(index=False))

print("\n=== 断板天数分布 ===")
for _, r in conn.execute(
    "SELECT gap_days, COUNT(*) c FROM monster_stocks GROUP BY gap_days ORDER BY gap_days"
).df().iterrows():
    print(f"  断板{r['gap_days']}天: {r['c']} 例")
db.close()
