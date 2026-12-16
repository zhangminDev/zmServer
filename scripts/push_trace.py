"""
push_trace.py — Phase 2.6: 五推逆向扫描器
对目标票 X @ T日,回溯 T-5~T-1 涨停池,实时计算"谁在推我":
  [首字母推] 声母全同/N同     [关键字推] 名同字
  [地域推]   同省             [概念推]   同概念
  [关联模型推] assoc_edges 历史边(若已建模)

不依赖 12 月 assoc_edges(验证集未入模),直接用 limit_up_pool 现算。
用法: python scripts/push_trace.py 首开股份 20261215 [回溯天数=5]
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
sys.path.insert(0, 'D:/workspace/zmServer/scripts')
from collections import defaultdict
from src.data.db import DatabaseManager
from position_model import leadership_profile, dragon_score, BOARD_PROMOTE

# ─── 与 build_assoc_edges 一致的角度权重 ──────────────────────────
W_INI_FULL = 0.90       # 声母全同
W_INI_MULTI = 0.80      # 声母>=2同
W_INI_SINGLE = 0.30     # 声母1同
W_CHAR_2 = 0.80
W_CHAR_1 = 0.50
W_AREA = 0.60
W_CONCEPT = 0.50
DECAY = {0: 1.0, 1: 0.6, 2: 0.45, 3: 0.30, 4: 0.22, 5: 0.18}
NOISE_CHARS = set('股份集团控股公司有限实业科技')

target_arg = sys.argv[1] if len(sys.argv) > 1 else '首开股份'
tdate = sys.argv[2] if len(sys.argv) > 2 else '20261215'
LOOKBACK = int(sys.argv[3]) if len(sys.argv) > 3 else 5

db = DatabaseManager()
conn = db.conn

# ── 属性库:每票取最近非空 attributes ──
attrs = {}
for code, name, ini, icore, core, area, con, ind in conn.execute("""
    SELECT stock_code, stock_name,
           ARG_MAX(initials, trade_date), ARG_MAX(initials_core, trade_date),
           ARG_MAX(name_core, trade_date),
           ARG_MAX(NULLIF(NULLIF(area,''),'nan'), trade_date),
           ARG_MAX(NULLIF(NULLIF(concepts,''),'nan'), trade_date),
           ARG_MAX(NULLIF(NULLIF(industry,''),'nan'), trade_date)
    FROM limit_up_pool GROUP BY stock_code, stock_name
""").fetchall():
    attrs[code] = {
        'name': name or '', 'ini': ini or '', 'ini_core': icore or ini or '',
        'core': core or name or '', 'area': area or '',
        'concepts': set(c.strip() for c in (con or '').split(',') if c.strip()),
        'industry': ind or '',
    }

# ── 交易日序列 ──
dates = [r[0] for r in conn.execute(
    "SELECT DISTINCT trade_date FROM limit_up_pool ORDER BY trade_date").fetchall()]
if tdate not in dates:
    print(f"{tdate} 非交易日"); sys.exit()
di = dates.index(tdate)
prev_dates = dates[max(0, di - LOOKBACK):di]

# 每日涨停池(含 board_count)
pools = {}
for d in prev_dates + [tdate]:
    pools[d] = conn.execute("""
        SELECT stock_code, board_count FROM limit_up_pool WHERE trade_date=?
    """, [d]).fetchall()
pool_codes = {d: set(c for c, _ in v) for d, v in pools.items()}

# ── 目标票 ──
trow = conn.execute("""
    SELECT stock_code, board_count FROM limit_up_pool
    WHERE trade_date=? AND (stock_name LIKE ? OR stock_code=?)
