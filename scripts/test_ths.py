"""测试 tushare 同花顺概念接口"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import tushare as ts
from config import TUSHARE_TOKEN

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

# 1. 获取同花顺概念列表
print("=== ths_index (概念类型) ===")
try:
    df = pro.ths_index(exchange='A', type='N')  # N=概念
    print(f"同花顺概念数: {len(df)}")
    if not df.empty:
        print(f"列: {list(df.columns)}")
        print(df.head(10).to_string(index=False))
except Exception as e:
    print(f"失败: {e}")

# 2. 拉一个概念的成分股
print("\n=== ths_member (概念成分股) ===")
try:
    if not df.empty:
        test_code = df.iloc[0]['ts_code']
        test_name = df.iloc[0]['name']
        print(f"测试: {test_name} ({test_code})")
        members = pro.ths_member(ts_code=test_code)
        print(f"成分股数: {len(members)}")
        if not members.empty:
            print(f"列: {list(members.columns)}")
            print(members.head(5).to_string(index=False))
except Exception as e:
    print(f"失败: {e}")
