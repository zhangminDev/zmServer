"""
validate_oos.py — Phase 2.7: 样本外(Walk-forward)验证
用 12 月数据(未参与建模)重放 angle_combo 规律,检验胜率是否延续。

原理: pattern_stats 的 angle_combo 规律 = "关联边标签 → 目标票T+1涨停率"。
验证 = 对 12 月每个目标日,回溯3天生成关联边,拆标签,看该标签票的
     真实 T+1/T+3 表现,对比 11/30 前的样本内胜率。

产出表: oos_validation (pattern_key, in_n, in_w1, oos_n, oos_w1, decay, verdict)
用法: python scripts/validate_oos.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

# ── 与 build_pattern_stats / build_assoc_edges 对齐 ──
W_INI_FULL, W_INI_MULTI, W_INI_SINGLE = 0.90, 0.80, 0.30
W_CHAR_2, W_CHAR_1, W_AREA, W_CONCEPT = 0.80, 0.50, 0.60, 0.50
NOISE_CHARS = set('股份集团控股公司有限实业科技')
EDGE_MIN_SCORE = 0.35
GAP_MAX = 3

IS_END = '20261130'      # 样本内截止
OOS_START, OOS_END = '20261201', '20261215'
MAX_DAILY_LIMIT = 150

db = DatabaseManager()
conn = db.conn

# ── 属性库(全量最近非空) ──
attrs = {}
for code, name, ini, icore, core, area, con in conn.execute("""
    SELECT stock_code, stock_name,
           ARG_MAX(initials, trade_date), ARG_MAX(initials_core, trade_date),
           ARG_MAX(name_core, trade_date),
           ARG_MAX(NULLIF(NULLIF(area,''),'nan'), trade_date),
           ARG_MAX(NULLIF(NULLIF(concepts,''),'nan'), trade_date)
    FROM limit_up_pool GROUP BY stock_code, stock_name
""").fetchall():
    attrs[code] = {'name': name or '', 'ini_core': icore or ini or '',
                   'core': core or name or '', 'area': area or '',
                   'concepts': set(c.strip() for c in (con or '').split(',') if c.strip())}


def score_pair(a, b):
    """返回命中的单标签列表(与 assoc_edges.angles 拆分一致)"""
    labels = []
    raw = 0.0
    ai, bi = a['ini_core'], b['ini_core']
    if ai and bi:
        if ai == bi:
            raw = max(raw, W_INI_FULL); labels.append('声母全同')
        else:
            common = sum(1 for x, y in zip(ai, bi) if x == y)
            if common >= 2:
                raw = max(raw, W_INI_MULTI); labels.append(f'声母{common}同')
            elif common == 1:
                raw = max(raw, W_INI_SINGLE); labels.append('声母1同')
    ca = set(c for c in a['core'] if '\u4e00' <= c <= '\u9fff' and c not in NOISE_CHARS)
    cb = set(c for c in b['core'] if '\u4e00' <= c <= '\u9fff' and c not in NOISE_CHARS)
    sh = ca & cb
    if len(sh) >= 2:
        raw += W_CHAR_2; labels.append(f"同字{''.join(sorted(sh))}")
    elif len(sh) == 1:
        raw += W_CHAR_1; labels.append(f"同字{list(sh)[0]}")
    if a['area'] and a['area'] == b['area']:
        raw += W_AREA; labels.append(f"同地({a['area']})")
    sc = a['concepts'] & b['concepts']
    if sc:
        raw += min(W_CONCEPT, W_CONCEPT * (1 + 0.2 * (len(sc) - 1)))
        labels.append(f"同概念({list(sc)[0]}{'...' if len(sc) > 1 else ''})")
    return raw, labels


# ── 全部交易日 + 有效日(排除突发) ──
dates = [r[0] for r in conn.execute(
    "SELECT DISTINCT trade_date FROM daily_bars ORDER BY trade_date").fetchall()]
valid_days = set(r[0] for r in conn.execute("""
    SELECT trade_date FROM limit_up_pool WHERE trade_date<=?
    GROUP BY trade_date HAVING COUNT(*) <= ?
