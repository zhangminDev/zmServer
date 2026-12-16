"""
历史涨停数据全量拉取脚本
运行: python scripts/fetch_history.py --start 20210101
      python scripts/fetch_history.py --start 20210101 --end 20261214
      python scripts/fetch_history.py --update  (增量更新到今天)
"""
import argparse
import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from loguru import logger
from src.data.db import DatabaseManager
from src.data.collector import LimitUpCollector
from src.data.stock_info import StockInfoCollector
from src.data.concept import ConceptCollector


def setup_logger(log_dir: str = None):
    """配置日志输出"""
    if log_dir is None:
        log_dir = str(Path(__file__).parent.parent / "logs")
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    logger.add(
        f"{log_dir}/fetch_{{time:YYYYMMDD}}.log",
        rotation="10 MB",
        retention="30 days",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {message}"
    )


def main():
    parser = argparse.ArgumentParser(description="涨停历史数据采集")
    parser.add_argument("--start", default="20210101", help="起始日期 (YYYYMMDD)")
    parser.add_argument("--end", default=None, help="结束日期 (YYYYMMDD)，默认今天")
    parser.add_argument("--update", action="store_true", help="增量更新模式")
    parser.add_argument("--init-stock", action="store_true", help="同时初始化股票属性")
    parser.add_argument("--init-concept", action="store_true", help="同时构建概念映射")
    args = parser.parse_args()

    setup_logger()

    print("=" * 50)
    print("  ZM Server - 涨停数据采集")
    print("=" * 50)

    # 连接数据库
    db = DatabaseManager()

    # 检查表是否存在
    try:
        db.conn.execute("SELECT 1 FROM limit_up_pool LIMIT 1")
    except Exception:
        print("数据库表尚未创建，正在初始化...")
        db.init_tables()
        print("表初始化完成\n")

    # 创建采集器
    collector = LimitUpCollector(db)

    if args.update:
        # 增量更新模式
        print("模式: 增量更新")
        print(f"当前最新日期: {db.get_latest_trade_date() or '无'}")
        print()
        collector.incremental_update()
    else:
        # 全量历史拉取模式
        print(f"模式: 全量历史拉取")
        print(f"时间范围: {args.start} ~ {args.end or '今天'}")
        print(f"数据源: {'tushare Pro' if collector._ts_pro else 'akshare (仅当日)'}")
        print()
        print("提示: 首次全量拉取耗时较长(约2-4小时)，中断后重新运行会自动续传")
        print()

        confirm = input("确认开始采集? (y/n): ").strip().lower()
        if confirm != 'y':
            print("已取消")
            return

        collector.fetch_history(start_date=args.start, end_date=args.end)

    # 可选：初始化股票属性
    if args.init_stock:
        print("\n--- 初始化股票属性 ---")
        stock_collector = StockInfoCollector(db)
        stock_collector.batch_update_stock_info()
        print("股票属性初始化完成")

    # 可选：构建概念映射
    if args.init_concept:
        print("\n--- 构建概念映射 ---")
        concept_collector = ConceptCollector(db)
        concept_collector.build_stock_concept_map()
        print("概念映射构建完成")

    # 最终统计
    print("\n" + "=" * 50)
    stats = db.get_stats()
    print("数据库统计:")
    for table, count in stats.items():
        if table != 'latest_trade_date':
            print(f"  {table}: {count} 条")
    if stats.get('latest_trade_date'):
        print(f"  最新交易日: {stats['latest_trade_date']}")
    print("=" * 50)

    db.close()


if __name__ == "__main__":
    main()
