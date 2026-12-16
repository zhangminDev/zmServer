import sys; sys.path.insert(0,'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
conn = db.conn
r = conn.execute("SELECT COUNT(DISTINCT stock_code), COUNT(*) FROM limit_up_pool").fetchone()
print(f"涨停池涉及股票: {r[0]} 只, 共 {r[1]} 条记录")
r2 = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM broken_board").fetchone()
print(f"断板池涉及股票: {r2[0]} 只")
r3 = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM limit_up_pool WHERE board_count>=5").fetchone()
print(f"5连板以上股票: {r3[0]} 只")
r4 = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM limit_up_pool WHERE board_count>=8").fetchone()
print(f"8连板以上股票: {r4[0]} 只")
db.close()
