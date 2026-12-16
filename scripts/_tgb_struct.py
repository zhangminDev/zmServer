"""单条回复块内部结构"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
import urllib.request, ssl
from bs4 import BeautifulSoup

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
HDR = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36'}
req = urllib.request.Request('https://www.tgb.cn/a/2xy25NYlp38', headers=HDR)
h = urllib.request.urlopen(req, timeout=20, context=ctx).read().decode('utf-8', 'ignore')

soup = BeautifulSoup(h, 'html.parser')
lst = soup.select_one('.comment-lists.list-reply')
blocks = lst.select('.comment-data') if lst else []
print("回复块数:", len(blocks))
for b in blocks[:2]:
    print("=" * 40, "class=", b.get('class'))
    # 后代标签骨架 + 文本长度
    for e in b.find_all(True)[:18]:
        txt = e.get_text(strip=True)
        snippet = (txt[:16] + '…') if len(txt) > 16 else txt
        print(f"  <{e.name} class={e.get('class')} href={e.get('href')}> {snippet}")
