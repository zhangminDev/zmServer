import duckdb
c = duckdb.connect("D:/workspace/zmServer/data_store/limit_up.duckdb", read_only=True)
r = c.execute("""
    SELECT dd.trade_date, dd.rows, dd.done_at,
           (SELECT COUNT(*) FROM daily_bars b WHERE b.trade_date = dd.trade_date) as actual
    FROM daily_done dd
    ORDER BY dd.done_at DESC LIMIT 15
""").fetchall()
print("trade_date | rows_written | done_at | actual_in_daily_bars")
for row in r:
    print(row)
empty = c.execute("SELECT COUNT(*) FROM daily_done WHERE rows=0 OR rows IS NULL").fetchone()[0]
print(f"\nrows=0 的伪完成日: {empty}")
c.close()
