"""
淘股吧语料入库器 (Phase 3 语料层) — 基于 tgb-cli 采集
subprocess 调 tgb-cli --json (干净 UTF-8) → 解析 → 写入 DuckDB tgb_post/tgb_reply。

匿名可做: user --posts(第1页30贴) + topic --all(每贴全部评论, isAuthor标记)
需Cookie : user -p N(历史翻页) / user --replies(跨帖跟帖) / search(搜人)

用法:
  python tgb_import.py                      # 匿名抓配置内用户第1页
  python tgb_import.py --cookie ck.txt --pages 20   # 带登录态翻历史
"""
import sys, json, time, argparse, pathlib, subprocess, shutil, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

CLI_CWD = 'D:/workspace/zmServer/tools/tgb-cli'
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
DELAY = 0.5
conn = DatabaseManager().conn

# 已确认 blogid; 延边=5894557 已入库。新增5位用户提供的主页
DEFAULT_IDS = [15623313, 10263242, 12292514, 8733671, 8384477]


def ensure_schema():
    conn.execute("""CREATE TABLE IF NOT EXISTS tgb_post(
        post_code VARCHAR PRIMARY KEY, author_id BIGINT, author_name VARCHAR,
        title VARCHAR, published_at VARCHAR, url VARCHAR, view_count INT,
        like_count INT, reply_count INT, content VARCHAR, crawl_time TIMESTAMP)""")
    conn.execute("CREATE SEQUENCE IF NOT EXISTS seq_tgb_reply")
    conn.execute("""CREATE TABLE IF NOT EXISTS tgb_reply(
        rid BIGINT PRIMARY KEY, post_code VARCHAR, floor VARCHAR, user_id BIGINT,
        user_name VARCHAR, is_author BOOLEAN, reply_time VARCHAR, like_count INT,
        content VARCHAR, crawl_time TIMESTAMP)""")


def run_cli(args, cookie=None):
    env = dict(os.environ)
    if cookie:
        env['TGB_COOKIE'] = cookie
    p = subprocess.run([BUN, 'run', 'src/index.ts'] + args,
                       cwd=CLI_CWD, capture_output=True, env=env)
    return p.stdout.decode('utf-8', 'ignore'), p.stderr.decode('utf-8', 'ignore'), p.returncode


def parse_json(txt):
    cand = [i for i in (txt.find('{'), txt.find('[')) if i != -1]
    if not cand:
        return None
    try:
        return json.loads(txt[min(cand):], strict=False)
    except Exception:
        return None


def user_post_codes(blog_id, cookie, pages):
    codes, seen = [], set()
    for pg in range(1, pages + 1):
        args = ['user', str(blog_id), '--posts', '--json']
        if pg > 1:                      # 翻页需登录, 第1页不传 -p
            args = ['user', str(blog_id), '--posts', '-p', str(pg), '--json']
        out, err, rc = run_cli(args, cookie)
        j = parse_json(out)
        topics = (j or {}).get('topics', []) if isinstance(j, dict) else []
        new = [t for t in topics if t.get('newTopicId') and t['newTopicId'] not in seen]
        if not new:
            break
        for t in new:
            seen.add(t['newTopicId']); codes.append(t)
        if len(topics) < 5:
            break
        time.sleep(DELAY)
    return codes


def ingest(code, author_name, cookie):
    t = None
    for attempt in range(5):        # 解析失败退避重试(兜底WAF限流)
        out, err, rc = run_cli(['topic', code, '--all', '--max-pages', '50', '--json'], cookie)
        t = parse_json(out)
        if isinstance(t, dict) and t.get('newTopicId'):
            break
        time.sleep(2 + attempt * 4)
    if not isinstance(t, dict) or not t.get('newTopicId'):
        return None
    conn.execute("""INSERT OR REPLACE INTO tgb_post
        (post_code,author_id,author_name,title,published_at,url,view_count,like_count,reply_count,content,crawl_time)
        VALUES (?,?,?,?,?,?,?,?,?,?,now())""",
                 [t.get('newTopicId'), t.get('authorId'), author_name, t.get('title'),
                  t.get('publishedAt'), t.get('url'), t.get('viewCount'),
                  t.get('likeCount'), len(t.get('replies', [])), t.get('content')])
    conn.execute("DELETE FROM tgb_reply WHERE post_code=?", [t.get('newTopicId')])
    for r in t.get('replies', []):
        rid = conn.execute("SELECT nextval('seq_tgb_reply')").fetchone()[0]
        conn.execute("""INSERT INTO tgb_reply
            (rid,post_code,floor,user_id,user_name,is_author,reply_time,like_count,content,crawl_time)
            VALUES (?,?,?,?,?,?,?,?,?,now())""",
                     [rid, t.get('newTopicId'), r.get('floor'), r.get('authorId'),
                      r.get('author'), r.get('isAuthor'), r.get('time'),
                      r.get('likeCount'), r.get('content')])
    return len(t.get('replies', []))


def resolve_name(blog_id, cookie):
    out, err, rc = run_cli(['user', str(blog_id), '--json'], cookie)
    j = parse_json(out) or {}
    prof = j.get('profile') if isinstance(j, dict) else None
    return (prof or {}).get('userName') or f'user{blog_id}'


def crawl(name, blog_id, cookie, pages):
    print(f"\n【{name}】blog={blog_id}  pages={pages}")
    topics = user_post_codes(blog_id, cookie, pages)
    print(f"  取到主贴 {len(topics)} 条")
    tot_r = self_r = 0
    for i, tp in enumerate(topics, 1):
        code = tp['newTopicId']
        nr = ingest(code, name, cookie)
        if nr is None:
            print(f"    [{i}] {code} 抓取失败"); continue
        mine = conn.execute("SELECT COUNT(*) FROM tgb_reply WHERE post_code=? AND is_author",
                            [code]).fetchone()[0]
        tot_r += nr; self_r += mine
        print(f"    [{i}/{len(topics)}] {tp.get('title','')[:8]} 回复{nr} 本人{mine}")
        time.sleep(1.5)   # 逐贴间隔
    print(f"  完成: 回复共{tot_r} 其中本人发言{self_r}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--cookie')
    ap.add_argument('--ids', help='逗号分隔 blogid; 不传则用 DEFAULT_IDS')
    ap.add_argument('--pages', type=int, default=1)
    a = ap.parse_args()
    ck = None
    if a.cookie and pathlib.Path(a.cookie).exists():
        ck = pathlib.Path(a.cookie).read_text(encoding='utf-8').strip()
        print("Cookie 已加载")
    ensure_schema()
    ids = [int(x) for x in a.ids.split(',')] if a.ids else DEFAULT_IDS
    for bid in ids:
        nm = resolve_name(bid, ck)
        crawl(nm, bid, ck, a.pages)
        time.sleep(5)
    print("\n库内: 主贴%d 回复%d 本人回复%d" % (
        conn.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0],
        conn.execute("SELECT COUNT(*) FROM tgb_reply").fetchone()[0],
        conn.execute("SELECT COUNT(*) FROM tgb_reply WHERE is_author").fetchone()[0]))
