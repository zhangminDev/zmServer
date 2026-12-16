import re
html = open('D:/workspace/zmServer/tools/tgb-cli/_page_2u7Ezgpt3Ui.html', encoding='utf-8', errors='replace').read()
# 找所有 url / api / action / ajax 片段
pats = [r'["\'][^"\']*(?:roll|zhibo|reply|comment|floor|getReply|listRepl|topicRepl|/api/|action=)[^"\']*["\']']
for pt in pats:
    for m in set(re.findall(pt, html, re.I)):
        if len(m) < 200:
            print(m)
print('--- script src ---')
for m in re.findall(r'<script[^>]*src="([^"]+)"', html):
    print(m)
print('--- 含 roll 的行 ---')
for line in html.splitlines():
    if 'roll' in line.lower() and len(line) < 300:
        print(line.strip()[:280])
