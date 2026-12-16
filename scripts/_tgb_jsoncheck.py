import sys, os, json, glob
sys.stdout.reconfigure(encoding='utf-8')
d = 'D:/workspace/zmServer/data_store/tgb_raw'
for f in glob.glob(d + '/*.json'):
    sz = os.path.getsize(f)
    print(f"\n{os.path.basename(f)}  size={sz}")
    if sz == 0:
        print("  (空文件)"); continue
    raw = open(f, encoding='utf-8-sig').read().strip()
    # 截取纯 JSON(可能混入日志行)
    start = raw.find('{'); sarr = raw.find('[')
    if sarr != -1 and (start == -1 or sarr < start):
        start = sarr
    try:
        j = json.loads(raw[start:])
    except Exception as e:
        print("  非纯JSON:", e, " head:", repr(raw[:120])); continue
    def walk(o, p='', depth=0):
        if depth > 2: return
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(v, (list, dict)):
                    print(f"  {p}{k}: {type(v).__name__}[{len(v)}]"); walk(v, p + '  ', depth+1)
                else:
                    print(f"  {p}{k} = {str(v)[:30]}")
        elif isinstance(o, list) and o:
            print(f"  {p}[0] of {len(o)}:")
            walk(o[0], p + '  ', depth+1)
    walk(j)
