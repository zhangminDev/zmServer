"""
mark_sanzu.py —— 每日三板组标的标记 + 向量属性关联提醒

用法:
    python scripts/mark_sanzu.py 劲旅环境 实丰文化 南方路机
    python scripts/mark_sanzu.py --date 20261215 劲旅环境 实丰文化

逻辑:
    1. 把输入的票写入 sanzu_daily 表(标记当天三板组)
    2. 取同交易日 + 次日涨停池所有票
    3. 按向量属性(声母/同字/地域/概念)逐票召回, 权重排序
    4. 输出简单提醒表: 三板组票 → 潜在主升 + 命中角度
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
import argparse
from datetime import datetime
from loguru import logger
from src.data.db import DatabaseManager

# ─── 角度权重 (用户拍板) ────────────────────────────────────────────
W_DOUBLE_INITIALS = 0.9   # 双/多声母一致
W_SHARED_CHAR = 0.8       # 共用名词字(去掉通用词后)
W_SAME_AREA = 0.6         # 同地域
W_SAME_CONCEPT = 0.5      # 同概念
W_SINGLE_INITIAL = 0.3    # 单声母重合

# 时间衰减
DECAY_SAME_DAY = 1.0
DECAY_NEXT_DAY = 0.6


def ensure_table(conn):
    conn.execute("""
    CREATE TABLE IF NOT EXISTS sanzu_daily (
        trade_date  VARCHAR NOT NULL,
        stock_code  VARCHAR NOT NULL,
        stock_name  VARCHAR,
        marked_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (trade_date, stock_code)
    )""")


def get_stock_attrs(conn, code):
    """获取一只票的向量属性: initials_core, name_core, area, concepts"""
    # 优先 limit_up_pool
    row = conn.execute("""
        SELECT stock_name, initials, name_core, initials_core, area, concepts
        FROM limit_up_pool WHERE stock_code = ?
        ORDER BY trade_date DESC LIMIT 1
    """, [code]).fetchone()
    if not row:
        row = conn.execute("""
            SELECT stock_name, initials, name_core, initials_core, area_province, concepts
            FROM stock_info WHERE stock_code = ?
        """, [code]).fetchone()
    if not row:
        return None
    name, initials, name_core, initials_core, area, concepts_str = row
    concept_set = set(concepts_str.split(',')) if concepts_str else set()
    return {
        'name': name or '',
        'initials': initials or '',
        'name_core': name_core or name or '',
        'initials_core': initials_core or initials or '',
        'area': area or '',
        'concepts': concept_set,
    }


def match_score(source_attrs, target_attrs):
    """计算 source→target 的向量关联得分, 返回 (score, reasons[])"""
    hits = []
    score = 0.0

    # 1) 声母关联
    src_init = source_attrs['initials_core'] or source_attrs['initials']
    tgt_init = target_attrs['initials_core'] or target_attrs['initials']
    if src_init and tgt_init:
        # 完全一致 = 双声母
        if src_init == tgt_init:
            score += W_DOUBLE_INITIALS
            hits.append(f"声母全同({src_init})")
        else:
            # 有 >=2 个位置重合
            common = sum(1 for a, b in zip(src_init, tgt_init) if a == b)
            if common >= 2:
                score += W_DOUBLE_INITIALS
                hits.append(f"声母多同({common}位)")
            elif common >= 1:
                score += W_SINGLE_INITIAL
                hits.append(f"声母单同({common}位)")

    # 2) 同字(取 name_core 的汉字交集, 排除单字姓)
    src_chars = set(source_attrs['name_core'])
    tgt_chars = set(target_attrs['name_core'])
    # 排除通用噪音字
    noise = set('股份集团控股公司有限实业科技发展')
    shared = (src_chars & tgt_chars) - noise
    if len(shared) >= 2:
        score += W_SHARED_CHAR
        hits.append(f"同字{''.join(sorted(shared))}")
    elif len(shared) == 1 and list(shared)[0] not in set('东南西北'):
        score += W_SHARED_CHAR * 0.6
        hits.append(f"同字{list(shared)[0]}")

    # 3) 同地域
    if source_attrs['area'] and target_attrs['area']:
        if source_attrs['area'] == target_attrs['area']:
            score += W_SAME_AREA
            hits.append(f"同地({source_attrs['area']})")
        elif source_attrs['area'][:2] == target_attrs['area'][:2]:
            score += W_SAME_AREA * 0.7
            hits.append(f"同省({source_attrs['area'][:2]})")

    # 4) 概念重叠
    shared_concepts = source_attrs['concepts'] & target_attrs['concepts']
    if shared_concepts:
        score += min(W_SAME_CONCEPT, W_SAME_CONCEPT * len(shared_concepts) * 0.3)
        top3 = list(shared_concepts)[:3]
        hits.append(f"同概念({','.join(top3)})")

    return round(min(score, 1.0), 2), hits


def run(mark_date, names):
    db = DatabaseManager()
    conn = db.conn
    ensure_table(conn)

    # 解析三板组标的: name → code
    targets = []
    for n in names:
        row = conn.execute("""
            SELECT DISTINCT stock_code FROM limit_up_pool
            WHERE stock_name = ? AND trade_date = ?
        """, [n, mark_date]).fetchone()
        if not row:
            # 尝试不限日期
            row = conn.execute("""
                SELECT stock_code FROM stock_info WHERE stock_name = ?
            """, [n]).fetchone()
        if row:
            targets.append((row[0], n))
        else:
            logger.warning(f"未找到 {n}")

    if not targets:
        print("没有有效标的")
        return

    # 写入 sanzu_daily
    for code, name in targets:
        conn.execute(
            "INSERT OR REPLACE INTO sanzu_daily (trade_date, stock_code, stock_name) VALUES (?,?,?)",
            [mark_date, code, name])
    print(f"[OK] 已标记 {len(targets)} 只三板组标的 (日期 {mark_date})")

    # 获取下一交易日 (从 daily_done 找 > mark_date 的最近日)
    next_day = conn.execute(
        "SELECT MIN(trade_date) FROM daily_done WHERE trade_date > ?", [mark_date]
    ).fetchone()[0]

    # 取同日 + 次日涨停池
    same_day_pool = conn.execute("""
        SELECT DISTINCT stock_code, stock_name FROM limit_up_pool WHERE trade_date = ?
    """, [mark_date]).fetchall()
    next_day_pool = []
    if next_day:
        next_day_pool = conn.execute("""
            SELECT DISTINCT stock_code, stock_name FROM limit_up_pool WHERE trade_date = ?
        """, [next_day]).fetchall()

    marked_codes = {c for c, _ in targets}
    print(f"同日涨停 {len(same_day_pool)} 只, 次日({next_day})涨停 {len(next_day_pool)} 只\n")

    # 对每只三板组票, 算向量关联
    print("=" * 70)
    print(f"[三板组向量关联提醒 ({mark_date})]")
    print("=" * 70)

    for code, name in targets:
        src = get_stock_attrs(conn, code)
        if not src:
            continue
        print(f"\n-- {name} ({code})  声母={src['initials_core']}  地域={src['area']}")
        print(f"   概念: {', '.join(list(src['concepts'])[:5]) or '无'}")

        results = []
        # 同日
        for tc, tn in same_day_pool:
            if tc in marked_codes:
                continue
            tgt = get_stock_attrs(conn, tc)
            if not tgt:
                continue
            s, hits = match_score(src, tgt)
            if s > 0.3 and hits:
                results.append((s * DECAY_SAME_DAY, tc, tn, '同日', hits))

        # 次日
        for tc, tn in next_day_pool:
            if tc in marked_codes:
                continue
            tgt = get_stock_attrs(conn, tc)
            if not tgt:
                continue
            s, hits = match_score(src, tgt)
            if s > 0.3 and hits:
                results.append((s * DECAY_NEXT_DAY, tc, tn, f'次日({next_day})', hits))

        # 排序输出
        results.sort(key=lambda x: -x[0])
        if results:
            print(f"   → 关联提醒 TOP{min(len(results), 10)}:")
            for w, tc, tn, day_tag, hits in results[:10]:
                print(f"     {w:.2f} | {tn}({tc}) [{day_tag}] | {' + '.join(hits)}")
        else:
            print(f"   → 无关联命中(阈值>0.3)")

    print("\n" + "=" * 70)
    db.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='三板组每日标记+向量关联提醒')
    parser.add_argument('names', nargs='+', help='当日三板组标的名称')
    parser.add_argument('--date', default=datetime.now().strftime('%Y%m%d'), help='标记日期 YYYYMMDD')
    args = parser.parse_args()
    run(args.date, args.names)
