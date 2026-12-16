"""全量历史数据拉取 - 后台运行版"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.db import DatabaseManager
from src.data.collector import LimitUpCollector
from loguru import logger

# 配置日志文件
logger.add(
    str(Path(__file__).parent.parent / "logs" / "fetch_full.log"),
    rotation="50 MB",
    retention="60 days",
    level="INFO",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {message}"
)

def main():
    print("启动全量历史数据拉取: 2020-01-01 ~ 今天")
    print("日志输出: logs/fetch_full.log")
    print("中断后重新运行本脚本会自动续传")
    print()

    db = DatabaseManager()
    collector = LimitUpCollector(db)

    # 拉取涨停 + 炸板数据
    collector.fetch_history(start_date="20200101")

    # 输出统计
    stats = db.get_stats()
    print("\n采集完成，数据库统计:")
    for k, v in stats.items():
        print(f"  {k}: {v}")

    db.close()

if __name__ == "__main__":
    main()