""", [tdate, f'%{target_arg}%', target_arg]).fetchone()
if not trow:
    print(f"未找到 {target_arg}@{tdate} (今日未涨停或名称有误)"); sys.exit()
tcode, tbc = trow
T = attrs[tcode]
pfx2 = T['ini_core'][:2]
print(f"\n{'='*74}\n【五推逆向扫描】{T['name']}({tcode}) {tdate}  {tbc}板  声母={T['ini_core']}")
print(f"  地域={T['area'] or '?'}  行业={T['industry'] or '?'}")
print(f"  概念={', '.join(list(T['concepts'])[:8]) or '(库中无,需外部知识)'}")
print('='*74)

# ── 角度打分 ──
def angle_hits(P):
    hits = {}
    a, b = P['ini_core'], T['ini_core']
    if a and b:
        if a == b:
            hits['ini'] = ('声母全同', W_INI_FULL)
        else:
            common = sum(1 for x, y in zip(a, b) if x == y)
            if common >= 2:
                hits['ini'] = (f'声母{common}同', W_INI_MULTI)
            elif common == 1:
                hits['ini'] = ('声母1同', W_INI_SINGLE)
    ca = set(ch for ch in P['core'] if '\u4e00' <= ch <= '\u9fff' and ch not in NOISE_CHARS)
    cb = set(ch for ch in T['core'] if '\u4e00' <= ch <= '\u9fff' and ch not in NOISE_CHARS)
    sh = ca & cb
    if len(sh) >= 2:
        hits['char'] = (f"同字{''.join(sorted(sh))}", W_CHAR_2)
    elif len(sh) == 1:
        hits['char'] = (f"同字{list(sh)[0]}", W_CHAR_1)
    if P['area'] and P['area'] == T['area']:
        hits['area'] = (f"同地({P['area']})", W_AREA)
    sc = P['concepts'] & T['concepts']
    if sc:
        hits['concept'] = (f"同概念({list(sc)[0]}{'..' if len(sc)>1 else ''})",
                           min(W_CONCEPT, W_CONCEPT * (1 + 0.2 * (len(sc) - 1))))
    if P['industry'] and P['industry'] == T['industry']:
        hits['industry'] = (f"同行业({P['industry']})", 0.35)
    return hits

# ── 回溯扫描 ──
pushers = []   # (code, date, gap, decayed_score, hits)
for d in prev_dates:
    gap = di - dates.index(d)
    for code, bc in pools[d]:
        if code == tcode or code not in attrs:
            continue
        hits = angle_hits(attrs[code])
        if not hits:
            continue
        raw = max([v[1] for k, v in hits.items() if k == 'ini'] or [0])
        raw += sum(v[1] for k, v in hits.items() if k != 'ini')
        final = min(raw, 1.2) * DECAY.get(gap, 0.15)
        if final >= 0.30:
            pushers.append((code, d, gap, round(final, 3), hits, bc))

pushers.sort(key=lambda x: -x[3])

# ── 分类别最强推送 ──
def best(cat):
    cands = [p for p in pushers if cat in p[4]]
    return cands[0] if cands else None

CATS = [('ini', '首字母推'), ('char', '关键字推'), ('area', '地域推'),
        ('concept', '概念推'), ('industry', '行业推')]

for cat, label in CATS:
    top = best(cat)
    print(f"\n【{label}】")
    if not top:
        print("  (回溯窗口内无匹配)")
        continue
    shown = [p for p in pushers if cat in p[4]][:4]
    for code, d, gap, sc, hits, bc in shown:
        desc, w = hits[cat]
        print(f"  {attrs[code]['name']:10s} {d}({gap}日前) {bc}板 | {desc} 分={sc:.2f}")

# ── 关联模型推:命中 angle_combo 规律(按目标票真实属性匹配) ──
print(f"\n【关联模型推】命中 pattern_stats 规律")
matched = []
# 逐个目标属性去 pattern_stats 找含该角度的高分规律
keys = []
if T['area']:
    keys.append(T['area'])
keys += list(T['concepts'])[:6]
if T['industry'] and T['industry'] != 'nan':
    keys.append(T['industry'])
for kw in keys:
    rows = conn.execute("""
        SELECT pattern_key, n_sample, win_rate_t1, avg_ret_t3, quality_score
        FROM pattern_stats WHERE pattern_type='angle_combo'
          AND (description LIKE '%'||?||'%' OR pattern_key LIKE '%'||?||'%')
          AND n_sample>=15
        ORDER BY quality_score DESC NULLS LAST LIMIT 3
    """, [kw, kw]).fetchall()
    for r in rows:
        matched.append((kw,) + r)
seen = set()
for kw, k, n, w1, r3, q in sorted(matched, key=lambda x: -(x[5] or 0)):
    if k in seen:
        continue
    seen.add(k)
    r3s = f"{r3:+.1%}" if r3 else "-"
    print(f"  [{kw}] {k[:50]:50s} n={n} T+1={w1:.1%} r3={r3s} q={q:.2f}")
    if len(seen) >= 6:
        break
if not seen:
    print("  (目标属性未命中高分规律)")

# ── 板块身位/龙头度分析 (Phase 2.8) ──
print(f"\n【板块身位分析】龙一 vs 跟风 (同概念/同地看板高+首封)")
best_dragon = None
for cl in ('concept', 'area'):
    pf = leadership_profile(conn, tcode, tdate, attrs, cluster=cl)
    if not pf:
        print(f"  [{cl}] (无当日板块归属)")
        continue
    mult, adj, brk = dragon_score(pf)
    tag = 'concept' if cl == 'concept' else 'area'
    print(f"  [{tag}] {pf['concept'][:16]:16s} 板块{pf['heat']:2d}只 "
          f"组内最高{pf['group_max']}板 我{pf['board']}板 | {brk}")
    print(f"        基线{BOARD_PROMOTE.get(min(pf['board'],6),0.17):.0%} "
          f"→ 龙头度调整后预期 T+1={adj:.1%} (乘数×{mult:.2f})")
    if best_dragon is None or adj > best_dragon[1]:
        best_dragon = (brk, adj, mult)

# ── SK家族时间线 ──
print(f"\n【声母家族 {pfx2} 时间线】(近{LOOKBACK+5}日)")
fam_dates = dates[max(0, di - LOOKBACK - 5):di + 1]
for d in fam_dates:
    members = conn.execute("""
        SELECT stock_name, board_count, COALESCE(initials_core,initials,'') 
        FROM limit_up_pool WHERE trade_date=? AND SUBSTR(COALESCE(initials_core,initials,''),1,2)=?
        ORDER BY board_count DESC
    """, [d, pfx2]).fetchall()
    if members:
        tag = ' ← 今日' if d == tdate else ''
        ms = ', '.join(f"{m[0]}({m[1]}板)" for m in members)
        print(f"  {d}{tag}: {ms}")

# ── 家族换棒历史基准率 ──
print(f"\n【家族接力历史基准率】")
r = conn.execute("""
    WITH di AS (SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
                FROM (SELECT DISTINCT trade_date FROM limit_up_pool)),
    lu AS (
        SELECT l.stock_code, l.trade_date, l.board_count,
               SUBSTR(COALESCE(l.initials_core,l.initials,''),1,2) pfx, d.di
        FROM limit_up_pool l JOIN di d ON l.trade_date=d.trade_date
        WHERE COALESCE(l.initials_core,l.initials,'')<>'' AND l.trade_date<='20261130'),
    cases AS (
        SELECT DISTINCT b.stock_code, b.di FROM lu a JOIN lu b
        ON a.pfx=b.pfx AND a.di=b.di
        WHERE a.board_count>=2 AND b.board_count=1 AND a.stock_code<>b.stock_code)
    SELECT COUNT(*) n,
      SUM(CASE WHEN c.board_count>=2 THEN 1 ELSE 0 END)*1.0/COUNT(*) rate
    FROM cases cs LEFT JOIN lu c ON c.stock_code=cs.stock_code AND c.di=cs.di+1
""").fetchone()
print(f"  家族内首板(有>=2板同门在前)次日晋级2板率: n={r[0]} {r[1]:.1%}")
r2 = conn.execute("""
    SELECT COUNT(*) n, AVG(CASE WHEN board_count>=? THEN 1.0 ELSE 0 END) rate
    FROM limit_up_pool WHERE trade_date<='20261130'
""", [tbc + 1]).fetchone()
print(f"  (对照)全市场任意票次日维持>={tbc+1}板率: {r2[1]:.1%}")

# ── 综合结论 ──
print(f"\n{'='*74}")
strong = [p for p in pushers if p[3] >= 0.4]
print(f"有效推送源: {len(pushers)} 只 | 强推送(分>=0.4): {len(strong)} 只")
if strong:
    print(f"最强推送: {attrs[strong[0][0]]['name']} via " +
          '+'.join(strong[0][4][k][0] for k in strong[0][4]))
db.close()
