"""探测日线补采进度(只读, 不干扰正在写的进程)"""
import duckdb
DB = 'D:/workspace/zmServer/data_store/limit_up.duckdb'
try:
    c = duckdb.connect(DB, read_only=True)
    try:
        done = c.execute("SELECT COUNT(*) FROM daily_done").fetchone()[0]
        bars = c.execute("SELECT COUNT(*) FROM daily_bars").fetchone()[0]
        rng = c.execute("SELECT MIN(trade_date),MAX(trade_date) FROM daily_done").fetchone()
        print(f"PROGRESS daily_done={done} daily_bars={bars} range={rng}")
    finally:
        c.close()
except Exception as e:
    print(f"LOCKED_OR_ERR: {type(e).__name__}: {str(e)[:120]}")
