"""
build_assoc_edges.py — Phase 2.2: 涨停股共现关联边生成

逻辑:
  对每个交易日, 取当日涨停池 + 后续 3 日涨停池的票对,
  按向量属性(声母/同字/地域/概念)打分 × 时间衰减,
  score >= EDGE_MIN_SCORE 的写入 assoc_edges。

产出表: assoc_edges
  (date_from, code_from, date_to, code_to, gap_days, score, angles)

用法:
  python scripts/build_assoc_edges.py [--year 2020] [--batch 200]
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
import argparse
import time
from collections import defaultdict
from src.data.db import DatabaseManager

# ─── 角度基础分 (用户拍板) ──────────────────────────────────────────
W_INITIALS_FULL = 0.90      # 声母完全一致(>=2字)
W_INITIALS_MULTI = 0.80     # 声母 >=2 位重合
W_INITIALS_SINGLE = 0.30    # 声母 1 位重合
W_CHAR_2 = 0.80             # 同字 >= 2 (去噪)
W_CHAR_1 = 0.50             # 同字 1
W_AREA = 0.60               # 同省
W_CONCEPT = 0.50            # 同概念

# 时间衰减
DECAY = {0: 1.0, 1: 0.6, 2: 0.45, 3: 0.30}

# 阈值
EDGE_MIN_SCORE = 0.35
# 排除噪音字(强通用词 + 科技级别泛化字)
NOISE_CHARS = set('股份集团控股公司有限实业科技')


def load_attrs(conn):
    """加载所有曾涨停票的属性字典"""
    attrs = {}
    rows = conn.execute("""
        SELECT DISTINCT stock_code, stock_name, initials, initials_core, name_core, area, concepts
        FROM limit_up_pool
    """).fetchall()
    for code, name, ini, ini_core, core, area, concepts in rows:
        if code in attrs:
            continue
        attrs[code] = {
            'name': name or '',
            'ini': ini or '',
            'ini_core': ini_core or ini or '',
            'core': core or name or '',
            'area': area or '',
            'concepts': set(c.strip() for c in (concepts or '').split(',') if c.strip()),
        }
    print(f"加载属性: {len(attrs)} 只票")
    return attrs


def load_daily_pools(conn):
    """按日期加载涨停池 code list"""
    rows = conn.execute("""
        SELECT trade_date, stock_code FROM limit_up_pool
        GROUP BY trade_date, stock_code ORDER BY trade_date
    """).fetchall()
    pools = defaultdict(list)
    for d, c in rows:
        pools[d].append(c)
    dates_sorted = sorted(pools.keys())
    print(f"交易日: {len(dates_sorted)}")
    return pools, dates_sorted


def score_pair(a, b):
    """计算两只票的关联得分和角度说明, 返回 (raw_score, angle_str)"""
    hits = []
    raw = 0.0

    # 1) 声母
    ai, bi = a['ini_core'], b['ini_core']
    if ai and bi:
        if ai == bi:
            raw = max(raw, W_INITIALS_FULL)
            hits.append('声母全同')
        else:
            common = sum(1 for x, y in zip(ai, bi) if x == y)
            if common >= 2:
                raw = max(raw, W_INITIALS_MULTI)
                hits.append(f'声母{common}同')
            elif common == 1:
                raw = max(raw, W_INITIALS_SINGLE)
                hits.append('声母1同')

    # 2) 同字 (name_core 汉字交集, 排除噪音)
    ca = set(ch for ch in a['core'] if '\u4e00' <= ch <= '\u9fff' and ch not in NOISE_CHARS)
    cb = set(ch for ch in b['core'] if '\u4e00' <= ch <= '\u9fff' and ch not in NOISE_CHARS)
    shared = ca & cb
    if len(shared) >= 2:
        raw += W_CHAR_2
        hits.append(f"同字{''.join(sorted(shared))}")
    elif len(shared) == 1:
        raw += W_CHAR_1
        hits.append(f"同字{list(shared)[0]}")

    # 3) 地域
    if a['area'] and b['area'] and a['area'] == b['area']:
        raw += W_AREA
        hits.append(f"同地({a['area']})")

    # 4) 概念
    sc = a['concepts'] & b['concepts']
    if sc:
        raw += min(W_CONCEPT, W_CONCEPT * (1 + 0.2 * (len(sc) - 1)))
        hits.append(f"同概念({list(sc)[0]}{'...' if len(sc) > 1 else ''})")

    return raw, '+'.join(hits) if hits else ''


def generate_edges(conn, attrs, pools, dates_sorted, start_year=2020):
    """逐日扫描生成边"""
    conn.execute("DROP TABLE IF EXISTS assoc_edges")
    conn.execute("""
    CREATE TABLE assoc_edges (
        date_from  VARCHAR,
        code_from  VARCHAR,
        name_from  VARCHAR,
        date_to    VARCHAR,
        code_to    VARCHAR,
        name_to    VARCHAR,
        gap_days   INTEGER,
        raw_score  DOUBLE,
        score      DOUBLE,
        angles     VARCHAR
    )""")

    # 建日期→index映射, 用于gap计算
    date_idx = {d: i for i, d in enumerate(dates_sorted)}

    total_edges = 0
    t0 = time.time()
    BATCH = 50000
    buf = []

    for di, d in enumerate(dates_sorted):
        if int(d[:4]) < start_year:
            continue
        day_codes = pools[d]
        n = len(day_codes)

        # 同日 pair
        for i in range(n):
            ci = day_codes[i]
            ai = attrs.get(ci)
            if not ai:
                continue
            for j in range(i + 1, n):
                cj = day_codes[j]
                aj = attrs.get(cj)
                if not aj:
                    continue
                raw, angles = score_pair(ai, aj)
                final = min(raw, 1.0) * DECAY[0]
                if final >= EDGE_MIN_SCORE:
                    buf.append((d, ci, ai['name'], d, cj, aj['name'], 0, round(raw, 3), round(final, 3), angles))

        # 跨日 (1~3天后涨停的票)
        for gap in (1, 2, 3):
            ni = di + gap
            if ni >= len(dates_sorted):
                break
            nd = dates_sorted[ni]
            next_codes = pools[nd]
            for ci in day_codes:
                ai = attrs.get(ci)
                if not ai:
                    continue
                for cj in next_codes:
                    aj = attrs.get(cj)
                    if not aj:
                        continue
                    raw, angles = score_pair(ai, aj)
                    final = min(raw, 1.0) * DECAY[gap]
                    if final >= EDGE_MIN_SCORE:
                        buf.append((d, ci, ai['name'], nd, cj, aj['name'], gap, round(raw, 3), round(final, 3), angles))

        # 批量写
        if len(buf) >= BATCH:
            conn.execute("BEGIN TRANSACTION")
            conn.executemany(
                "INSERT INTO assoc_edges VALUES (?,?,?,?,?,?,?,?,?,?)", buf)
            conn.execute("COMMIT")
            total_edges += len(buf)
            buf = []

        if (di + 1) % 100 == 0:
            elapsed = time.time() - t0
            print(f"  {di+1}/{len(dates_sorted)} 日 | {total_edges+len(buf)} 边 | {elapsed:.0f}s")

    # flush 尾批
    if buf:
        conn.execute("BEGIN TRANSACTION")
        conn.executemany(
            "INSERT INTO assoc_edges VALUES (?,?,?,?,?,?,?,?,?,?)", buf)
        conn.execute("COMMIT")
        total_edges += len(buf)

    elapsed = time.time() - t0
    print(f"\n完成: {total_edges} 条关联边, 耗时 {elapsed:.0f}s")
    return total_edges


def stats(conn):
    print("\n=== assoc_edges 统计 ===")
    r = conn.execute("SELECT COUNT(*), AVG(score), MAX(score) FROM assoc_edges").fetchone()
    print(f"  总边数: {r[0]:,} | 平均分: {r[1]:.3f} | 最高分: {r[2]:.3f}")

    gap_dist = conn.execute(
        "SELECT gap_days, COUNT(*) FROM assoc_edges GROUP BY gap_days ORDER BY gap_days"
    ).fetchall()
    print("  gap 分布:")
    for g, c in gap_dist:
        print(f"    gap={g}: {c:,}")

    top = conn.execute("""
        SELECT name_from, name_to, score, angles FROM assoc_edges
        WHERE score >= 0.9 ORDER BY score DESC LIMIT 10
    """).fetchall()
    print("\n  TOP10 高分边(≥0.9):")
    for nf, nt, s, a in top:
        print(f"    {s:.2f} | {nf} ↔ {nt} | {a}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--year', type=int, default=2020, help='起始年份')
    args = parser.parse_args()

    db = DatabaseManager()
    attrs = load_attrs(db.conn)
    pools, dates = load_daily_pools(db.conn)
    generate_edges(db.conn, attrs, pools, dates, args.year)
    stats(db.conn)
    db.close()
    print("\n[OK] assoc_edges 构建完成")
