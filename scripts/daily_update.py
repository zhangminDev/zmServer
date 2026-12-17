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

    # 输出统计
    stats = db.get_stats()
    print(f"更新完成 - 涨停总计: {stats.get('limit_up_pool', 0)} 条, "
          f"断板总计: {stats.get('broken_board', 0)} 条, "
          f"最新日期: {stats.get('latest_trade_date', '无')}")
    print(fetch_index.latest_snapshot(db))

    db.close()


if __name__ == "__main__":
    main()
