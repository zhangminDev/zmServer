"""
build_assoc_hub.py — Phase 2.3: 每日关联情绪龙头

定义: 当日所有涨停票中, 被最多关联边"指向"(作为关联对中的高分方) 且
      出度最高(关联到最多次日潜在主升票) 的票 = 当日"指引龙头"。

指标:
  - in_strength: 同日/前日高分边连入该票的总权重(被确认热度)
  - out_strength: 该票向次日发出的边总权重(指引力)
  - top_angle: 最强命中角度

产出表: assoc_hub (trade_date, stock_code, stock_name, in_strength, out_strength, top_angle, rank)

用法:
  python scripts/build_assoc_hub.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager


def build(conn):
    conn.execute("DROP TABLE IF EXISTS assoc_hub")

    # 利用 assoc_edges:
    # 对每只票每天:
    #   out_strength = SUM(score) WHERE code_from=this AND gap_days=0/1 (指引别人)
    #   in_strength = SUM(score) WHERE code_to=this AND gap_days=0/1 (被指引)
    #   total_strength = out + in
    #   top_angle = 最高分边的角度
    # 排名: rank = ROW_NUMBER() OVER (PARTITION BY trade_date ORDER BY total DESC)

    conn.execute("""
    CREATE TABLE assoc_hub AS
    WITH out_agg AS (
        SELECT date_from AS trade_date, code_from AS stock_code, name_from AS stock_name,
               SUM(score) AS out_strength,
               MAX(score) AS max_out_score,
               FIRST(angles ORDER BY score DESC) AS top_out_angle
        FROM assoc_edges
        WHERE gap_days <= 1
        GROUP BY date_from, code_from, name_from
    ),
    in_agg AS (
        SELECT date_to AS trade_date, code_to AS stock_code, name_to AS stock_name,
               SUM(score) AS in_strength,
               MAX(score) AS max_in_score,
               FIRST(angles ORDER BY score DESC) AS top_in_angle
        FROM assoc_edges
        WHERE gap_days <= 1
        GROUP BY date_to, code_to, name_to
    ),
    combined AS (
        SELECT
            COALESCE(o.trade_date, i.trade_date) AS trade_date,
            COALESCE(o.stock_code, i.stock_code) AS stock_code,
            COALESCE(o.stock_name, i.stock_name) AS stock_name,
            COALESCE(o.out_strength, 0) AS out_strength,
            COALESCE(i.in_strength, 0) AS in_strength,
            COALESCE(o.out_strength, 0) + COALESCE(i.in_strength, 0) AS total_strength,
            COALESCE(o.top_out_angle, i.top_in_angle) AS top_angle
        FROM out_agg o
        FULL OUTER JOIN in_agg i
            ON o.trade_date = i.trade_date AND o.stock_code = i.stock_code
    )
    SELECT *,
        ROW_NUMBER() OVER (PARTITION BY trade_date ORDER BY total_strength DESC) AS rank
    FROM combined
    """)

    # 统计
    n_days = conn.execute("SELECT COUNT(DISTINCT trade_date) FROM assoc_hub").fetchone()[0]
    n_stocks = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM assoc_hub").fetchone()[0]
    print(f"assoc_hub: {n_days} 天, {n_stocks} 只票")

    # 展示最近 5 天的 TOP3 龙头
    print("\n=== 最近 5 个交易日 TOP3 情绪龙头 ===")
    rows = conn.execute("""
        SELECT trade_date, rank, stock_name, stock_code,
               out_strength, in_strength, total_strength, top_angle
        FROM assoc_hub
        WHERE rank <= 3
        ORDER BY trade_date DESC, rank
        LIMIT 15
    """).fetchall()
    print(f"  {'日期':10s} {'#':2s} {'票名':8s} {'代码':10s} {'out':6s} {'in':6s} {'total':6s} 角度")
    for d, r, name, code, o, i, t, ang in rows:
        print(f"  {d:10s} {r:2d} {name:8s} {code:10s} {o:6.2f} {i:6.2f} {t:6.2f} {ang[:30]}")


if __name__ == '__main__':
    db = DatabaseManager()
    build(db.conn)
    db.close()
    print("\n[OK] assoc_hub 构建完成")
