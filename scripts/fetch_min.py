"""
分钟K线采集 (akshare / 东方财富, 仅涨停/炸板"事件当日"的分时) -> min_bars 表。

为什么是"每日向前累积"而不是回填历史:
  - 东财 push2 的 5 分钟线只保留最近几个交易日, 拿不到全年历史;
  - 但每日收盘后把"当天"的涨停/炸板票分时抓下来入库, 攒久了自然就有整段历史。
  - 故本脚本按单个交易日工作: 给定 trade_date, 抓该日事件票的 5 分钟线。

设计:
  - 幂等: min_bars UNIQUE(ts_code,freq,trade_time) + INSERT OR REPLACE; 同日重跑不产生脏数据。
  - 限流: 每只之间 sleep --interval(默认 3s); 撞东财IP限流(连接被断开)则退避 --cooldown 秒后重试。
  - 只存事件当日: 东财返回近几日, 按 (ts_code, trade_date) 过滤后入库。
  - 单只失败不影响整体: try/except 隔离, 继续下一只。

用法:
  python fetch_min.py                       # 抓"今天"的事件票分时
  python fetch_min.py --date 20261217       # 抓指定交易日
  python fetch_min.py --limit 3             # 冒烟: 只抓前3只
  python fetch_min.py --freq 1              # 1分钟粒度(默认 5)
"""
import sys
import time
import argparse
from pathlib import Path
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
from loguru import logger

try:
    import akshare as ak
except Exception as e:  # akshare 未装时给出友好提示
    ak = None
    _AK_IMPORT_ERR = e

from src.data.db import DatabaseManager

TABLE_MIN = "min_bars"
TABLE_DONE = "min_done"

# 东财返回列 -> min_bars 字段
_COLMAP = {
    '时间': 'trade_time', '开盘': 'open', '收盘': 'close',
    '最高': 'high', '最低': 'low', '成交量': 'vol', '成交额': 'amount',
}
# 触发退避重试的错误关键词(东财IP临时限流/连接被切断)
_THROTTLE_HINTS = ('连接', '断开', '限流', '频繁', 'Frequency', '抱歉', 'Max retries', 'Time out', 'timeout')


