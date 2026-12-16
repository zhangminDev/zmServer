"""
重估首开股份:真实驱动 = 人形机器人(入股宇树科技)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn
today = '20261215'
code = '600376.SH'

# 1) 首开历史 concepts 里是否含"机器人/人形"
print("=== 首开股份历史概念 ===")
r = conn.execute("""
    SELECT DISTINCT concepts, trade_date FROM limit_up_pool 
    WHERE stock_code=? AND concepts<>'' ORDER BY trade_date DESC LIMIT 5
""", [code]).fetchall()
for x in r:
    print(f"  {x[1]}: {x[0]}")

# 2) 12/15 涨停池里所有"机器人"相关票
print("\n=== 12/15 涨停池 — 机器人相关票 ===")
rows = conn.execute(f"""
    SELECT stock_code, stock_name, board_count, COALESCE(reason,''), COALESCE(concepts,'')
    FROM limit_up_pool 
    WHERE trade_date='{today}' 
      AND (reason LIKE '%机器人%' OR reason LIKE '%宇树%' OR reason LIKE '%人形%'
        OR concepts LIKE '%机器人%' OR concepts LIKE '%宇树%' OR concepts LIKE '%人形%')
    ORDER BY board_count DESC
""").fetchall()
for r in rows:
    print(f"  {r[2]}板 {r[1]:12s} {r[0]} | {(r[3] or '')[:30]} | {(r[4] or '')[:60]}")

# 3) 12/15 全市场首板/高板里含"机器人"字样
print("\n=== 12/15 涨停池(全部)+ reason 含'机器人'/'宇树' ===")
rows = conn.execute(f"""
    SELECT stock_code, stock_name, board_count, COALESCE(reason,'')
    FROM limit_up_pool 
    WHERE trade_date='{today}' AND (reason LIKE '%机器人%' OR reason LIKE '%宇树%')
""").fetchall()
for r in rows: print(f"  {r[3]}板 {r[1]} {r[2]}")

# 4) 11月人形机器人板块的强势票+接力
print("\n=== 11/30 前 人形机器人 板块 DNA ===")
rows = conn.execute("""
    SELECT stock_name, trade_date, board_count, COALESCE(reason,'')
    FROM limit_up_pool 
    WHERE trade_date<='20261130' 
      AND (reason LIKE '%机器人%' OR reason LIKE '%宇树%' OR reason LIKE '%人形机器人%')
    ORDER BY board_count DESC LIMIT 20
""").fetchall()
for r in rows:
    print(f"  {r[2]:>2d}板 {r[0]:12s} {r[1]} {(r[3] or '')[:30]}")

# 5) 首开股份 声母 SK 组 在机器人相关票 里的强弱
print("\n=== SK 组 vs 机器人相关票声母组 ===")
robot_stocks = set()
for x in conn.execute("""
    SELECT DISTINCT stock_code FROM limit_up_pool 
    WHERE trade_date<='20261215' 
      AND (reason LIKE '%机器人%' OR reason LIKE '%宇树%' OR concepts LIKE '%机器人%' OR concepts LIKE '%人形%')
""").fetchall():
    robot_stocks.add(x[0])
print(f"机器人相关票总数: {len(robot_stocks)}")

# 6) 首开的历史席位接力:是否曾经跟 机器人 票同批
print("\n=== 首开股份 & 机器人票 同日出现记录 ===")
rows = conn.execute("""
    SELECT a.trade_date, a.board_count sk_bc, b.stock_name, b.board_count rb_bc, b.reason
    FROM limit_up_pool a
    JOIN limit_up_pool b 
      ON a.trade_date=b.trade_date AND a.stock_code<>b.stock_code
    WHERE a.stock_code='600376.SH' 
      AND b.stock_code IN ({})
    ORDER BY a.trade_date DESC LIMIT 15
""".format(','.join(f"'{c}'" for c in robot_stocks)) if robot_stocks else "SELECT 1 WHERE 1=0").fetchall()
for x in rows:
    print(f"  {x[0]}: 首开{x[1]}板 ↔ {x[2]}({x[3]}板) {(x[4] or '')[:30]}")

# 7) 关键: 首开最近一次涨停日 + 前 3 天的机器人票池
print("\n=== 首开启动前 3 天(12/10-12/12) 机器人票池 ===")
rows = conn.execute(f"""
    SELECT trade_date, stock_name, board_count, COALESCE(reason,'')
    FROM limit_up_pool 
    WHERE trade_date BETWEEN '20261210' AND '20261214'
      AND (reason LIKE '%机器人%' OR reason LIKE '%宇树%' 
        OR concepts LIKE '%人形机器人%' OR concepts LIKE '%机器人%')
    ORDER BY trade_date, board_count DESC
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]:12s} {r[2]}板 {(r[3] or '')[:35]}")

# 8) 从 pattern_stats 里找"机器人"角度规律
print("\n=== pattern_stats 含'机器人/宇树/人形' ===")
for pt in ['angle_combo', 'seat_relay']:
    rows = conn.execute("""
        SELECT pattern_key, description, n_sample, win_rate_t1, avg_ret_t3, quality_score
        FROM pattern_stats 
        WHERE pattern_type=? 
          AND (pattern_key LIKE '%机器人%' OR pattern_key LIKE '%宇树%' OR pattern_key LIKE '%人形%')
        ORDER BY quality_score DESC NULLS LAST LIMIT 8
    """, [pt]).fetchall()
    if rows:
        print(f"  [{pt}]")
        for k, d, n, w1, r3, q in rows:
            print(f"    {k:60s} n={n} T+1={w1:.1%} r3={r3:+.1%} q={q}")

db.close()
