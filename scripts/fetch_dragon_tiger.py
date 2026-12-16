"""
补采龙虎榜数据: tushare top_list(榜单) + top_inst(席位明细)
新表: dragon_tiger, dragon_tiger_inst
新列: limit_up_pool.on_lhb (是否上龙虎榜)
可续传: 已采的交易日跳过
"""
import sys
import time
from datetime import datetime
sys.path.insert(0, 'D:/workspace/zmServer')

import tushare as ts
import pandas as pd
from loguru import logger
from tqdm import tqdm
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

logger.add('D:/workspace/zmServer/logs/lhb.log', rotation='50 MB', level='INFO',
           format='{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}')

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

db = DatabaseManager()
conn = db.conn

# 1. 建表 + 加列
conn.execute("""
    CREATE TABLE IF NOT EXISTS dragon_tiger (
        id INTEGER PRIMARY KEY,
        trade_date VARCHAR(10) NOT NULL,
        stock_code VARCHAR(10) NOT NULL,
        stock_name VARCHAR(50),
        close DOUBLE,
        pct_change DOUBLE,
        turnover_rate DOUBLE,
        amount DOUBLE,
        l_buy DOUBLE,
        l_sell DOUBLE,
        l_amount DOUBLE,
        net_amount DOUBLE,
        net_rate DOUBLE,
        amount_rate DOUBLE,
        float_values DOUBLE,
        reason TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(trade_date, stock_code, reason)
    )
""")
conn.execute("""
    CREATE TABLE IF NOT EXISTS dragon_tiger_inst (
        id INTEGER PRIMARY KEY,
        trade_date VARCHAR(10) NOT NULL,
        stock_code VARCHAR(10) NOT NULL,
        exalter VARCHAR(200),
        buy DOUBLE,
        buy_rate DOUBLE,
        sell DOUBLE,
        sell_rate DOUBLE,
        net_buy DOUBLE,
        side VARCHAR(10),
        reason TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
""")
conn.execute("CREATE INDEX IF NOT EXISTS idx_lhb_code ON dragon_tiger(stock_code)")
conn.execute("CREATE INDEX IF NOT EXISTS idx_lhb_inst_code ON dragon_tiger_inst(stock_code)")
conn.execute("CREATE INDEX IF NOT EXISTS idx_lhb_inst_seat ON dragon_tiger_inst(exalter)")

# limit_up_pool 加 on_lhb 列
cols = [c[0] for c in conn.execute("DESCRIBE limit_up_pool").fetchall()]
if 'on_lhb' not in cols:
    conn.execute("ALTER TABLE limit_up_pool ADD COLUMN on_lhb BOOLEAN DEFAULT FALSE")
    logger.info("limit_up_pool 新增列 on_lhb")

# 续传
conn.execute("""
    CREATE TABLE IF NOT EXISTS lhb_done (
        trade_date VARCHAR(10) PRIMARY KEY,
        list_rows INTEGER,
        inst_rows INTEGER,
        done_at TIMESTAMP
    )
""")
done = set(r[0] for r in conn.execute("SELECT trade_date FROM lhb_done").fetchall())

# 交易日: 用 limit_up_pool 已覆盖的日期
all_dates = [r[0] for r in conn.execute(
    "SELECT DISTINCT trade_date FROM limit_up_pool ORDER BY trade_date"
).fetchall()]
todo_dates = [d for d in all_dates if d not in done]
print(f"交易日总数: {len(all_dates)}, 待采: {len(todo_dates)}")

# id 起点
next_id_lhb = conn.execute("SELECT COALESCE(MAX(id),0)+1 FROM dragon_tiger").fetchone()[0]
next_id_inst = conn.execute("SELECT COALESCE(MAX(id),0)+1 FROM dragon_tiger_inst").fetchone()[0]

