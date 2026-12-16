"""
每日短线情绪指标 → daily_sentiment 表 (纯本地计算, 无需网络)
指标:
  limit_up_count   涨停家数
  broken_count     炸板家数
  seal_rate        封板率 = 涨停/(涨停+炸板)
  max_board        最高连板高度(情绪空间)
  lianban_count    连板家数(board>=2, 接力意愿)
  first_board      首板家数
  promotion_rate   次日晋级率 = 昨日首板今日继续涨停的比例 (打在首板日)
依赖: limit_up_pool, broken_board 已采完
"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import pandas as pd
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

conn.execute("""
    CREATE TABLE IF NOT EXISTS daily_sentiment (
        trade_date VARCHAR(10) PRIMARY KEY,
        limit_up_count INTEGER,
        broken_count INTEGER,
        seal_rate DOUBLE,
        max_board INTEGER,
        lianban_count INTEGER,
        first_board INTEGER,
        promotion_rate DOUBLE
    )
""")

lu = conn.execute("SELECT trade_date, stock_code, board_count FROM limit_up_pool").df()
broken = conn.execute("SELECT trade_date, stock_code FROM broken_board").df()

dates = sorted(lu['trade_date'].unique().tolist())
d_idx = {d: i for i, d in enumerate(dates)}

by_date_first = {d: set(g.loc[g.board_count == 1, 'stock_code']) for d, g in lu.groupby('trade_date')}
by_date_all = {d: set(g['stock_code']) for d, g in lu.groupby('trade_date')}
by_date_lianban = {d: len(g.loc[g.board_count >= 2]) for d, g in lu.groupby('trade_date')}
by_date_max = {d: int(g.board_count.max()) for d, g in lu.groupby('trade_date')}
by_date_broken = broken.groupby('trade_date').size().to_dict()

rows = []
for i, d in enumerate(dates):
    zt = len(by_date_all.get(d, ()))
    zb = int(by_date_broken.get(d, 0))
    seal_rate = round(zt / (zt + zb) * 100, 1) if (zt + zb) > 0 else None
    max_b = by_date_max.get(d, 0)
    lian = int(by_date_lianban.get(d, 0))
    first = len(by_date_first.get(d, ()))
    # 次日晋级率: 今天首板, 明天(下一个有数据日)仍在涨停池的比例
    promo = None
    if first > 0 and i + 1 < len(dates):
        nd = dates[i + 1]
        nxt = by_date_all.get(nd, set())
        promoted = len(by_date_first[d] & nxt)
        promo = round(promoted / first * 100, 1)
    rows.append((d, zt, zb, seal_rate, max_b, lian, first, promo))

conn.executemany("INSERT OR REPLACE INTO daily_sentiment VALUES (?,?,?,?,?,?,?,?)", rows)

print(f"daily_sentiment 写入 {len(rows)} 个交易日")
sm = conn.execute("""
    SELECT MIN(limit_up_count) 最少涨停, MAX(limit_up_count) 最多涨停,
           MAX(max_board) 历史最高板, AVG(seal_rate) 平均封板率, AVG(promotion_rate) 平均晋级率
    FROM daily_sentiment
""").df()
print(sm.to_string(index=False))

print("\n=== 最近5日情绪 ===")
recent = conn.execute("""
    SELECT trade_date, limit_up_count, broken_count, seal_rate, max_board, lianban_count, promotion_rate
    FROM daily_sentiment ORDER BY trade_date DESC LIMIT 5
""").df()
print(recent.to_string(index=False))
db.close()
