"""
predict_tomorrow.py — 基于 T 日数据,预判 T+1 日某票是否值得打板
输入: 股票名/代码 + 分析日(T)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
sys.path.insert(0, 'D:/workspace/zmServer/scripts')
from src.data.db import DatabaseManager
from position_model import leadership_profile, dragon_score, BOARD_PROMOTE

target = sys.argv[1] if len(sys.argv) > 1 else '首开股份'
today = sys.argv[2] if len(sys.argv) > 2 else '20261215'

db = DatabaseManager()
conn = db.conn

# 规范化属性库(最近非空,供身位分析用)
attrs = {}
for c0, ini0, icore0, core0, area0, con0 in conn.execute("""
    SELECT stock_code, ARG_MAX(initials,trade_date), ARG_MAX(initials_core,trade_date),
           ARG_MAX(name_core,trade_date),
           ARG_MAX(NULLIF(NULLIF(area,''),'nan'),trade_date),
           ARG_MAX(NULLIF(NULLIF(concepts,''),'nan'),trade_date)
    FROM limit_up_pool GROUP BY stock_code
""").fetchall():
    attrs[c0] = {'ini_core': icore0 or ini0 or '', 'core': core0 or '',
                 'area': area0 or '',
                 'concepts': set(x.strip() for x in (con0 or '').split(',') if x.strip())}

# 目标票 T日属性
row = conn.execute("""
    SELECT stock_code, stock_name, board_count, COALESCE(initials,''), 
           COALESCE(first_seal_time,''), COALESCE(last_seal_time,''), 
           COALESCE(open_times,0), COALESCE(seal_amount,0),
           COALESCE(up_stat,''), COALESCE(float_mv,0)
    FROM limit_up_pool WHERE trade_date=? AND (stock_name LIKE ? OR stock_code=?)
""", [today, f'%{target}%', target]).fetchone()
if not row:
    print(f"未找到 {target}@{today}")
    sys.exit()

code, name, bc, ini, t1, tl, ot, seal, ups, fmv = row
pfx = ini[:2]
print(f"\n{'='*72}\n【{name}({code}) {today} → 明日打板预测】")
print('='*72)
print(f"  {bc}板  声母={ini}  首封={t1} 末封={tl}  炸{ot}次  封板金{seal/1e8:.2f}亿")
print(f"  流通市值 {fmv/1e8:.1f}亿   涨停统计 {ups}")

score = 0

# 1) 封板质量
print(f"\n【1. 封板质量】")
ot_i = int(ot or 0)
tl_i = int(tl) if str(tl).isdigit() else 0
if ot_i == 0: score += 25; print(f"  ✓ 未炸板 +25")
elif ot_i <= 1: score += 10; print(f"  · 炸{ot_i}次 +10")
else: print(f"  ✗ 炸{ot_i}次 +0")

if 0 < tl_i <= 103000: score += 15; print(f"  ✓ 早盘封死({tl}) +15")
elif 103000 < tl_i <= 140000: score += 8; print(f"  · 午盘封({tl}) +8")
else: print(f"  ✗ 尾盘才封({tl}) +0")

if seal > 5e8: score += 20; print(f"  ✓ 封板金{seal/1e8:.1f}亿(充足) +20")
elif seal > 1e8: score += 10; print(f"  · 封板金{seal/1e8:.1f}亿(一般) +10")
else: print(f"  ✗ 封板金{seal/1e8:.2f}亿(单薄) +0")

if fmv < 30e8: score += 15; print(f"  ✓ 小市值{fmv/1e8:.0f}亿易拉 +15")
elif fmv < 80e8: score += 8; print(f"  · 中市值{fmv/1e8:.0f}亿 +8")
else: print(f"  · 大市值{fmv/1e8:.0f}亿 +0")

# 2) 同板块共振
print(f"\n【2. 同板块共振】")
concept_row = conn.execute("""
    SELECT concepts FROM limit_up_pool 
    WHERE stock_code=? AND concepts IS NOT NULL AND concepts<>'' 
    ORDER BY trade_date DESC LIMIT 1
