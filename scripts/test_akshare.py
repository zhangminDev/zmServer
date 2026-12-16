"""测试 akshare 1.20.78 可用接口"""
import akshare as ak
import time

print(f"akshare version: {ak.__version__}")

# 1. 交易日历(新版函数名)
try:
    df = ak.calendar_trade_date_hist_sina()
    print(f"交易日历: {len(df)} 条, 列: {list(df.columns)}, 最新: {df.iloc[-1, 0]}")
except Exception as e:
    print(f"calendar_trade_date_hist_sina 失败: {e}")
    # 试旧名
    try:
        df = ak.tool_trade_date_hist_sina()
        print(f"tool_trade_date_hist_sina OK: {len(df)}")
    except Exception as e2:
        print(f"旧名也失败: {e2}")

time.sleep(1)

# 2. 涨停池 - 试几个不同日期
print("\n--- 涨停池测试 ---")
for dt in ["20261212", "20250115", "20240115", "20230103", "20200203"]:
    try:
        zt = ak.stock_zt_pool_em(date=dt)
        if zt is not None and not zt.empty:
            print(f"  {dt}: {len(zt)} 只涨停, 列={list(zt.columns[:5])}...")
        else:
            print(f"  {dt}: 空数据 (非交易日或接口不返回)")
    except Exception as e:
        print(f"  {dt}: 失败 - {e}")
    time.sleep(0.5)

# 3. 十大股东(正确参数)
print("\n--- 十大股东 ---")
try:
    # 试不同接口
    holders = ak.stock_main_stock_holder(stock="603960")
    print(f"stock_main_stock_holder OK: {len(holders)} rows")
except TypeError as e:
    print(f"参数错误: {e}")
    try:
        import inspect
        sig = inspect.signature(ak.stock_main_stock_holder)
        print(f"  正确签名: {sig}")
    except: pass
except Exception as e:
    print(f"失败: {e}")

# 4. 概念板块列表
print("\n--- 概念板块 ---")
try:
    concepts = ak.stock_board_concept_name_em()
    print(f"概念板块数: {len(concepts)}, 示例: {concepts.iloc[0].to_dict()}")
except Exception as e:
    print(f"概念板块失败: {e}")

print("\n=== DONE ===")
