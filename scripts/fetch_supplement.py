"""
补采: 概念板块 + 十大股东 + 个股属性(地域/行业)
策略: 地域/行业用tushare stock_basic (已包含)，概念用tushare concept，股东用akshare
"""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import tushare as ts
import akshare as ak
import pandas as pd
from loguru import logger
from tqdm import tqdm
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager
from src.data.stock_info import StockInfoCollector

# 配置日志
logger.add(
    str(Path(__file__).parent.parent / "logs" / "supplement.log"),
    rotation="50 MB", level="INFO",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {message}"
)

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

db = DatabaseManager()
conn = db.conn
si = StockInfoCollector(db)

# 获取所有股票
all_stocks = conn.execute("SELECT DISTINCT stock_code, stock_name FROM limit_up_pool").df()
print(f"待补充股票: {len(all_stocks)} 只")

# ==================== 1. 地域/行业 (tushare stock_basic) ====================
print("\n" + "="*50)
print("  [1/3] 拉取地域+行业 (tushare)")
print("="*50)

# stock_basic 包含 area, industry 字段
basic = pro.stock_basic(exchange='', list_status='L',
                        fields='ts_code,name,area,industry,market,list_date')
basic_d = pro.stock_basic(exchange='', list_status='D',
                          fields='ts_code,name,area,industry,market,list_date')
basic_all = pd.concat([basic, basic_d], ignore_index=True)
print(f"获取 {len(basic_all)} 只股票属性")

# 建映射表
stock_props = {}  # code -> {area, industry, market, list_date}
for _, row in basic_all.iterrows():
    stock_props[row['ts_code']] = {
        'area': str(row.get('area', '') or ''),
        'industry': str(row.get('industry', '') or ''),
        'market': str(row.get('market', '') or ''),
        'list_date': str(row.get('list_date', '') or ''),
    }

# 更新 limit_up_pool 的 industry/area
updated = 0
for code, props in stock_props.items():
    conn.execute(
        "UPDATE limit_up_pool SET industry=?, area=? WHERE stock_code=?",
        [props['industry'], props['area'], code]
    )
    updated += 1
print(f"更新涨停表行业/地域: {updated} 只")

