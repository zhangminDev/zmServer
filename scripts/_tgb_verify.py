"""验证已入库语料的结构与质量(只打印骨架/计数,不外泄正文)"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
conn = DatabaseManager().conn

print("== tgb_post ==")
for r in conn.execute("""SELECT COUNT(*) posts, SUM(n_reply) replies,
    MIN(post_mmdd), MAX(post_mmdd) FROM tgb_post""").fetchall():
    print(f"  主贴{r[0]} 标称回复{r[1]} 日期范围{r[2]}~{r[3]}")

print("\n== 回复时间是否规范(取样前3) ==")
for r in conn.execute("""SELECT post_code, floor, user_name, reply_time,
    length(content) clen, is_target_author FROM tgb_reply ORDER BY rid LIMIT 3""").fetchall():
    print(f"  {r[0]} F{r[1]} {r[2]!r} {r[3]} 内容{r[4]}字 目标作者={r[5]}")

print("\n== 每贴回复数分布 ==")
for r in conn.execute("""SELECT n_reply, COUNT(*) FROM tgb_post GROUP BY n_reply
    ORDER BY n_reply DESC LIMIT 6""").fetchall():
    print(f"  回复数={r[0]}: {r[1]}贴")

print("\n== 正文最短的贴(疑似付费墙/截断) ==")
for r in conn.execute("""SELECT post_code,title,length(content) FROM tgb_post
    ORDER BY length(content) LIMIT 5""").fetchall():
    print(f"  {r[0]} '{r[1][:8]}' {r[2]}字")

print("\n== 目标作者本人回复(延边刺客在跟帖里发言) 计数 ==")
print("  ", conn.execute("SELECT COUNT(*) FROM tgb_reply WHERE is_target_author").fetchone()[0], "条")
