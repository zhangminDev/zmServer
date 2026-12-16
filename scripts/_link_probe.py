import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import duckdb, os
DB = 'D:/workspace/zmServer/data_store/limit_up.duckdb'
try:
    c = duckdb.connect(DB, read_only=True)
    print("READ_OK")
    for nm in ['森特股份', '首开股份']:
        r = c.execute("SELECT MIN(trade_date),MAX(trade_date),COUNT(*),MAX(board_count) FROM limit_up_pool WHERE stock_name=?", [nm]).fetchone()
        print(nm, '涨停次数/区间/峰值板:', r)
    # 同板日(两只票同一天都涨停)
    co = c.execute("""
        SELECT a.trade_date, a.board_count, b.board_count
        FROM limit_up_pool a JOIN limit_up_pool b
          ON a.trade_date=b.trade_date
        WHERE a.stock_name='森特股份' AND b.stock_name='首开股份'
        ORDER BY a.trade_date""").fetchall()
    print('同板日数:', len(co))
    for d, ba, bb in co:
        print('  ', d, '森特%d板' % ba, '首开%d板' % bb)
except Exception as e:
    print("READ_FAIL:", type(e).__name__, str(e)[:200])
