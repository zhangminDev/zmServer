"""
数据库初始化脚本
运行: python scripts/init_db.py
"""
import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from loguru import logger
from src.data.db import DatabaseManager


def main():
    print("=" * 50)
    print("  ZM Server - 数据库初始化")
    print("=" * 50)

    db = DatabaseManager()
    db.init_tables()

    # 显示统计
    stats = db.get_stats()
    print("\n表创建完成，当前数据量:")
    for table, count in stats.items():
        if table != 'latest_trade_date':
            print(f"  {table}: {count} 条")

    print("\n下一步: 运行 python scripts/fetch_history.py 拉取历史数据")
    db.close()


if __name__ == "__main__":
    main()