# 写入 stock_info
for code, props in stock_props.items():
    name_row = all_stocks[all_stocks['stock_code'] == code]
    stock_name = name_row.iloc[0]['stock_name'] if not name_row.empty else ''
    initials = StockInfoCollector.calc_initials(stock_name)
    keywords = ','.join(StockInfoCollector.extract_name_keywords(stock_name))
    list_dt = props['list_date']
    if len(list_dt) == 8 and '-' not in list_dt:
        list_dt = f"{list_dt[:4]}-{list_dt[4:6]}-{list_dt[6:]}"
    conn.execute("""
        INSERT OR REPLACE INTO stock_info
        (stock_code, stock_name, initials, name_keywords, area_province, industry_l1, board_type, list_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, [code, stock_name, initials, keywords, props['area'], props['industry'],
          props['market'], list_dt])
print(f"写入 stock_info: {len(stock_props)} 条")

# ==================== 2. 概念板块 (tushare) ====================
print("\n" + "="*50)
print("  [2/3] 拉取概念板块 (tushare)")
print("="*50)

stock_concept_map = {}  # code -> [concept1, concept2, ...]

try:
    # tushare 概念列表
    concept_list = pro.concept(src='ts')
    if concept_list is None or concept_list.empty:
        # 用东财概念
        concept_list = pro.concept(src='dc')
    
    print(f"概念板块数: {len(concept_list)}")
    
    for _, row in tqdm(concept_list.iterrows(), total=len(concept_list), desc="概念"):
        try:
            code = row['code']
            name = row['name']
            detail = pro.concept_detail(id=code, fields='ts_code,name')
            if detail is not None and not detail.empty:
                for ts_code in detail['ts_code'].tolist():
                    if ts_code not in stock_concept_map:
                        stock_concept_map[ts_code] = []
                    stock_concept_map[ts_code].append(name)
            time.sleep(0.15)  # tushare限速
        except Exception as e:
            logger.debug(f"概念 {row.get('name','?')} 失败: {e}")
            continue

    print(f"概念映射: {len(stock_concept_map)} 只股票")
except Exception as e:
    logger.error(f"tushare概念接口失败: {e}")
    print("尝试用 akshare 补充...")
    # fallback: 等限流解除后重试

# 写入概念到 stock_info
concept_updated = 0
for code, concepts in stock_concept_map.items():
    concept_str = ','.join(concepts[:20])  # 最多存20个
    conn.execute(
        "UPDATE stock_info SET concepts=? WHERE stock_code=?",
        [concept_str, code]
    )
    concept_updated += 1
print(f"更新概念: {concept_updated} 只")

# ==================== 3. 十大股东 (akshare) ====================
print("\n" + "="*50)
print("  [3/3] 采集十大股东 (akshare)")
print("="*50)

# 先清空旧数据
conn.execute("DELETE FROM stock_holders")

holders_success = 0
holders_fail = 0
codes_to_fetch = all_stocks['stock_code'].tolist()
print(f"需采集: {len(codes_to_fetch)} 只")

for code in tqdm(codes_to_fetch, desc="股东"):
    try:
        symbol = code.split('.')[0]
        df = ak.stock_main_stock_holder(symbol=symbol)
        if df is not None and not df.empty:
            for _, r in df.iterrows():
                holder_name = str(r.get('股东名称', '') or '')
                if not holder_name or holder_name == 'nan':
                    continue
                # 安全转换
                rank_val = r.get('编号', 0)
                try:
                    rank_int = int(float(rank_val)) if pd.notna(rank_val) else 0
                except:
                    rank_int = 0
                ratio_val = r.get('持股比例', 0)
                try:
                    ratio_float = float(ratio_val) if pd.notna(ratio_val) else 0.0
                except:
                    ratio_float = 0.0
                amount_val = r.get('持股数量', 0)
                try:
                    amount_float = float(amount_val) if pd.notna(amount_val) else 0.0
                except:
                    amount_float = 0.0

                next_id = conn.execute("SELECT COALESCE(MAX(id),0)+1 FROM stock_holders").fetchone()[0]
                conn.execute("""
                    INSERT INTO stock_holders
                    (id, stock_code, holder_name, hold_ratio, hold_amount, hold_share_type, end_date, ann_date, rank)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [
                    next_id, code, holder_name,
                    ratio_float, amount_float,
                    str(r.get('股本性质', '') or ''),
                    str(r.get('截至日期', '') or ''),
                    str(r.get('公告日期', '') or ''),
                    rank_int,
                ])
            holders_success += 1
        else:
            holders_fail += 1
        time.sleep(0.3)
    except Exception as e:
        holders_fail += 1
        if holders_fail <= 3:
            logger.debug(f"{code} 失败: {e}")
        continue

    # 每500只打印进度
    if (holders_success + holders_fail) % 500 == 0:
        logger.info(f"股东进度: {holders_success+holders_fail}/{len(codes_to_fetch)}, "
                   f"成功{holders_success}, 失败{holders_fail}")

print(f"\n股东采集完成: 成功 {holders_success}, 失败 {holders_fail}")

# ==================== 最终统计 ====================
print("\n" + "="*50)
print("  采集完成 - 最终统计")
print("="*50)
stats = db.get_stats()
for k, v in stats.items():
    print(f"  {k}: {v}")
holders_total = conn.execute("SELECT COUNT(*) FROM stock_holders").fetchone()[0]
holders_stocks = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM stock_holders").fetchone()[0]
print(f"  stock_holders: {holders_total} 条 ({holders_stocks} 只股票)")
with_industry = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM limit_up_pool WHERE industry != ''").fetchone()[0]
with_area = conn.execute("SELECT COUNT(DISTINCT stock_code) FROM limit_up_pool WHERE area != ''").fetchone()[0]
with_concepts = conn.execute("SELECT COUNT(*) FROM stock_info WHERE concepts != '' AND concepts IS NOT NULL").fetchone()[0]
print(f"  有行业: {with_industry}, 有地域: {with_area}, 有概念: {with_concepts}")

db.close()
print("\n=== ALL DONE ===")
