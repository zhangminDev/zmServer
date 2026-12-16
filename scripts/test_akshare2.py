"""排查 akshare 涨停池历史数据"""
import akshare as ak
import time

# 试今天和最近日期
test_dates = ["20261215", "20261214", "20261213", "20261211", "20261210"]
print("=== stock_zt_pool_em 逐日测试 ===")
for dt in test_dates:
    try:
        zt = ak.stock_zt_pool_em(date=dt)
        if zt is not None and not zt.empty:
            print(f"  {dt}: {len(zt)} 只, 列名={list(zt.columns)}")
            if dt == test_dates[0]:
                print(f"    示例行: {zt.iloc[0].to_dict()}")
        else:
            print(f"  {dt}: None or empty (shape={zt.shape if zt is not None else 'None'})")
    except Exception as e:
        print(f"  {dt}: ERROR - {type(e).__name__}: {e}")
    time.sleep(1)

# 不带date参数
print("\n=== 无date参数(默认当天) ===")
try:
    zt = ak.stock_zt_pool_em()
    print(f"当天涨停: {len(zt)} 只")
    if not zt.empty:
        print(f"  列名: {list(zt.columns)}")
except Exception as e:
    print(f"失败: {e}")

# 试涨停其他接口
print("\n=== 其他涨停相关接口 ===")
try:
    funcs = [f for f in dir(ak) if 'zt' in f.lower() or 'limit' in f.lower()]
    print(f"含zt/limit的函数: {funcs[:20]}")
except: pass

# 十大股东测试
print("\n=== 十大股东 ===")
try:
    holders = ak.stock_main_stock_holder(symbol="603960")
    print(f"OK: {len(holders)} rows, 列={list(holders.columns)}")
    if not holders.empty:
        print(f"  第一行: {holders.iloc[0].to_dict()}")
except Exception as e:
    print(f"失败: {e}")
