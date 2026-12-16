"""调试: 测试akshare涨停接口可用性"""
import akshare as ak
import pandas as pd
from datetime import datetime, timedelta

print(f"当前时间: {datetime.now()}")
print(f"akshare版本: {ak.__version__}")

# 尝试不同方式调用
dates_to_try = []
for i in range(7):
    d = datetime.now() - timedelta(days=i)
    if d.weekday() < 5:  # 工作日
        dates_to_try.append(d.strftime("%Y%m%d"))

print(f"\n尝试日期: {dates_to_try}")

for date_str in dates_to_try:
    try:
        df = ak.stock_zt_pool_em(date=date_str)
        if df is not None and not df.empty:
            print(f"\n[成功] 日期 {date_str}: {len(df)} 只涨停股")
            print(f"  列名: {list(df.columns)}")
            print(f"\n  前5条:")
            show_cols = [c for c in ['代码','名称','连板数','涨停统计','封板资金','所属行业'] if c in df.columns]
            if show_cols:
                print(df[show_cols].head().to_string(index=False))
            else:
                print(df.head().to_string(index=False))
            break
        else:
            print(f"  {date_str}: 空数据")
    except Exception as e:
        print(f"  {date_str}: 错误 - {type(e).__name__}: {e}")
else:
    print("\n所有日期均无数据，尝试不带参数调用...")
    try:
        df = ak.stock_zt_pool_em()
        if df is not None and not df.empty:
            print(f"[成功] 当日涨停池: {len(df)} 只")
            print(f"  列名: {list(df.columns)}")
            show_cols = [c for c in ['代码','名称','连板数'] if c in df.columns]
            if show_cols:
                print(df[show_cols].head().to_string(index=False))
        else:
            print("  当日也无数据（可能是休市时间）")
    except Exception as e:
        print(f"  失败: {e}")
