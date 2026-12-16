"""攻克回复翻页(尽量匿名) + 找 loadmore 端点"""
import sys, re, json
sys.stdout.reconfigure(encoding='utf-8')
import urllib.request, ssl
from bs4 import BeautifulSoup

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36'

def fetch(u, data=None, xhr=False):
    h = {'User-Agent': UA, 'Referer': 'https://www.tgb.cn/a/2xy25NYlp38'}
    if xhr: h['X-Requested-With'] = 'XMLHttpRequest'
    if data: h['Content-Type'] = 'application/x-www-form-urlencoded'
    req = urllib.request.Request(u, headers=h, data=data.encode() if data else None)
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        return r.read().decode('utf-8', 'ignore')

# 1) 从详情页源码里扒 loadmore/comment 分页 JS
h = fetch('https://www.tgb.cn/a/2xy25NYlp38')
print("== 页面里 comment/reply 相关 URL 模板 ==")
for m in sorted(set(re.findall(r'["\'(]([/\w:\-.]*tgb\.cn)?/(user|new|a)/[\w/\-]*(?:comment|reply|replay|more|floor|list)[\w/\-]*', h)))[:20]:
    print("  ", m)
for kw in ['loadMore', 'loadmore', 'moreComment', 'getReply', 'commentList', 'pageIndex', 'curPage', 'totalPage']:
    i = h.find(kw)
    if i != -1:
        print(f"  [{kw}] ...{re.sub(chr(92)+'s+',' ',h[i-50:i+70])}...")

# 2) 直接试翻页 URL
print("\n== 试回复翻页URL ==")
for u in ['https://www.tgb.cn/a/2xy25NYlp38?page=2',
          'https://www.tgb.cn/a/2xy25NYlp38-2',
          'https://www.tgb.cn/user/topic/comment?topicId=2xy25NYlp38&page=2']:
    try:
        r = fetch(u, xhr=True)
        soup = BeautifulSoup(r, 'html.parser')
        n = len(soup.select('.comment-data'))
        print(f"  len={len(r):7d} comment块={n}  {u[:70]}")
    except Exception as e:
        print(f"  ERR {u[:70]} {str(e)[:50]}")
