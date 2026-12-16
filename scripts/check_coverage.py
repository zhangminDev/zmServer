"""检查概念和行业覆盖情况"""
import sys; sys.path.insert(0,'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
conn = db.conn

# 概念数量分布
print("=== 每只股票的概念数量分布 ===")
r = conn.execute("""
    SELECT 
        CASE 
            WHEN concepts IS NULL OR concepts = '' THEN '0个'
            WHEN ARRAY_LENGTH(String_split(concepts, ',')) <= 3 THEN '1-3个'
            WHEN ARRAY_LENGTH(String_split(concepts, ',')) <= 10 THEN '4-10个'
            WHEN ARRAY_LENGTH(String_split(concepts, ',')) <= 20 THEN '11-20个'
            ELSE '21-30个'
        END as bucket,
        COUNT(*) as cnt
    FROM stock_info
    GROUP BY bucket
    ORDER BY cnt DESC
""").df()
print(r.to_string(index=False))

# 示例: 克来机电的所有概念
print("\n=== 示例: 克来机电 ===")
row = conn.execute("SELECT concepts FROM stock_info WHERE stock_name='克来机电'").fetchone()
if row and row[0]:
    concepts = row[0].split(',')
    print(f"  共 {len(concepts)} 个概念: {concepts}")

# 示例: 万泰生物
print("\n=== 示例: 中通客车 ===")
row = conn.execute("SELECT concepts FROM stock_info WHERE stock_name='中通客车'").fetchone()
if row and row[0]:
    concepts = row[0].split(',')
    print(f"  共 {len(concepts)} 个概念: {concepts}")

# 行业分布
print("\n=== 行业分布(前15) ===")
ind = conn.execute("""
    SELECT industry_l1, COUNT(*) as cnt 
    FROM stock_info 
    WHERE industry_l1 != '' AND industry_l1 IS NOT NULL
    GROUP BY industry_l1 ORDER BY cnt DESC LIMIT 15
""").df()
print(ind.to_string(index=False))

# 地域分布
print("\n=== 地域分布(前15) ===")
area = conn.execute("""
    SELECT area_province, COUNT(*) as cnt 
    FROM stock_info 
    WHERE area_province != '' AND area_province IS NOT NULL
    GROUP BY area_province ORDER BY cnt DESC LIMIT 15
""").df()
print(area.to_string(index=False))

# 统计
total = conn.execute("SELECT COUNT(*) FROM stock_info").fetchone()[0]
with_concepts = conn.execute("SELECT COUNT(*) FROM stock_info WHERE concepts != '' AND concepts IS NOT NULL").fetchone()[0]
avg_concepts = conn.execute("""
    SELECT AVG(ARRAY_LENGTH(String_split(concepts, ','))) 
    FROM stock_info WHERE concepts != '' AND concepts IS NOT NULL
""").fetchone()[0]
print(f"\n总计: {total} 只, 有概念: {with_concepts} 只, 平均概念数: {avg_concepts:.1f}")
db.close()
