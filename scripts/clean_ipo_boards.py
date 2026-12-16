"""拉取上市日期 + 识别IPO连板 + 清理"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import tushare as ts
import pandas as pd
from config import TUSHARE_TOKEN
from src.data.db import DatabaseManager

ts.set_token(TUSHARE_TOKEN)
pro = ts.pro_api()

db = DatabaseManager()
conn = db.conn

# 1. 拉取全部股票上市日期
print("=== 拉取股票列表 ===")
basic_l = pro.stock_basic(exchange='', list_status='L', fields='ts_code,name,list_date')
basic_d = pro.stock_basic(exchange='', list_status='D', fields='ts_code,name,list_date')
basic_all = pd.concat([basic_l, basic_d], ignore_index=True)
print(f"在市: {len(basic_l)}, 退市: {len(basic_d)}, 合计: {len(basic_all)}")

# 存入表（日期统一为YYYY-MM-DD格式方便DuckDB解析）
conn.execute("CREATE TABLE IF NOT EXISTS stock_list_dates (stock_code VARCHAR(10) PRIMARY KEY, list_date VARCHAR(10))")
for _, row in basic_all.iterrows():
    ld = str(row['list_date'])
    # 转为 YYYY-MM-DD
    if len(ld) == 8 and '-' not in ld:
        ld = f"{ld[:4]}-{ld[4:6]}-{ld[6:]}"
    conn.execute("INSERT OR REPLACE INTO stock_list_dates VALUES (?, ?)",
                 [row['ts_code'], ld])

# 2. 识别IPO连板(上市40天内 >= 3连板)
print("\n=== IPO连板识别(上市40天内, >=3连板) ===")
ipo_stocks = conn.execute("""
    SELECT 
        lu.stock_code,
        lu.stock_name,
        ld.list_date,
        MIN(lu.trade_date) as first_zt_date,
        MAX(lu.board_count) as max_board,
        COUNT(*) as records,
        DATEDIFF('day', strptime(ld.list_date, '%Y-%m-%d')::DATE, strptime(MIN(lu.trade_date), '%Y%m%d')::DATE) as days_after_list
    FROM limit_up_pool lu
    JOIN stock_list_dates ld ON lu.stock_code = ld.stock_code
    WHERE lu.board_count >= 3
      AND strptime(lu.trade_date, '%Y%m%d')::DATE <= strptime(ld.list_date, '%Y-%m-%d')::DATE + INTERVAL '40 days'
    GROUP BY lu.stock_code, lu.stock_name, ld.list_date
    ORDER BY max_board DESC
""").df()

print(f"识别出 {len(ipo_stocks)} 只股票的连板属于IPO定价行为:")
print(ipo_stocks.head(25).to_string(index=False))

# 3. 计算要删除的总行数
del_count = conn.execute("""
    SELECT COUNT(*) FROM limit_up_pool lu
    JOIN stock_list_dates ld ON lu.stock_code = ld.stock_code
    WHERE lu.board_count >= 3
      AND strptime(lu.trade_date, '%Y%m%d')::DATE <= strptime(ld.list_date, '%Y-%m-%d')::DATE + INTERVAL '40 days'
""").fetchone()[0]

total = conn.execute("SELECT COUNT(*) FROM limit_up_pool").fetchone()[0]
print(f"\n将清理 {del_count} 条涨停记录 (总 {total} 条, 占比 {del_count*100/total:.1f}%)")

# 4. 执行清理
if del_count > 0:
    print("\n正在清理...")
    # 删除上市40天内且>=3连板的记录
    # 注意：保留这些股票40天之后的正常连板
    conn.execute("""
        DELETE FROM limit_up_pool 
        WHERE id IN (
            SELECT lu.id FROM limit_up_pool lu
            JOIN stock_list_dates ld ON lu.stock_code = ld.stock_code
            WHERE lu.board_count >= 3
              AND strptime(lu.trade_date, '%Y%m%d')::DATE <= strptime(ld.list_date, '%Y-%m-%d')::DATE + INTERVAL '40 days'
        )
    """)
    
    remaining = conn.execute("SELECT COUNT(*) FROM limit_up_pool").fetchone()[0]
    print(f"清理完成: {total} -> {remaining} (删除 {total-remaining} 条)")
    
    # 验证：剩余最高连板
    print("\n清理后最高连板TOP10:")
    top = conn.execute("""
        SELECT trade_date, stock_name, stock_code, board_count, initials
        FROM limit_up_pool ORDER BY board_count DESC LIMIT 10
    """).df()
    print(top.to_string(index=False))

db.close()
