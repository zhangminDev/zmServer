import sys
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
print('延边刺客 主贴数:', c.execute("SELECT COUNT(*) FROM tgb_post WHERE author_name='延边刺客'").fetchone()[0])
print('日期范围:', c.execute("SELECT MIN(published_at),MAX(published_at) FROM tgb_post WHERE author_name='延边刺客'").fetchone())
print('\n== 全部列名 ==')
print([d[0] for d in c.execute("SELECT * FROM tgb_post LIMIT 0").description])
