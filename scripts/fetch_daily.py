"""
补采日线 OHLC → daily_bars 表 (v3: 多进程并发 + 批量事务)
数据源: tushare daily (按交易日全市场)

v3 相比 v2:
- ProcessPoolExecutor 而非 ThreadPoolExecutor: 绕开 GIL, 每 worker 独立进程
- Worker 端直接把 DF 转成 tuple list 回传, 避免主线程处理 DataFrame 时缓冲堆积
- 主线程: 每 N 个结果一个事务, executemany 批量写 daily_bars + daily_done
- 独立进度文件 logs/daily_progress.txt, 不受 DuckDB 锁影响
- 续传: daily_done 已记录的日期自动跳过
"""
import sys
import time
from datetime import datetime
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, 'D:/workspace/zmServer')

PROGRESS = Path('D:/workspace/zmServer/logs/daily_progress.txt')
MAX_WORKERS = 6
RETRY = 3
BATCH_TXN = 10  # 每 10 天一个事务, 平摊 WAL fsync
FIELDS = 'ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount'


# ===== 工作进程: 必须模块级函数才能 pickle =====
def _init_worker(token):
    import tushare as ts
    ts.set_token(token)


def _fetch(d):
    """worker 进程: 拉一天 → 转 tuple list → 返回"""
    import tushare as ts
    import pandas as pd
    last_err = None
    for k in range(RETRY):
        try:
            pro = ts.pro_api()
            df = pro.daily(trade_date=d, fields=FIELDS)
            if df is None or df.empty:
                # 空响应通常是 tushare 限流/网络抖动, 视为失败重试
                raise RuntimeError(f"empty df for {d}")
            rows = []
            for r in df.itertuples(index=False):
                def nz(v):
                    return None if pd.isna(v) else float(v)
                rows.append((
                    d, str(r.ts_code),
                    nz(r.open), nz(r.high), nz(r.low), nz(r.close),
                    nz(r.pre_close), nz(r.change), nz(r.pct_chg),
                    nz(r.vol), nz(r.amount),
                ))
            return d, rows, None
        except Exception as e:
            last_err = repr(e)
            time.sleep(1 + k * 2)
    return d, None, last_err


