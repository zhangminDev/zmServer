"""
重算并扩展名称派生字段 (需在流水线结束、数据库空闲后运行)
三表: limit_up_pool / broken_board / stock_info
新增/刷新列:
  initials       全字声母串 (克来机电→KLJD)
  name_core      剥强通用词后的核心词 (首开股份→首开)
  initials_core  核心词声母 (顺控发展→SKFZ; 若确认剥'发展'则→SK)
  weak_suffix    残留弱行业词标记 (''或'发展'/'科技'...)
另建 name_core_override: 用户确认后登记"某票剥弱词"的特例, 优先级最高
"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import pandas as pd
from src.data.db import DatabaseManager
from src.data.stock_info import StockInfoCollector

db = DatabaseManager()
conn = db.conn

TABLES = ['limit_up_pool', 'broken_board', 'stock_info']

# 确保列存在
for t in TABLES:
    cols = [c[0] for c in conn.execute(f"DESCRIBE {t}").fetchall()]
    for col, typ in [('initials', 'VARCHAR(20)'), ('name_core', 'VARCHAR(50)'),
                     ('initials_core', 'VARCHAR(20)'), ('weak_suffix', 'VARCHAR(20)')]:
        if col not in cols:
            conn.execute(f"ALTER TABLE {t} ADD COLUMN {col} {typ}")
            print(f"{t} 新增列 {col}")

# 用户覆盖表(手动登记: 确认把某票的弱词也剥掉)
conn.execute("""
    CREATE TABLE IF NOT EXISTS name_core_override (
        stock_code VARCHAR(10) PRIMARY KEY,
        strip_weak BOOLEAN DEFAULT TRUE,   -- 是否剥掉弱行业词
        note VARCHAR(100),
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
""")

# 收集所有名称
names = set()
for t in TABLES:
    try:
        for (n,) in conn.execute(f"SELECT DISTINCT stock_name FROM {t} WHERE stock_name IS NOT NULL").fetchall():
            if n:
                names.add(n)
    except Exception as e:
        print(f"读 {t} 名称失败: {e}")

# name → (initials_full, name_core, initials_core, weak_suffix)
mapping = []
for n in names:
    full = StockInfoCollector.calc_initials(n)               # KLJD
    core_word, weak = StockInfoCollector.calc_name_core(n)   # 首开, ''
    core_ini = StockInfoCollector.calc_initials(core_word)   # 核心词声母
    mapping.append((n, full, core_word, core_ini, weak))

conn.execute("DROP TABLE IF EXISTS tmp_name_init")
conn.execute("""CREATE TEMP TABLE tmp_name_init(
    stock_name VARCHAR, initials VARCHAR, name_core VARCHAR,
    initials_core VARCHAR, weak_suffix VARCHAR)""")
conn.executemany("INSERT INTO tmp_name_init VALUES (?,?,?,?,?)", mapping)

# 三表批量回填
for t in TABLES:
    try:
        conn.execute(f"""
            UPDATE {t} SET
                initials = n.initials,
                name_core = n.name_core,
                initials_core = n.initials_core,
                weak_suffix = n.weak_suffix
            FROM tmp_name_init n WHERE {t}.stock_name = n.stock_name
        """)
        print(f"{t}: initials/name_core/initials_core/weak_suffix 已刷新")
    except Exception as e:
        print(f"更新 {t} 失败: {e}")

# 应用用户覆盖: 登记了 strip_weak 的票, 把弱词也从 core 剥掉
ov = conn.execute("SELECT stock_code, strip_weak FROM name_core_override WHERE strip_weak=TRUE").df()
if not ov.empty:
    conn.execute("""
        UPDATE stock_info SET
            name_core = CASE WHEN weak_suffix!='' THEN
                SUBSTRING(name_core, 1, LENGTH(name_core)-LENGTH(weak_suffix))
            ELSE name_core END
        WHERE stock_code IN (SELECT stock_code FROM name_core_override WHERE strip_weak=TRUE)
          AND weak_suffix != ''
    """)
    # 重算这些票剥弱词后的核心声母
    for _, r in ov.iterrows():
        info = conn.execute("SELECT name_core FROM stock_info WHERE stock_code=?",
                            [r['stock_code']]).fetchone()
        if info and info[0]:
            ci = StockInfoCollector.calc_initials(info[0])
            conn.execute("UPDATE stock_info SET initials_core=? WHERE stock_code=?", [ci, r['stock_code']])
    print(f"已对 {len(ov)} 只登记确认的票剥除弱行业词")
else:
    print("name_core_override 为空(未登记弱词剥除确认)")

# 验证
print("\n=== 验证 ===")
for name in ['克来机电', '首开股份', '顺控发展', '顺钠股份', '二六三', '金开新能']:
    r = conn.execute("""
        SELECT DISTINCT initials, name_core, initials_core, weak_suffix
        FROM limit_up_pool WHERE stock_name=?
        UNION SELECT DISTINCT initials, name_core, initials_core, weak_suffix
        FROM stock_info WHERE stock_name=?
    """, [name, name]).df()
    print(f"  {name}:")
    for _, x in r.iterrows():
        print(f"      full={x['initials']}  core={x['name_core']}  核心声母={x['initials_core']}  弱词={x['weak_suffix']!r}")

conn.execute("DROP TABLE IF EXISTS tmp_name_init")
db.close()
print("\n名称派生字段重算完成")
