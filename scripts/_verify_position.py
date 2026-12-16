"""
验证"身位+首封时间"对同概念/同地规律的影响:
  假设A: 同概念组内,身位(board_count)越高,次日晋级率越高
  假设B: 同身位下,先封(first_seal_time早)的更强
  假设C: 有后封跟风票时,先封龙头的持续性(反推效应)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn
END = '20261130'
MAX_DAILY = 150

conn.execute("""
    CREATE OR REPLACE TEMP TABLE _vd AS
    SELECT trade_date FROM limit_up_pool WHERE trade_date<=?
    GROUP BY trade_date HAVING COUNT(*)<=?
""", [END, MAX_DAILY])

# 每票次日是否晋级(T+1再涨停)
conn.execute("""
    CREATE OR REPLACE TEMP TABLE _promote AS
    WITH di AS (SELECT trade_date, ROW_NUMBER() OVER (ORDER BY trade_date) di
                FROM (SELECT DISTINCT trade_date FROM daily_bars))
    SELECT l.stock_code, l.trade_date, l.board_count,
           COALESCE(CAST(l.first_seal_time AS INTEGER), 999999) fst,
           CASE WHEN l2.stock_code IS NOT NULL THEN 1 ELSE 0 END t1_lu
    FROM limit_up_pool l
    JOIN _vd v ON v.trade_date=l.trade_date
    JOIN di d1 ON d1.trade_date=l.trade_date
    LEFT JOIN di d2 ON d2.di=d1.di+1
    LEFT JOIN limit_up_pool l2 ON l2.stock_code=l.stock_code AND l2.trade_date=d2.trade_date
    WHERE l.trade_date<=? AND l.concepts IS NOT NULL AND l.concepts<>'' AND l.concepts<>'nan'
""", [END])

print("=" * 70)
print("【假设A】同概念组内 身位(板高) vs 次日晋级率")
print("=" * 70)
for bc in range(1, 7):
    r = conn.execute(f"""
        SELECT COUNT(*) n, AVG(t1_lu) rate FROM _promote WHERE board_count={bc}
    """).fetchone()
    print(f"  {bc}板: 样本 {r[0]:6d}  次日涨停率 {r[1]:.1%}")

print("\n" + "=" * 70)
print("【假设B】同概念+同身位下,先封 vs 后封 次日晋级率")
print("=" * 70)
# 在同一概念同一板高的组内,按首封时间排名,看排名与晋级率
conn.execute("""
    CREATE OR REPLACE TEMP TABLE _exploded AS
    SELECT p.stock_code, p.trade_date, p.board_count, p.fst, p.t1_lu,
           UNNEST(STRING_TO_ARRAY(p2.concepts, ',')) AS concept
    FROM _promote p
    JOIN limit_up_pool p2 ON p2.stock_code=p.stock_code AND p2.trade_date=p.trade_date
    WHERE p2.concepts IS NOT NULL AND p2.concepts<>'' AND p2.concepts<>'nan'
""")
r = conn.execute("""
    WITH grp AS (
        SELECT concept, trade_date, board_count,
               ROW_NUMBER() OVER (PARTITION BY concept,trade_date,board_count
                                  ORDER BY fst) seal_rank,
               COUNT(*) OVER (PARTITION BY concept,trade_date,board_count) grp_n,
               stock_code, trade_date2, t1_lu
        FROM (SELECT *, trade_date AS trade_date2 FROM _exploded)
        WHERE grp_check(concept, trade_date, board_count)
    )
    SELECT 1
""").fetchall() if False else None

# seal_rank 需要 grp_n>=2 才有意义(组内多个同板票)
rows = conn.execute("""
    WITH ranked AS (
        SELECT concept, trade_date, board_count, stock_code, t1_lu, fst,
               ROW_NUMBER() OVER (PARTITION BY concept,trade_date,board_count
                                  ORDER BY fst) seal_rank,
               COUNT(*) OVER (PARTITION BY concept,trade_date,board_count) grp_n
        FROM _exploded
    )
    SELECT seal_rank, COUNT(*) n, AVG(t1_lu) rate
    FROM ranked WHERE grp_n>=2 AND board_count BETWEEN 1 AND 4
    GROUP BY seal_rank HAVING COUNT(*)>=30 ORDER BY seal_rank LIMIT 6
""").fetchall()
print("  (同概念+同板高组内,按首封先后排名)")
for sr, n, rate in rows:
    lbl = '先封(龙一)' if sr == 1 else f'第{sr}封'
    print(f"  组内排{sr} [{lbl}]: 样本 {n:5d}  次日涨停率 {rate:.1%}")

print("\n" + "=" * 70)
print("【假设C】跟风效应:某概念当日 跟风票越多,龙头(最高板)次日是否更强")
print("=" * 70)
rows = conn.execute("""
    WITH cd AS (  -- concept-day 热度
        SELECT concept, trade_date, COUNT(*) heat, MAX(board_count) max_bc
        FROM _exploded GROUP BY concept, trade_date
    ),
    leader AS (   -- 该概念当日最高板票(取先封)
        SELECT e.concept, e.trade_date, e.stock_code, e.t1_lu,
               ROW_NUMBER() OVER (PARTITION BY e.concept,e.trade_date
                                  ORDER BY e.board_count DESC, e.fst) lr
        FROM _exploded e
    )
    SELECT 
        CASE WHEN cd.heat=1 THEN '1(独苗)' WHEN cd.heat=2 THEN '2' 
             WHEN cd.heat BETWEEN 3 AND 4 THEN '3-4' ELSE '5+' END heat_bucket,
        COUNT(*) n, AVG(leader.t1_lu) leader_rate
    FROM leader JOIN cd ON cd.concept=leader.concept AND cd.trade_date=leader.trade_date
    WHERE leader.lr=1 AND leader.trade_date<=?
    GROUP BY 1 ORDER BY leader_rate DESC
""", [END]).fetchall()
print("  (概念当日涨停家数 → 该概念龙一头次日晋级率)")
for hb, n, rate in rows:
    print(f"  板块热度 {hb:8s}: 样本 {n:5d}  龙一次日涨停率 {rate:.1%}")

print("\n" + "=" * 70)
print("【身位差】同概念组内 龙一 与 龙二 板高差 → 龙一持续性")
print("=" * 70)
rows = conn.execute("""
    WITH ranked AS (
        SELECT concept, trade_date, stock_code, board_count, t1_lu, fst,
               ROW_NUMBER() OVER (PARTITION BY concept,trade_date
                                  ORDER BY board_count DESC, fst) rk,
               MAX(board_count) OVER (PARTITION BY concept,trade_date) mx,
               MIN(board_count) OVER (PARTITION BY concept,trade_date) mn
        FROM _exploded
    )
    SELECT 
        CASE WHEN mx-mn>=3 THEN '差>=3板' WHEN mx-mn=2 THEN '差2板' 
             WHEN mx-mn=1 THEN '差1板' ELSE '全平(0差)' END gap_label,
        COUNT(*) n, AVG(t1_lu) rate
    FROM ranked WHERE rk=1 AND mx>=2
    GROUP BY 1 ORDER BY rate DESC
""").fetchall()
for gl, n, rate in rows:
    print(f"  板块内身位 {gl:10s}: 样本 {n:5d}  龙一次日涨停率 {rate:.1%}")

db.close()
