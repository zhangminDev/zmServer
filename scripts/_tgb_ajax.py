import re
html = open('D:/workspace/zmServer/tools/tgb-cli/_page_2u7Ezgpt3Ui.html', encoding='utf-8', errors='replace').read()
# 抓每个 $.ajax / $.post / $.get 的 url 与 data 上下文
for m in re.finditer(r'\$\.(?:ajax|post|get|getJSON)\s*\(', html):
    seg = html[m.start():m.start()+260].replace('\n', ' ')
    seg = re.sub(r'\s+', ' ', seg)
    print('>>>', seg[:250])
    print()
print('=== 含 Reply/reply 的字符串字面量 ===')
for m in set(re.findall(r'["\']([^"\']{2,80}[Rr]eply[^"\']{0,80})["\']', html)):
    print(repr(m))
