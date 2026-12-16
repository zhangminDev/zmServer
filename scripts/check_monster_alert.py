"""
check_monster_alert.py — 当日涨停池 vs 大妖股DNA匹配

核心逻辑:
  1. 前置声母匹配: 今天涨停池有票的initials_core与DNA前置声母共享>=2字前缀
  2. 目标家族匹配: 今天涨停池有票的initials_core包含目标声母前缀子串(或反过来)
  3. 地域/概念辅助加分

用法:
  python scripts/check_monster_alert.py --date 20261127
  python scripts/check_monster_alert.py  (默认最近交易日)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
import argparse
from collections import Counter
from src.data.db import DatabaseManager

# 权重
W_PREV_MATCH = 0.40      # 前置声母命中(关键)
W_TARGET_FAMILY = 0.35   # 目标声母家族出现
W_AREA = 0.10            # 地域
W_CONCEPT = 0.15         # 概念
MATCH_THRESHOLD = 0.45
# 多日窗口: 向前看N天累计信号
LOOKBACK_DAYS = 3


def get_prefix2(ini):
    """取声母前2字作为匹配key"""
    return ini[:2] if len(ini) >= 2 else ini


def get_pool_pool_attrs_for_date(conn, date):
    """获取某日的涨停票声母列表"""
    rows = conn.execute("""
        SELECT stock_name, initials_core, initials, board_count
        FROM limit_up_pool WHERE trade_date = ?
    """, [date]).fetchall()
    return [(r[0] or '', r[1] or r[2] or '', r[3] or 1) for r in rows]


def get_today_pool(conn, date):
    """取当日涨停池属性"""
    rows = conn.execute("""
        SELECT stock_code, stock_name, initials, initials_core, name_core, area, concepts,
               board_count
        FROM limit_up_pool WHERE trade_date = ?
    """, [date]).fetchall()
    ini_cores = []       # (initials_core, board_count, name)
    chars = Counter()
    areas = Counter()
    concepts = Counter()
    for code, name, ini, ini_core, core, area, cpts, bc in rows:
        ic = ini_core or ini or ''
        if ic:
            ini_cores.append((ic, bc or 1, name or ''))
        for ch in (core or name or ''):
            if '\u4e00' <= ch <= '\u9fff' and ch not in '股份集团控股公司有限实业科技':
                chars[ch] += 1
        if area:
            areas[area] += 1
        for c in (cpts or '').split(','):
            c = c.strip()
            if c:
                concepts[c] += 1
    return {
        'ini_cores': ini_cores,  # list of (ini_core, board_count, name)
        'ini_prefixes': set(get_prefix2(ic) for ic, _, _ in ini_cores),
        'chars': set(chars.keys()),
        'areas': set(areas.keys()),
        'concepts': set(concepts.keys()),
        'count': len(rows),
        'rows': rows,
    }


def score_dna(dna, today, conn, check_date):
    """计算DNA与今日池的匹配分 (支持多日窗口)"""
    reasons = []
    total = 0.0

    # 目标票已在当日池中 = 已启动, 标注但仍计分(给用户“延续性”参考)
    tgt_name = dna['target_name'] or ''
    already_active = any(nm == tgt_name for _, _, nm in today['ini_cores'])

    # 计算回看窗口日期
    all_dates = [r[0] for r in conn.execute(
        "SELECT trade_date FROM daily_done WHERE trade_date <= ? ORDER BY trade_date DESC LIMIT ?",
        [check_date, LOOKBACK_DAYS + 1]).fetchall()]

    # 1) 前置声母匹配: 在T日+T-1~T-3天内, 高标(≥3板)票的声母前缀命中
    prev_inis = [x.strip() for x in (dna['prev_initials'] or '').split(',') if x.strip()]
    if prev_inis:
        prev_prefixes = set(get_prefix2(p) for p in prev_inis)
        # 排除与目标同前缀的(防自匹配)
        tgt_pfx = get_prefix2(dna['target_initials'] or '')
        prev_prefixes.discard(tgt_pfx)

        window_hits = set()
        strong_detail = []
        for dt in all_dates:
            pool = get_pool_pool_attrs_for_date(conn, dt)
            for nm, ic, bc in pool:
                if nm == tgt_name:
                    continue
                pfx = get_prefix2(ic)
                if pfx in prev_prefixes and bc >= 3:
                    window_hits.add(pfx)
                    strong_detail.append(f"{nm}({ic},{bc}板)")

        n_hit = len(window_hits)
        if n_hit >= 3:
            s = min(0.40 + (n_hit - 3) * 0.04, W_PREV_MATCH * 1.2)
            total += s
            reasons.append(f"前置高标{n_hit}个: {', '.join(strong_detail[:4])}")
        elif n_hit == 2:
            total += 0.38
            reasons.append(f"前置高标2个: {', '.join(strong_detail[:3])}")
        elif n_hit == 1:
            total += 0.18
            reasons.append(f"前置高标1个: {', '.join(strong_detail[:2])}")

    # 2) 目标声母家族: 支持多日窗口 + 稀有度加权
    tgt_ini = dna['target_initials'] or ''
    tgt_prefix2 = tgt_ini[:2] if len(tgt_ini) >= 2 else tgt_ini
    family_hits = []
    family_count = 0  # 含目标前缀的票总数(用于稀有度)
    for ic, bc, nm in today['ini_cores']:
        if nm == tgt_name:
            continue  # 排除自己
        if tgt_prefix2 and len(tgt_prefix2) >= 2 and tgt_prefix2 in ic:
            family_hits.append(f"{nm}({ic},{bc}板)含{tgt_prefix2}")
            family_count += 1
        elif len(ic) >= 2 and ic[:2] in tgt_ini and ic[:2] != tgt_prefix2:
            family_hits.append(f"{nm}({ic})是{tgt_ini}家族")
            family_count += 1
    # 回看窗口
    if not family_hits:
        for dt in all_dates[1:]:
            pool = get_pool_pool_attrs_for_date(conn, dt)
            for nm, ic, bc in pool:
                if nm == tgt_name:
                    continue
                if tgt_prefix2 and len(tgt_prefix2) >= 2 and tgt_prefix2 in ic:
                    family_hits.append(f"{nm}({ic},{bc}板)[{dt[-2:]}]含{tgt_prefix2}")
                    family_count += 1
                elif len(ic) >= 2 and ic[:2] in tgt_ini and ic[:2] != tgt_prefix2:
                    family_hits.append(f"{nm}({ic})是{tgt_ini}家族[{dt[-2:]}]")
                    family_count += 1
            if family_hits:
                break

    if family_hits:
        # 稀有度: 家族命中越少越精准 (1只=满分, 10只=降权)
        rarity = min(1.0, 3.0 / max(family_count, 1))
        s = W_TARGET_FAMILY * (0.5 + 0.5 * rarity)
        total += s
        tag = '已启动' if already_active else '未启动'
        reasons.append(f"目标家族[{tag}](稀有{rarity:.1f}): {', '.join(family_hits[:2])}")

    # 3) 地域
    tgt_area = dna['target_area'] or ''
    if tgt_area and tgt_area in today['areas']:
        total += W_AREA
        reasons.append(f"同地({tgt_area})")

    # 4) 概念
    tgt_concepts = set((dna['target_concepts'] or '').split(','))
    tgt_concepts.discard('')
    if tgt_concepts:
        hit = tgt_concepts & today['concepts']
        if hit:
            s = min(len(hit) / 3, 1.0) * W_CONCEPT
            total += s
            reasons.append(f"同概念({','.join(list(hit)[:3])})")

    return round(total, 3), reasons


def run(check_date):
    db = DatabaseManager()
    conn = db.conn

    exists = conn.execute("SELECT COUNT(*) FROM monster_dna").fetchone()[0]
    if exists == 0:
        print("monster_dna 表为空, 请先运行 build_monster_dna.py")
        return

    if not check_date:
        check_date = conn.execute("SELECT MAX(trade_date) FROM limit_up_pool").fetchone()[0]

    today = get_today_pool(conn, check_date)
    print(f"检查日期: {check_date}, 当日涨停 {today['count']} 只")
    print(f"DNA库: {exists} 条大妖股基因")
    print("=" * 70)

    dnas = conn.execute("""
        SELECT target_code, target_name, target_initials, target_initials_core,
               target_area, target_concepts, max_board, start_date,
               prev_initials, prev_chars, prev_areas, prev_concepts,
               post_pattern
        FROM monster_dna
    """).fetchall()

    results = []
    for row in dnas:
        d = {
            'target_code': row[0], 'target_name': row[1],
            'target_initials': row[2], 'target_initials_core': row[3],
            'target_area': row[4], 'target_concepts': row[5],
            'max_board': row[6], 'start_date': row[7],
            'prev_initials': row[8], 'prev_chars': row[9],
            'prev_areas': row[10], 'prev_concepts': row[11],
            'post_pattern': row[12],
        }
        score, reasons = score_dna(d, today, conn, check_date)
        if score >= MATCH_THRESHOLD:
            results.append((score, d, reasons))

    results.sort(key=lambda x: -x[0])

    if results:
        print(f"\n[ALERT] 命中 {len(results)} 条大妖股DNA (阈值>={MATCH_THRESHOLD}):")
        print(f"  {'得分':6s} {'妖股':10s} {'板数':4s} {'启动日':10s} 匹配原因")
        print("  " + "-" * 65)
        for score, d, reasons in results[:20]:
            r = ' | '.join(reasons[:3])
            print(f"  {score:.3f} {d['target_name']:10s} {d['max_board']:4d}板 "
                  f"{d['start_date']:10s} {r}")
    else:
        print(f"\n[INFO] 无命中 (阈值>={MATCH_THRESHOLD})")
        # 显示TOP5最接近
        near = []
        for row in dnas:
            d = {
                'target_code': row[0], 'target_name': row[1],
                'target_initials': row[2], 'target_initials_core': row[3],
                'target_area': row[4], 'target_concepts': row[5],
                'max_board': row[6], 'start_date': row[7],
                'prev_initials': row[8], 'prev_chars': row[9],
                'prev_areas': row[10], 'prev_concepts': row[11],
                'post_pattern': row[12],
            }
            score, reasons = score_dna(d, today, conn, check_date)
            near.append((score, d['target_name'], d['max_board'], reasons))
        near.sort(key=lambda x: -x[0])
        print("  TOP5 最接近:")
        for s, n, mb, r in near[:5]:
            print(f"    {s:.3f} {n}({mb}板) {' | '.join(r[:2])}")

    db.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', default=None, help='检查日期 YYYYMMDD')
    args = parser.parse_args()
    run(args.date)
