"""check 克来机电 DNA + 模拟触发"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

# 1. 克来机电 DNA 详情
print("=== 克来机电 DNA ===")
row = conn.execute("""
    SELECT target_name, target_initials, target_initials_core, max_board, start_date,
           prev_date, prev_initials, prev_chars, prev_pool_desc
    FROM monster_dna WHERE target_name = '克来机电'
""").fetchone()
if row:
    print(f"  {row[0]}({row[1]}/{row[2]}) {row[3]}板 启动={row[4]}")
    print(f"  前置日={row[5]}")
    print(f"  前置声母集: {row[6]}")
    print(f"  前置高频字: {row[7]}")
    print(f"  前置票池: {row[8]}")

# 2. 验证前置日涨停池里确实有ZJ和ZS
print("\n=== 20240131 涨停池中含ZJ/ZS的票 ===")
if row and row[5]:
    prev_rows = conn.execute("""
        SELECT stock_name, initials, initials_core
        FROM limit_up_pool 
        WHERE trade_date = ? AND (initials LIKE '%ZJ%' OR initials LIKE '%ZS%' 
              OR initials_core LIKE '%ZJ%' OR initials_core LIKE '%ZS%')
    """, [row[5]]).fetchall()
    for name, ini, ic in prev_rows:
        print(f"  {name}: {ini} (core={ic})")

# 3. 找11月真视通+中京电子同日涨停的日期
print("\n=== 2026年11月: 真视通+中京电子同日涨停? ===")
dates = conn.execute("""
    SELECT a.trade_date
    FROM limit_up_pool a
    JOIN limit_up_pool b ON a.trade_date = b.trade_date
    WHERE a.stock_name = '真视通' AND b.stock_name = '中京电子'
      AND a.trade_date >= '20261101' AND a.trade_date <= '20261130'
""").fetchall()
print(f"  同日出现: {[d[0] for d in dates]}")

# 4. 找11月这些票分别高标时 + 卡莱特同日的日期
print("\n=== 2026年11月: 真视通/中京电子/卡莱特 涨停日 ===")
for name in ['真视通', '中京电子', '卡莱特']:
    hits = conn.execute("""
        SELECT trade_date, board_count FROM limit_up_pool 
        WHERE stock_name = ? AND trade_date >= '20261101' AND trade_date <= '20261130'
        ORDER BY trade_date
    """, [name]).fetchall()
    print(f"  {name}: {hits}")

# 5. 模拟匹配: 找一个三只同日或相邻的日
print("\n=== 尝试对20261127运行check_monster_alert ===")
db.close()
