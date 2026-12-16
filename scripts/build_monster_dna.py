"""
build_monster_dna.py — 大妖股"点火基因"提取

对每段 max_board >= 6 的连板行情, 提取:
  ① 目标属性: 首字母/关键字/地域/概念/板数/时间
  ② 前置指纹: T-1日涨停池的声母/字/地域/概念聚合
  ③ 同日指纹: T日(启动当日)同池其他票的属性
  ④ 情绪环境: 当日涨停数/最高板/炸板率
  
产出表: monster_dna (每个大行情一行, 包含完整DNA信息)

用法:
  python scripts/build_monster_dna.py [--min_board 6]
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
import argparse
from collections import Counter
from src.data.db import DatabaseManager


def get_pool_attrs(conn, date):
    """取某交易日涨停池所有票的属性"""
    rows = conn.execute("""
        SELECT stock_code, stock_name, initials, initials_core, name_core, area, concepts
        FROM limit_up_pool WHERE trade_date = ?
    """, [date]).fetchall()
    pools = []
    for code, name, ini, ini_core, core, area, concepts in rows:
        pools.append({
            'code': code, 'name': name or '',
            'initials': ini or '', 'ini_core': ini_core or ini or '',
            'core': core or name or '', 'area': area or '',
            'concepts': set(c.strip() for c in (concepts or '').split(',') if c.strip()),
        })
    return pools


def extract_signature(pools, exclude_code=None):
    """从票池提取声纹特征: 全声母串/关键字集/地域分布/概念分布"""
    ini_cores = []  # 存储每票的完整 initials_core
    chars = Counter()
    areas = Counter()
    concepts = Counter()
    names = []
    for p in pools:
        if exclude_code and p['code'] == exclude_code:
            continue
        names.append(f"{p['name']}({p['ini_core']})")
        if p['ini_core']:
            ini_cores.append(p['ini_core'])
        for ch in p['core']:
            if '\u4e00' <= ch <= '\u9fff' and ch not in '股份集团控股公司有限实业科技':
                chars[ch] += 1
        if p['area']:
            areas[p['area']] += 1
        for c in p['concepts']:
            concepts[c] += 1

    return {
        'ini_cores': sorted(set(ini_cores)),  # 全声母列表
        'top_chars': [ch for ch, _ in chars.most_common(10)],
        'top_areas': [a for a, _ in areas.most_common(5)],
        'top_concepts': [c for c, _ in concepts.most_common(10)],
        'pool_names': names[:20],
        'pool_count': len(names),
    }


def build(conn, min_board=6):
    conn.execute("DROP TABLE IF EXISTS monster_dna")
    conn.execute("""
    CREATE TABLE monster_dna (
        run_id INTEGER,
        target_code VARCHAR,
        target_name VARCHAR,
        target_initials VARCHAR,
        target_initials_core VARCHAR,
        target_area VARCHAR,
        target_concepts VARCHAR,
        max_board INTEGER,
        start_date VARCHAR,
        end_date VARCHAR,
        prev_date VARCHAR,
        prev_initials VARCHAR,
        prev_chars VARCHAR,
        prev_areas VARCHAR,
        prev_concepts VARCHAR,
        prev_pool_desc VARCHAR,
        prev_pool_count INTEGER,
        same_initials VARCHAR,
        same_chars VARCHAR,
        same_areas VARCHAR,
        same_concepts VARCHAR,
        same_pool_desc VARCHAR,
        same_pool_count INTEGER,
        day_limit_up_count INTEGER,
        day_max_board INTEGER,
        day_seal_rate DOUBLE,
        post_pattern VARCHAR,
        retrace_ratio DOUBLE,
        rarity DOUBLE
    )""")

    # 取所有大行情段
    runs = conn.execute("""
        SELECT run_id, stock_code, stock_name, start_date, end_date, max_board
        FROM board_runs
        WHERE max_board >= ?
        ORDER BY max_board DESC
    """, [min_board]).fetchall()
    print(f"大行情段 (≥{min_board}板): {len(runs)} 段")

    # 日期列表用于找 T-1
    all_dates = [r[0] for r in conn.execute(
        "SELECT trade_date FROM daily_done ORDER BY trade_date").fetchall()]
    date_idx = {d: i for i, d in enumerate(all_dates)}

    inserted = 0
    for run_id, code, name, start, end, mb in runs:
        # 目标属性
        tgt = conn.execute("""
            SELECT initials, initials_core, name_core, area, concepts
            FROM limit_up_pool WHERE stock_code = ? AND trade_date = ?
            LIMIT 1
        """, [code, start]).fetchone()
        if not tgt:
            tgt = conn.execute("""
                SELECT initials, initials_core, name_core, area_province, concepts
                FROM stock_info WHERE stock_code = ? LIMIT 1
            """, [code]).fetchone()
        if not tgt:
            continue
        t_ini, t_ini_core, t_core, t_area, t_concepts = tgt
        t_ini_core = t_ini_core or t_ini or ''
        t_core = t_core or name or ''

        # T-1 日涨停池
        pos = date_idx.get(start)
        prev_date = all_dates[pos - 1] if pos and pos > 0 else None
        prev_sig = {}
        if prev_date:
            prev_pools = get_pool_attrs(conn, prev_date)
            prev_sig = extract_signature(prev_pools)

        # 同日 T 涨停池(排除自己)
        same_pools = get_pool_attrs(conn, start)
        same_sig = extract_signature(same_pools, exclude_code=code)

        # 情绪环境
        sent = conn.execute("""
            SELECT limit_up_count, max_board, seal_rate
            FROM daily_sentiment WHERE trade_date = ?
        """, [start]).fetchone()
        day_lu, day_mb, day_sr = sent if sent else (0, 0, 0)

        # 后续分类
        post = conn.execute("""
            SELECT pattern, retrace_ratio FROM board_run_post
            WHERE run_id = ? AND mode = 'std' LIMIT 1
        """, [run_id]).fetchone()
        post_pat, post_retrace = post if post else (None, None)

        # 稀有度: 板数越高越稀有
        rarity = round(mb / 25.0, 3)  # 归一化到 0~1

        conn.execute(
            "INSERT INTO monster_dna VALUES (" + ','.join(['?']*29) + ")",
            [run_id, code, name, t_ini, t_ini_core,
            t_area, t_concepts, mb, start, end,
            prev_date,
            ','.join(prev_sig.get('ini_cores', [])),
            ','.join(prev_sig.get('top_chars', [])),
            ','.join(prev_sig.get('top_areas', [])),
            ','.join(prev_sig.get('top_concepts', [])),
            ' | '.join(prev_sig.get('pool_names', [])[:10]),
            prev_sig.get('pool_count', 0),
            ','.join(same_sig.get('ini_cores', [])),
            ','.join(same_sig.get('top_chars', [])),
            ','.join(same_sig.get('top_areas', [])),
            ','.join(same_sig.get('top_concepts', [])),
            ' | '.join(same_sig.get('pool_names', [])[:10]),
            same_sig.get('pool_count', 0),
            day_lu, day_mb, day_sr,
            post_pat, post_retrace, rarity
        ])
        inserted += 1

    print(f"写入 monster_dna: {inserted} 条")
    print(f"\n=== TOP10 大妖股 ===")
    top = conn.execute("""
        SELECT target_name, target_initials, max_board, start_date,
               prev_initials, prev_chars, post_pattern
        FROM monster_dna ORDER BY max_board DESC LIMIT 10
    """).fetchall()
    for tn, ti, mb, sd, pi, pc, pp in top:
        print(f"  {tn}({ti}) {mb}板 {sd} | 前置声母:[{pi}] 字:[{pc[:20]}] | 后={pp}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--min_board', type=int, default=6)
    args = parser.parse_args()
    db = DatabaseManager()
    build(db.conn, args.min_board)
    db.close()
    print("\n[OK] monster_dna 构建完成")
