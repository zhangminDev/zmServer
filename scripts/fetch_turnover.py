"""
回填 实际换手率(turnover_rate_f) + 换手率(turnover_rate) + 量比(volume_ratio)
数据源: tushare daily_basic (按交易日全市场，含自由流通换手率)
可续传: 已回填的交易日跳过
"""
import sys
import time
sys.path.insert(0, 'D:/workspace/zmServer')

import tushare as ts
import pandas as pd
from loguru import logger
from tqdm import tqdm
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

logger.add('D:/workspace/zmServer/logs/turnover.log', rotation='50 MB', level='INFO',
           format='{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}')

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

db = DatabaseManager()
conn = db.conn

# 1. 确保列存在（旧库可能没有）
def ensure_col(table, col, typ='DOUBLE'):
    cols = [c[0] for c in conn.execute(f"DESCRIBE {table}").fetchall()]
    if col not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        logger.info(f"{table} 新增列 {col}")

ensure_col('limit_up_pool', 'turnover_rate')
ensure_col('limit_up_pool', 'turnover_rate_f')
ensure_col('limit_up_pool', 'volume_ratio')
ensure_col('broken_board', 'turnover_rate_f')

# 2. 续传记录表
conn.execute("""
    CREATE TABLE IF NOT EXISTS turnover_done (
        trade_date VARCHAR(10) PRIMARY KEY,
        done_at TIMESTAMP
    )
""")
done = set(r[0] for r in conn.execute("SELECT trade_date FROM turnover_done").fetchall())

# 3. 全部交易日及其涉及股票
date_codes = conn.execute("""
    SELECT trade_date, array_agg(DISTINCT stock_code) as codes FROM (
        SELECT trade_date, stock_code FROM limit_up_pool
        UNION ALL
        SELECT trade_date, stock_code FROM broken_board
    ) GROUP BY trade_date ORDER BY trade_date
""").df()

todo = [row for _, row in date_codes.iterrows() if row['trade_date'] not in done]
print(f"交易日总数: {len(date_codes)}, 待回填: {len(todo)}")

# staging
conn.execute("DROP TABLE IF EXISTS turnover_stage")
conn.execute("""
    CREATE TABLE turnover_stage (
        trade_date VARCHAR(10), stock_code VARCHAR(10),
        turnover_rate DOUBLE, turnover_rate_f DOUBLE, volume_ratio DOUBLE
    )
""")

STAGE_SQL = "INSERT INTO turnover_stage VALUES (?, ?, ?, ?, ?)"
batch = []
processed = 0

for row in tqdm(todo, desc="换手率"):
    d = row['trade_date']
    target_codes = set(row['codes'])
    try:
        df = pro.daily_basic(trade_date=d,
                             fields='ts_code,turnover_rate,turnover_rate_f,volume_ratio')
        if df is not None and not df.empty:
            df = df[df['ts_code'].isin(target_codes)]
            for _, r in df.iterrows():
                batch.append((
                    d, r['ts_code'],
                    float(r['turnover_rate']) if pd.notna(r['turnover_rate']) else None,
                    float(r['turnover_rate_f']) if pd.notna(r['turnover_rate_f']) else None,
                    float(r['volume_ratio']) if pd.notna(r['volume_ratio']) else None,
                ))
        batch.append((d, '__DONE__', None, None, None))  # 标记该日期已处理
        if len(batch) >= 3000:
            conn.executemany(STAGE_SQL, batch)
            batch = []
        conn.execute("INSERT OR REPLACE INTO turnover_done VALUES (?, CURRENT_TIMESTAMP)", [d])
        processed += 1
        time.sleep(0.15)
    except Exception as e:
        logger.error(f"{d} daily_basic 失败: {e}")
        time.sleep(1.5)
        continue

if batch:
    conn.executemany(STAGE_SQL, batch)

# 4. 一次性 UPDATE 回填
print("\n回填 limit_up_pool ...")
conn.execute("""
    UPDATE limit_up_pool AS lu
    SET turnover_rate = s.turnover_rate,
        turnover_rate_f = s.turnover_rate_f,
        volume_ratio = s.volume_ratio
    FROM turnover_stage s
    WHERE lu.trade_date = s.trade_date AND lu.stock_code = s.stock_code
      AND s.stock_code != '__DONE__'
""")
print("回填 broken_board ...")
conn.execute("""
    UPDATE broken_board AS bb
    SET turnover_rate_f = s.turnover_rate_f
    FROM turnover_stage s
    WHERE bb.trade_date = s.trade_date AND bb.stock_code = s.stock_code
      AND s.stock_code != '__DONE__'
""")

# 5. 校验
chk = conn.execute("""
    SELECT COUNT(*) total,
           COUNT(turnover_rate_f) has_f,
           ROUND(AVG(turnover_rate_f),2) avg_f,
           MAX(turnover_rate_f) max_f
    FROM limit_up_pool
""").df()
print("\n=== limit_up_pool 换手率填充情况 ===")
print(chk.to_string(index=False))

conn.execute("DROP TABLE IF EXISTS turnover_stage")
db.close()
print("\n完成。本次处理交易日:", processed)
