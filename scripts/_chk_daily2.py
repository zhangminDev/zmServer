import duckdb
try:
    c = duckdb.connect("D:/workspace/zmServer/data_store/limit_up.duckdb", read_only=True)
    try:
        n = c.execute("SELECT COUNT(*) FROM daily_done").fetchone()[0]
        mn = c.execute("SELECT MIN(trade_date) FROM daily_done").fetchone()[0]
        mx = c.execute("SELECT MAX(trade_date) FROM daily_done").fetchone()[0]
        rows = c.execute("SELECT COUNT(*) FROM daily_bars").fetchone()[0]
        print(f"PROGRESS daily_done={n} range={mn}..{mx} bars={rows}")
    except Exception as e:
        print("TBL_ERR", type(e).__name__, str(e)[:150])
    c.close()
except Exception as e:
    print("LOCKED_OR_ERR", type(e).__name__, str(e)[:150])
