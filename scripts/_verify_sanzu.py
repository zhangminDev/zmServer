"""
三板组验证: 7 只近期典型案例
检查: ① 龙虎榜席位是否命中 sanzu_seats ② 首板日线形态(一字/快拉) ③ 连板后走势分类
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

TARGETS = ['劲旅环境', '实丰文化', '南方路机', '林州重机', '瑞尔特', '农心科技', '楚环科技']

print("=" * 70)
print("三板组验证: 席位命中 + 首板形态 + 走势分类")
print("=" * 70)

for name in TARGETS:
    # 找 stock_code
    row = conn.execute("""
        SELECT DISTINCT stock_code FROM limit_up_pool WHERE stock_name = ?
    """, [name]).fetchone()
    if not row:
        print(f"\n❌ {name}: 未在 limit_up_pool 中找到")
        continue
    code = row[0]

    # 连板段
    runs = conn.execute("""
        SELECT run_id, start_date, end_date, max_board
        FROM board_runs WHERE stock_code = ?
        ORDER BY start_date DESC LIMIT 5
    """, [code]).fetchall()

    print(f"\n{'='*50}")
    print(f"📌 {name} ({code})")
    print(f"  连板段 (最近5段):")
    for rid, sd, ed, bc in runs:
        print(f"    {sd}~{ed}  {bc}连板")

        # 龙虎榜席位命中
        lhb = conn.execute("""
            SELECT di.exalter, di.side, di.net_buy
            FROM dragon_tiger_inst di
            WHERE di.stock_code = ? AND di.trade_date >= ? AND di.trade_date <= ?
            ORDER BY di.trade_date, di.side
        """, [code, sd, ed]).fetchall()

        if lhb:
            # 拿全部 sanzu_seats 名单做模糊匹配
            all_seats = conn.execute("SELECT seat_name, full_name FROM sanzu_seats").fetchall()
            seats_hit = []
            for seat, side_val, nb in lhb:
                for sn, fn in all_seats:
                    match_key = fn if fn and fn in (seat or '') else (sn if sn and sn in (seat or '') else None)
                    if match_key:
                        seats_hit.append((seat, side_val, nb, sn))
                        break
            print(f"    上榜席位 {len(lhb)} 条, 命中三板组: {len(seats_hit)}")
            for s, sv, nb, ms in seats_hit:
                print(f"      🔴 {s} (匹配:{ms}) side={sv} net_buy={nb:.0f}")
        else:
            print(f"    无龙虎榜记录")

        # 首板日线形态
        first_bar = conn.execute("""
            SELECT open, high, low, close, pre_close, pct_chg, vol
            FROM daily_bars WHERE ts_code = ? AND trade_date = ?
        """, [code, sd]).fetchone()
        if first_bar:
            o, h, l, c, pc, pct, vol = first_bar
            # 一字板: open==close==high==low (或极近似)
            is_yizi = abs(h - l) / max(c, 0.01) < 0.005 if c else False
            # 快拉: 收盘=涨停价 但开盘远低于收盘
            is_kuaila = (c / pc >= 1.095) and (o / pc < 1.05) if pc else False
            pattern = "一字板" if is_yizi else ("90度快拉" if is_kuaila else "普通涨停")
            print(f"    首板日线: O={o:.2f} H={h:.2f} L={l:.2f} C={c:.2f} 涨幅={pct:.1f}% → {pattern}")

        # board_run_post 分类
        post = conn.execute("""
            SELECT mode, window_days, retrace_ratio, net_ret_pct, pattern
            FROM board_run_post WHERE run_id = ?
        """, [rid]).fetchall()
        for mode, wd, rr, nr, pat in post:
            rr_str = f"{rr:.1%}" if rr is not None else 'N/A'
            nr_str = f"{nr:.1f}%" if nr is not None else 'N/A'
            print(f"    后走势({mode} {wd}日): retrace={rr_str} net={nr_str} → {pat}")

print("\n\n=== 汇总 ===")
# 全局: sanzu_seats 覆盖了多少 limit_up_pool 的龙虎榜记录
coverage = conn.execute("""
    SELECT COUNT(DISTINCT dt.stock_code || dt.trade_date) as hits
    FROM dragon_tiger dt
    JOIN dragon_tiger_inst di ON di.trade_date = dt.trade_date AND di.stock_code = dt.stock_code
    JOIN sanzu_seats s ON di.exalter LIKE '%' || s.seat_name || '%'
""").fetchone()
print(f"三板组席位覆盖涨停日: {coverage[0]} 条记录")

db.close()
