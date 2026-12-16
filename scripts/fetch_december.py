"""
fetch_december.py — 补采 2026-12-01 至今的涨停/炸板数据
(用户后续验证专用,不参与模型训练)
执行完成后自动跑 fetch_dragon_tiger 和 fetch_daily 补齐关联表
"""
import sys
import time
from datetime import datetime
sys.path.insert(0, 'D:/workspace/zmServer')
sys.stdout.reconfigure(encoding='utf-8')

from src.data.db import DatabaseManager
from src.data.collector import LimitUpCollector


def main():
    db = DatabaseManager()
    collector = LimitUpCollector(db)
    conn = db.conn

    # 目标区间
    start = '20261201'
    end = datetime.now().strftime('%Y%m%d')

    # 交易日
    dates = collector._get_trade_date_list(start, end)
    if not dates:
        dates = collector._generate_workdays(start, end)
    print(f"目标区间 {start}~{end}, 交易日 {len(dates)}: {dates}")

    # 已有数据日期
    have = set(r[0] for r in conn.execute(
        f"SELECT DISTINCT trade_date FROM limit_up_pool WHERE trade_date >= '{start}'"
    ).fetchall())
    todo = [d for d in dates if d not in have]
    print(f"已有 {len(have)} 天, 待采 {len(todo)} 天")

    total_zt = total_broken = 0
    for d in todo:
        try:
            zt = collector.fetch_limit_up_by_tushare(d)
            if not zt.empty:
                n = db.insert_limit_up(zt)
                total_zt += n
                print(f"  {d} 涨停 +{n}")

            bk = collector.fetch_broken_by_tushare(d)
            if not bk.empty:
                n = db.insert_broken(bk)
                total_broken += n
                print(f"  {d} 炸板 +{n}")

            db.update_sync_state("limit_up", d, total_zt + total_broken)
            time.sleep(0.3)
        except Exception as e:
            print(f"  {d} 失败: {e}")

    print(f"\n[OK] 涨停+{total_zt} 炸板+{total_broken}")

    # 验证
    rows = conn.execute(f"""
        SELECT trade_date, COUNT(*) FROM limit_up_pool 
        WHERE trade_date >= '{start}' GROUP BY trade_date ORDER BY trade_date
    """).fetchall()
    print("\n=== 12月涨停池 ===")
    for r in rows:
        print(f"  {r[0]}: {r[1]}")

    db.close()


if __name__ == '__main__':
    main()