def main():
    import tushare as ts
    from loguru import logger
    from config import TUSHARE_TOKEN
    from src.data.db import DatabaseManager

    logger.add('D:/workspace/zmServer/logs/daily.log', rotation='50 MB', level='INFO',
               format='{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}')

    ts.set_token(TUSHARE_TOKEN)
    db = DatabaseManager()
    conn = db.conn

    conn.execute("""
        CREATE TABLE IF NOT EXISTS daily_bars (
            trade_date VARCHAR(10) NOT NULL,
            ts_code VARCHAR(10) NOT NULL,
            open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
            pre_close DOUBLE, change DOUBLE, pct_chg DOUBLE,
            vol DOUBLE, amount DOUBLE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(trade_date, ts_code)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_daily_code ON daily_bars(ts_code)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS daily_done (
            trade_date VARCHAR(10) PRIMARY KEY,
            rows INTEGER,
            done_at TIMESTAMP
        )
    """)

    done_set = set(r[0] for r in conn.execute("SELECT trade_date FROM daily_done").fetchall())
    all_dates = [r[0] for r in conn.execute(
        "SELECT DISTINCT trade_date FROM limit_up_pool ORDER BY trade_date").fetchall()]
    todo = [d for d in all_dates if d not in done_set]
    total = len(all_dates)
    start_ts = time.time()
    fail_n = 0

    print(f"[v3] 交易日总数 {total}, 已完成 {len(done_set)}, 待采 {len(todo)}, workers={MAX_WORKERS}", flush=True)

    # 真优: 实测 tushare 网络 0.3s, INSERT OR REPLACE 因 PK upsert 灾难性慢 (25s/5000行)
    # 改用普通 INSERT + BEGIN/COMMIT 将 daily_bars 与 daily_done 原子同一事务
    # 崩溃时两者均不提交, 下次从 daily_done 自动重试该日, 不会留下部分写入。
    INS_BARS = """INSERT INTO daily_bars
        (trade_date, ts_code, open, high, low, close, pre_close, change, pct_chg, vol, amount)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)"""
    INS_DONE = "INSERT INTO daily_done (trade_date, rows, done_at) VALUES (?,?,?)"

    def write_progress(done_n, last_date, phase='RUN'):
        el = max(time.time() - start_ts, 1)
        new_done = done_n - done_n_0
        rate = new_done / el * 60  # days/min
        remain = total - done_n
        eta_min = int(remain / rate) if rate > 0 else -1
        line = (f"{datetime.now():%H:%M:%S} | {phase} | done={done_n}/{total} "
                f"({done_n*100//total}%) | rate={rate:.1f}日/分 | ETA={eta_min}分 "
                f"| last={last_date} | fail={fail_n}\n")
        try:
            PROGRESS.write_text(line, encoding='utf-8')
        except Exception:
            pass
        if new_done > 0 and new_done % 10 == 0:
            print(line.strip(), flush=True)

    done_n_0 = len(done_set)
    done_n = done_n_0
    write_progress(done_n, None, 'START')

    if not todo:
        print("无待采日期", flush=True)
        write_progress(done_n, 'DONE', 'FINISH')
        db.close()
        return

    # 攒批: BATCH_TXN 个结果后一次事务提交
    buf_rows = []
    buf_done = []
    last_date = None

    try:
        with ProcessPoolExecutor(
            max_workers=MAX_WORKERS,
            initializer=_init_worker, initargs=(TUSHARE_TOKEN,)
        ) as ex:
            futures = {ex.submit(_fetch, d): d for d in todo}
            for fut in as_completed(futures):
                d, rows, err = fut.result()
                if err is not None:
                    fail_n += 1
                    logger.error(f"{d} 最终失败: {err}")
                    continue
                buf_rows.extend(rows)
                buf_done.append((d, len(rows), datetime.now()))
                last_date = d
                done_n += 1
                write_progress(done_n, last_date)

                if len(buf_done) >= BATCH_TXN:
                    conn.execute("BEGIN TRANSACTION")
                    try:
                        conn.executemany(INS_BARS, buf_rows)
                        conn.executemany(INS_DONE, buf_done)
                        conn.execute("COMMIT")
                    except Exception as e:
                        conn.execute("ROLLBACK")
                        logger.error(f"批量提交失败({len(buf_done)}天): {e}")
                        # 逐日重试 (PK 冲突时只跳过当天)
                        for d2, rws2, at2 in buf_done:
                            try:
                                conn.execute("BEGIN")
                                conn.executemany(INS_BARS,
                                    [r for r in buf_rows if r[0] == d2])
                                conn.execute(INS_DONE, [d2, rws2, at2])
                                conn.execute("COMMIT")
                            except Exception as e2:
                                conn.execute("ROLLBACK")
                                logger.error(f"  {d2} 单独提交也失败: {e2}")
                    buf_rows = []
                    buf_done = []

        # 收尾
        if buf_done:
            conn.execute("BEGIN TRANSACTION")
            try:
                conn.executemany(INS_BARS, buf_rows)
                conn.executemany(INS_DONE, buf_done)
                conn.execute("COMMIT")
            except Exception as e:
                conn.execute("ROLLBACK")
                logger.error(f"收尾批量失败: {e}")
    except KeyboardInterrupt:
        logger.warning("中断; daily_done 已标记的日期下次自动跳过")
        if buf_done:
            try:
                conn.executemany(INS_BARS, buf_rows)
                conn.executemany(INS_DONE, buf_done)
            except Exception:
                pass

    res = conn.execute("SELECT COUNT(*), COUNT(DISTINCT ts_code), COUNT(DISTINCT trade_date) FROM daily_bars").fetchone()
    print(f"\n[daily_bars 最终] {res[0]} 行, {res[1]} 只股票, {res[2]} 个交易日", flush=True)
    write_progress(done_n, 'DONE', 'FINISH')
    db.close()


if __name__ == '__main__':
    main()