""", [OOS_END, MAX_DAILY_LIMIT]).fetchall())
date_idx = {d: i for i, d in enumerate(dates)}

# ── 票→涨停日集合(全量) ──
lu_days = {}
for code, d in conn.execute(
        "SELECT DISTINCT stock_code, trade_date FROM limit_up_pool").fetchall():
    lu_days.setdefault(code, set()).add(d)

# ── T+1/T+3 结果查询(daily_bars close) ──
close_map = {}
for ts, d, c in conn.execute(
        "SELECT ts_code, trade_date, close FROM daily_bars WHERE trade_date>=?",
        [IS_END]).fetchall():
    close_map[(ts, d)] = c


def outcome(code, d):
    """返回 (t1_lu, t3_lu, r1, r3)"""
    i = date_idx.get(d)
    if i is None:
        return None
    nxt = dates[i + 1] if i + 1 < len(dates) else None
    n3 = dates[i + 3] if i + 3 < len(dates) else None
    p0 = close_map.get((code, d))
    if p0 is None or nxt is None:
        return None
    t1_lu = 1 if (nxt in lu_days.get(code, set())) else 0
    t3_lu = 1 if (n3 and n3 in lu_days.get(code, set())) else 0
    c1 = close_map.get((code, nxt))
    c3 = close_map.get((code, n3)) if n3 else None
    r1 = (c1 / p0 - 1) if c1 else None
    r3 = (c3 / p0 - 1) if c3 else None
    return t1_lu, t3_lu, r1, r3


# ── 生成 OOS 关联边:12月目标日 × 回溯GAP_MAX ──
oos_label_stats = {}   # label -> [n, sum_t1, sum_t3, sum_r3]
targets_seen = 0
for d in dates:
    if not (OOS_START <= d <= OOS_END) or d not in valid_days:
        continue
    day_pool = [r[0] for r in conn.execute(
        "SELECT DISTINCT stock_code FROM limit_up_pool WHERE trade_date=?", [d]).fetchall()]
    for tgt in day_pool:
        if tgt not in attrs:
            continue
        oc = outcome(tgt, d)
        if oc is None:
            continue
        targets_seen += 1
        t1_lu, t3_lu, r1, r3 = oc
        ti = date_idx[d]
        for gap in range(1, GAP_MAX + 1):
            pd_ = dates[ti - gap] if ti - gap >= 0 else None
            if not pd_:
                continue
            preds = [r[0] for r in conn.execute(
                "SELECT DISTINCT stock_code FROM limit_up_pool WHERE trade_date=?",
                [pd_]).fetchall()]
            for pf in preds:
                if pf == tgt or pf not in attrs:
                    continue
                raw, labels = score_pair(attrs[pf], attrs[tgt])
                if raw < EDGE_MIN_SCORE:
                    continue
                for lb in labels:
                    s = oos_label_stats.setdefault(lb, [0, 0.0, 0.0, 0.0, 0])
                    s[0] += 1; s[1] += t1_lu; s[2] += t3_lu
                    if r3 is not None:
                        s[3] += r3; s[4] += 1

print(f"OOS 目标样本(票日): {targets_seen} | 涉及标签: {len(oos_label_stats)}")

# ── OOS 全局基准 ──
base = conn.execute(f"""
    WITH di AS (SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
                FROM (SELECT DISTINCT trade_date FROM daily_bars WHERE trade_date<='{OOS_END}'))
    SELECT AVG(t1) FROM (
      SELECT CASE WHEN l2.stock_code IS NOT NULL THEN 1.0 ELSE 0 END t1
      FROM limit_up_pool l1
      JOIN di d1 ON l1.trade_date=d1.trade_date
      JOIN (SELECT trade_date AS vd FROM limit_up_pool WHERE trade_date BETWEEN '{OOS_START}' AND '{OOS_END}'
            GROUP BY trade_date HAVING COUNT(*)<={MAX_DAILY_LIMIT}) v ON v.vd=l1.trade_date
      LEFT JOIN di d2 ON d2.di=d1.di+1
      LEFT JOIN limit_up_pool l2 ON l2.stock_code=l1.stock_code AND l2.trade_date=d2.trade_date
    )
