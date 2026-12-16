import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

print("=== SK 家族完整时间线 (11/20~12/15) ===")
rows = conn.execute("""
    SELECT trade_date, stock_name, board_count, COALESCE(initials,'') ini, COALESCE(reason,'')
    FROM limit_up_pool 
    WHERE trade_date BETWEEN '20261120' AND '20261215' AND SUBSTR(initials,1,2)='SK'
    ORDER BY trade_date, board_count DESC
""").fetchall()
for r in rows:
    print(f"  {r[0]}: {r[1]:12s} {r[2]}板 {r[3]} | {(r[4] or '')[:35]}")

# 顺控发展 & 首开股份 & 时空科技 关系
print("\n=== 关键接力链 ===")
print("  12/01 时空科技 SKKJ 3板 → 首棒")
print("  12/07 三棵树 SKS 1板 → (可能断)")
print("  12/11 顺控发展 SKFZ 1板 → 接力启动")
print("  12/14 顺控发展 SKFZ 2板 + 首开股份 SKGF 1板 → 顺控带首开")
print("  12/15 首开股份 SKGF 2板 → 顺控退位,首开接棒")
print("  12/16 ?")

# 顺控发展 12/15 是否真断板
print("\n=== 顺控发展 12/14-15 状态 ===")
for x in conn.execute("""
    SELECT trade_date, stock_name, board_count FROM limit_up_pool 
    WHERE stock_code='003039.SZ' AND trade_date BETWEEN '20261214' AND '20261215'
""").fetchall():
    print(f"  {x}")
b = conn.execute("""
    SELECT trade_date, stock_name, prev_board_count, close_pct FROM broken_board 
    WHERE stock_code='003039.SZ' AND trade_date BETWEEN '20261214' AND '20261215'
""").fetchall()
print(f"  炸板池: {b}")

# 历史"接力换棒"的规律
print("\n=== 历史'声母家族换棒'规律 ===")
# 若某日A票是家族N板最高标,B票同家族首板出现,次日A断而B继续,那B后续表现如何
rows = conn.execute("""
    WITH di AS (SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
                FROM (SELECT DISTINCT trade_date FROM limit_up_pool)),
    lu AS (
        SELECT l.stock_code, l.stock_name, l.trade_date, l.board_count,
               SUBSTR(l.initials,1,2) pfx, d.di
        FROM limit_up_pool l JOIN di d ON l.trade_date=d.trade_date
        WHERE l.initials IS NOT NULL AND LENGTH(l.initials)>=2 AND l.trade_date<='20261130'
    )
    SELECT 
        a.pfx, a.stock_name a_nm, a.board_count a_bc, 
        b.stock_name b_nm, b.board_count b_bc, a.trade_date,
        c.board_count c_bc_next
    FROM lu a
    JOIN lu b ON a.pfx=b.pfx AND a.di=b.di AND a.board_count>b.board_count
    LEFT JOIN lu c ON c.stock_code=b.stock_code AND c.di=b.di+1
    WHERE a.board_count>=2 AND b.board_count=1
    ORDER BY RANDOM() LIMIT 10
""").fetchall()
print(f"  样本示例(家族内 A高标+B首板 同日):")
for r in rows:
    nxt = f"B次日{r[6]}板" if r[6] else "B次日断"
    print(f"    {r[0]}: {r[1]}({r[2]}板) & {r[3]}(1板) {r[5]} → {nxt}")

# 量化统计: 家族内高标+首板同日,首板次日晋级率
print("\n=== 家族内接力换棒晋级率 ===")
r = conn.execute("""
    WITH di AS (SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
                FROM (SELECT DISTINCT trade_date FROM limit_up_pool)),
    lu AS (
        SELECT l.stock_code, l.trade_date, l.board_count,
               SUBSTR(l.initials,1,2) pfx, d.di
        FROM limit_up_pool l JOIN di d ON l.trade_date=d.trade_date
        WHERE l.initials IS NOT NULL AND LENGTH(l.initials)>=2 AND l.trade_date<='20261130'
    ),
    cases AS (
        SELECT DISTINCT b.stock_code, b.trade_date, b.di
        FROM lu a
        JOIN lu b ON a.pfx=b.pfx AND a.di=b.di 
        WHERE a.board_count>=2 AND b.board_count=1 AND a.stock_code<>b.stock_code
    )
    SELECT 
        COUNT(*) n,
        SUM(CASE WHEN c.board_count>=2 THEN 1 ELSE 0 END)*1.0/COUNT(*) promote_rate
    FROM cases cs
    LEFT JOIN lu c ON c.stock_code=cs.stock_code AND c.di=cs.di+1
""").fetchone()
print(f"  家族内首板(有≥2板同门在前)次日晋级 2板率: {r[0]} 样本 {r[1]:.1%}")

db.close()
