import re
html = open('D:/workspace/zmServer/tools/tgb-cli/_replymod.html', encoding='utf-8', errors='replace').read()
# 切出第一个 <div class="blogReply"> 到下一个 blogReply 之前
starts = [m.start() for m in re.finditer(r'class="blogReply"', html)]
print('blogReply 块数', len(starts))
blk = html[starts[0]: starts[1]] if len(starts) > 1 else html[starts[0]:starts[0]+1500]
print('=== 完整块1 ===')
print(re.sub(r'\s+', ' ', blk)[:1600])
print('\n=== 块2 ===')
blk2 = html[starts[1]: starts[2]]
print(re.sub(r'\s+', ' ', blk2)[:1200])
