"""
淘股吧 全历史采集 (2023-01-01 → 今天)
- 本人跟帖: moreReplyMod?pageNo=N 按时间倒序翻页, 解析 div.blogReply → tgb_self_reply
- 主贴列表: user --posts -p N (CLI) → tgb_post (code/title/published_at)
必须登录 Cookie。日期下限 floor 到点即停。

用法: python tgb_replies.py --cookie ck.txt [--ids 5894557,...] [--floor 2023-01-01] [--max 8000]
"""
import sys, os, re, json, time, argparse, pathlib, subprocess, shutil
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

CLI_CWD = 'D:/workspace/zmServer/tools/tgb-cli'
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
conn = DatabaseManager().conn
USERS = {5894557: '延边刺客', 12292514: '季韭', 8384477: '秋秋Q',
         15623313: '布布路', 8733671: '臧曜'}

_GRAB = ('import { http } from "./src/http.ts";\n'
         'const html=await http.getText(process.env.GURL!,{referer:process.env.GREF!});\n'
         'await Bun.write(process.env.GOUT!,html);process.stdout.write(String(html.length));')
pathlib.Path(CLI_CWD + '/_grab3.ts').write_text(_GRAB, encoding='utf-8')


def fetch_html(url, referer):
    """用 CLI 的 http 栈抓原始 HTML(处理 WAF/UA/cookie); URL 走 env 避开 & 拆分"""
    env = dict(os.environ); env['GURL'] = url; env['GREF'] = referer
    env['GOUT'] = CLI_CWD + '/_page.html'
    for attempt in range(5):
        p = subprocess.run([BUN, 'run', '_grab3.ts'], cwd=CLI_CWD, capture_output=True, env=env)
        if os.path.exists(env['GOUT']):
            html = open(env['GOUT'], encoding='utf-8', errors='replace').read()
            if 'blogReply' in html or 'moreReply' in html or len(html) > 2000:
                return html
        time.sleep(2 + attempt * 4)
    return ''


def parse_reply_blocks(html):
    """切 div.blogReply 块 → dict 列表"""
    starts = [m.start() for m in re.finditer(r'class="blogReply"', html)]
    out = []
    for i, s in enumerate(starts):
        blk = html[s: starts[i + 1] if i + 1 < len(starts) else s + 2000]
        rid = (re.search(r'/a/([A-Za-z0-9]+)/(\d+)#', blk) or [None, None, None])
        m = re.search(r'/a/([A-Za-z0-9]+)/(\d+)#', blk)
        if not m:
            continue
        post_code, reply_id = m.group(1), int(m.group(2))
        rt = re.search(r'blogReply-date">([^<]+)', blk)
        content = re.search(r'blogReply-subinfo[^>]*>\s*(.*?)\s*</a>', blk, re.S)
        like = re.search(r'zanNums">(\d+)', blk)
        src = re.search(r'blogReply-from.*?<a[^>]*title="([^"]*)"', blk, re.S)
        sp = re.search(r'发布于\s*([\d-]+)', blk)
        txt = re.sub(r'\s+', ' ', content.group(1)).strip() if content else ''
        txt = re.sub(r'\s*\(\d+\)\s*$', '', txt)   # 去尾部 (N)
        out.append(dict(reply_id=reply_id, post_code=post_code,
                        reply_time=(rt.group(1).strip() if rt else ''),
                        content=txt, like_count=int(like.group(1)) if like else 0,
                        source_title=(src.group(1).strip() if src else ''),
                        source_date=(sp.group(1) if sp else '')))
    return out


def ensure_schema():
    conn.execute("CREATE SEQUENCE IF NOT EXISTS seq_self_reply")
    conn.execute("""CREATE TABLE IF NOT EXISTS tgb_self_reply(
        reply_id BIGINT PRIMARY KEY, user_id BIGINT, author_name VARCHAR,
        post_code VARCHAR, reply_time VARCHAR, reply_date VARCHAR, content VARCHAR,
        like_count INT, source_title VARCHAR, source_post_date VARCHAR, crawl_time TIMESTAMP)""")


PROG = 'D:/workspace/zmServer/data_store/tgb_raw/progress.json'


