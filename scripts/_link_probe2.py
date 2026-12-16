import sys, shutil, os, time
sys.path.insert(0, 'D:/workspace/zmServer')
import duckdb
SRC = 'D:/workspace/zmServer/data_store/limit_up.duckdb'
DST = 'D:/workspace/zmServer/data_store/_ro_copy.duckdb'
try:
    shutil.copy2(SRC, DST)
    print("copy ok size=", os.path.getsize(DST))
except Exception as e:
    print("COPY_FAIL:", type(e).__name__, str(e)[:160]); sys.exit(1)
try:
    c = duckdb.connect(DST, read_only=True)
    print("READ_OK")
except Exception as e:
    print("OPEN_FAIL:", str(e)[:160]); sys.exit(1)

for nm in ['森特股份', '首开股份']:
    r = c.execute("SELECT MIN(trade_date),MAX(trade_date),COUNT(*),MAX(board_count) FROM limit_up_pool WHERE stock_name=?", [nm]).fetchone()
    print(nm, '区间/涨停次数/峰值板:', r)

print('--- 同板日(两只票同日都涨停) ---')
co = c.execute("""SELECT a.trade_date, a.board_count, b.board_count
    FROM limit_up_pool a JOIN limit_up_pool b ON a.trade_date=b.trade_date
    WHERE a.stock_name='森特股份' AND b.stock_name='首开股份' ORDER BY a.trade_date""").fetchall()
print('同板日数:', len(co))
for d, ba, bb in co:
    print('  ', d, '森特%d板' % ba, '首开%d板' % bb)

print('--- 各自概念/行业/地域标签(最近非空) ---')
for nm in ['森特股份', '首开股份']:
    row = c.execute("""SELECT industry,area,concepts FROM limit_up_pool
        WHERE stock_name=? AND (concepts IS NOT NULL AND concepts<>'') ORDER BY trade_date DESC LIMIT 1""", [nm]).fetchone()
    print(nm, row)

os.remove(DST)
