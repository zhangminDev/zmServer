import sys, os, glob
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
print('== 各用户跟帖量 & 日期覆盖 ==')
for r in c.execute("""SELECT author_name, COUNT(*), MIN(reply_date), MAX(reply_date)
                      FROM tgb_self_reply GROUP BY 1 ORDER BY 2 DESC""").fetchall():
    print(f'  {r[0]:8s} {r[1]:7d}  {r[2]} ~ {r[3]}')
print('主贴:', c.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0],
      ' 各作者:', c.execute("SELECT author_name,COUNT(*) FROM tgb_post GROUP BY 1").fetchall())
print('\n== corpus 产出 ==')
for f in glob.glob('D:/workspace/zmServer/data_store/corpus/*'):
    print('  ', f, os.path.getsize(f), 'bytes')
cj = 'D:/workspace/zmServer/data_store/corpus/corpus.jsonl'
if os.path.exists(cj):
    n = sum(1 for _ in open(cj, encoding='utf-8'))
    print('  corpus.jsonl 行数:', n)
print('\n== auto_pipeline.log 全文 ==')
lg = 'D:/workspace/zmServer/data_store/tgb_raw/auto_pipeline.log'
print(open(lg, encoding='utf-8', errors='replace').read() if os.path.exists(lg) else '无')
