import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
p = c.execute("SELECT COUNT(*) FROM tgb_post").fetchone()[0]
r = c.execute("SELECT COUNT(*) FROM tgb_reply").fetchone()[0]
s = c.execute("SELECT COUNT(*) FROM tgb_reply WHERE is_author").fetchone()[0]
print(f"posts={p} replies={r} self_author={s}")
for row in c.execute("""SELECT post_code,title,reply_count FROM tgb_post
    ORDER BY crawl_time DESC LIMIT 5""").fetchall():
    print(f"  {row[0]} '{row[1]}' 回复{row[2]}")
