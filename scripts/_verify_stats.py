import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

db = DatabaseManager()
conn = db.conn

print("=== pattern_stats 新列确认 ===")
r = conn.execute("""
    SELECT COUNT(*) total,
           SUM(CASE WHEN angle_class IS NOT NULL THEN 1 ELSE 0 END) has_class,
           SUM(CASE WHEN oos_verdict<>'PENDING' THEN 1 ELSE 0 END) oos_tagged
    FROM pattern_stats""").fetchone()
print(f"  总规律 {r[0]} | 有angle_class {r[1]} | 已回写OOS {r[2]}")

print("\n=== angle_class 分布 ===")
for x in conn.execute("""
    SELECT angle_class, COUNT(*), ROUND(AVG(win_rate_t1),3), ROUND(AVG(quality_score),3)
    FROM pattern_stats WHERE pattern_type='angle_combo'
    GROUP BY angle_class ORDER BY COUNT(*) DESC""").fetchall():
    print(f"  {str(x[0]):10s} n={x[1]:5d} 均胜率={x[2]} 均加权分={x[3]}")

print("\n=== oos_verdict 分布(angle_combo) ===")
for x in conn.execute("""
    SELECT oos_verdict, COUNT(*) FROM pattern_stats
    WHERE pattern_type='angle_combo' GROUP BY oos_verdict ORDER BY COUNT(*) DESC""").fetchall():
    print(f"  {str(x[0]):14s} {x[1]}")

print("\n=== 加权后 angle_combo TOP15 (综合可信度) ===")
print(f"  {'规律':26s} {'类别':9s} {'样本内':>12s} {'样本外':>12s} {'判定':12s} 加权分")
for pk, cls, n, w1, ootn, ootw1, vd, q in conn.execute("""
    SELECT pattern_key, angle_class, n_sample, win_rate_t1, oot_n, oot_w1, oos_verdict, quality_score
    FROM pattern_stats WHERE pattern_type='angle_combo'
      AND oos_verdict IN ('PASS','WEAK') AND oot_n>=10
    ORDER BY quality_score DESC NULLS LAST LIMIT 15""").fetchall():
    iw = f"{w1:.0%}" if w1 else "-"
    ow = f"{ootw1:.0%}" if ootw1 else "-"
    print(f"  {pk[:24]:26s} {cls:9s} n={n} {iw:>5s}     n={ootn} {ow:>5s}  {vd:12s} {q:.3f}")

print("\n=== 被样本外打脸的样本内高分(FAIL) ===")
for pk, cls, n, w1, ootn, ootw1, q in conn.execute("""
    SELECT pattern_key, angle_class, n_sample, win_rate_t1, oot_n, oot_w1, quality_score
    FROM pattern_stats WHERE pattern_type='angle_combo' AND oos_verdict='FAIL' AND n_sample>=50
    ORDER BY n_sample DESC LIMIT 10""").fetchall():
    print(f"  {pk[:26]:28s} {cls:9s} 样本内n={n} {w1:.0%} → 样本外n={ootn} {ootw1:.0%}")

db.close()
