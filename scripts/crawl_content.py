"""
主贴正文全量抓取 — 复用 CLI fetchTopic 解析 #first 正文, 分块驱动写回 tgb_post.content
只抓 content 为空的 → 天然断点续抓。cookie 走 env TGB_COOKIE(CLI getCookie 自动读)。
用法: python crawl_content.py [--chunk 40] [--author 延边刺客] [--limit N]
"""
import os, re, sys, json, time, argparse, pathlib, subprocess, shutil
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

CLI = 'D:/workspace/zmServer/tools/tgb-cli'
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
conn = DatabaseManager().conn
CODES = CLI + '/_codes.txt'
OUT = CLI + '/_content.jsonl'
PROG = 'D:/workspace/zmServer/data_store/tgb_raw/content_progress.json'

_TS = '''import { fetchTopic } from "./src/api/topic.ts";
import { readFileSync, writeFileSync, appendFileSync } from "node:fs";
const inp = process.argv[2], outp = process.argv[3];
const codes = readFileSync(inp, "utf8").split(/\\r?\\n/).map(s => s.trim()).filter(Boolean);
writeFileSync(outp, "");
for (const code of codes) {
  let rec: any = { code };
  try {
    const t = await fetchTopic(code);
    rec.content = t.content || "";
    rec.publishedAt = t.publishedAt || "";
    rec.viewCount = t.viewCount || 0;
    rec.likeCount = t.likeCount || 0;
    rec.topicType = t.topicType || "";
    if (!rec.content) rec.err = "empty";
  } catch (e: any) { rec.err = String(e && e.message || e); }
  appendFileSync(outp, JSON.stringify(rec) + "\\n");
}
process.stdout.write("done " + codes.length);'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--chunk', type=int, default=40)
    ap.add_argument('--author')
    ap.add_argument('--limit', type=int)
    a = ap.parse_args()
    ck = open('D:/workspace/zmServer/data_store/tgb_raw/ck.txt', encoding='utf-8').read().strip()
    os.environ['TGB_COOKIE'] = ck
    pathlib.Path(CLI + '/_content.ts').write_text(_TS, encoding='utf-8')

    sql = "SELECT post_code, author_name FROM tgb_post WHERE content IS NULL OR trim(content)=''"
    params = []
    if a.author:
        sql += " AND author_name=?"; params.append(a.author)
    if a.limit:
        sql += f" LIMIT {a.limit}"
    todo = conn.execute(sql, params).fetchall()
    total = len(todo)
    print(f"待抓正文: {total} 条")
    done = fail = 0
    t0 = time.time()
    for i in range(0, total, a.chunk):
        batch = todo[i:i + a.chunk]
        open(CODES, 'w', encoding='utf-8').write("\n".join(c for c, _ in batch))
        subprocess.run([BUN, 'run', '_content.ts', CODES, OUT], cwd=CLI,
                       capture_output=True, env=dict(os.environ))
        for line in open(OUT, encoding='utf-8', errors='replace'):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get('content'):
                conn.execute("UPDATE tgb_post SET content=? WHERE post_code=?",
                             [r['content'], r['code']])
                done += 1
            else:
                fail += 1
        done_rate = f"{done}/{total}"
        pathlib.Path(PROG).write_text(json.dumps({
            'updated': time.strftime('%Y-%m-%d %H:%M:%S'), 'filled': done, 'empty_or_err': fail,
            'total_todo': total, 'pct': round(done / total * 100, 1) if total else 100,
            'eta_sec': int((time.time() - t0) / (i + a.chunk) * (total - i - a.chunk)) if i + a.chunk < total else 0},
            ensure_ascii=False, indent=2), encoding='utf-8')
        print(f"  chunk@{i}: 已填{done} 空/失败{fail} 用时{int(time.time()-t0)}s")
    print(f"\n正文抓取完成: 填充{done} 空/失败{fail} 总{total}")


if __name__ == '__main__':
    main()
