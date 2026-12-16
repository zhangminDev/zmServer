import os, re, subprocess, shutil, sys
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
CLI = 'D:/workspace/zmServer/tools/tgb-cli'
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
ck = open('D:/workspace/zmServer/data_store/tgb_raw/ck.txt', encoding='utf-8').read().strip()
os.environ['TGB_COOKIE'] = ck
env = dict(os.environ)
env['GURL'] = 'https://www.tgb.cn/user/blog/moreTopic?userID=5894557&pageNo=2'
env['GREF'] = 'https://www.tgb.cn/blog/5894557'
env['GOUT'] = CLI + '/_pp2.html'
subprocess.run([BUN, 'run', '_grab3.ts'], cwd=CLI, capture_output=True, env=env)
h = open(env['GOUT'], encoding='utf-8', errors='replace').read()
print('len=', len(h))
# 找第一个 /a/ 位置,打印上下文
m = re.search(r'/a/([A-Za-z0-9]+)', h)
s = m.start()
print('\n===== 首个/a/上下文 =====')
print(h[s - 400: s + 700])
# 统计可能出现的块级 class
print('\n===== 出现频次较高的class =====')
from collections import Counter
cls = Counter(re.findall(r'class="([^"]+)"', h))
for c, n in cls.most_common(25):
    print(f'  {n:4d}  {c}')
