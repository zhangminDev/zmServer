import re
html = open('D:/workspace/zmServer/tools/tgb-cli/_page_2u7Ezgpt3Ui.html', encoding='utf-8', errors='replace').read()
print('=== 隐藏input ===')
for m in re.findall(r'<input[^>]*id="([^"]+)"[^>]*>', html):
    pass
for m in re.finditer(r'<input[^>]*>', html):
    tag = re.sub(r'\s+', ' ', m.group(0))
    if len(tag) < 160:
        print(tag)
print('=== topicID 赋值 ===')
for m in set(re.findall(r'(?:topicID|topicId|tid|TOPIC_ID)\s*[:=]\s*["\']?(\d{4,})', html)):
    print('num topicID =', m)
print('=== live/roll/news 相关字符串 ===')
for m in set(re.findall(r'["\'](/[^"\']{2,90}(?:live|roll|news|Reply|reply)[^"\']{0,60})["\']', html)):
    print(m)
print('=== require / define 模块路径 ===')
for m in set(re.findall(r'["\']([^"\']*(?:livenews|liveNews|roll|viewTopic)[^"\']*)["\']', html, re.I)):
    if len(m) < 120: print(m)
