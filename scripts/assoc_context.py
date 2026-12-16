"""
关联边检索 — 把 assoc_edges(声母/同字/地域/概念共现关联) 织成"无未来"上下文块。
训练与推理共用同一函数, 保证输入分布一致。

防泄露口径(与 render_board 同): 只取截至 T 收盘可观测的边——
  1) 同日关联: date_from=T AND gap_days=0   (两端都在 T 日榜上)
  2) 接力回指: date_to  = T AND gap_days=1..3 (今票 ← 近1-3日旧票, 全是过去信息)
  绝不取 date_from=T AND gap_days>0 (那是 T+1..T+3 的未来票)。
另附当日概念热度(由 limit_up_pool 当日概念聚合, 同样无未来)。

用法(自检): python assoc_context.py 20261113
"""
import sys
sys.path.insert(0, 'D:/workspace/zmServer')
sys.path.insert(0, 'D:/workspace/zmServer/scripts')
from render_board import norm_date


def _concept_heat(conn, d, top=6):
    from collections import Counter
    rows = conn.execute("SELECT concepts FROM limit_up_pool WHERE trade_date=?", [d]).fetchall()
    c = Counter()
    for (cs,) in rows:
        for x in str(cs or '').split(','):
            x = x.strip()
            if x:
                c[x] += 1
    hot = [(k, n) for k, n in c.most_common(top) if n >= 2]
    return hot


def assoc_context(conn, trade_date, max_same=10, max_back=8, min_score=0.5, with_heat=True):
    """返回可直接拼进模型输入的关联边文本块(无未来)。无数据返回 ''。"""
    d = norm_date(trade_date)
    lines = []

    same = conn.execute("""
        SELECT name_from, name_to, angles, score FROM assoc_edges
        WHERE date_from=? AND gap_days=0 AND score>=?
        ORDER BY score DESC, angles LIMIT ?""", [d, min_score, max_same]).fetchall()
    if same:
        lines.append("【同日关联簇(同概念/同基因/同地)】")
        for nf, nt, ag, sc in same:
            lines.append(f"  {nf} ↔ {nt} : {ag}")

    back = conn.execute("""
        SELECT name_from, date_from, name_to, angles FROM assoc_edges
        WHERE date_to=? AND gap_days BETWEEN 1 AND 3 AND score>=?
        ORDER BY gap_days, score DESC LIMIT ?""", [d, min_score, max_back]).fetchall()
    if back:
        lines.append("【接力回指(近日龙头→今日)】")
        for nf, df, nt, ag in back:
            lines.append(f"  今日{nt} ← {df} {nf} : {ag}")

    if with_heat:
        hot = _concept_heat(conn, d)
        if hot:
            lines.append("【当日概念热度】" + " ".join(f"{k}({n})" for k, n in hot))

    return "\n".join(lines)


if __name__ == '__main__':
    from src.data.db import DatabaseManager
    d = sys.argv[1] if len(sys.argv) > 1 else '20261113'
    conn = DatabaseManager().conn
    blk = assoc_context(conn, d)
    print(f"=== {d} 关联边上下文 ===")
    print(blk or "(无)")