""", [code]).fetchone()
if concept_row:
    concepts = [c.strip() for c in concept_row[0].split(',') if c.strip()][:5]
    for cn in concepts[:3]:
        peers = conn.execute("""
            SELECT COUNT(*) FROM limit_up_pool 
            WHERE trade_date=? AND concepts LIKE ? AND stock_code<>?
        """, [today, f'%{cn}%', code]).fetchone()[0]
        tag = "✓ 板块共振" if peers >= 2 else ("· 单点" if peers == 1 else "✗ 无跟票")
        print(f"  {tag} [{cn}] 今日同概念 {peers} 只")
        if peers >= 2: score += 10
        elif peers == 1: score += 3
else:
    print("  (无 concepts 数据)")

# 3) 历史连板延续率
print(f"\n【3. 同{bc}板→{bc+1}板 历史延续率】(≤11/30)")
r = conn.execute(f"""
    WITH di AS (SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
                FROM (SELECT DISTINCT trade_date FROM limit_up_pool))
    SELECT 
        COUNT(*) n,
        AVG(CASE WHEN lu2.stock_code IS NOT NULL THEN 1.0 ELSE 0 END) promote_rate,
        AVG(CASE WHEN lu2.board_count >= {bc+1} THEN 1.0 ELSE 0 END) reach_next
    FROM limit_up_pool l
    JOIN di d1 ON l.trade_date = d1.trade_date
    LEFT JOIN di d2 ON d2.di = d1.di + 1
    LEFT JOIN limit_up_pool lu2 
      ON lu2.stock_code=l.stock_code AND lu2.trade_date=d2.trade_date
    WHERE l.board_count = {bc} AND l.trade_date <= '20261130'
""").fetchone()
n, pr, rn = r
print(f"  {bc}板票样本 {n} 个, 次日再涨停率 {pr:.1%}, 达到{bc+1}板率 {rn:.1%}")
if pr >= 0.5: score += 20; print(f"  ✓ 延续率高 +20")
elif pr >= 0.35: score += 10; print(f"  · 延续率一般 +10")
else: print(f"  ✗ 延续率低 +0")

# 4) 声母组强弱
print(f"\n【4. 声母组 {pfx} vs 今日同梯队】")
peers = conn.execute("""
    SELECT stock_name, board_count, COALESCE(initials,'') ini
    FROM limit_up_pool WHERE trade_date=? AND board_count >= ?
      AND stock_code <> ?
    ORDER BY board_count DESC LIMIT 8
""", [today, bc, code]).fetchall()
for pn, pb, pi in peers:
    pp = pi[:2] if len(pi) >= 2 else pi
    r2 = conn.execute("""
        SELECT pattern_key, win_rate_t1, avg_ret_t1 FROM pattern_stats
        WHERE pattern_type='ini_pair' AND (pattern_key=? OR pattern_key=?)
    """, [f'{pfx}_vs_{pp}', f'{pp}_vs_{pfx}']).fetchone()
    if r2:
        k, wr, diff = r2
        is_a = k.startswith(f'{pfx}_vs_')
        if not is_a:
            wr = 1 - (wr or 0.5); diff = -(diff or 0)
        tag = "强" if wr >= 0.55 else ("弱" if wr <= 0.45 else "平")
        print(f"  {pfx}({tag}) vs {pp}[{pn}]  胜率={wr:.0%} 板差={diff:+.2f}")
    else:
        print(f"  {pfx} vs {pp}[{pn}] (无历史对样本)")

# 5) 地域强弱
print(f"\n【5. 地域强弱】")
arow = conn.execute("""
    SELECT area FROM limit_up_pool 
    WHERE stock_code=? AND area<>'' AND area IS NOT NULL AND area<>'nan'
    ORDER BY trade_date DESC LIMIT 1
""", [code]).fetchone()
if arow:
    area = arow[0]
    rivals = conn.execute("""
        SELECT DISTINCT area FROM limit_up_pool 
        WHERE trade_date=? AND board_count >= ? AND area<>'' 
          AND area<>? AND area IS NOT NULL AND area<>'nan'
    """, [today, bc, area]).fetchall()
    for (rr,) in rivals[:5]:
        pr2 = conn.execute("""
            SELECT pattern_key, win_rate_t1, avg_ret_t1 FROM pattern_stats
            WHERE pattern_type='area_pair' AND (pattern_key=? OR pattern_key=?)
        """, [f'{area}_vs_{rr}', f'{rr}_vs_{area}']).fetchone()
        if pr2:
            k, wr, diff = pr2
            is_a = k.startswith(area)
            if not is_a:
                wr = 1 - wr; diff = -diff
            tag = "强" if wr >= 0.55 else ("弱" if wr <= 0.45 else "平")
            print(f"  {area}({tag}) vs {rr}  胜率={wr:.0%} 板差={diff:+.2f}")

# 6) 席位接力
print(f"\n【6. 席位接力上游】")
relay = conn.execute("""
    SELECT pattern_key, n_sample, win_rate_t1, avg_ret_t3, quality_score
    FROM pattern_stats 
    WHERE pattern_type='seat_relay' AND pattern_key LIKE ? AND n_sample>=3
    ORDER BY quality_score DESC NULLS LAST LIMIT 5
