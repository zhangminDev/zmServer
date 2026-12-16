import re
html = open('D:/workspace/zmServer/tools/tgb-cli/_page_2u7Ezgpt3Ui.html', encoding='utf-8', errors='replace').read()
for kw in ['id="reply"', "#reply", "davreplyID", 'class="reply', 'reply-item', 'replyList', 'zhibo', 'content-right-scroll']:
    i = html.find(kw)
    print(f'=== {kw} @ {i} ===')
    if i >= 0:
        print(html[i-120:i+300].replace('\n', ' ')[:420])
# 列出所有 class 名里含 reply/live/zibo/comment 的
print('=== class 候选 ===')
cls = set(re.findall(r'class="([^"]*(?:reply|live|zhibo|comment|content-right|floor)[^"]*)"', html, re.I))
for c in list(cls)[:40]:
    print(repr(c))
