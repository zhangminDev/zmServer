"""
用 tushare 同花顺概念接口补采概念数据
"""
import sys
import time
sys.path.insert(0, 'D:/workspace/zmServer')

import tushare as ts
import pandas as pd
from tqdm import tqdm
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

db = DatabaseManager()
conn = db.conn

# 需要过滤的无区分度概念（太宽泛）
NOISE_CONCEPTS = {
    '融资融券', '沪深300样本股', '上证50样本股', '上证180成份股',
    '上证380成份股', '中证500成份股', '中证1000成份股',
    '深证成指样本股', '创业板成份股', '沪股通', '深股通',
    '转融券标的', '机构的股票', '机构重仓', '基金重仓',
    'QFII重仓', '社保重仓', '券商重仓', '保险重仓',
    '标准普尔', 'MSCI中国', '富时罗素', '标普道琼斯',
    'B股', 'AH股', 'H股', '红筹架构', '中概股回归',
    'IPO受益', '新股解套', '次新股', '举牌',
    '定增加权', '增持回购', '股权激励', '股权激励修正',
    '破股价', '破发股', '低价股', '高价股', '中盘', '小盘', '大盘',
    '昨日涨停', '昨日连板', '昨日触板', '昨日涨停_含一字',
    '机构监测', '沪市', '深市', '创业板', '科创板', '北交所',
    'ST板块', '*ST板块', '风险警示板',
}

# 1. 拉概念列表
print("=== 拉取同花顺概念列表 ===")
concepts = pro.ths_index(exchange='A', type='N')
print(f"总概念数: {len(concepts)}")

# 过滤
useful_concepts = concepts[~concepts['name'].isin(NOISE_CONCEPTS)]
# 再过滤 count > 500 的太宽泛概念
useful_concepts = useful_concepts[useful_concepts['count'] <= 500]
print(f"过滤后有效概念: {len(useful_concepts)}")

# 2. 逐概念拉成分股
print("\n=== 拉取概念成分股 ===")
stock_concept_map = {}  # con_code -> [concept_name1, ...]

for _, row in tqdm(useful_concepts.iterrows(), total=len(useful_concepts), desc="概念"):
    try:
        ts_code = row['ts_code']
        name = row['name']
        members = pro.ths_member(ts_code=ts_code)
        if members is not None and not members.empty:
            for con_code in members['con_code'].tolist():
                if con_code not in stock_concept_map:
                    stock_concept_map[con_code] = []
                stock_concept_map[con_code].append(name)
        time.sleep(0.3)  # 限速
    except Exception as e:
        logger_msg = f"  {name} 失败: {e}"
        print(logger_msg)
        time.sleep(1)
        continue

print(f"\n概念映射完成: {len(stock_concept_map)} 只股票有概念标签")

# 3. 写入数据库
print("\n=== 写入 stock_info + limit_up_pool ===")

# 更新 stock_info
updated_info = 0
for code, con_list in stock_concept_map.items():
    concept_str = ','.join(con_list[:30])  # 最多保留30个概念
    conn.execute(
        "UPDATE stock_info SET concepts=? WHERE stock_code=?",
        [concept_str, code]
    )
    updated_info += 1
print(f"stock_info 更新概念: {updated_info} 条")

# 更新 limit_up_pool
updated_zt = 0
for code, con_list in stock_concept_map.items():
    concept_str = ','.join(con_list[:10])  # 涨停表存前10个
    conn.execute(
        "UPDATE limit_up_pool SET concepts=? WHERE stock_code=? AND (concepts='' OR concepts IS NULL)",
        [concept_str, code]
    )
    updated_zt += 1
print(f"limit_up_pool 更新概念: {updated_zt} 条")

# 4. 验证
print("\n=== 验证 ===")
sample = conn.execute("""
    SELECT stock_code, stock_name, concepts FROM stock_info 
    WHERE concepts != '' AND concepts IS NOT NULL 
    ORDER BY LENGTH(concepts) DESC LIMIT 5
""").df()
print("概念最丰富的5只:")
for _, r in sample.iterrows():
    concepts_list = str(r['concepts']).split(',')
    print(f"  {r['stock_name']}({r['stock_code']}): {len(concepts_list)}个概念 - {','.join(concepts_list[:8])}...")

# 统计
total_with_concepts = conn.execute(
    "SELECT COUNT(*) FROM stock_info WHERE concepts != '' AND concepts IS NOT NULL"
).fetchone()[0]
print(f"\n有概念标签的股票: {total_with_concepts} / {conn.execute('SELECT COUNT(*) FROM stock_info').fetchone()[0]}")

db.close()
print("\n=== DONE ===")
