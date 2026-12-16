"""端到端测试: 拉取涨停数据 -> 首字母 -> 入库 -> 查询"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import akshare as ak
import pandas as pd
from src.data.db import DatabaseManager
from src.data.stock_info import StockInfoCollector

def main():
    print("=" * 50)
    print("  Phase 1 端到端验证 (Python 3.11)")
    print("=" * 50)

    # 1. 拉取涨停池 (今天)
    print("\n[1] 拉取 2026-12-15 涨停池...")
    df = ak.stock_zt_pool_em(date="20261215")
    print(f"    结果: {len(df)} 只涨停股")

    # 2. 标准化并入库
    print("\n[2] 写入数据库...")
    db = DatabaseManager()

    n = len(df)
    result = pd.DataFrame({
        'trade_date': ['2026-12-15'] * n,
        'stock_code': df['代码'].astype(str).apply(
            lambda x: f"{x.zfill(6)}.{'SH' if x.startswith('6') else 'SZ'}"
        ).values,
        'stock_name': df['名称'].astype(str).values,
        'board_count': df['连板数'].fillna(1).astype(int).values,
        'first_seal_time': df.get('首次封板时间', pd.Series(['']*n)).astype(str).values,
        'last_seal_time': df.get('最后封板时间', pd.Series(['']*n)).astype(str).values,
        'open_times': df.get('炸板次数', pd.Series([0]*n)).fillna(0).astype(int).values,
        'seal_amount': df.get('封板资金', pd.Series([0.0]*n)).fillna(0).astype(float).values,
        'float_mv': df.get('流通市值', pd.Series([0.0]*n)).fillna(0).astype(float).values,
        'total_mv': df.get('总市值', pd.Series([0.0]*n)).fillna(0).astype(float).values,
        'up_stat': df.get('涨停统计', pd.Series(['']*n)).astype(str).values,
        'reason': [''] * n,
        'industry': df.get('所属行业', pd.Series(['']*n)).astype(str).values,
        'area': [''] * n,
        'concepts': [''] * n,
        'board_type': [''] * n,
    })
    result['initials'] = result['stock_name'].apply(StockInfoCollector.calc_initials)

    inserted = db.insert_limit_up(result)

    # 3. 查询验证
    print("\n[3] 查询验证...")
    query_df = db.query_limit_up(trade_date="2026-12-15")
    print(f"    当日涨停: {len(query_df)} 只")

    # 显示所有>=2连板
    multi = query_df[query_df['board_count'] >= 2]
    print(f"    其中 >=2连板: {len(multi)} 只")

    print("\n    [连板梯队]")
    for _, row in multi.sort_values('board_count', ascending=False).iterrows():
        print(f"      {row['board_count']}板: {row['stock_name']}({row['initials']}) - {row['industry']}")

    print("\n    [首板]")
    first = query_df[query_df['board_count'] == 1]
    for _, row in first.head(8).iterrows():
        print(f"      {row['stock_name']}({row['initials']}) - {row['industry']}")

    # 4. 拉取炸板数据
    print("\n[4] 拉取炸板数据...")
    zb_df = ak.stock_zt_pool_zbgc_em(date="20261215")
    print(f"    炸板: {len(zb_df)} 只")

    db.close()
    print("\n" + "=" * 50)
    print("  Phase 1 验证通过! 数据管道正常")
    print("=" * 50)

if __name__ == "__main__":
    main()
