"""测试 tushare top10_holders 分页能力 + 最新报告期"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import tushare as ts
from config import TUSHARE_TOKEN

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

# 1. 探测最新可用报告期
print("=== 探测报告期 ===")
for period in ['20260930', '20260630', '20260331', '20251231']:
    try:
        df = pro.top10_holders(period=period, fields='ts_code,holder_name')
        print(f"  {period}: {len(df)} 行, {df['ts_code'].nunique() if not df.empty else 0} 只")
    except Exception as e:
        print(f"  {period}: 失败 {e}")

# 2. 测试 offset 分页
print("\n=== 测试 offset 分页 (period=20260930) ===")
try:
    df1 = pro.top10_holders(period='20260930', offset=0, fields='ts_code,holder_name')
    codes1 = set(df1['ts_code'])
    print(f"  offset=0: {len(df1)} 行, {len(codes1)} 只")
    df2 = pro.top10_holders(period='20260930', offset=6000, fields='ts_code,holder_name')
    codes2 = set(df2['ts_code'])
    print(f"  offset=6000: {len(df2)} 行, {len(codes2)} 只")
    print(f"  两批股票重叠数: {len(codes1 & codes2)}  (若offset生效应接近0或为整股边界)")
    df3 = pro.top10_holders(period='20260930', offset=12000, fields='ts_code,holder_name')
    print(f"  offset=12000: {len(df3)} 行, {df3['ts_code'].nunique() if not df3.empty else 0} 只")
except Exception as e:
    print(f"  offset 不支持或报错: {type(e).__name__}: {e}")
