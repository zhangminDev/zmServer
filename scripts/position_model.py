"""
position_model.py — 身位/首封时间 龙头度因子库 (Phase 2.8)
基于 _verify_position.py 样本内实测(≤11/30,排除突发日)固化的系数。
供 push_trace.py / predict_tomorrow.py 复用。

核心原理(用户洞察 + 数据验证):
  同概念/同地不能一视同仁,要分龙一 vs 跟风:
    · 同身位先封更强    龙一25% vs 第2封18%  ← 首要因子
    · 身位越高越强      1板17% → 3板46% → 6板53%  ← 次要因子
    · 跟风越多龙头越强  独苗21% vs 5+跟风40%(反推效应)
    · 梯队越陡龙头越稳  差≥3板50% vs 差1板34%

因子优先级(用户判定 Phase 2.8 修订): 首封 > 身位。
  用 PRIORITY 指数调节相对影响力: 首封幂>1放大, 身位幂<1压低,
  原始因子值仍来自样本内实测, 不篡改数据。
"""

# ── 板高 → 次日晋级率(基准锚点) ──
BOARD_PROMOTE = {1: 0.172, 2: 0.330, 3: 0.465, 4: 0.476, 5: 0.498, 6: 0.526}

# ── 因子优先级指数 (首封主导, 身位次要) ──
PRIORITY_SEAL = 1.5   # 首封时间: 主因子, 放大影响力
PRIORITY_GAP  = 0.6   # 身位差:   次因子, 压低影响力

# ── 身位差(板块内龙一领先跟风板数) → 乘数(相对板高基线) ──
def gap_factor(leader_gap):
    if leader_gap >= 3: return 1.19   # 49.8%/基线
    if leader_gap == 2: return 1.12   # 47.2%
    if leader_gap == 0: return 0.90   # 全平 37.8%
    return 0.82                        # 差1板 34.5%(最危险,位置没拉开)

# ── 同身位首封排名 → 乘数 ──
def seal_rank_factor(rank):
    base = {1: 1.28, 2: 0.95, 3: 0.81, 4: 0.77, 5: 0.70}
    return base.get(rank, 0.68)        # 第6+ 13.3%

# ── 板块跟风热度(同概念当日涨停家数) → 乘数 ──
def heat_factor(heat):
    if heat >= 5: return 1.45          # 40.5%
    if heat >= 3: return 1.14          # 31.8%
    if heat == 2: return 0.95          # 26.5%
    return 0.75                        # 独苗 21.1%


def leadership_profile(conn, code, trade_date, attrs, cluster='concept'):
    """
    计算目标票在 T 日某板块簇内的龙头度。
    板块成员归属用各票的规范化属性 attrs(最近非空),不依赖当日空字段。
    cluster='concept' 按同概念分组;'area' 按同地域分组。
    """
    day = conn.execute("""
        SELECT stock_code, board_count,
               COALESCE(CAST(NULLIF(NULLIF(first_seal_time,''),'nan') AS INTEGER),999999)
        FROM limit_up_pool WHERE trade_date=?
    """, [trade_date]).fetchall()
    if not day:
        return None

    def build(cn_label, members):
        codes = [m[0] for m in members]
        if code not in codes:
            return None
        idx = codes.index(code)
        my_bc = members[idx][1]
        mx = max(m[1] for m in members)
        same_bc = [m for m in members if m[1] == my_bc]
        seal_rank = [m[0] for m in same_bc].index(code) + 1
        lower = [m[1] for m in members if m[1] < my_bc]
        leader_gap = (my_bc - max(lower)) if lower else (my_bc if my_bc > 1 else 0)
        return dict(concept=cn_label, heat=len(members), board=my_bc, group_max=mx,
                    seal_rank=seal_rank, leader_gap=leader_gap,
                    is_top=(my_bc == mx), n_group=len(members))

    if cluster == 'concept':
        tcs = attrs.get(code, {}).get('concepts') or set()
        if not tcs:
            return None
        best = None
        for cn in tcs:
            members = [m for m in day
                       if cn in (attrs.get(m[0], {}).get('concepts') or set())]
            cand = build(cn, members)
            if cand and (best is None or cand['heat'] > best['heat']):
                best = cand
        return best
    else:  # area
        ta = attrs.get(code, {}).get('area') or ''
        if not ta:
            return None
        members = [m for m in day if (attrs.get(m[0], {}).get('area') or '') == ta]
        return build(f"地域{ta}", members)


def dragon_score(pf, base_w1=None):
    """
    龙头度综合乘数 + 调整后预期胜率。
    返回 (multiplier, adj_w1, breakdown_str)
    """
    if not pf:
        return 1.0, base_w1, "无板块归属"
    bc = pf['board']
    anchor = BOARD_PROMOTE.get(min(bc, 6), 0.17)
    if base_w1 is None:
        base_w1 = anchor
    gf = gap_factor(pf['leader_gap']) if pf['is_top'] else 0.72  # 非龙一律减分(跟风)
    sf = seal_rank_factor(pf['seal_rank']) if pf['is_top'] else seal_rank_factor(pf['seal_rank'] + 1)
    hf = heat_factor(pf['heat'])
    # 优先级加权: 首封主导(^PRIORITY_SEAL), 身位次要(^PRIORITY_GAP)
    mult = (gf ** PRIORITY_GAP) * (sf ** PRIORITY_SEAL) * hf
    adj = min(0.85, base_w1 * mult)
    role = '龙一' if (pf['is_top'] and pf['seal_rank'] == 1) else \
           ('前排' if pf['is_top'] else f"跟风#{pf['seal_rank']}")
    brk = (f"首封排{pf['seal_rank']}×{sf ** PRIORITY_SEAL:.2f}(主) "
           f"身位差{pf['leader_gap']:+d}×{gf ** PRIORITY_GAP:.2f}(次) "
           f"热度{pf['heat']}只×{hf:.2f} → {role}")
    return mult, adj, brk
