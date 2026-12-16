import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

# side 0/1 含义验证: 看具体记录里 buy_net 是否>0
print("=== side 与 net_buy 关系 ===")
for r in conn.execute("""
    SELECT side, 
           AVG(net_buy) avg_net, 
           SUM(CASE WHEN net_buy>0 THEN 1 ELSE 0 END) pos_cnt,
           SUM(CASE WHEN net_buy<0 THEN 1 ELSE 0 END) neg_cnt,
           AVG(buy) avg_buy, AVG(sell) avg_sell
    FROM dragon_tiger_inst GROUP BY side
""").fetchall():
    print(f"  side={r[0]}: 净买均={r[1]:.0f} 正={r[2]} 负={r[3]} 买均={r[4]:.0f} 卖均={r[5]:.0f}")

# 结论: side=1 应该是"买入榜"(buy_rate>0), side=0 应该是"卖出榜"

print("\n=== 核心席位活跃度 ===")
rows = conn.execute("""
    SELECT exalter, COUNT(DISTINCT trade_date) d, COUNT(DISTINCT stock_code) s, SUM(net_buy)/1e8 净买_亿
    FROM dragon_tiger_inst 
    WHERE exalter LIKE '%开源证券%西安%' OR exalter LIKE '%华鑫证券%上海%' 
       OR exalter LIKE '%国盛%桑田路%' OR exalter LIKE '%华鑫%益田路%'
    GROUP BY exalter ORDER BY s DESC LIMIT 10
""").fetchall()
for r in rows:
    print(f"  {r[0]:50s} 交易{r[1]}日 票{r[2]}只 净买{r[3]:.1f}亿")

print("\n=== reason 字段样本 ===")
rows = conn.execute("""
    SELECT reason, COUNT(*) FROM dragon_tiger_inst 
    WHERE reason IS NOT NULL GROUP BY reason ORDER BY 2 DESC LIMIT 8
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]}")

print("\n=== 一个具体接力场景: 华鑫上海 2026年最近一次连买2日 ===")
rows = conn.execute("""
    SELECT a.trade_date d1, a.stock_code c1, b.trade_date d2, b.stock_code c2
    FROM dragon_tiger_inst a
    JOIN dragon_tiger_inst b 
      ON a.exalter=b.exalter AND b.trade_date > a.trade_date
    WHERE a.exalter LIKE '%华鑫证券有限责任公司上海%'
      AND a.net_buy>0 AND b.net_buy>0
      AND a.trade_date >= '20261101'
      AND TRY_CAST(b.trade_date AS INT) - TRY_CAST(a.trade_date AS INT) BETWEEN 1 AND 3
    ORDER BY a.trade_date DESC LIMIT 15
""").fetchall()
for r in rows:
    print(f"  {r}")

db.close()
