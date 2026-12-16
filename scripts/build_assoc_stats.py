"""
build_assoc_stats.py — Phase 2.4: 属性组合条件概率统计

核心问题: "当三板组票触发关联后, 关联票次日/3日内继续涨停的概率是多少?"

产出表:
  assoc_stats (attr_combo, sample_count, hit_count, hit_rate, avg_gain_pct)

用法:
  python scripts/build_assoc_stats.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager


def build(conn):
    """
    逻辑:
    1. 从 assoc_edges 取 gap_days=0/1 且 score>=0.5 的"有效指引边"
    2. 对 date_to 的票(code_to), 检查它在 date_to 之后的 T+1/T+3 内是否再次涨停
    3. 按 angle 类型分组统计命中率
    """
    conn.execute("DROP TABLE IF EXISTS assoc_stats")

    conn.execute("""
    CREATE TABLE assoc_stats AS
    WITH valid_edges AS (
        -- 有效指引边: 分数>=0.5, 且 code_from 是当日高标(连板>=3) 或 sanzu_daily 标记票
        SELECT e.*
        FROM assoc_edges e
        LEFT JOIN board_runs br
            ON br.stock_code = e.code_from AND br.end_date = e.date_from
        LEFT JOIN sanzu_daily sd
            ON sd.stock_code = e.code_from AND sd.trade_date = e.date_from
        WHERE e.score >= 0.5
          AND (br.max_board >= 3 OR sd.stock_code IS NOT NULL)
    ),
    -- 目标票: 在 date_to 涨停后, 后续 1~3 日内是否再次涨停
    targets AS (
        SELECT DISTINCT ve.date_to, ve.code_to, ve.angles, ve.score,
               -- 找 date_to 之后最近交易日
               (SELECT MIN(td.trade_date) FROM daily_done td WHERE td.trade_date > ve.date_to) AS next_day
        FROM valid_edges ve
    ),
    -- 检查后续 3 个交易日内该 code_to 是否出现在 limit_up_pool
    follow_up AS (
        SELECT t.date_to, t.code_to, t.angles, t.score,
               CASE WHEN lup.stock_code IS NOT NULL THEN 1 ELSE 0 END as hit
        FROM targets t
        LEFT JOIN limit_up_pool lup
            ON lup.stock_code = t.code_to
            AND lup.trade_date > t.date_to
            AND lup.trade_date <= (
                SELECT MIN(td2.trade_date) FROM daily_done td2
                WHERE td2.trade_date > t.date_to
                  AND td2.trade_date NOT IN (t.date_to)
                LIMIT 1
            )
    )
    SELECT
        angles as attr_combo,
        COUNT(*) as sample_count,
        SUM(hit) as hit_count,
        ROUND(CAST(SUM(hit) AS DOUBLE) / COUNT(*), 4) as hit_rate,
        ROUND(AVG(score), 3) as avg_score
    FROM follow_up
    GROUP BY angles
    HAVING COUNT(*) >= 5
    ORDER BY hit_rate DESC
    """)

    # 如果上面的复杂嵌套SQL不兼容DuckDB, 退化为Python逐算
    n = conn.execute("SELECT COUNT(*) FROM assoc_stats").fetchone()[0]
    if n == 0:
        print("SQL 方案未产出, 使用 Python fallback...")
        _fallback(conn)
    else:
        _report(conn)


def _fallback(conn):
    """Python 逐行统计"""
    conn.execute("""
    CREATE TABLE IF NOT EXISTS assoc_stats (
        attr_combo VARCHAR, sample_count INTEGER, hit_count INTEGER,
        hit_rate DOUBLE, avg_score DOUBLE
    )""")

    edges = conn.execute("""
        SELECT e.date_to, e.code_to, e.angles, e.score
        FROM assoc_edges e
        LEFT JOIN board_runs br ON br.stock_code = e.code_from AND br.end_date = e.date_from
        WHERE e.score >= 0.5 AND e.gap_days <= 1
          AND br.max_board >= 3
    """).fetchall()
    print(f"有效指引边: {len(edges)}")

    # 建日期索引
    all_dates = [r[0] for r in conn.execute("SELECT trade_date FROM daily_done ORDER BY trade_date").fetchall()]
    date_pos = {d: i for i, d in enumerate(all_dates)}

    from collections import defaultdict
    stats = defaultdict(lambda: [0, 0, 0.0])  # [count, hits, sum_score]

    for dt, code, angles, score in edges:
        pos = date_pos.get(dt)
        if pos is None:
            continue
        # 检查 T+1 到 T+3 内是否再次涨停
        hit = 0
        for check in range(pos + 1, min(pos + 4, len(all_dates))):
            found = conn.execute(
                "SELECT 1 FROM limit_up_pool WHERE stock_code=? AND trade_date=? LIMIT 1",
                [code, all_dates[check]]).fetchone()
            if found:
                hit = 1
                break
        key = angles or 'unknown'
        stats[key][0] += 1
        stats[key][1] += hit
        stats[key][2] += score

    conn.execute("BEGIN TRANSACTION")
    for combo, (cnt, hc, ss) in stats.items():
        if cnt >= 3:
            conn.execute("INSERT INTO assoc_stats VALUES (?,?,?,?,?)",
                         [combo, cnt, hc, round(hc / cnt, 4), round(ss / cnt, 3)])
    conn.execute("COMMIT")
    _report(conn)


def _report(conn):
    n = conn.execute("SELECT COUNT(*) FROM assoc_stats").fetchone()[0]
    print(f"\n=== assoc_stats: {n} 种角度组合 ===")
    rows = conn.execute("""
        SELECT attr_combo, sample_count, hit_count, hit_rate, avg_score
        FROM assoc_stats ORDER BY hit_rate DESC LIMIT 15
    """).fetchall()
    print(f"  {'角度组合':30s} {'样本':6s} {'命中':6s} {'概率':8s} {'均分'}")
    for combo, sc, hc, hr, avs in rows:
        print(f"  {combo[:30]:30s} {sc:6d} {hc:6d} {hr:8.1%} {avs:.3f}")


if __name__ == '__main__':
    db = DatabaseManager()
    build(db.conn)
    db.close()
    print("\n[OK] assoc_stats 构建完成")
