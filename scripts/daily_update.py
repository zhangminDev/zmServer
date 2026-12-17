"""
每日增量更新脚本（供crontab调用）
运行: python scripts/daily_update.py
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from loguru import logger
from src.data.db import DatabaseManager
from src.data.collector import LimitUpCollector
import fetch_index
import fetch_min


def main():
    """每日数据更新主流程"""
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 开始每日数据更新...")

    db = DatabaseManager()
    collector = LimitUpCollector(db)

    # 1) 增量更新涨停/断板数据
    collector.incremental_update()

    # 2) 增量更新大盘指数(上证/深成/创业板), 复用同一连接
    try:
        fetch_index.update_index(db)
    except Exception as e:
        print(f"指数更新失败(不影响涨停数据): {e}")

    # 3) 抓取当日涨停/炸板票的5分钟分时(akshare/东财, 向前累积; 失败不影响主流程)
    try:
        latest = db.get_stats().get('latest_trade_date')
        if latest:
            fetch_min.fetch_day(db, trade_date=str(latest).replace('-', ''))
    except Exception as e:
        print(f"分时采集失败(不影响主数据): {e}")

    # 输出统计
    stats = db.get_stats()
    print(f"更新完成 - 涨停总计: {stats.get('limit_up_pool', 0)} 条, "
          f"断板总计: {stats.get('broken_board', 0)} 条, "
          f"最新日期: {stats.get('latest_trade_date', '无')}")
    print(fetch_index.latest_snapshot(db))

    db.close()


if __name__ == "__main__":
    main()
