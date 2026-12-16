"""
十大股东采集 - tushare 按报告期批量翻页版
优势: 每报告期全市场仅需~9次API调用(offset翻页)，远快于逐只akshare(4.5h)
逻辑: 报告期从新到旧遍历，每只股票只保留最新一期前十大，涨停池股票全覆盖后停止
"""
import sys
import time
sys.path.insert(0, 'D:/workspace/zmServer')

import tushare as ts
import pandas as pd
from loguru import logger
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

logger.add('D:/workspace/zmServer/logs/holders.log', rotation='50 MB', level='INFO',
           format='{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}')

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

# 报告期: 从新到旧 (当前2026-12，2026Q3已披露完毕)
PERIODS = ['20260930', '20260630', '20260331', '20251231', '20250930', '20250630', '20250331', '20241231']
PAGE = 6000
FIELDS = 'ts_code,ann_date,holder_name,hold_amount,hold_ratio,hold_share_type,holder_rank,period'

db = DatabaseManager()
conn = db.conn

# 目标股票 = 涨停池全部股票
target = set(r[0] for r in conn.execute("SELECT DISTINCT stock_code FROM limit_up_pool").fetchall())
print(f"涨停池目标股票: {len(target)} 只")

# 已采集(最新一期)的股票，跳过
captured = set(r[0] for r in conn.execute("SELECT DISTINCT stock_code FROM stock_holders").fetchall())
print(f"已有股东数据: {len(captured)} 只")

# 清理旧的akshare数据(格式可能不一致，统一用tushare重采)——保留，直接补充最新一期
next_id = conn.execute("SELECT COALESCE(MAX(id),0)+1 FROM stock_holders").fetchone()[0]

INSERT_SQL = """
    INSERT INTO stock_holders
    (id, stock_code, ann_date, end_date, holder_name, hold_amount, hold_ratio, hold_share_type, rank)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

total_inserted = 0

for period in PERIODS:
    remaining = target - captured
    if not remaining:
        print("\n所有目标股票已覆盖，提前结束")
        break
    print(f"\n=== 报告期 {period}: 还差 {len(remaining)} 只 ===")
    offset = 0
    period_new = 0
    while True:
        try:
            df = pro.top10_holders(period=period, offset=offset, fields=FIELDS)
        except Exception as e:
            logger.error(f"{period} offset={offset} 调用失败: {e}")
            time.sleep(2)
            break
        if df is None or df.empty:
            break

        batch = []
        codes_this_page = set(df['ts_code'])
        for code in codes_this_page:
            if code not in remaining:
                continue  # 已有更新一期 或 不在目标
            sub = df[df['ts_code'] == code]
            for _, r in sub.iterrows():
                hname = str(r.get('holder_name', '') or '')
                if not hname or hname == 'nan':
                    continue
                rank_raw = r.get('holder_rank', None)
                rank_int = int(float(rank_raw)) if pd.notna(rank_raw) else 0
                batch.append((
                    next_id, code,
                    str(r.get('ann_date', '') or ''),
                    period,
                    hname,
                    float(r['hold_amount']) if pd.notna(r.get('hold_amount')) else 0.0,
                    float(r['hold_ratio']) if pd.notna(r.get('hold_ratio')) else 0.0,
                    str(r.get('hold_share_type', '') or ''),
                    rank_int,
                ))
                next_id += 1
            captured.add(code)
            remaining.discard(code)

        if batch:
            conn.executemany(INSERT_SQL, batch)
            total_inserted += len(batch)
            period_new += len(batch)

        offset += PAGE
        if len(df) < PAGE:  # 最后一页
            break
        if not remaining:   # 目标已满
            break
        time.sleep(0.3)     # 轻微限速避免触发频控

    print(f"  {period}: 本期新增 {period_new} 行, 累计覆盖 {len(captured & target)}/{len(target)} 只")

print(f"\n完成: 本次插入 {total_inserted} 行")
res = conn.execute("""
    SELECT COUNT(*), COUNT(DISTINCT stock_code) FROM stock_holders
""").fetchone()
print(f"stock_holders 总计: {res[0]} 条, {res[1]} 只股票")
cov = conn.execute("""
    SELECT COUNT(DISTINCT stock_code) FROM stock_holders
    WHERE stock_code IN (SELECT DISTINCT stock_code FROM limit_up_pool)
""").fetchone()[0]
print(f"涨停池股票覆盖率: {cov}/{len(target)} = {cov*100//max(len(target),1)}%")
db.close()
