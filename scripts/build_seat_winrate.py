"""
build_seat_winrate.py — 每个席位的历史胜率/赔率

对每个活跃席位 S:
  取所有 S 在 T日净买入的票 A (net_buy>=500万, side=0)
  用 daily_bars 计算 T+1/T+2/T+3 的收盘价
  用 limit_up_pool 判断 T+1/T+2/T+3 是否涨停

产出表:
  seat_winrate: (seat, n_sample, t1_limitup_rate, t2_rate, t3_rate, 
                 t1_avg_ret, t3_avg_ret, max_ret_3d, drawdown_3d)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

NET_BUY_MIN = 5_000_000
SEAT_DAY_MIN = 50


def build(conn):
    print("构建席位胜率统计...")

    # 1) 交易日索引
    conn.execute("""
        CREATE OR REPLACE TEMP TABLE _date_idx AS
        SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
        FROM (SELECT DISTINCT trade_date FROM daily_bars)
    """)

    # 2) 席位买入 + 未来3日表现 (用 LEAD 或 JOIN)
    #    注意: daily_bars 里 pre_close 是当日昨收,close 是当日收盘
    #    T日买入价≈T日收盘价。用 close_T 作为基准,T+n 的 close / close_T 就是持有n日收益
    conn.execute("DROP TABLE IF EXISTS _seat_buy_perf")
    conn.execute("""
        CREATE TEMP TABLE _seat_buy_perf AS
        WITH buys AS (
            SELECT DISTINCT 
                l.trade_date, l.stock_code, l.exalter seat, l.net_buy,
                d.di
            FROM dragon_tiger_inst l
            JOIN _date_idx d ON l.trade_date = d.trade_date
            WHERE l.side='0' AND l.net_buy >= 5000000
        ),
        base AS (
            SELECT b.seat, b.stock_code, b.trade_date, b.di,
                   db0.close AS p0
            FROM buys b
            JOIN daily_bars db0 
              ON db0.ts_code = b.stock_code AND db0.trade_date = b.trade_date
        ),
        nxt AS (
            SELECT 
                base.seat, base.stock_code, base.di, base.p0,
                d1.close AS p1, d2.close AS p2, d3.close AS p3,
                CASE WHEN lu1.stock_code IS NOT NULL THEN 1 ELSE 0 END AS lu1,
                CASE WHEN lu2.stock_code IS NOT NULL THEN 1 ELSE 0 END AS lu2,
                CASE WHEN lu3.stock_code IS NOT NULL THEN 1 ELSE 0 END AS lu3
            FROM base
            LEFT JOIN _date_idx di1 ON di1.di = base.di + 1
            LEFT JOIN _date_idx di2 ON di2.di = base.di + 2
            LEFT JOIN _date_idx di3 ON di3.di = base.di + 3
            LEFT JOIN daily_bars d1 ON d1.ts_code=base.stock_code AND d1.trade_date=di1.trade_date
            LEFT JOIN daily_bars d2 ON d2.ts_code=base.stock_code AND d2.trade_date=di2.trade_date
            LEFT JOIN daily_bars d3 ON d3.ts_code=base.stock_code AND d3.trade_date=di3.trade_date
            LEFT JOIN limit_up_pool lu1 ON lu1.stock_code=base.stock_code AND lu1.trade_date=di1.trade_date
            LEFT JOIN limit_up_pool lu2 ON lu2.stock_code=base.stock_code AND lu2.trade_date=di2.trade_date
            LEFT JOIN limit_up_pool lu3 ON lu3.stock_code=base.stock_code AND lu3.trade_date=di3.trade_date
        )
        SELECT 
            seat, stock_code, di, p0,
            (p1/p0 - 1) AS r1, (p2/p0 - 1) AS r2, (p3/p0 - 1) AS r3,
            lu1, lu2, lu3
        FROM nxt
        WHERE p0 IS NOT NULL AND p0 > 0
    """)
    n = conn.execute("SELECT COUNT(*) FROM _seat_buy_perf").fetchone()[0]
    print(f"席位买入-表现样本: {n}")

    # 3) 聚合到席位
    conn.execute("DROP TABLE IF EXISTS seat_winrate")
    conn.execute("""
        CREATE TABLE seat_winrate AS
        SELECT 
            seat,
            COUNT(*) n_sample,
            AVG(CASE WHEN r1 IS NOT NULL THEN lu1 END) t1_limitup_rate,
            AVG(CASE WHEN r2 IS NOT NULL THEN lu2 END) t2_limitup_rate,
            AVG(CASE WHEN r3 IS NOT NULL THEN lu3 END) t3_limitup_rate,
            AVG(r1) t1_avg_ret,
            AVG(r2) t2_avg_ret,
            AVG(r3) t3_avg_ret,
            MEDIAN(r3) t3_med_ret,
            SUM(CASE WHEN r3 < -0.15 THEN 1 ELSE 0 END) * 1.0 / COUNT(*) big_loss_rate
        FROM _seat_buy_perf
        GROUP BY seat
        HAVING COUNT(*) >= 20
    """)
    total = conn.execute("SELECT COUNT(*) FROM seat_winrate").fetchone()[0]
    print(f"\n席位胜率表: {total} 个席位")

    # 4) 榜单
    print("\n=== TOP20 席位 (按T+1涨停率) ===")
    rows = conn.execute("""
        SELECT seat, n_sample, t1_limitup_rate, t2_limitup_rate, t3_limitup_rate,
               t1_avg_ret, t3_avg_ret, big_loss_rate
        FROM seat_winrate
        WHERE n_sample >= 100
        ORDER BY t1_limitup_rate DESC LIMIT 20
    """).fetchall()
    print(f"  {'席位':40s} {'样本':>5s} {'T+1':>6s} {'T+2':>6s} {'T+3':>6s} {'r1':>7s} {'r3':>7s} {'大面':>6s}")
    for s, n, r1, r2, r3, ar1, ar3, bl in rows:
        s_disp = s[:38] if len(s) > 38 else s
        print(f"  {s_disp:40s} {n:5d} {r1:6.1%} {r2:6.1%} {r3:6.1%} "
              f"{ar1:+6.1%} {ar3:+6.1%} {bl:6.1%}")

    print("\n=== 三板组席位单独看 ===")
    rows = conn.execute("""
        SELECT w.seat, w.n_sample, w.t1_limitup_rate, w.t3_limitup_rate, 
               w.t1_avg_ret, w.t3_avg_ret, w.big_loss_rate
        FROM seat_winrate w
        JOIN sanzu_seats s 
          ON w.seat LIKE '%' || SUBSTR(s.seat_name, INSTR(s.seat_name, '证券') + 2) || '%'
        ORDER BY w.n_sample DESC LIMIT 20
    """).fetchall()
    for s, n, r1, r3, ar1, ar3, bl in rows:
        s_disp = s[:38] if len(s) > 38 else s
        print(f"  {s_disp:40s} {n:5d} T+1={r1:.1%} T+3={r3:.1%} r1={ar1:+.1%} r3={ar3:+.1%}")

    print("\n=== 大盘基准(所有席位平均) ===")
    r = conn.execute("""
        SELECT COUNT(*), AVG(t1_limitup_rate), AVG(t3_limitup_rate),
               AVG(t1_avg_ret), AVG(t3_avg_ret)
        FROM seat_winrate
    """).fetchone()
    print(f"  样本{r[0]} | T+1均涨停率 {r[1]:.1%} | T+3均涨停率 {r[2]:.1%}")
    print(f"  T+1均涨幅 {r[3]:+.2%} | T+3均涨幅 {r[4]:+.2%}")


if __name__ == '__main__':
    db = DatabaseManager()
    build(db.conn)
    db.close()
    print("\n[OK] seat_winrate 构建完成")
