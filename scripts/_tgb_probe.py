"""探测淘股吧可达性与页面结构"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
import urllib.request, ssl

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
HDR = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                     '(KHTML, like Gecko) Chrome/120.0 Safari/537.36'}

urls = [
    'https://www.taoguba.com.cn/',
    'https://www.taoguba.com.cn/searchList?keyWord=%E5%BB%B6%E8%BE%B9%E5%88%BA%E5%AE%A2',
]
for u in urls:
    try:
        req = urllib.request.Request(u, headers=HDR)
        with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
            body = r.read()
            print(f"OK  {r.status}  len={len(body)}  {u}")
            txt = body[:600].decode('utf-8', 'ignore')
            print("  head:", txt.replace('\n', ' ')[:300])
    except Exception as e:
        print(f"ERR {u}  ->  {type(e).__name__}: {e}")
