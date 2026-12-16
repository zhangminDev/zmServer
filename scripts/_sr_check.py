import sys
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
for r in c.execute("""SELECT reply_time,LEFT(content,40),like_count,source_title,source_post_date,post_code
                      FROM tgb_self_reply ORDER BY reply_time DESC LIMIT 12""").fetchall():
    print(r)
print('--- 空正文率 ---')
tot, empty = c.execute("SELECT COUNT(*), SUM(CASE WHEN content='' OR content IS NULL THEN 1 ELSE 0 END) FROM tgb_self_reply").fetchone()
print(f'总{tot} 空正文{empty}')
print('--- 日期跨度 ---')
print(c.execute("SELECT MIN(reply_date),MAX(reply_date) FROM tgb_self_reply").fetchone())
