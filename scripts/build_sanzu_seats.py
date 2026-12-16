"""
三板组关联席位名单: 手动种子 + 龙虎榜自动挖掘
- sanzu_seats 表存名单
- 自动挖掘: 统计在小盘高连板票"首板抱团买 & 三板集中卖"事件中高频出现的营业部
依赖: dragon_tiger_inst 采集完成
"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
import pandas as pd
from loguru import logger
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

# 运行时探测 float_mv 单位: 涨停票流通市值中位数 >1e6 视为元, 否则万元
med = conn.execute("SELECT MEDIAN(float_mv) FROM limit_up_pool WHERE float_mv>0").fetchone()[0] or 0
MV_IN_YUAN = med > 1e6
MV_CAP = 40e8 if MV_IN_YUAN else 40e4   # 40亿
print(f"float_mv 中位数={med:.0f} → 判定单位={'元' if MV_IN_YUAN else '万元'}, 40亿阈值={MV_CAP:.0f}")

# 探测 top_inst.side 取值(卖出向编码不确定, 运行时打印确认)
sides = conn.execute("SELECT DISTINCT side FROM dragon_tiger_inst").df()['side'].tolist()
print(f"dragon_tiger_inst.side 取值: {sides}")
SELL_SIDE = '1' if '1' in [str(s) for s in sides] else '0'  # 默认1=卖, 无则退0
print(f"本次按卖出向 side={SELL_SIDE} 统计砸盘席位")

conn.execute("""
    CREATE TABLE IF NOT EXISTS sanzu_seats (
        seat_name VARCHAR(200) PRIMARY KEY,   -- 匹配用关键词(营业部简称)
        full_name VARCHAR(300),               -- 备注
        source VARCHAR(20),                   -- manual / mined
        hit_runs INTEGER DEFAULT 0,           -- 命中连板事件数(挖掘得分)
        added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
""")

# 1. 用户提供的 7 个核心席位（存关键词，匹配 exalter 时用 LIKE）
MANUAL_SEATS = [
    ('华鑫证券', '西安锦业路'),
    ('华鑫证券', '上海源深路'),
    ('华鑫证券', '西安分公司'),
    ('联储证券', '宁波分公司'),
    ('华源证券', '深圳分公司'),
    ('天风证券', '江阴人民东路'),
    ('华林证券', '深圳福华三路'),
    ('万联证券', '云南分公司'),
    ('粤开证券', '广州分公司'),
]
for firm, branch in MANUAL_SEATS:
    kw = branch if firm not in branch else branch
    # 用 券商+分支 组合关键词，匹配时同时 LIKE 两部分
    conn.execute(
        "INSERT OR IGNORE INTO sanzu_seats (seat_name, full_name, source) VALUES (?, ?, 'manual')",
        [f"{firm}{branch}", f"{firm}·{branch}"])
print(f"手动种子席位: {len(MANUAL_SEATS)} 个")

# 2. 自动挖掘：找"小盘 + 高连板 + 三板放量出货"的连板事件，统计其龙虎榜席位频次
#    先构建候选事件（这里用简化规则，精准版在 detect_sanzu 完成后迭代）
print("\n=== 自动挖掘高频协同席位 ===")
# 2a. 小盘高连板票(max_board>=3, 首板流通市值<40亿)
candidate_runs = conn.execute(f"""
    SELECT lu.stock_code, MAX(lu.board_count) AS mx, MIN(lu.trade_date) AS d0, MAX(lu.trade_date) AS d1
    FROM limit_up_pool lu
    WHERE lu.float_mv < {MV_CAP} AND lu.float_mv > 0
    GROUP BY lu.stock_code
    HAVING MAX(lu.board_count) >= 3
""").df()
print(f"小盘高连板候选股票: {len(candidate_runs)} 只")

# 2b. 统计这些票在三板卖出侧(砸盘)出现的营业部频次
if len(candidate_runs) > 0:
    seat_freq = conn.execute(f"""
        SELECT i.exalter, COUNT(DISTINCT i.stock_code) as stocks,
               COUNT(*) as appearances
        FROM dragon_tiger_inst i
        JOIN (
            SELECT stock_code, MAX(trade_date) as top_date, MAX(board_count) as mx
            FROM limit_up_pool
            WHERE float_mv < {MV_CAP} AND float_mv > 0
            GROUP BY stock_code HAVING MAX(board_count) >= 3
        ) r ON i.stock_code = r.stock_code
        WHERE i.side = '{SELL_SIDE}'   -- 卖向
          AND i.exalter NOT LIKE '%机构%'
          AND i.exalter NOT LIKE '%沪股通%'
          AND i.exalter NOT LIKE '%深股通%'
        GROUP BY i.exalter
        ORDER BY stocks DESC
        LIMIT 60
    """).df()
    print(f"高连板小票卖出营业部 TOP{len(seat_freq)}:")
    mined = 0
    for _, r in seat_freq.iterrows():
        seat = r['exalter']
        if r['stocks'] >= 3:  # 至少3只票才算协同
            conn.execute("""
                INSERT OR IGNORE INTO sanzu_seats (seat_name, full_name, source, hit_runs)
                VALUES (?, ?, 'mined', ?)
            """, [seat, seat, int(r['stocks'])])
            mined += 1
        if mined >= 40:
            break
    print(f"自动挖掘补充席位: {mined} 个")

total = conn.execute("SELECT COUNT(*) FROM sanzu_seats").fetchone()[0]
print(f"\nsanzu_seats 总席位: {total}")
for _, r in conn.execute("SELECT source, COUNT(*) c FROM sanzu_seats GROUP BY source").df().iterrows():
    print(f"  {r['source']}: {r['c']}")
db.close()