""", [f'%>{code}@%']).fetchall()
if relay:
    for k, n, w1, r3, qq in relay:
        fn = k.split('>')[0]
        fnm = conn.execute("SELECT stock_name FROM limit_up_pool WHERE stock_code=? LIMIT 1", [fn]).fetchone()
        fnd = fnm[0] if fnm else fn
        in_pool = conn.execute("SELECT 1 FROM limit_up_pool WHERE trade_date=? AND stock_code=?",
                               [today, fn]).fetchone()
        active = "★今日已在池 +8" if in_pool else ""
        r3s = f"{r3:+.1%}" if r3 else "-"
        print(f"  {fnd} → {name} | n={n} T+1={w1:.1%} r3={r3s} q={qq:.2f} {active}")
        if in_pool and (w1 or 0) >= 0.5: score += 8
else:
    print("  (无强接力对)")

# 7) 龙虎榜席位
print(f"\n【7. 今日龙虎榜核心席位】")
lhb = conn.execute("""
    SELECT exalter, net_buy/1e8 
    FROM dragon_tiger_inst 
    WHERE trade_date=? AND stock_code=? AND side='0' AND net_buy>1e7
    ORDER BY net_buy DESC LIMIT 8
""", [today, code]).fetchall()
if lhb:
    for s, nn in lhb:
        w = conn.execute("""
            SELECT n_sample, t1_limitup_rate, t3_avg_ret 
            FROM seat_winrate WHERE seat=?
        """, [s]).fetchone()
        wtxt = f"[T+1涨停率{w[1]:.0%} r3={w[2]:+.1%}]" if w and w[1] else "[样本不足]"
        print(f"  {s[:38]:40s} 净买{nn:+.2f}亿 {wtxt}")
        if w and w[1] and w[1] >= 0.30: score += 5
else:
    print("  (今日未上龙虎榜或买入金额<1000万)")

# 8) 同梯队对比 (今日 board_count >= bc 的票)
print(f"\n【8. 当日高梯队对比】")
tops = conn.execute("""
    SELECT stock_name, board_count, COALESCE(initials,'') ini, COALESCE(reason,'')
    FROM limit_up_pool WHERE trade_date=? AND board_count >= ?
    ORDER BY board_count DESC, seal_amount DESC NULLS LAST LIMIT 10
""", [today, bc]).fetchall()
for nm, b, ii, rs in tops:
    mark = "  ← 目标" if nm == name else ""
    print(f"  {b}板 {nm:12s} {ii:6s} {(rs or '')[:20]}{mark}")

# 9) 龙头度调整 (身位+首封+热度)
print(f"\n【9. 龙头度调整】龙一 vs 跟风")
best_adj = None
for cl in ('concept', 'area'):
    pf = leadership_profile(conn, code, today, attrs, cluster=cl)
    if not pf:
        print(f"  [{cl}] (无当日板块归属)")
        continue
    mult, adj, brk = dragon_score(pf)
    print(f"  [{cl}] {pf['concept'][:14]:14s} 板块{pf['heat']}只 "
          f"组高{pf['group_max']}板 我{pf['board']}板 | {brk}")
    print(f"        基线{BOARD_PROMOTE.get(min(pf['board'],6),0.17):.0%} "
          f"→ 调整后 T+1={adj:.1%} (乘数×{mult:.2f})")
    if best_adj is None or adj > best_adj:
        best_adj = adj
# 按龙头度角色加减分
if best_adj is not None:
    if best_adj >= 0.45: score += 15; print(f"  ✓ 强龙头预期 {best_adj:.0%} +15")
    elif best_adj >= 0.35: score += 8; print(f"  · 龙头预期 {best_adj:.0%} +8")
    elif best_adj >= 0.25: score += 3; print(f"  · 中性预期 {best_adj:.0%} +3")
    else: print(f"  ✗ 弱身位/跟风预期 {best_adj:.0%} +0")

print(f"\n{'='*72}")
print(f"综合评分: {score}/100")
grade = "★ 可打" if score >= 70 else ("☆ 观望" if score >= 50 else "✗ 慎打")
print(f"建议: {grade}")

db.close()
