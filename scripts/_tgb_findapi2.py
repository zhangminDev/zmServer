import re, subprocess, shutil, os
html = open('D:/workspace/zmServer/tools/tgb-cli/_page_2u7Ezgpt3Ui.html', encoding='utf-8', errors='replace').read()
print('=== url: 片段 ===')
for m in re.findall(r'url\s*:\s*[\'"]([^\'"]+)[\'"]', html):
    print(m)
print('=== topic/ 路径 ===')
for m in set(re.findall(r'[\'"](/?[A-Za-z0-9_./]*topic[A-Za-z0-9_./]*)[\'"]', html, re.I)):
    if len(m) < 120: print(m)
print('=== ajax/getJSON/getScript 目标 ===')
for m in set(re.findall(r'(?:\$\.get|\$\.post|getJSON|ajax|load)\s*\(\s*[\'"]([^\'"]+)[\'"]', html)):
    print(m)

# 抓 viewTopic.js 找回复分页接口
BUN = shutil.which('bun')
cwd = 'D:/workspace/zmServer/tools/tgb-cli'
ts = 'const r=await fetch("https://js.tgb.cn/res/js/topic/viewTopic.js");const t=await r.text();await Bun.write(process.argv[2],t);console.log("len",t.length);'
open(cwd + '/_grabjs.ts', 'w', encoding='utf-8').write(ts)
p = subprocess.run([BUN, 'run', '_grabjs.ts', cwd + '/_viewTopic.js'], cwd=cwd, capture_output=True, env=dict(os.environ))
print('viewTopic.js:', p.stdout.decode(), p.stderr.decode()[:150])
js = open(cwd + '/_viewTopic.js', encoding='utf-8', errors='replace').read()
print('=== js 内 url ===')
for m in set(re.findall(r'[\'"]([^\'"]*(?:topic|reply|comment|Roll|live|More|List)[^\'"]*)[\'"]', js, re.I)):
    if '/' in m and len(m) < 120:
        print(m)
