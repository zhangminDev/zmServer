import sys
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
print('== 各作者 主贴数 / 已填正文 / 日期范围 ==')
for r in c.execute("""SELECT author_name, author_id, COUNT(*),
        SUM(CASE WHEN content IS NOT NULL AND trim(content)<>'' THEN 1 ELSE 0 END),
        MIN(published_at), MAX(published_at)
        FROM tgb_post GROUP BY 1,2 ORDER BY 3 DESC""").fetchall():
    print(f'  {r[0]:8s} id={r[1]}  主贴{r[2]:5d}  有正文{r[3]:5d}  {r[4]} ~ {r[5]}')
print('总主贴:', c.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0],
      ' 有正文:', c.execute("SELECT COUNT(*) FROM tgb_post WHERE content IS NOT NULL AND trim(content)<>''").fetchone()[0])
