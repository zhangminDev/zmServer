"""
主贴历史回补 — moreTopic?pageNo=N 按发布日倒序翻页(每页~100), 自解析 <tr> 块
(绕开 CLI parseUserTopicList 不认表格结构的问题)。补 tgb_post 列表字段。
用法: python backfill_posts.py [--id 5894557] [--floor 2023-01-01] [--maxp 40] [--content]
--content: 额外抓取每条主贴正文(较慢, 走 CLI topic)。
"""
import os, re, sys, json, time, argparse, subprocess, shutil
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

CLI = 'D:/workspace/zmServer/tools/tgb-cli'
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
conn = DatabaseManager().conn
NAME = {}


def grab(url):
    env = dict(os.environ)
    env['GURL'] = url; env['GREF'] = 'https://www.tgb.cn/blog/' + env.get('GID', '5894557')
    env['GOUT'] = CLI + '/_bp.html'
    for a in range(5):
        subprocess.run([BUN, 'run', '_grab3.ts'], cwd=CLI, capture_output=True, env=env)
        if os.path.exists(env['GOUT']):
            h = open(env['GOUT'], encoding='utf-8', errors='replace').read()
            if '/a/' in h and len(h) > 2000:
                return h
        time.sleep(2 + a * 4)
    return ''


def parse_rows(html):
    out = []
    for blk in re.split(r'<tr\b', html)[1:]:
        m = re.search(r'/a/([A-Za-z0-9]+)"\s+title="([^"]*)"', blk)
        if not m:
            continue
        code, title = m.group(1), m.group(2)
        dm = re.search(r'>(\d{4}-\d{2}-\d{2})</td>', blk)
        rm = re.search(r'(\d+)&nbsp;/&nbsp;(\d+)', blk)
        out.append(dict(code=code, title=title,
                        date=dm.group(1) if dm else '',
                        reply=int(rm.group(1)) if rm else 0,
                        view=int(rm.group(2)) if rm else 0))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id', default='5894557')
    ap.add_argument('--name', default='延边刺客')
    ap.add_argument('--cookie', default='D:/workspace/zmServer/data_store/tgb_raw/ck.txt')
    ap.add_argument('--floor', default='2023-01-01')
    ap.add_argument('--maxp', type=int, default=40)
    a = ap.parse_args()
    os.environ['TGB_COOKIE'] = open(a.cookie, encoding='utf-8').read().strip()
    os.environ['GID'] = a.id
    uid = int(a.id)

    seen = set(r[0] for r in conn.execute("SELECT post_code FROM tgb_post WHERE author_id=?", [uid]).fetchall())
    start = len(seen)
    new = 0
    for pg in range(1, a.maxp + 1):
        rows = parse_rows(grab(f'https://www.tgb.cn/user/blog/moreTopic?userID={uid}&pageNo={pg}'))
        if not rows:
            print(f"  pg{pg} 空, 停止"); break
        pgnew = 0
        oldest = ''
        for r in rows:
            oldest = min(oldest or r['date'], r['date']) if r['date'] else oldest
            if r['code'] in seen or (r['date'] and r['date'] < a.floor):
                continue
            seen.add(r['code']); pgnew += 1; new += 1
            conn.execute("""INSERT OR IGNORE INTO tgb_post
                (post_code,author_id,author_name,title,published_at,url,view_count,reply_count)
                VALUES (?,?,?,?,?,?,?,?)""",
                         [r['code'], uid, a.name, r['title'], r['date'],
                          f"https://www.tgb.cn/a/{r['code']}", r['view'], r['reply']])
        print(f"  pg{pg}: {len(rows)}条 最早{oldest} 新增{pgnew} 累计新增{new}")
        if pgnew == 0:
            print("  本页无新增(触底), 停止"); break
        time.sleep(0.8)
    print(f"\n【{a.name}】主贴 {start} → {start+new}")


if __name__ == '__main__':
    main()
