import sys
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
c = DatabaseManager().conn
NM = '延边刺客'
tot, mn, mx, nd = c.execute(
    "SELECT COUNT(*),MIN(reply_date),MAX(reply_date),COUNT(DISTINCT reply_date) FROM tgb_self_reply WHERE author_name=?",
    [NM]).fetchone()
print(f'{NM}: 总{tot} 范围 {mn} ~ {mx} 去重发言日{nd}')
print('\n== 按月分布(找断档) ==')
rows = c.execute("""SELECT substr(reply_date,1,7) ym, COUNT(*), COUNT(DISTINCT reply_date)
                    FROM tgb_self_reply WHERE author_name=? GROUP BY 1 ORDER BY 1""", [NM]).fetchall()
prev = None
for ym, cnt, days in rows:
    gap = ''
    if prev:
        py, pm = int(prev[:4]), int(prev[5:7])
        ny, nm2 = int(ym[:4]), int(ym[5:7])
        diff = (ny - py) * 12 + (nm2 - pm)
        if diff > 1:
            gap = f'  <<< 缺 {diff-1} 个月'
    print(f'  {ym}: {cnt:6d}条 /{days:2d}天{gap}')
    prev = ym
