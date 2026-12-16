"""
潜在主升(≥5板)DNA 分析
把每条连板序列归组 → 标记最终峰值。对比 1板/2板 起涨点:
  赢家(峰值≥5板) vs 输家(峰值<5板) 的特征分布, 找出主升苗子的辨识维度。
起涨日限制 ≤20261130, 保证序列有走完的时间。
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

conn = DatabaseManager().conn
CUT = '20261130'

# 连板序列归组: board_count==1 视为新序列起点
conn.execute("CREATE OR REPLACE TEMP TABLE _st AS \
    SELECT *, SUM(CASE WHEN board_count=1 THEN 1 ELSE 0 END) \
        OVER (PARTITION BY stock_code ORDER BY trade_date) sid \
    FROM limit_up_pool WHERE board_count>=1")
conn.execute("CREATE OR REPLACE TEMP TABLE _pk AS \
    SELECT stock_code, sid, MAX(board_count) peak FROM _st GROUP BY 1,2")
conn.execute("CREATE OR REPLACE TEMP TABLE _dy AS \
    SELECT trade_date, COUNT(*) dcount, MAX(board_count) dmax FROM limit_up_pool GROUP BY 1")

# 起涨点视图(1板/2板行) + 序列峰值 + 当日市场结构
def stage(bc):
    return conn.execute(f"""
        SELECT s.*, p.peak, (p.peak>=5) winner, d.dcount, d.dmax
        FROM _st s JOIN _pk p ON s.stock_code=p.stock_code AND s.sid=p.sid
        JOIN _dy d ON s.trade_date=d.trade_date
        WHERE s.board_count={bc} AND s.trade_date<='{CUT}'
    """).fetchall()

cols = [d[0] for d in conn.execute("SELECT * FROM _st LIMIT 0").description]

def seal_bucket(t):
    try:
        v = int(str(t))
    except (ValueError, TypeError):
        return None
    if v < 100000: return '09:30-10:00'
    if v < 110000: return '10:00-11:00'
    if v < 120000: return '11:00-11:30'
    if v < 140000: return '13:00-14:00'
    if v < 143000: return '14:00-14:30'
    return '尾盘14:30后'

def analyze(bc):
    rows = stage(bc)
    idx = {c: i for i, c in enumerate(cols + ['peak', 'winner', 'dcount', 'dmax'])}
    W = [r for r in rows if r[idx['winner']]]
    L = [r for r in rows if not r[idx['winner']]]
    n = len(rows)
    print("\n" + "=" * 60)
    print(f"【{bc}板起涨点】样本 {n} 条 | 赢家(≥5板) {len(W)} = {len(W)/n:.2%} | 输家 {len(L)}")
    print("=" * 60)

    def mean(rs, key, scale=1.0):
        vals = [r[idx[key]] for r in rs if r[idx[key]] is not None]
        return sum(vals) / len(vals) * scale if vals else float('nan')

    def med(rs, key):
        vals = sorted(r[idx[key]] for r in rs if r[idx[key]] is not None)
        return vals[len(vals)//2] if vals else float('nan')

    print(f"{'特征':16s}{'赢家':>12s}{'输家':>12s}{'倍数':>10s}")
    for label, key, sc in [
        ('封单/流通市值', 'seal_ratio', None),
        ('换手率%', 'turnover_rate', 1),
        ('量比', 'volume_ratio', 1),
        ('开板次数', 'open_times', 1),
        ('当日涨停家数', 'dcount', 1),
        ('当日最高板', 'dmax', 1),
    ]:
        if key == 'seal_ratio':
            w = [r[idx['seal_amount']]/r[idx['float_mv']] for r in W
                 if r[idx['seal_amount']] and r[idx['float_mv']]]
            l = [r[idx['seal_amount']]/r[idx['float_mv']] for r in L
                 if r[idx['seal_amount']] and r[idx['float_mv']]]
            wm = sum(w)/len(w) if w else float('nan')
            lm = sum(l)/len(l) if l else float('nan')
            print(f"{label:16s}{wm:>12.4f}{lm:>12.4f}{wm/lm if lm else 0:>9.2f}x")
        else:
            wm, lm = mean(W, key), mean(L, key)
            print(f"{label:16s}{wm:>12.2f}{lm:>12.2f}{wm/lm if lm else 0:>9.2f}x")
        # 中位数更抗极值
    print(f"{'--中位数--':16s}")
    for key in ['turnover_rate', 'volume_ratio']:
        print(f"  {key:14s}{med(W,key):>12.2f}{med(L,key):>12.2f}")

    # 上龙虎榜率
    wl = sum(1 for r in W if r[idx['on_lhb']]) / len(W) if W else 0
    ll = sum(1 for r in L if r[idx['on_lhb']]) / len(L) if L else 0
    print(f"{'上龙虎榜率':16s}{wl:>11.1%}{ll:>11.1%}{wl/ll if ll else 0:>9.2f}x")

    # 封板时段分布
    print(f"\n  首封时段分布 (赢家 vs 输家):")
    for b in ['09:30-10:00', '10:00-11:00', '11:00-11:30', '13:00-14:00', '14:00-14:30', '尾盘14:30后']:
        wc = sum(1 for r in W if seal_bucket(r[idx['first_seal_time']]) == b)
        lc = sum(1 for r in L if seal_bucket(r[idx['first_seal_time']]) == b)
        wp = wc/len(W) if W else 0
        lp = lc/len(L) if L else 0
        print(f"    {b:14s} 赢{wp:>6.1%}  输{lp:>6.1%}  ({wc}/{len(W)} vs {lc}/{len(L)})")

    # 开板次数(硬板 vs 烂板)
    print(f"\n  开板次数占比:")
    for cond, nm in [(lambda x: x == 0, '0次(硬板)')]:
        wp = sum(1 for r in W if cond(r[idx['open_times']] or 0))/len(W) if W else 0
        lp = sum(1 for r in L if cond(r[idx['open_times']] or 0))/len(L) if L else 0
        print(f"    {nm:12s} 赢{wp:>6.1%}  输{lp:>6.1%}")

analyze(1)
analyze(2)
