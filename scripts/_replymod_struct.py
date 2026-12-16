import re
html = open('D:/workspace/zmServer/tools/tgb-cli/_replymod.html', encoding='utf-8', errors='replace').read()
# 定位第一条"跟帖"附近,打印结构
i = html.find('跟帖')
print('=== 首个跟帖上下文 ===')
print(re.sub(r'\s+', ' ', html[i-600:i+700]))
print('\n=== 含 /a/ 的锚点样本 ===')
for m in re.findall(r'<a[^>]*href="/a/[^"]*"[^>]*>', html)[:6]:
    print(re.sub(r'\s+', ' ', m)[:200])
print('\n=== 可能的列表容器 class ===')
for c in set(re.findall(r'class="([^"]*(?:list|item|reply|blog|mod|cont|txt|time)[^"]*)"', html, re.I)):
    if len(c) < 60:
        print(repr(c), html.count('class="%s"' % c))
