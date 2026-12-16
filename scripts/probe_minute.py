"""实测分钟线数据源的历史回溯深度"""
import akshare as ak
import pandas as pd

print("=== akshare 东财分钟线 stock_zh_a_hist_min_em ===")
# 1分钟, 试图拉很久以前
for period in ['1', '5']:
    try:
        df = ak.stock_zh_a_hist_min_em(symbol='603960', period=period, adjust='',
                                       start_date='2020-01-01 09:30:00',
                                       end_date='2026-12-15 15:00:00')
        if df is not None and not df.empty:
            print(f"  period={period}min: 返回 {len(df)} 行, 最早={df.iloc[0,0]}, 最晚={df.iloc[-1,0]}")
            print(f"    列: {list(df.columns)}")
        else:
            print(f"  period={period}min: 空")
    except Exception as e:
        print(f"  period={period}min 失败: {type(e).__name__}: {e}")

# 看看只按最近的方式（不传历史start）默认能给多少
print("\n=== 默认(近期)1分钟 ===")
try:
    df = ak.stock_zh_a_hist_min_em(symbol='603960', period='1')
    print(f"  {len(df)} 行, 最早={df.iloc[0,0]}, 最晚={df.iloc[-1,0]}")
except Exception as e:
    print(f"  失败: {e}")

print("\n=== 默认 5分钟 ===")
try:
    df = ak.stock_zh_a_hist_min_em(symbol='603960', period='5')
    print(f"  {len(df)} 行, 最早={df.iloc[0,0]}, 最晚={df.iloc[-1,0]}")
except Exception as e:
    print(f"  失败: {e}")
