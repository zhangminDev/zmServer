import sys
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
print('== 按作者: 主贴数 / 回复数 / 本人回复 ==')
rows = c.execute("""
  SELECT p.author_name,
         COUNT(DISTINCT p.post_code) posts,
         COUNT(r.rid) replies,
         SUM(CASE WHEN r.is_author THEN 1 ELSE 0 END) self_r
  FROM tgb_post p LEFT JOIN tgb_reply r ON r.post_code=p.post_code
  GROUP BY 1 ORDER BY replies DESC
""").fetchall()
for a, po, re_, se in rows:
    print(f'  {a:10s} 主贴{po:3d}  回复{re_:6d}  本人{se:5d}')
tp = c.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0]
tr = c.execute("SELECT COUNT(*) FROM tgb_reply").fetchone()[0]
ts = c.execute("SELECT COUNT(*) FROM tgb_reply WHERE is_author").fetchone()[0]
print(f'\n合计: 主贴{tp} 回复{tr} 本人回复{ts}')
print('== 回复为0的主贴 ==')
for r in c.execute("""SELECT p.author_name,p.post_code,LEFT(p.title,20) FROM tgb_post p
   LEFT JOIN tgb_reply r ON r.post_code=p.post_code WHERE r.rid IS NULL""").fetchall():
    print('  ', r)
