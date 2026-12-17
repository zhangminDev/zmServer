"""
大盘指数日线采集 (上证指数 / 深证成指 / 创业板指)
数据源: tushare pro.index_daily; 存 DuckDB 表 index_daily。

设计要点:
  - 幂等: UNIQUE(ts_code, trade_date) + INSERT OR REPLACE, 重复运行只覆盖当日行。
  - 增量: 读 sync_state('index') 的最后日期, 只拉 [last ~ today]; 非交易日 API 自然返回空。
  - 无未来/无副作用: 只做数据采集, 不涉及模型。

用法:
  python fetch_index.py               # 增量(默认): 从上次同步日补到今天
  python fetch_index.py --backfill    # 全量回填: 从 DATA_START_DATE 到今天
  (daily_update.py 会以依赖注入 db 的方式调用 update_index(db), 不重复开库)
"""
import sys
import time
import argparse
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import tushare as ts
import pandas as pd
from loguru import logger

from src.data.db import DatabaseManager
from config import TUSHARE_TOKEN, DATA_START_DATE, REQUEST_INTERVAL, MAX_RETRIES, RETRY_DELAY

TABLE_INDEX = "index_daily"

# 目标指数: (tushare ts_code, 中文别名)
INDEX_LIST = [
    ("000001.SH", "上证指数"),
    ("399001.SZ", "深证成指"),
    ("399006.SZ", "创业板指"),
]

_COLS = ['ts_code', 'name', 'trade_date', 'open', 'high', 'low', 'close',
         'pre_close', 'change', 'pct_chg', 'vol', 'amount']


def _get_pro():
    """初始化并返回 tushare pro 句柄 (需在已加载 .env 的环境)。"""
    if not TUSHARE_TOKEN:
        raise RuntimeError("未配置 TUSHARE_TOKEN, 无法采集指数数据")
    ts.set_token(TUSHARE_TOKEN)
    return ts.pro_api()


def ensure_index_table(conn):
    """建表(幂等)。index_daily 独立于涨停表, 不复用。"""
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {TABLE_INDEX} (
            ts_code VARCHAR(12) NOT NULL,
            name VARCHAR(20),
            trade_date VARCHAR(10) NOT NULL,
            open DOUBLE,
            high DOUBLE,
            low DOUBLE,
            close DOUBLE,
            pre_close DOUBLE,
            change DOUBLE,
            pct_chg DOUBLE,
            vol DOUBLE,
            amount DOUBLE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(ts_code, trade_date)
        )
    """)
    conn.execute(f"CREATE INDEX IF NOT EXISTS idx_index_date ON {TABLE_INDEX}(trade_date)")


def _fetch_one(pro, code, name, start, end) -> pd.DataFrame:
    """拉单个指数在 [start, end] 区间的日线。"""
    for attempt in range(MAX_RETRIES):
        try:
            df = pro.index_daily(ts_code=code, start_date=start, end_date=end)
            if df is None or df.empty:
                return pd.DataFrame()
            df = df.copy()
            df['name'] = name
            df['trade_date'] = df['trade_date'].astype(str)
            return df
        except Exception as e:
            if attempt < MAX_RETRIES - 1:
                wait = RETRY_DELAY * (attempt + 1)
                logger.warning(f"{name}({code}) 拉取失败({e}), {wait}s 后重试...")
                time.sleep(wait)
            else:
                logger.error(f"{name}({code}) 拉取最终失败: {e}")
                return pd.DataFrame()
    return pd.DataFrame()


def _upsert(conn, df: pd.DataFrame) -> int:
    """INSERT OR REPLACE 写入, 返回处理行数。"""
    if df is None or df.empty:
        return 0
    for c in _COLS:
        if c not in df.columns:
            df[c] = None
    placeholders = ', '.join(['?'] * len(_COLS))
    sql = f"INSERT OR REPLACE INTO {TABLE_INDEX} ({', '.join(_COLS)}) VALUES ({placeholders})"
    n = 0
    for _, row in df[_COLS].iterrows():
        try:
            conn.execute(sql, [DatabaseManager._to_native(row[c]) for c in _COLS])
            n += 1
        except Exception as e:
            logger.debug(f"指数写入失败 {row.get('ts_code')} {row.get('trade_date')}: {e}")
    return n


def update_index(db: DatabaseManager, pro=None, backfill=False) -> int:
    """
    采集/增量更新指数日线。依赖注入 db(复用调用方连接, 不重复开库)。

    Returns: 本次写入/更新的总行数
    """
    conn = db.conn
    ensure_index_table(conn)
    pro = pro or _get_pro()

    today = datetime.now().strftime('%Y%m%d')
    if backfill:
        start = DATA_START_DATE.replace('-', '')
    else:
        last = db.get_last_sync_date('index')
        start = last.replace('-', '') if last else DATA_START_DATE.replace('-', '')

    logger.info(f"指数采集区间: {start} ~ {today}")
    total = 0
    detail = []
    for code, name in INDEX_LIST:
        df = _fetch_one(pro, code, name, start, today)
        k = _upsert(conn, df)
        total += k
        detail.append(f"{name}:{k}")
        time.sleep(REQUEST_INTERVAL)

    db.update_sync_state('index', today, total)
    logger.info(f"指数日线更新完成 ({', '.join(detail)}), 累计 {total} 行")
    return total


def latest_snapshot(db: DatabaseManager) -> str:
    """返回最新交易日三大指数一句话摘要(供日更统计打印)。"""
    conn = db.conn
    try:
        mx = conn.execute(f"SELECT MAX(trade_date) FROM {TABLE_INDEX}").fetchone()
        if not mx or not mx[0]:
            return "指数: 库内暂无数据"
        d = str(mx[0])
        rows = conn.execute(
            f"SELECT name, close, pct_chg FROM {TABLE_INDEX} WHERE trade_date=?", [d]
        ).fetchall()
        parts = [f"{n}{c:.0f}({p:+.2f}%)" for n, c, p in rows]
        return f"指数[{d}] " + " ".join(parts) if parts else f"指数[{d}] 无"
    except Exception as e:
        return f"指数摘要获取失败: {e}"


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='大盘指数日线采集')
    ap.add_argument('--backfill', action='store_true', help='全量回填历史(默认增量)')
    args = ap.parse_args()

    db = DatabaseManager()
    try:
        n = update_index(db, backfill=args.backfill)
        print(latest_snapshot(db))
        print(f"完成: 本次写入/更新 {n} 行")
    finally:
        db.close()
