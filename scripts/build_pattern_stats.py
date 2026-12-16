"""
build_pattern_stats.py — 统一"资金记忆规律库"

对以下 4 类 pattern,分别计算:
  n_sample / win_rate_t1 / win_rate_t3 / avg_ret_t1 / avg_ret_t3 / a_kill_rate

Pattern 类型:
  A. angle_combo   — 每种关联角度 (同字联/同音联/同概念X/同地域X/兄弟字/...)
  B. seat_relay    — 席位接力对 (from_code → to_code)
  C. ini_pair      — 声母 2字前缀对 (X组 vs C组) 同日强弱
  D. area_pair     — 地域对 (福建 vs 上海) 同日强弱

产出表: pattern_stats (统一 schema)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

RET_MIN_BOARD = 1            # 目标票至少要 1 板才算数
DATA_END = '20261130'        # 建模样品截止,12月留给验证
MAX_DAILY_LIMIT = 150        # 当日涨停数>150视为突发日,排除

# ── 分类别抗过拟合先验权重 (Phase 2.7 样本外验证结论) ──
# 概念类最易过拟合(题材会死); 字/音/地/声母类=资金稳定记忆,更能穿越
CAT_WEIGHTS = {
    'concept': 0.60,     # 同概念X   → 大幅打折
    'industry': 0.75,    # 同行业X   → 打折
    'char': 1.20,        # 同字X     → 加分(单字名共振最强存活)
    'phonetic': 1.15,    # 同音X     → 加分
    'area': 1.15,        # 同地X     → 加分(地域记忆稳健)
    'initials': 1.10,    # 声母X同   → 加分
    'other': 1.00,
}


def angle_class(label):
    """从 angle_combo 标签解析角度大类"""
    if not label:
        return 'other'
    if label.startswith('同概念'):
        return 'concept'
    if label.startswith('同行业'):
        return 'industry'
    if label.startswith('同字'):
        return 'char'
    if label.startswith('同音'):
        return 'phonetic'
    if label.startswith('同地'):
        return 'area'
    if label.startswith('声母'):
        return 'initials'
    return 'other'


# ---------- 交易日索引 ----------
def _ensure_di(conn):
    conn.execute("""
        CREATE OR REPLACE TEMP TABLE _di AS
        SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
        FROM (SELECT DISTINCT trade_date FROM daily_bars WHERE trade_date <= ?)
    """, [DATA_END])


# ---------- 目标票 T+1/T+3 表现基表 ----------
def _build_stock_perf(conn):
    """每票每日: 是否涨停 T+1/T+3 / T+1/T+3 涨幅 / 该段连板高度"""
    # 排除突发日(当日涨停>150)
    conn.execute("""
        CREATE OR REPLACE TEMP TABLE _valid_days AS
        SELECT trade_date
        FROM limit_up_pool
        WHERE trade_date <= ?
        GROUP BY trade_date
        HAVING COUNT(*) <= ?
    """, [DATA_END, MAX_DAILY_LIMIT])
    n_all = conn.execute("SELECT COUNT(DISTINCT trade_date) FROM limit_up_pool WHERE trade_date <= ?", [DATA_END]).fetchone()[0]
    n_valid = conn.execute("SELECT COUNT(*) FROM _valid_days").fetchone()[0]
    print(f"排除突发日: 总{n_all}天, 有效{n_valid}天 (排除{n_all-n_valid}天涨停>{MAX_DAILY_LIMIT})")

    conn.execute("DROP TABLE IF EXISTS _stock_perf")
    conn.execute("""
        CREATE TEMP TABLE _stock_perf AS
        WITH di AS (
            SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
            FROM (SELECT DISTINCT trade_date FROM daily_bars)
        ),
        lu AS (
            SELECT lu0.stock_code, lu0.trade_date, MAX(lu0.board_count) board_count
            FROM limit_up_pool lu0
            JOIN _valid_days vd ON vd.trade_date = lu0.trade_date
            GROUP BY lu0.stock_code, lu0.trade_date
        ),
        lu_idx AS (
            SELECT lu.stock_code, lu.trade_date, lu.board_count, d.di, d.trade_date AS date_here
            FROM lu JOIN di d ON lu.trade_date = d.trade_date
            WHERE lu.trade_date <= ?
        ),
        nxt AS (
            SELECT 
                li.stock_code, li.trade_date, li.di, li.board_count,
                MAX(CASE WHEN d1.di = li.di + 1 AND lu1.stock_code IS NOT NULL THEN 1 ELSE 0 END) t1_lu,
                MAX(CASE WHEN d1.di = li.di + 3 AND lu1.stock_code IS NOT NULL THEN 1 ELSE 0 END) t3_lu
            FROM lu_idx li
            LEFT JOIN di d1 ON d1.di BETWEEN li.di + 1 AND li.di + 3
            LEFT JOIN limit_up_pool lu1 
                   ON lu1.stock_code = li.stock_code AND lu1.trade_date = d1.trade_date
            GROUP BY li.stock_code, li.trade_date, li.di, li.board_count
        )
        SELECT 
            n.stock_code, n.trade_date, n.di,
            db0.close AS p0,
            n.t1_lu, n.t3_lu,
            (db1.close / NULLIF(db0.close,0) - 1) AS r1,
            (db3.close / NULLIF(db0.close,0) - 1) AS r3,
            n.board_count AS max_board
        FROM nxt n
        LEFT JOIN daily_bars db0 ON db0.ts_code=n.stock_code 
             AND db0.trade_date=(SELECT trade_date FROM di WHERE di=n.di)
        LEFT JOIN daily_bars db1 ON db1.ts_code=n.stock_code 
             AND db1.trade_date=(SELECT trade_date FROM di WHERE di=n.di+1)
        LEFT JOIN daily_bars db3 ON db3.ts_code=n.stock_code 
             AND db3.trade_date=(SELECT trade_date FROM di WHERE di=n.di+3)
        WHERE db0.close IS NOT NULL
    """, [DATA_END])
    n = conn.execute("SELECT COUNT(*) FROM _stock_perf").fetchone()[0]
    print(f"_stock_perf 样本: {n}")


# ---------- A. angle_combo ----------
def build_angle_combo(conn):
    """把 angles 拆成大类,统计每类命中后 to_code 的 T+1/T+3 表现"""
    print("A. angle_combo 关联角度胜率-赔率...")

    # 拆 angles → 单标签
    conn.execute("DROP TABLE IF EXISTS _edge_labels")
    conn.execute("""
        CREATE TEMP TABLE _edge_labels AS
        SELECT 
            e.code_to, e.date_to, 
            UNNEST(STRING_TO_ARRAY(e.angles, ',')) AS label
        FROM assoc_edges e
        JOIN _valid_days vd ON vd.trade_date = e.date_to
        WHERE e.date_to <= ?
    """, [DATA_END])

    rows = conn.execute("""
        SELECT 
            el.label pattern_key,
            COUNT(*) n_sample,
            AVG(sp.t1_lu) win_rate_t1,
            AVG(sp.t3_lu) win_rate_t3,
            AVG(sp.r1) avg_ret_t1,
            AVG(sp.r3) avg_ret_t3,
            AVG(sp.max_board) avg_board
        FROM _edge_labels el
        JOIN _stock_perf sp 
          ON sp.stock_code = el.code_to AND sp.trade_date = el.date_to
        WHERE el.label IS NOT NULL AND el.label <> ''
        GROUP BY el.label
        HAVING COUNT(*) >= 30
        ORDER BY n_sample DESC
    """).fetchall()

    out = []
    for label, n, w1, w3, r1, r3, mb in rows:
        q0 = (w1 or 0) * 0.4 + (w3 or 0) * 0.2 + (r3 or 0) * 3 * 0.4
        q = q0 * CAT_WEIGHTS.get(angle_class(label), 1.0)   # 类别先验加权
        out.append(('angle_combo', label, f'关联角度[{label}]命中',
                    n, w1, w3, r1, r3, mb, None, q))
    return out


# ---------- B. seat_relay ----------
def build_seat_relay(conn):
    print("B. seat_relay 席位接力胜率...")
    # 先去重: 每个 (from,to,date) 只算一次样本
    conn.execute("DROP TABLE IF EXISTS _relay_uniq")
    conn.execute("""
        CREATE TEMP TABLE _relay_uniq AS
        SELECT DISTINCT from_code, from_name, to_code, to_name, gap_days, to_date, seat
        FROM seat_relay_edges
        WHERE to_date <= ?
    """, [DATA_END])

    rows = conn.execute("""
        WITH pair_seats AS (
            SELECT from_code, to_code, gap_days, to_date,
                   from_name, to_name,
                   COUNT(DISTINCT seat) seats_on_day
            FROM _relay_uniq
            GROUP BY 1,2,3,4,5,6
        )
        SELECT 
            ps.from_name || '→' || ps.to_name pattern_key,
            ps.from_code || '>' || ps.to_code || '@' || ps.gap_days sub_key,
            COUNT(*) n_sample,
            AVG(sp.t1_lu) win_rate_t1,
            AVG(sp.t3_lu) win_rate_t3,
            AVG(sp.r1) avg_ret_t1,
            AVG(sp.r3) avg_ret_t3,
            AVG(sp.max_board) avg_board,
            AVG(ps.seats_on_day) avg_seats
        FROM pair_seats ps
        JOIN _stock_perf sp 
          ON sp.stock_code = ps.to_code AND sp.trade_date = ps.to_date
        GROUP BY 1,2
        HAVING COUNT(*) >= 3
        ORDER BY n_sample DESC
        LIMIT 3000
    """).fetchall()

    out = []
    for key, sub, n, w1, w3, r1, r3, mb, seats in rows:
        q = (w1 or 0) * 0.4 + (w3 or 0) * 0.2 + (r3 or 0) * 3 * 0.4
        out.append(('seat_relay', sub, key, n, w1, w3, r1, r3, mb, seats, q))
    return out


# ---------- C. 声母对强弱 (ini_pair) ----------
def build_ini_pair(conn):
    """同日两组声母票池,谁更容易晋级"""
    print("C. ini_pair 声母组强弱...")
    rows = conn.execute(f"""
        WITH ini2 AS (
            SELECT l.trade_date, l.stock_code, l.board_count, 
                   SUBSTR(l.initials, 1, 2) pfx
            FROM limit_up_pool l
            JOIN _valid_days vd ON vd.trade_date = l.trade_date
            WHERE l.trade_date <= '{DATA_END}' AND l.initials IS NOT NULL AND LENGTH(l.initials)>=2
        ),
        day_pair AS (
            SELECT a.trade_date, a.pfx pa, b.pfx pb,
                   AVG(a.board_count) ba, AVG(b.board_count) bb,
                   MAX(a.board_count) ma, MAX(b.board_count) mb
            FROM ini2 a
            JOIN ini2 b ON a.trade_date=b.trade_date AND a.pfx < b.pfx
            GROUP BY 1,2,3
        )
        SELECT 
            pa || '_vs_' || pb pattern_key,
            COUNT(*) n_sample,
            AVG(CASE WHEN ma > mb THEN 1.0 
                     WHEN ma < mb THEN 0.0 
                     ELSE 0.5 END) win_rate_a,
            AVG(ba - bb) avg_board_diff,
            AVG(ba) avg_a,
            AVG(bb) avg_b,
            SUM(CASE WHEN ma >= 3 THEN 1 ELSE 0 END) hi_n
        FROM day_pair
        GROUP BY pa, pb
        HAVING COUNT(*) >= 20
        ORDER BY ABS(AVG(ba - bb)) DESC
        LIMIT 500
    """).fetchall()

    out = []
    for key, n, wr, diff, avg_a, avg_b, hi in rows:
        q = abs(diff or 0) * 0.6 + (wr or 0) * 0.4
        out.append(('ini_pair', key,
                    f'{key}: 板差{diff:+.2f} 胜A率{wr:.0%}',
                    n, wr, None, diff, None, avg_a, avg_b, q))
    return out


# ---------- D. 地域对强弱 (area_pair) ----------
def build_area_pair(conn):
    print("D. area_pair 省份强弱...")
    rows = conn.execute(f"""
        WITH lu AS (
            SELECT l.trade_date, l.stock_code, l.board_count, l.area,
                   SUBSTR(l.initials, 1, 2) pfx
            FROM limit_up_pool l
            JOIN _valid_days vd ON vd.trade_date = l.trade_date
            WHERE l.trade_date <= '{DATA_END}' AND l.area IS NOT NULL AND l.area <> '' AND l.area <> 'nan'
        ),
        day_pair AS (
            SELECT a.trade_date, a.area aa, b.area ab,
                   AVG(a.board_count) ba, AVG(b.board_count) bb,
                   MAX(a.board_count) ma, MAX(b.board_count) mb
            FROM lu a
            JOIN lu b ON a.trade_date=b.trade_date AND a.area < b.area
            GROUP BY 1,2,3
        )
        SELECT 
            aa || '_vs_' || ab pattern_key,
            COUNT(*) n_sample,
            AVG(CASE WHEN ma > mb THEN 1.0 
                     WHEN ma < mb THEN 0.0 
                     ELSE 0.5 END) win_rate_a,
            AVG(ba - bb) avg_board_diff,
            AVG(ba) avg_a, AVG(bb) avg_b
        FROM day_pair
        GROUP BY aa, ab
        HAVING COUNT(*) >= 30
        ORDER BY ABS(AVG(ba - bb)) DESC
        LIMIT 500
    """).fetchall()

    out = []
    for key, n, wr, diff, avg_a, avg_b in rows:
        q = abs(diff or 0) * 0.6 + (wr or 0) * 0.4
        out.append(('area_pair', key,
                    f'{key}: 板差{diff:+.2f} 胜A率{wr:.0%}',
                    n, wr, None, diff, None, avg_a, avg_b, q))
    return out


def main():
    db = DatabaseManager()
    conn = db.conn

    _ensure_di(conn)
    _build_stock_perf(conn)

    conn.execute("DROP TABLE IF EXISTS pattern_stats")
    conn.execute("""
    CREATE TABLE pattern_stats (
        pattern_type VARCHAR,
        pattern_key  VARCHAR,
        description  VARCHAR,
        n_sample     INTEGER,
        win_rate_t1  DOUBLE,
        win_rate_t3  DOUBLE,
        avg_ret_t1   DOUBLE,
        avg_ret_t3   DOUBLE,
        extra_a      DOUBLE,
        extra_b      DOUBLE,
        quality_score DOUBLE,
        angle_class  VARCHAR,
        oos_verdict  VARCHAR,
        oot_w1       DOUBLE,
        oot_n        INTEGER)
