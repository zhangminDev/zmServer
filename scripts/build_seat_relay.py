"""
build_seat_relay.py — 席位接力路径挖掘

对每个"活跃席位",找:
  T日净买入票A → T+1/T+2/T+3日 同一席位净买入票B
  建立 A → B 的接力边, 按 累计净买额/接力次数 打分

产出表:
  seat_relay_edges: (from_code, to_code, gap_days, seat, n, net_sum)
  seat_relay_agg : 跨席位聚合 (from_code, to_code, gap_days, seats_n, total_net, top_seats)

净买阈值: 500万 (过滤小单噪音)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

NET_BUY_MIN = 5_000_000       # 净买门槛 500万
SEAT_DAY_MIN = 50             # 席位至少活跃50天(排除偶发)
GAP_DAYS_MAX = 3              # 只看 T+1 ~ T+3


def build(conn):
    # 找活跃席位
    active_seats = conn.execute(f"""
        SELECT exalter
        FROM dragon_tiger_inst
        WHERE side='0' AND net_buy > {NET_BUY_MIN}
        GROUP BY exalter
        HAVING COUNT(DISTINCT trade_date) >= {SEAT_DAY_MIN}
    """).fetchall()
    print(f"活跃席位(side=0 & net_buy>500万 & ≥{SEAT_DAY_MIN}日): {len(active_seats)}")

    # 交易日排序索引
    conn.execute("DROP TABLE IF EXISTS _date_idx")
    conn.execute("""
        CREATE TEMP TABLE _date_idx AS
        SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
        FROM (SELECT DISTINCT trade_date FROM dragon_tiger_inst)
    """)

    # 建表
    conn.execute("DROP TABLE IF EXISTS seat_relay_edges")
    conn.execute("""
    CREATE TABLE seat_relay_edges (
        seat VARCHAR,
        from_code VARCHAR, from_name VARCHAR, from_date VARCHAR, from_net DOUBLE,
        to_code   VARCHAR, to_name   VARCHAR, to_date   VARCHAR, to_net   DOUBLE,
        gap_days INTEGER
    )""")

    # 单席位视角的买入序列
    conn.execute("DROP TABLE IF EXISTS _buys")
    conn.execute(f"""
        CREATE TEMP TABLE _buys AS
        SELECT 
            l.trade_date, l.stock_code, si.stock_name, l.exalter seat, l.net_buy,
            d.di
        FROM dragon_tiger_inst l
        JOIN _date_idx d ON l.trade_date = d.trade_date
        LEFT JOIN (SELECT DISTINCT stock_code, stock_name FROM limit_up_pool) si
               ON l.stock_code = si.stock_code
        WHERE l.side='0' AND l.net_buy >= {NET_BUY_MIN}
          AND l.exalter IN ({','.join(['?']*len(active_seats))})
    """, [r[0] for r in active_seats])

    n_buys = conn.execute("SELECT COUNT(*) FROM _buys").fetchone()[0]
    print(f"有效买入记录: {n_buys}")

    # 自连接: 同席位 T -> T+1/T+2/T+3
    conn.execute(f"""
        INSERT INTO seat_relay_edges
        SELECT 
            a.seat, a.stock_code, a.stock_name, a.trade_date, a.net_buy,
            b.stock_code, b.stock_name, b.trade_date, b.net_buy,
            b.di - a.di
        FROM _buys a
        JOIN _buys b
          ON a.seat = b.seat
         AND b.di > a.di
         AND b.di - a.di <= {GAP_DAYS_MAX}
         AND a.stock_code <> b.stock_code
    """)
    n = conn.execute("SELECT COUNT(*) FROM seat_relay_edges").fetchone()[0]
    print(f"席位接力边(明细): {n}")

    # 跨席位聚合
    conn.execute("DROP TABLE IF EXISTS seat_relay_agg")
    conn.execute("""
    CREATE TABLE seat_relay_agg AS
    SELECT 
        from_code, from_name, to_code, to_name, gap_days,
        COUNT(DISTINCT seat) seats_n,
        COUNT(*) relay_n,
        SUM(to_net) total_net,
        LIST(DISTINCT seat) seats_list
    FROM seat_relay_edges
    GROUP BY from_code, from_name, to_code, to_name, gap_days
    """)
    n_agg = conn.execute("SELECT COUNT(*) FROM seat_relay_agg").fetchone()[0]
    print(f"跨席位聚合边: {n_agg}")

    print("\n=== TOP15 强接力对 (多席位共识) ===")
    rows = conn.execute("""
        SELECT from_name, to_name, gap_days, seats_n, relay_n, total_net/1e8
        FROM seat_relay_agg
        WHERE seats_n >= 3 AND relay_n >= 5
        ORDER BY seats_n DESC, total_net DESC
        LIMIT 15
    """).fetchall()
    for fn, tn, gd, sn, rn, net in rows:
        print(f"  {fn} → {tn}  gap={gd}  {sn}席位接力{rn}次  累计{net:.1f}亿")

    print("\n=== gap 分布 ===")
    for r in conn.execute("SELECT gap_days, COUNT(*) FROM seat_relay_agg GROUP BY gap_days ORDER BY gap_days").fetchall():
        print(f"  gap={r[0]}: {r[1]}")


if __name__ == '__main__':
    db = DatabaseManager()
    build(db.conn)
    db.close()
    print("\n[OK] seat_relay 构建完成")