def write_progress(user, phase, frontier, pages):
    """写真实落库计数到外部文件(采集器自身持连接,可查),供外部监控"""
    try:
        sr = conn.execute("SELECT COUNT(*) FROM tgb_self_reply").fetchone()[0]
        po = conn.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0]
        per = conn.execute("SELECT COUNT(*) FROM tgb_self_reply WHERE author_name=?", [user]).fetchone()[0]
        span = conn.execute("SELECT MIN(reply_date) FROM tgb_self_reply WHERE author_name=?", [user]).fetchone()[0]
        pathlib.Path(PROG).write_text(json.dumps({
            'updated': time.strftime('%Y-%m-%d %H:%M:%S'), 'user': user, 'phase': phase,
            'frontier': frontier, 'pages': pages, 'this_user_replies': per,
            'this_user_oldest': span, 'self_reply_total': sr, 'posts_total': po},
            ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        pass


def crawl_replies(uid, name, floor, maxp):
    print(f"\n【{name}】本人跟帖全量 floor={floor}")
    total = new = 0
    for pg in range(1, maxp + 1):
        html = fetch_html(f'https://www.tgb.cn/user/blog/moreReplyMod?userID={uid}&pageNo={pg}',
                          f'https://www.tgb.cn/blog/{uid}')
        blocks = parse_reply_blocks(html)
        if not blocks:
            print(f"  pageNo={pg} 空, 停止"); break
        stop = False
        for b in blocks:
            total += 1
            d = b['reply_time'][:10]
            b['reply_date'] = d
            if d < floor:
                stop = True
            conn.execute("""INSERT OR IGNORE INTO tgb_self_reply
                (reply_id,user_id,author_name,post_code,reply_time,reply_date,content,
                 like_count,source_title,source_post_date,crawl_time)
                VALUES (?,?,?,?,?,?,?,?,?,?,now())""",
                         [b['reply_id'], uid, name, b['post_code'], b['reply_time'], d,
                          b['content'], b['like_count'], b['source_title'], b['source_date']])
            new += 1
        if pg % 20 == 0 or stop:
            print(f"  pageNo={pg} 至 {blocks[-1]['reply_time']} 累计{new}")
        write_progress(name, 'replies', blocks[-1]['reply_time'], pg)
        if stop:
            print(f"  触达下限 {floor}, 停止"); break
        time.sleep(0.8)
    print(f"  完成: 解析{total} 入库{new}")


def crawl_mainposts(uid, name, floor, maxp):
    print(f"\n【{name}】主贴全量")
    seen = set(); n = 0
    for pg in range(1, maxp + 1):
        env = dict(os.environ); env['TGB_COOKIE'] = ''
        args = ['user', str(uid), '--posts', '-p', str(pg), '--json'] if pg > 1 \
            else ['user', str(uid), '--posts', '--json']
        p = subprocess.run([BUN, 'run', 'src/index.ts'] + args, cwd=CLI_CWD,
                           capture_output=True, env=_env_with_cookie())
        try:
            j = json.loads(re.sub(r'^.*?(?=[{\[])', '', p.stdout.decode('utf-8', 'ignore'), re.S))
        except Exception:
            break
        topics = j.get('topics', []) if isinstance(j, dict) else []
        if not topics:
            break
        stop = False
        for t in topics:
            code = t.get('newTopicId')
            if not code or code in seen:
                continue
            seen.add(code); n += 1
            pd = (t.get('postedAt') or '')[:10]
            if pd and pd < floor:
                stop = True
            conn.execute("""INSERT OR IGNORE INTO tgb_post
                (post_code,author_id,author_name,title,published_at,url,view_count,reply_count)
                VALUES (?,?,?,?,?,?,?,?)""",
                         [code, uid, name, t.get('title'), t.get('postedAt'),
                          f'https://www.tgb.cn/a/{code}', t.get('viewCount'), t.get('replyCount')])
        if stop:
            break
        write_progress(name, 'posts', (topics[-1].get('postedAt') or '')[:10], pg)
        time.sleep(0.8)
    print(f"  完成: 主贴{n}")


def _env_with_cookie():
    return _CK_ENV


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--cookie', required=True)
    ap.add_argument('--ids', help='逗号分隔, 默认全部5位')
    ap.add_argument('--floor', default='2023-01-01')
    ap.add_argument('--max', type=int, default=8000)
    ap.add_argument('--what', default='both', choices=['both', 'replies', 'posts'])
    a = ap.parse_args()
    ck = pathlib.Path(a.cookie).read_text(encoding='utf-8').strip()
    os.environ['TGB_COOKIE'] = ck          # fetch_html/subprocess 继承 env 即带 cookie
    global _CK_ENV
    _CK_ENV = dict(os.environ)
    ensure_schema()
    ids = [int(x) for x in a.ids.split(',')] if a.ids else list(USERS)
    for uid in ids:
        nm = USERS.get(uid, f'user{uid}')
        if a.what in ('both', 'posts'):
            crawl_mainposts(uid, nm, a.floor, a.max)
        if a.what in ('both', 'replies'):
            crawl_replies(uid, nm, a.floor, a.max)
    print("\n库内: 主贴%d 跟帖%d" % (
        conn.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0],
        conn.execute("SELECT COUNT(*) FROM tgb_self_reply").fetchone()[0]))
