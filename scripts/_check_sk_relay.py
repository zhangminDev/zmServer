import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

# 1) 顺控发展 12/14 状态
print("=== 顺控发展 ===")
rows = conn.execute("""
    SELECT trade_date, stock_code, stock_name, board_count, COALESCE(initials,''), 
           COALESCE(reason,''), COALESCE(area,'')
    FROM limit_up_pool 
    WHERE stock_name LIKE '%顺控%' AND trade_date BETWEEN '20261201' AND '20261215'
    ORDER BY trade_date DESC
""").fetchall()
for r in rows:
    print(f"  {r[0]} {r[1]} {r[2]} {r[3]}板 声母={r[4]} 地域={r[6]} | {r[5][:30]}")

# 2) 12/14 全部涨停票声母前缀SK的
print("\n=== 12/14 SK 前缀 ===")
r14 = conn.execute("""
    SELECT stock_code, stock_name, board_count, COALESCE(initials,'') ini, COALESCE(reason,'')
    FROM limit_up_pool WHERE trade_date='20261214' AND SUBSTR(initials,1,2)='SK'
""").fetchall()
for x in r14:
    print(f"  {x[0]} {x[1]} {x[2]}板 {x[3]} | {x[4][:30]}")

# 3) 首开启动前 3 日 SK 组票池
print("\n=== 12/11-12/14 SK 组所有票 ===")
rows = conn.execute("""
    SELECT trade_date, stock_code, stock_name, board_count, COALESCE(reason,'')
    FROM limit_up_pool 
    WHERE trade_date BETWEEN '20261211' AND '20261214' AND SUBSTR(initials,1,2)='SK'
    ORDER BY trade_date, board_count DESC
""").fetchall()
for r in rows:
    print(f"  {r[0]} {r[2]:12s} {r[3]}板 {(r[4] or '')[:35]}")

# 4) 关键: SK→SK 接力(同2字前缀接力)的历史规律
print("\n=== pattern_stats: SK→SK 关联 ===")
rows = conn.execute("""
    SELECT pattern_key, description, n_sample, win_rate_t1, avg_ret_t1, quality_score
    FROM pattern_stats
    WHERE pattern_type='ini_pair' AND pattern_key LIKE '%SK%'
    ORDER BY n_sample DESC LIMIT 10
""").fetchall()
for r in rows:
    print(f"  {r[0]:20s} n={r[2]:4d} win_A={r[3]:.0%} diff={r[4] or 0:+.2f} q={r[5]:.2f}")

# 5) angle_combo 里 SK 相关
print("\n=== angle_combo 声母 SK 相关 ===")
rows = conn.execute("""
    SELECT pattern_key, n_sample, win_rate_t1, avg_ret_t3, quality_score
    FROM pattern_stats
    WHERE pattern_type='angle_combo' 
      AND (pattern_key LIKE '%声母全同%SK%' OR pattern_key LIKE '%SKGF%' OR pattern_key LIKE '%SKFZ%')
      AND n_sample >= 10
    ORDER BY quality_score DESC NULLS LAST LIMIT 10
""").fetchall()
for k, n, w1, r3, q in rows:
    r3s = f"{r3:+.1%}" if r3 else "-"
    print(f"  {k[:60]:60s} n={n} T+1={w1:.1%} r3={r3s} q={q}")

# 6) 顺控发展的席位接力
print("\n=== 顺控发展→首开 席位接力 (assoc_edges) ===")
rows = conn.execute("""
    SELECT e.date_from, e.date_to, e.gap_days, e.angles, e.score,
           a.stock_name, b.stock_name
    FROM assoc_edges e
    JOIN limit_up_pool a ON a.stock_code=e.code_from AND a.trade_date=e.date_from
    JOIN limit_up_pool b ON b.stock_code=e.code_to AND b.trade_date=e.date_to
    WHERE e.code_to='600376.SH' 
      AND e.date_to BETWEEN '20261214' AND '20261215'
      AND e.date_from BETWEEN '20261210' AND '20261215'
    ORDER BY e.score DESC LIMIT 15
""").fetchall()
if rows:
    for x in rows:
        print(f"  {x[5]:12s}({x[0]}) → {x[6]}({x[1]}) gap={x[2]} score={x[4]:.2f} | {x[3][:50]}")
else:
    print("  (12月未参与建模,无边)")

# 7) 手工查 assoc_index 里 顺控发展 的 SKFZ 与首开 SKGF 关联
print("\n=== 手工匹配 ===")
print("  顺控发展 声母: SKFZ (S-K-F-Z)")
print("  首开股份 声母: SKGF (S-K-G-F)")
print("  前 2 字: 相同 (SK)")
print("  → 属于'声母2同'关联")

# 8) 顺控发展 & 首开股份 同日/邻近日历史共同涨停
print("\n=== 顺控发展 & 首开股份 历史共现 ===")
rows = conn.execute("""
    SELECT a.trade_date, a.board_count sk_bc, b.board_count sk_bc2
    FROM limit_up_pool a
    JOIN limit_up_pool b ON a.trade_date=b.trade_date
    WHERE a.stock_name LIKE '%顺控%' AND b.stock_name LIKE '%首开%'
""").fetchall()
print(f"  同日共现: {len(rows)}次")

# 9) SK 组 12/14-12/15 完整梳理
print("\n=== SK 家族时间线 ===")
rows = conn.execute("""
    SELECT trade_date, stock_name, board_count, COALESCE(initials,'') ini, COALESCE(reason,'')
    FROM limit_up_pool 
    WHERE trade_date BETWEEN '20261201' AND '20261215' 
      AND SUBSTR(initials,1,2)='SK'
    ORDER BY trade_date, board_count DESC
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]:12s} {r[2]}板 {r[3]} | {(r[4] or '')[:30]}")

db.close()
