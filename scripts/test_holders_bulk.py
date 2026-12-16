"""测试 tushare top10_holders 是否支持按period批量拉全市场"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import tushare as ts
from config import TUSHARE_TOKEN

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

for period in ['20241231', '20250630', '20250930']:
    try:
        df = pro.top10_holders(period=period, fields='ts_code,ann_date,period,holder_name,hold_ratio,hold_amount')
        print(f"period={period}: {len(df)} 行, 覆盖股票 {df['ts_code'].nunique() if not df.empty else 0} 只")
        if not df.empty:
            print(f"  列: {list(df.columns)}")
            print(df.head(3).to_string(index=False))
    except Exception as e:
        print(f"period={period} 失败: {type(e).__name__}: {e}")
    print("-"*50)
