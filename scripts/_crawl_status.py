import os, time, re
p = 'D:/workspace/zmServer/tools/tgb-cli/_page.html'
l = 'D:/workspace/zmServer/data_store/tgb_raw/full_backfill.log'
now = time.time()
for f, tag in [(p, 'page.html'), (l, 'log')]:
    if os.path.exists(f):
        age = now - os.path.getmtime(f)
        print(f'{tag}: size={os.path.getsize(f)} 修改于{age:.0f}秒前')
    else:
        print(f'{tag}: 不存在')
if os.path.exists(p):
    h = open(p, encoding='utf-8', errors='replace').read()
    d = re.findall(r'blogReply-date">([\d-]+ [\d:]+)', h)
    if d:
        print(f'当前页 {len(d)}条 首{d[0]} 末{d[-1]}')
