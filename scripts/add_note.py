"""
自有语料收件箱 — 把你每天的新发现/复盘判断按日期存起来, 供每周重训时并入。

存储: data_store/corpus_inbox/notes.jsonl (每行一条 JSON, 只追加)
  {"date": "2026-12-16", "text": "...", "tags": ["连板","情绪"], "ts": "2026-12-16T20:30:00"}

用法:
  python add_note.py "今天注意到低吸承接明显的首板更容易走主升" --tags 首板,低吸
  python add_note.py            # 不带参数则从 stdin 读多行(EOF 结束), 适合长笔记
  python add_note.py --list     # 查看最近 20 条
  python add_note.py --stats    # 统计条数与覆盖天数

说明: 这些是"你的思维语料", 与 SFT 输入(涨停榜)不天然配对。近期用途=沉淀备查/未来构造
逐票判定样本时的素材; 若要直接进训练, 需人工/脚本把它对齐到某个交易日的盘面(见 weekly 说明)。
"""
import sys
import json
import argparse
import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

INBOX = Path('D:/workspace/zmServer/data_store/corpus_inbox')
NOTES = INBOX / 'notes.jsonl'


def append_note(text, tags):
    INBOX.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now()
    rec = dict(date=now.strftime('%Y-%m-%d'), text=text.strip(),
               tags=tags, ts=now.isoformat(timespec='seconds'))
    with open(NOTES, 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return rec


def load_all():
    if not NOTES.exists():
        return []
    out = []
    for ln in NOTES.read_text(encoding='utf-8').splitlines():
        ln = ln.strip()
        if ln:
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                pass
    return out


def main():
    ap = argparse.ArgumentParser(description='自有语料收件箱')
    ap.add_argument('text', nargs='?', help='一条笔记正文; 省略则从 stdin 读')
    ap.add_argument('--tags', default='', help='逗号分隔标签, 如 连板,情绪')
    ap.add_argument('--list', action='store_true', help='列出最近20条')
    ap.add_argument('--stats', action='store_true', help='统计')
    a = ap.parse_args()

    tags = [t.strip() for t in a.tags.split(',') if t.strip()]

    if a.list:
        for r in load_all()[-20:]:
            tg = f" [{','.join(r['tags'])}]" if r.get('tags') else ''
            print(f"{r['date']}{tg}  {r['text'][:60]}")
        return

    if a.stats:
        rows = load_all()
        days = sorted({r['date'] for r in rows})
        print(f"共 {len(rows)} 条, 覆盖 {len(days)} 天")
        if days:
            print(f"最早 {days[0]}  最新 {days[-1]}")
        return

    if a.text:
        rec = append_note(a.text, tags)
    else:
        print("从 stdin 读取(输入完按 Ctrl+Z 再回车 / Mac/Linux Ctrl+D 结束):")
        buf = sys.stdin.read()
        if not buf.strip():
            print("空输入, 未保存"); return
        rec = append_note(buf, tags)

    print(f"已保存 [{rec['date']}] tags={rec['tags']} 共{len(rec['text'])}字")


if __name__ == '__main__':
    main()