""")

    SQL = ("INSERT INTO pattern_stats VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    all_rows = []
    for builder in [build_angle_combo, build_seat_relay, build_ini_pair, build_area_pair]:
        try:
            r = builder(conn)
            print(f"  {builder.__name__}: {len(r)}")
            for row in r:
                cls = angle_class(row[1]) if row[0] == 'angle_combo' else None
                all_rows.append(tuple(row) + (cls, 'PENDING', None, None))
        except Exception as e:
            print(f"  {builder.__name__} 失败: {e}")
            import traceback; traceback.print_exc()

    conn.executemany(SQL, all_rows)
    print(f"\npattern_stats 总计 {len(all_rows)} 条规律")

    # 展示
    def fmt(desc, n, w1, r3, q):
        w1s = f"{w1:.1%}" if w1 is not None else "-"
        r3s = f"{r3:+.1%}" if r3 is not None else "-"
        qs = f"{q:.3f}" if q is not None else "-"
        ds = str(desc) if desc is not None else '-'
        print(f"  {ds:60s} n={n:4d} T+1={w1s} r3={r3s} q={qs}")

    for t in ['angle_combo', 'seat_relay', 'ini_pair', 'area_pair']:
        print(f"\n=== {t} TOP10 (按 quality_score) ===")
        rows = conn.execute(f"""
            SELECT pattern_key, description, n_sample, win_rate_t1, avg_ret_t3, quality_score
            FROM pattern_stats WHERE pattern_type=?
            ORDER BY quality_score DESC NULLS LAST LIMIT 10
        """, [t]).fetchall()
        for pk, desc, n, w1, r3, q in rows:
            fmt(desc, n, w1, r3, q)

        print(f"\n=== {t} TOP10 (按 n_sample) ===")
        rows = conn.execute(f"""
            SELECT pattern_key, description, n_sample, win_rate_t1, avg_ret_t3, quality_score
            FROM pattern_stats WHERE pattern_type=?
            ORDER BY n_sample DESC LIMIT 10
        """, [t]).fetchall()
        for pk, desc, n, w1, r3, q in rows:
            fmt(desc, n, w1, r3, q)

    db.close()


if __name__ == '__main__':
    main()
