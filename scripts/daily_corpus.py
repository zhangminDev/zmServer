"""
每日大V语料增量爬取 (延边刺客等已启用用户) — 供 crontab 调用。

复用 tgb_corpus 的抓取/入库逻辑(写入 tgb_post / tgb_reply):
  - 无 cookie: 只翻第1页(约最近31条主贴), 重新解析这些主贴页 => 捕获新跟帖/新主贴。
  - 有 cookie: 可多翻页, 覆盖更全。日更通常 pages=2~3 足够(聚焦近期活跃贴)。
增量友好: tgb_post 用 INSERT OR REPLACE, 每贴的 tgb_reply 先删后插 => 重复运行不产生脏数据。

注意: tgb_corpus 模块级会开一个 DuckDB 连接, 本脚本不重复开库(全部走 tgb_corpus._conn)。
淘股吧 cookie 会过期, 若失效需手动刷新 data_store/tgb_raw/ck.txt。
"""
import sys
import argparse
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')

import tgb_corpus as tc

CK_FILE = Path('D:/workspace/zmServer/data_store/tgb_raw/ck.txt')


def main():
    ap = argparse.ArgumentParser(description='每日大V语料增量爬取')
    ap.add_argument('--pages', type=int, default=3, help='每用户翻页数(日更建议2~3)')
    ap.add_argument('--name', default=None, help='只爬某个作者(默认爬 USERS 中全部已启用)')
    ap.add_argument('--cookie', default=str(CK_FILE), help='cookie 文件(存在则启用翻页)')
    a = ap.parse_args()

    ck = None
    cp = Path(a.cookie)
    if cp.exists():
        ck = cp.read_text(encoding='utf-8').strip()
        print(f"已加载 cookie ({cp.name}), 启用翻页")
    else:
        print(f"未找到 cookie({cp}), 仅抓第1页(近期贴)")

    tc.ensure_schema()

    targets = {a.name: tc.USERS[a.name]} if a.name and tc.USERS.get(a.name) else tc.USERS
    for name, cfg in targets.items():
        blog = cfg.get('blog')
        if not blog:
            print(f"跳过 {name}: 未配置 blog id")
            continue
        tc.crawl(name, blog, ck, a.pages)

    r = tc._conn.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0]
    q = tc._conn.execute("SELECT COUNT(*) FROM tgb_reply").fetchone()[0]
    print(f"\n[日更语料] 库内累计: 主贴{r} 回复{q}")


if __name__ == '__main__':
    main()
