"""检查概念和行业的多值覆盖情况"""
import sys; sys.path.insert(0,'D:/workspace/zmServer')
from src.data.db import DatabaseManager
db = DatabaseManager()
conn = db.conn

# 1. 概念覆盖情况
print("=== 概念板块覆盖 ===")
r = conn.execute("""
    SELECT 
        COUNT(*) as total,
        COUNT(CASE WHEN concepts IS NOT NULL AND concepts != '' THEN 1 END) as has_concepts,
        ROUND(AVG(ARRAY_LENGTH(String_split(concepts, ','))), 1) as avg_concepts
    FROM stock_info
    WHERE concepts IS NOT NULL AND concepts != ''
""").df()
print(f"有概念标签的股票: {r.iloc[0]['has_concepts']} 只")
print(f"平均每只概念数: {r.iloc[0]['avg_concepts']} 个")

# 2. 概念数量分布
print("\n=== 概念数量分布 ===")
dist = conn.execute("""
    SELECT 
        ARRAY_LENGTH(String_split(concepts, ',')) as num_concepts,
        COUNT(*) as stock_count
    FROM stock_info
    WHERE concepts IS NOT NULL AND concepts != ''
    GROUP BY num_concepts
    ORDER BY num_concepts
""").df()
print(dist.to_string(index=False))

# 3. 示例: 几只妖股的所有概念
print("\n=== 示例: 多概念股票 ===")
examples = conn.execute("""
    SELECT stock_name, concepts, industry_l1 
    FROM stock_info 
    WHERE stock_name IN ('克来机电','中通客车','松发股份','双成药业','圣龙股份')
""").df()
for _, row in examples.iterrows():
    concepts_list = row['concepts'].split(',') if row['concepts'] else []
    print(f"\n  {row['stock_name']} (行业: {row['industry_l1']})")
    print(f"  共{len(concepts_list)}个概念: {concepts_list}")

# 4. 行业情况 - 检查是否有申万二级
print("\n\n=== 行业字段说明 ===")
r2 = conn.execute("SELECT COUNT(DISTINCT industry_l1) FROM stock_info WHERE industry_l1 IS NOT NULL").fetchone()
print(f"不重复行业数: {r2[0]} 个 (申万一级分类，每只股票归属唯一行业)")

# 5. 查看是否有更细粒度的行业数据
print("\n=== 数据库中 stock_info 表的列 ===")
cols = conn.execute("DESCRIBE stock_info").df()
print(cols[['column_name', 'data_type']].to_string(index=False))

db.close()