def ensure_schema(conn):
    """建表(与旧版结构一致, IF NOT EXISTS 幂等)。"""
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {TABLE_MIN} (
            ts_code VARCHAR(12) NOT NULL,
            freq VARCHAR(8) NOT NULL,
            trade_time VARCHAR(20) NOT NULL,
            trade_date VARCHAR(10) NOT NULL,
            open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
            vol DOUBLE, amount DOUBLE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(ts_code, freq, trade_time)
        )
    """)
    conn.execute(f"CREATE INDEX IF NOT EXISTS idx_min_code_date ON {TABLE_MIN}(ts_code, trade_date)")
    conn.execute(f"""
        CREATE TABLE IF NOT EXISTS {TABLE_DONE} (
            ts_code VARCHAR(12) NOT NULL,
            freq VARCHAR(8) NOT NULL,
            year VARCHAR(6) NOT NULL,
            n_rows INTEGER DEFAULT 0,
            done_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(ts_code, freq, year)
        )
    """)


def event_stocks_on_date(conn, trade_date):
    """某交易日 涨停 ∪ 炸板 的去重 ts_code 列表(带交易所后缀)。"""
    rows = conn.execute("""
        SELECT stock_code FROM limit_up_pool WHERE trade_date = ?
        UNION
        SELECT stock_code FROM broken_board WHERE trade_date = ?
    """, [str(trade_date), str(trade_date)]).fetchall()
    return [r[0] for r in rows]


def _bare(ts_code):
    """'000026.SZ' -> '000026' (akshare symbol 用纯6位码)。"""
    return str(ts_code).split('.')[0]


def _freq_param(freq):
    """'5min'->'5'; 也接受直接传 '5'/'1'/'15'/'30'/'60'。"""
    return str(freq).lower().replace('min', '').strip() or '5'


def _fetch_one(ts_code, period, cooldown, max_retry=3):
    """抓单只近几日分时; 撞限流则退避重试。返回 DataFrame(可能空)。"""
    for attempt in range(max_retry):
        try:
            df = ak.stock_zh_a_hist_min_em(symbol=_bare(ts_code), period=period, adjust='')
            return df if df is not None else pd.DataFrame()
        except Exception as e:
            msg = str(e)
            if any(h.lower() in msg.lower() for h in _THROTTLE_HINTS):
                logger.warning(f"{ts_code} 疑似限流/断连, 等 {cooldown}s 重试({attempt+1}/{max_retry})")
                time.sleep(cooldown)
            elif attempt < max_retry - 1:
                time.sleep(5 * (attempt + 1))
            else:
                logger.error(f"{ts_code} 抓取失败: {msg[:120]}")
                return pd.DataFrame()
    return pd.DataFrame()


def _upsert_min(conn, df, ts_code, freq, trade_date):
    """写入分钟线, 仅保留目标交易日; 返回写入行数。"""
    if df is None or df.empty or '时间' not in df.columns:
        return 0
    cols = {cn: en for cn, en in _COLMAP.items() if cn in df.columns}
    if 'trade_time' not in cols.values():
        return 0
    n = 0
    for _, r in df.iterrows():
        tt = str(r['时间'])
        dcompact = tt[:10].replace('-', '')
        if str(trade_date) != dcompact:          # 只存事件当日
            continue
        vals = {en: r.get(cn) for cn, en in _COLMAP.items() if cn in df.columns}
        try:
            conn.execute(
                f"INSERT OR REPLACE INTO {TABLE_MIN} "
                f"(ts_code,freq,trade_time,trade_date,open,high,low,close,vol,amount) "
                f"VALUES (?,?,?,?,?,?,?,?,?,?)",
                [ts_code, freq, tt, dcompact,
                 DatabaseManager._to_native(vals.get('open')), DatabaseManager._to_native(vals.get('high')),
                 DatabaseManager._to_native(vals.get('low')), DatabaseManager._to_native(vals.get('close')),
                 DatabaseManager._to_native(vals.get('vol')), DatabaseManager._to_native(vals.get('amount'))])
            n += 1
        except Exception as e:
            logger.debug(f"分钟写入失败 {ts_code} {tt}: {e}")
    return n


def fetch_day(db, trade_date=None, freq='5min', interval=3.0, cooldown=120, limit=None):
    """抓取 trade_date(默认今天) 当日涨停/炸板票的分时并入库。返回写入总行数。"""
    if ak is None:
        raise RuntimeError(f"akshare 未安装或导入失败: {_AK_IMPORT_ERR}")
    conn = db.conn
    ensure_schema(conn)
    if not trade_date:
        trade_date = datetime.now().strftime('%Y%m%d')
    trade_date = str(trade_date)
    period = _freq_param(freq)

    codes = event_stocks_on_date(conn, trade_date)
    if limit:
        codes = codes[:limit]
    logger.info(f"{trade_date} {freq}: 事件票 {len(codes)} 只, 开始抓取(间隔{interval}s)")

    total = 0
    t0 = time.time()
    for i, code in enumerate(codes, 1):
        df = _fetch_one(code, period, cooldown)
        got = _upsert_min(conn, df, code, freq, trade_date)
        total += got
        logger.info(f"[{i}/{len(codes)}] {code} 写入 {got} 行")
        if i < len(codes):
            time.sleep(interval)

    logger.info(f"完成: {trade_date} 共写入 {total} 行, 用时 {(time.time()-t0)/60:.1f} 分钟")
    return total


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='涨停/炸板事件当日分钟K线采集(akshare/东财)')
    ap.add_argument('--date', default=None, help='交易日 YYYYMMDD, 默认今天')
    ap.add_argument('--freq', default='5min', help="5min / 1min / 15min ...(默认5)")
    ap.add_argument('--interval', type=float, default=3.0, help='每只之间间隔秒(防东财IP限流)')
    ap.add_argument('--cooldown', type=int, default=120, help='撞限流后退避秒数')
    ap.add_argument('--limit', type=int, default=None, help='本轮最多处理几只(冒烟用)')
    a = ap.parse_args()

    db = DatabaseManager()
    try:
        fetch_day(db, trade_date=a.date, freq=a.freq,
                  interval=a.interval, cooldown=a.cooldown, limit=a.limit)
    finally:
        db.close()
