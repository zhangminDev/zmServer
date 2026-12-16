"""
将2026-12-01之后的数据导出为验证集，并从主表中删除
用途: 模型回测验证，不参与训练
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from src.data.db import DatabaseManager
import pandas as pd

CUTOFF_DATE = "20261201"  # 这个日期之后的数据不参与训练

db = DatabaseManager()
conn = db.conn

# 1. 导出验证集
print(f"=== 导出 {CUTOFF_DATE} 之后的数据作为验证集 ===\n")

zt_val = conn.execute(
    f"SELECT * FROM limit_up_pool WHERE trade_date >= ? ORDER BY trade_date",
    [CUTOFF_DATE]
).df()

zb_val = conn.execute(
    f"SELECT * FROM broken_board WHERE trade_date >= ? ORDER BY trade_date",
    [CUTOFF_DATE]
).df()

print(f"验证集涨停: {len(zt_val)} 条 ({zt_val['trade_date'].nunique() if not zt_val.empty else 0} 个交易日)")
print(f"验证集断板: {len(zb_val)} 条")

# 保存到单独文件
val_dir = Path("D:/workspace/zmServer/data_store/validation")
val_dir.mkdir(parents=True, exist_ok=True)

if not zt_val.empty:
    zt_val.to_csv(val_dir / "limit_up_val.csv", index=False, encoding='utf-8-sig')
if not zb_val.empty:
    zb_val.to_csv(val_dir / "broken_val.csv", index=False, encoding='utf-8-sig')

print(f"\n已保存到: {val_dir}/")

# 2. 从主表删除
if not zt_val.empty:
    conn.execute(f"DELETE FROM limit_up_pool WHERE trade_date >= ?", [CUTOFF_DATE])
if not zb_val.empty:
    conn.execute(f"DELETE FROM broken_board WHERE trade_date >= ?", [CUTOFF_DATE])

# 3. 更新同步状态（回退到11月底）
conn.execute(
    "INSERT OR REPLACE INTO sync_state (task_name, last_date, last_sync_at, total_records) VALUES (?, ?, CURRENT_TIMESTAMP, ?)",
    ["limit_up", "20261128", conn.execute("SELECT COUNT(*) FROM limit_up_pool").fetchone()[0] + conn.execute("SELECT COUNT(*) FROM broken_board").fetchone()[0]]
)

# 4. 验证结果
remaining = conn.execute("SELECT MAX(trade_date) FROM limit_up_pool").fetchone()[0]
total_zt = conn.execute("SELECT COUNT(*) FROM limit_up_pool").fetchone()[0]
total_zb = conn.execute("SELECT COUNT(*) FROM broken_board").fetchone()[0]

print(f"\n=== 清理完成 ===")
print(f"主表最新日期: {remaining}")
print(f"训练集涨停: {total_zt} 条")
print(f"训练集断板: {total_zb} 条")
print(f"\n回测时运行: python scripts/backtest.py --start 20261201")

db.close()
