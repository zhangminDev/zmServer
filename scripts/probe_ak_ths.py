"""搜索 akshare 中所有可能含涨停原因/最强风口的接口"""
import akshare as ak

print(f"akshare version: {ak.__version__}")

# 搜索所有含相关关键词的函数
keywords = ['zt', 'zhangting', 'limit_up', 'fengkou', 'strong', 'theme']
fns = set()
for name in dir(ak):
    if name.startswith('_'):
        continue
    lower = name.lower()
    for kw in keywords:
        if kw in lower:
            fns.add(name)
            break
print(f"\n=== 涨停相关函数 ({len(fns)} 个) ===")
for f in sorted(fns):
    print(f"  {f}")

# 直接看几个可能的候选
print("\n=== 候选接口签名 ===")
for name in sorted(fns):
    try:
        fn = getattr(ak, name)
        doc = (fn.__doc__ or '')[:100].strip()
        print(f"  {name}: {doc}")
    except Exception:
        pass
