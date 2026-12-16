"""
淘股吧语料采集器 (Phase 3 语料层)
抓取指定用户的 主贴正文 + 跟帖回复(含上下文), 存入 DuckDB: tgb_post / tgb_reply。

用法:
  python tgb_corpus.py                 # 匿名: 抓配置里每位用户第1页主贴(约31条)+全部回复
  python tgb_corpus.py --cookie FILE   # 带登录态: 额外翻页取全量历史
说明: 内容版权归淘股吧及原作者, 仅供个人研究/模型训练本地使用, 不对外分发。
"""
import sys, time, re, argparse, pathlib
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
import urllib.request, urllib.parse, ssl
from bs4 import BeautifulSoup
from src.data.db import DatabaseManager

CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0 Safari/537.36')
DELAY = 0.6          # 礼貌间隔
BASE = 'https://www.tgb.cn'

# ── 目标用户 (blog id 已确认的先用; 其余待 Cookie 搜索或用户补 URL) ──
USERS = {
    '延边刺客': {'blog': 5894557},
    # '臧曜': {'blog': None}, '季韭': {'blog': None},
    # '布布路': {'blog': None}, '秋秋Q': {'blog': None},
}

_conn = DatabaseManager().conn


def ensure_schema():
    _conn.execute("""
        CREATE TABLE IF NOT EXISTS tgb_post(
            post_code VARCHAR PRIMARY KEY, author_id BIGINT, author_name VARCHAR,
            title VARCHAR, post_mmdd VARCHAR, url VARCHAR, content VARCHAR,
            n_reply INT, crawl_time TIMESTAMP)""")
    _conn.execute("""
        CREATE SEQUENCE IF NOT EXISTS seq_tgb_reply""")
    _conn.execute("""
        CREATE TABLE IF NOT EXISTS tgb_reply(
            rid BIGINT PRIMARY KEY, post_code VARCHAR, floor INT,
            user_id BIGINT, user_name VARCHAR, reply_time VARCHAR, content VARCHAR,
            is_target_author BOOLEAN, crawl_time TIMESTAMP)""")


def _hdr(cookie=None, referer=None):
    h = {'User-Agent': UA, 'Accept': 'text/html,application/json'}
    if referer: h['Referer'] = referer
    if cookie: h['Cookie'] = cookie
    return h


def fetch(url, cookie=None, referer=None):
    req = urllib.request.Request(url, headers=_hdr(cookie, referer))
    with urllib.request.urlopen(req, timeout=25, context=CTX) as r:
        return r.read().decode('utf-8', 'ignore')


def list_post_codes(blog_id, cookie=None, max_pages=1):
    codes = []
    # 第1页: /blog/{id} 服务端渲染
    try:
        h = fetch(f'{BASE}/blog/{blog_id}', cookie, referer=f'{BASE}/')
        codes += re.findall(r'/a/([A-Za-z0-9]{6,})', h)
    except Exception as e:
        print(f"    blog页失败 {e}")
    # 翻页(需 cookie): /user/blog/moreTopic
    if cookie:
        seen = set(codes)
        for p in range(2, max_pages + 1):
            try:
                h = fetch(f'{BASE}/user/blog/moreTopic?blogid={blog_id}&page={p}',
                          cookie, referer=f'{BASE}/blog/{blog_id}')
                nc = [c for c in re.findall(r'/a/([A-Za-z0-9]{6,})', h) if c not in seen]
                if not nc:
                    break
                seen.update(nc); codes += nc
                time.sleep(DELAY)
            except Exception as e:
                print(f"    page{p} 停止: {e}"); break
    # 去重保序
    return list(dict.fromkeys(codes))


def clean(t):
    return re.sub(r'\s+', ' ', (t or '')).strip()


def parse_post(code, target_author):
    url = f'{BASE}/a/{code}'
    soup = BeautifulSoup(fetch(url, referer=f'{BASE}/'), 'html.parser')
    tt = soup.select_one('.article-tittle')
    title = clean(tt.get_text()) if tt else ''
    m = re.match(r'^(0?\d{1,2})(0?[1-9]|[12]\d|3[01])$', title)
    mmdd = f'{int(m.group(1)):02d}{int(m.group(2)):02d}' if m else title[:8]
    body = soup.select_one('.article-text')
    content = clean(body.get_text('\n')) if body else ''
    # 楼主 author id
    aid = None
    ad = soup.select_one('.article-data')
    if ad:
        a = ad.find('a', href=re.compile(r'/blog/(\d+)'))
        if a:
            aid = re.search(r'/blog/(\d+)', a['href']).group(1)
    # 回复
    replies = []
    lst = soup.select_one('.comment-lists.list-reply')
    if lst:
        for i, b in enumerate(lst.select('.comment-data'), 1):
            cls = ' '.join(b.get('class') or [])
            um = re.search(r'user_(\d+)', cls)
            uid = int(um.group(1)) if um else None
            nm = b.select_one('a.user-name')
            name = clean(nm.get_text()) if nm else ''
            tm = b.select_one('span.pcyclspan')
            rtime = clean(tm.get_text()) if tm else ''
            tx = b.select_one('.comment-data-text')
            rtxt = clean(tx.get_text('\n')) if tx else ''
            if not rtxt:
                continue
            replies.append((i, uid, name, rtime, rtxt, name == target_author))
    return dict(code=code, title=title, mmdd=mmdd, author_id=int(aid) if aid else None,
                content=content, url=url, replies=replies)


def crawl(name, blog_id, cookie, max_pages):
    print(f"\n【{name}】blog={blog_id}")
    codes = list_post_codes(blog_id, cookie, max_pages)
    print(f"  主贴 {len(codes)} 条, 开始抓取正文+回复...")
    okp = okr = 0
    for c in codes:
        try:
            p = parse_post(c, name)
        except Exception as e:
            print(f"    /a/{c} 解析失败 {e}"); continue
        _conn.execute("INSERT OR REPLACE INTO tgb_post VALUES (?,?,?,?,?,?,?,?,now())",
                      [p['code'], p['author_id'], name, p['title'], p['mmdd'],
                       p['url'], p['content'], len(p['replies'])])
        _conn.execute("DELETE FROM tgb_reply WHERE post_code=?", [p['code']])
        for (fl, uid, nm, rt, tx, tgt) in p['replies']:
            rid = _conn.execute("SELECT nextval('seq_tgb_reply')").fetchone()[0]
            _conn.execute("INSERT INTO tgb_reply VALUES (?,?,?,?,?,?,?,?,now())",
                          [rid, p['code'], fl, uid, nm, rt, tx, tgt])
        okp += 1; okr += len(p['replies'])
        print(f"    {p['code']} 标题'{p['title'][:10]}' 正文{len(p['content'])}字 回复{len(p['replies'])}")
        time.sleep(DELAY)
    print(f"  完成: 主贴{okp} 回复{okr}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--cookie', help='cookie 文件路径(启用全量翻页)')
    ap.add_argument('--pages', type=int, default=1, help='每用户最多翻页数')
    args = ap.parse_args()
    ck = None
    if args.cookie and pathlib.Path(args.cookie).exists():
        ck = pathlib.Path(args.cookie).read_text(encoding='utf-8').strip()
        print("已加载 Cookie, 启用翻页")
    ensure_schema()
    for name, cfg in USERS.items():
        if cfg.get('blog'):
            crawl(name, cfg['blog'], ck, args.pages)
    r = _conn.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0]
    q = _conn.execute("SELECT COUNT(*) FROM tgb_reply").fetchone()[0]
    print(f"\n库内累计: 主贴{r} 回复{q}")
