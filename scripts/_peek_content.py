import sys
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
for code, title, ln, txt in c.execute(
        "SELECT post_code, title, length(content), substr(content,1,180) FROM tgb_post "
        "WHERE content IS NOT NULL AND trim(content)<>'' ORDER BY crawl_time DESC NULLS LAST LIMIT 3").fetchall():
    print(f'\n[{code}] {title}  (正文{ln}字)\n  {txt}')