LHB_SQL = """INSERT OR IGNORE INTO dragon_tiger
    (id, trade_date, stock_code, stock_name, close, pct_change, turnover_rate,
     amount, l_buy, l_sell, l_amount, net_amount, net_rate, amount_rate, float_values, reason)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""

INST_SQL = """INSERT INTO dragon_tiger_inst
    (id, trade_date, stock_code, exalter, buy, buy_rate, sell, sell_rate, net_buy, side, reason)
    VALUES (?,?,?,?,?,?,?,?,?,?,?)"""


def num(v):
    if pd.isna(v):
        return None
    try:
        return float(v)
    except Exception:
        return None


def s(v):
    if pd.isna(v):
        return ''
    return str(v)


try:
    pbar = tqdm(total=len(todo_dates), desc="龙虎榜", unit="日")
    for d in todo_dates:
        # top_list
        try:
            tl = pro.top_list(trade_date=d)
        except Exception as e:
            logger.error(f"{d} top_list: {e}")
            tl = pd.DataFrame()
        time.sleep(0.3)
        # top_inst
        try:
            ti = pro.top_inst(trade_date=d)
        except Exception as e:
            logger.error(f"{d} top_inst: {e}")
            ti = pd.DataFrame()
        time.sleep(0.3)

        lhb_batch = []
        if tl is not None and not tl.empty:
            for _, r in tl.iterrows():
                lhb_batch.append((
                    next_id_lhb, d, s(r.get('ts_code')), s(r.get('name')),
                    num(r.get('close')), num(r.get('pct_change')), num(r.get('turnover_rate')),
                    num(r.get('amount')), num(r.get('l_buy')), num(r.get('l_sell')),
                    num(r.get('l_amount')), num(r.get('net_amount')), num(r.get('net_rate')),
                    num(r.get('amount_rate')), num(r.get('float_values')),
                    s(r.get('reason')),
                ))
                next_id_lhb += 1

        inst_batch = []
        if ti is not None and not ti.empty:
            for _, r in ti.iterrows():
                inst_batch.append((
                    next_id_inst, d, s(r.get('ts_code')), s(r.get('exalter')),
                    num(r.get('buy')), num(r.get('buy_rate')),
                    num(r.get('sell')), num(r.get('sell_rate')),
                    num(r.get('net_buy')), s(r.get('side')), s(r.get('reason')),
                ))
                next_id_inst += 1

        if lhb_batch:
            conn.executemany(LHB_SQL, lhb_batch)
        if inst_batch:
            conn.executemany(INST_SQL, inst_batch)
        conn.execute("INSERT OR REPLACE INTO lhb_done (trade_date, list_rows, inst_rows, done_at) VALUES (?, ?, ?, ?)",
                     [d, len(lhb_batch), len(inst_batch), datetime.now()])
        pbar.set_postfix_str(f"榜{len(lhb_batch)} 席{len(inst_batch)}")
        pbar.update(1)
    pbar.close()
except KeyboardInterrupt:
    logger.warning("用户中断，已写入日期已在 lhb_done 标记，重跑可续")
finally:
    # 标记 limit_up_pool.on_lhb
    print("\n回填 limit_up_pool.on_lhb ...")
    conn.execute("""
        UPDATE limit_up_pool SET on_lhb = TRUE
        WHERE EXISTS (
            SELECT 1 FROM dragon_tiger dt
            WHERE dt.trade_date = limit_up_pool.trade_date
              AND dt.stock_code = limit_up_pool.stock_code
        )
    """)

res_lhb = conn.execute("SELECT COUNT(*), COUNT(DISTINCT stock_code), COUNT(DISTINCT trade_date) FROM dragon_tiger").fetchone()
res_inst = conn.execute("SELECT COUNT(*), COUNT(DISTINCT stock_code), COUNT(DISTINCT exalter) FROM dragon_tiger_inst").fetchone()
print(f"\ndragon_tiger:       {res_lhb[0]} 行, {res_lhb[1]} 只股票, {res_lhb[2]} 个交易日")
print(f"dragon_tiger_inst:  {res_inst[0]} 行, {res_inst[1]} 只股票, {res_inst[2]} 个席位")

flag = conn.execute("SELECT COUNT(*) FROM limit_up_pool WHERE on_lhb=TRUE").fetchone()
print(f"limit_up_pool.on_lhb=TRUE: {flag[0]} 条")

db.close()
print("\n龙虎榜回填完成")
