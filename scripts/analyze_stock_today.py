"""
analyze_stock_today.py — 个股打板决策 v2
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

target = sys.argv[1] if len(sys.argv) > 1 else '首开股份'
today = sys.argv[2] if len(sys.argv) > 2 else '20261215'


def main():
    db = DatabaseManager()
    conn = db.conn

    # 定位
    row = conn.execute("""
        SELECT stock_code, stock_name, trade_date, board_count, initials
        FROM limit_up_pool 
        WHERE (stock_name LIKE ? OR stock_code = ?) AND trade_date = ?
        LIMIT 1
    """, [f'%{target}%', target, today]).fetchone()
    if not row:
        print(f"未找到 {target}@{today}")
        rows = conn.execute("SELECT trade_date, board_count FROM limit_up_pool WHERE stock_name LIKE ? ORDER BY trade_date DESC LIMIT 5", [f'%{target}%']).fetchall()
        print("最近涨停:", rows)
        return
    code, name, dt, bc, ini = row
    ini = ini or ''
    pfx = ini[:2] if len(ini) >= 2 else ini

    # 从该股**任何历史日**里补 area/concepts/industry/reason
    extra = conn.execute("""
        SELECT COALESCE(area,''), COALESCE(industry,''), 
               COALESCE(concepts,''), COALESCE(reason,'')
        FROM limit_up_pool 
        WHERE stock_code=? AND (area IS NOT NULL AND area<>'') 
           OR (stock_code=? AND concepts IS NOT NULL AND concepts<>'')
        LIMIT 1
    """, [code, code]).fetchone()
    if not extra:
        # fallback: 从 focus_stocks / assoc_index 查
        e2 = conn.execute("SELECT area, industry, concepts FROM assoc_index WHERE stock_code=? LIMIT 1", [code]).fetchone() if conn.execute("SHOW TABLES").fetchall() and ('assoc_index',) in [tuple(r) for r in conn.execute("SHOW TABLES").fetchall()] else None
        extra = e2 if e2 else ('', '', '', '')
    area, ind, concepts, reason = (extra + ('','','',''))[:4]

    print(f"\n{'='*72}")
    print(f"【打板分析】 {name} ({code}) @ {dt}")
    print('='*72)
    print(f"  连板: {bc}板   声母: {ini} (前缀{pfx})   地域: {area or '?'}   行业: {ind or '?'}")
    print(f"  概念: {(concepts or '?')[:80]}")
    print(f"  涨停原因: {reason or '?'}")

    # 大盘
    tot = conn.execute("SELECT COUNT(*), MAX(board_count) FROM limit_up_pool WHERE trade_date=?", [dt]).fetchone()
    burst = tot[0] > 150
    print(f"\n【当日大盘】 {dt} 涨停{tot[0]}只 最高{tot[1]}板 {'⚠ 突发日' if burst else ''}")
    try:
        s = conn.execute("SELECT * FROM daily_sentiment WHERE trade_date=?", [dt]).fetchone()
        if s:
            cols = [d[0] for d in conn.description]
            d = dict(zip(cols, s))
            print(f"  情绪: 涨停{d.get('limit_up_cnt','?')} 炸板率{d.get('broken_rate','?')} "
                  f"连板梯队{d.get('board_ladder','?')} 昨日晋级率{d.get('prev_promote_rate','?')}")
    except Exception as e:
        pass

    # 关联规律命中 (用历史 assoc_edges,12月未参与建模)
    print(f"\n{'-'*72}\n【1. angle_combo 关联规律命中】(基于 ≤11/30 建模)")
    # 从 assoc_stats 里找 "同概念/同地/同声母" 命中的组合
    concept_list = [c.strip() for c in (concepts or '').split(',') if c.strip()]

    hits = conn.execute("""
        SELECT attr_combo, sample_count, hit_rate, avg_score
        FROM assoc_stats
        WHERE (attr_combo LIKE ? OR attr_combo LIKE ?)
           OR (? <> '' AND attr_combo LIKE ?)
        ORDER BY sample_count DESC LIMIT 15
    """, [f'%{pfx}%', f'%{name}%', area, f'%{area}%']).fetchall()

    # 从 pattern_stats.angle_combo 里匹配
    angle_hits = []
    if concepts:
        for cn in concept_list[:5]:
            rows = conn.execute("""
                SELECT pattern_key, n_sample, win_rate_t1, avg_ret_t3, quality_score
                FROM pattern_stats 
                WHERE pattern_type='angle_combo' AND pattern_key LIKE ?
                  AND n_sample >= 10
                ORDER BY quality_score DESC NULLS LAST LIMIT 5
            """, [f'%{cn}%']).fetchall()
            angle_hits.extend([('概念:'+cn, *r) for r in rows])
    if area:
        rows = conn.execute("""
            SELECT pattern_key, n_sample, win_rate_t1, avg_ret_t3, quality_score
            FROM pattern_stats 
            WHERE pattern_type='angle_combo' AND pattern_key LIKE ?
              AND n_sample >= 10
            ORDER BY quality_score DESC NULLS LAST LIMIT 5
        """, [f'%{area}%']).fetchall()
        angle_hits.extend([('地域:'+area, *r) for r in rows])

    if angle_hits:
        seen = set()
        uniq = []
        for tag, k, n, w1, r3, q in angle_hits:
            if k in seen: continue
            seen.add(k)
            uniq.append((tag, k, n, w1, r3, q))
        uniq.sort(key=lambda x: -(x[5] or 0))
        for tag, k, n, w1, r3, q in uniq[:10]:
            r3s = f"{r3:+.1%}" if r3 else "-"
            flag = "✓" if (w1 or 0) >= 0.35 else "·"
            print(f"  {flag} [{tag}] {k:60s} n={n:4d} T+1={w1:.1%} r3={r3s} q={q:.2f}")
    else:
        print("  (无匹配;可能 area/concepts 未填充或概念冷门)")

    # 席位接力
    print(f"\n{'-'*72}\n【2. 席位接力上游 seat_relay】")
    rows = conn.execute("""
        SELECT pattern_key, description, n_sample, win_rate_t1, avg_ret_t3, quality_score
        FROM pattern_stats 
        WHERE pattern_type='seat_relay' AND pattern_key LIKE ?
        ORDER BY quality_score DESC NULLS LAST LIMIT 10
    """, [f'%>{code}@%']).fetchall()
    if rows:
        for k, desc, n, w1, r3, q in rows:
            fn = k.split('>')[0] if '>' in k else ''
            fnm = conn.execute("SELECT stock_name FROM limit_up_pool WHERE stock_code=? LIMIT 1", [fn]).fetchone()
            fnd = fnm[0] if fnm else fn
            r3s = f"{r3:+.1%}" if r3 else "-"
            print(f"  {fnd} → {name} | n={n} T+1={w1:.1%} r3={r3s} q={q:.2f}")
    else:
        print("  (11/30 前无历史接力样本)")

    # 声母对强弱 (ini_pair): 修复字段
    # pattern_stats.ini_pair: win_rate_t1=win_rate_a, avg_ret_t1=板差, extra_a=avg_a, extra_b=avg_b
    print(f"\n{'-'*72}\n【3. 声母组 {pfx} 同期强弱 ini_pair】")
    rows = conn.execute("""
        SELECT pattern_key, n_sample, win_rate_t1, avg_ret_t1
        FROM pattern_stats
        WHERE pattern_type='ini_pair' 
          AND (pattern_key LIKE ? OR pattern_key LIKE ?)
        ORDER BY n_sample DESC LIMIT 12
    """, [f'{pfx}_vs_%', f'%_vs_{pfx}']).fetchall()
    for k, n, wr_a, diff_a in rows:
        pa, pb = k.split('_vs_')
        is_a = (pa == pfx)
        opp = pb if is_a else pa
        # 我方视角
        my_win = wr_a if is_a else (1 - wr_a)
        my_diff = diff_a if is_a else -(diff_a or 0)
        tag = "强" if my_win >= 0.55 else ("弱" if my_win <= 0.45 else "平")
        print(f"  {pfx}({tag}) vs {opp:4s} n={n:3d}  胜率={my_win:.0%}  板差={my_diff:+.2f}")

    # 地域对
    print(f"\n{'-'*72}\n【4. 地域 {area or '?'} 同期强弱 area_pair】")
    if area and area != 'nan':
        rows = conn.execute("""
            SELECT pattern_key, n_sample, win_rate_t1, avg_ret_t1
            FROM pattern_stats
            WHERE pattern_type='area_pair' 
              AND (pattern_key LIKE ? OR pattern_key LIKE ?)
            ORDER BY n_sample DESC LIMIT 10
        """, [f'{area}_vs_%', f'%_vs_{area}']).fetchall()
        for k, n, wr_a, diff_a in rows:
            pa, pb = k.split('_vs_')
            is_a = (pa == area)
            opp = pb if is_a else pa
            my_win = wr_a if is_a else (1 - wr_a)
            my_diff = diff_a if is_a else -(diff_a or 0)
            tag = "强" if my_win >= 0.55 else ("弱" if my_win <= 0.45 else "平")
            print(f"  {area}({tag}) vs {opp:6s} n={n:3d}  胜率={my_win:.0%}  板差={my_diff:+.2f}")

    # 今日同批高标
    print(f"\n{'-'*72}\n【5. 当日梯队 (板数≥2)】")
    rows = conn.execute("""
        SELECT stock_name, board_count, COALESCE(initials,''), COALESCE(reason,'')
        FROM limit_up_pool WHERE trade_date = ? AND board_count >= 2
        ORDER BY board_count DESC LIMIT 20
    """, [dt]).fetchall()
    for nm, b, ini_, rs in rows:
        mark = "  ← 目标" if nm == name else ""
        print(f"  {b}板 {nm:12s} {ini_:6s} {(rs or '')[:20]}{mark}")

    # 结论
    print(f"\n{'='*72}\n【结论】")
    print(f"  1. 突发日状态: {'⚠ 是' if burst else '否'}")
    print(f"  2. 关联规律命中数: {len(angle_hits) if angle_hits else 0}")
    print(f"  3. 席位接力数: {len(rows) if False else 'N/A'}")


if __name__ == '__main__':
    main()
    db = DatabaseManager()
    db.close()