""").fetchone()[0]
print(f"OOS 全市场基准 T+1涨停率: {base:.1%}")

# ── 对比样本内 ──
conn.execute("DROP TABLE IF EXISTS oos_validation")
conn.execute("""
CREATE TABLE oos_validation (
    pattern_key VARCHAR, in_n INTEGER, in_w1 DOUBLE, in_q DOUBLE,
    oos_n INTEGER, oos_w1 DOUBLE, oos_w3 DOUBLE, oos_r3 DOUBLE,
    decay DOUBLE, verdict VARCHAR)""")

in_rules = {r[0]: (r[1], r[2], r[3]) for r in conn.execute("""
    SELECT pattern_key, n_sample, win_rate_t1, quality_score FROM pattern_stats
    WHERE pattern_type='angle_combo'""").fetchall()}

rows = []
for lb, s in oos_label_stats.items():
    oos_n, w1, w3 = s[0], s[1] / s[0], s[2] / s[0]
    r3 = (s[3] / s[4]) if s[4] >= 3 else None
    in_n, in_w1, in_q = in_rules.get(lb, (None, None, None))
    if in_w1 is None:
        verdict = 'NEW'   # 样本内没这条(阈值/噪音差异)
        decay = None
    else:
        decay = (in_w1 or 0) - w1
        if oos_n < 8:
            verdict = 'INSUFFICIENT'
        elif w1 >= base + 0.10 and decay <= 0.15:
            verdict = 'PASS'
        elif decay > 0.20 or w1 < base:
            verdict = 'FAIL'
        else:
            verdict = 'WEAK'
    rows.append((lb, in_n, in_w1, in_q, oos_n, w1, w3, r3, decay, verdict))

conn.executemany("INSERT INTO oos_validation VALUES (?,?,?,?,?,?,?,?,?,?)", rows)

# ── 回写样本外实测到 pattern_stats (后验锤实) ──
wb = [(v, w1, n, lb)
      for lb, in_n, in_w1, in_q, n, w1, w3, r3, decay, v in rows]
conn.executemany("""
    UPDATE pattern_stats
    SET oos_verdict=?, oot_w1=?, oot_n=?
    WHERE pattern_type='angle_combo' AND pattern_key=?
""", wb)
n_upd = conn.execute(
    "SELECT COUNT(*) FROM pattern_stats WHERE oos_verdict<>'PENDING'").fetchone()[0]
print(f"\n已回写 pattern_stats 样本外标签: {n_upd} 条")

# ── 报告 ──
from collections import Counter
vc = Counter(r[9] for r in rows)
print(f"\n=== 验证结论分布 ===")
for k in ['PASS', 'WEAK', 'FAIL', 'INSUFFICIENT', 'NEW']:
    print(f"  {k:14s}: {vc.get(k,0)}")

print(f"\n=== 样本内最强规律 TOP20 → 样本外表现 ===")
best = sorted([r for r in rows if r[3] is not None], key=lambda x: -x[3])[:20]
print(f"  {'规律':30s} {'样本内':>13s} {'样本外':>16s} 判定")
for lb, in_n, in_w1, in_q, oos_n, oos_w1, oos_w3, oos_r3, decay, verdict in best:
    iss = f"n={in_n} {in_w1:.0%}"
    oos = f"n={oos_n} {oos_w1:.0%}" + (f" Δ{-decay:+.0%}" if decay is not None else "")
    print(f"  {lb[:28]:30s} {iss:>13s} {oos:>18s} {verdict}")

print(f"\n=== 样本外依然最强的规律 TOP15 (oos_n>=10 按oos_w1) ===")
for lb, in_n, in_w1, in_q, oos_n, oos_w1, oos_w3, oos_r3, decay, verdict in \
        sorted([r for r in rows if r[4] >= 10], key=lambda x: -x[5])[:15]:
    inw = f"{in_w1:.0%}" if in_w1 else "-"
    r3s = f"{oos_r3:+.1%}" if oos_r3 is not None else "-"
    print(f"  {lb[:30]:32s} OOS n={oos_n} T+1={oos_w1:.0%} r3={r3s} (样本内{inw}) {verdict}")

db.close()
