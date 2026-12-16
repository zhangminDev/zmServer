import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
# 验证科技类票的剥离效果
rows = db.conn.execute("""
    SELECT stock_name, initials, name_core, initials_core, weak_suffix
    FROM limit_up_pool 
    WHERE stock_name LIKE '%科技%'
    GROUP BY stock_name, initials, name_core, initials_core, weak_suffix
    LIMIT 10
""").fetchall()
print("stock_name | initials | name_core | initials_core | weak_suffix")
for r in rows:
    print(f"  {r[0]:10s} | {r[1]:8s} | {r[2]:8s} | {r[3]:6s} | {r[4] or ''}")
db.close()
