"""
build_assoc_index.py — Phase 2.1: 声母/汉字/地域/概念 倒排索引

产出表:
  assoc_index (attr_type, attr_value, stock_code, stock_name)
  用于后续快速召回: 给定一票 → 查同属性票

用法:
  python scripts/build_assoc_index.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
import re

# 噪音字(建索引时排除, 避免"科""技"这些泛化字命中几千票)
NOISE_CHARS = set('股份集团控股公司有限实业科技')
# 弱行业词: 保留但标记 low_signal
WEAK_WORDS = {'科技', '发展', '电子', '机电', '智能', '装备', '机械', '通信', '传媒'}


def build(conn):
    conn.execute("DROP TABLE IF EXISTS assoc_index")
    conn.execute("""
    CREATE TABLE assoc_index (
        attr_type  VARCHAR NOT NULL,   -- 'initials' / 'char' / 'area' / 'concept'
        attr_value VARCHAR NOT NULL,   -- 具体值: 'KLJD' / '克' / '浙江' / '光伏'
        stock_code VARCHAR NOT NULL,
        stock_name VARCHAR,
        signal     VARCHAR DEFAULT 'normal'  -- 'normal' / 'low_signal'(弱词泛化)
    )""")

    # ─── 1. 全量声母 (initials_full + initials_core) ─────────────
    rows = conn.execute("""
        SELECT DISTINCT stock_code, stock_name, initials, initials_core, name_core, area, concepts
        FROM limit_up_pool
        WHERE initials IS NOT NULL AND initials != ''
    """).fetchall()
    # 合并 stock_info 里有但 limit_up_pool 没出现的票
    extra = conn.execute("""
        SELECT stock_code, stock_name, initials, initials_core, name_core, area_province, concepts
        FROM stock_info
        WHERE initials IS NOT NULL AND initials != ''
          AND stock_code NOT IN (SELECT DISTINCT stock_code FROM limit_up_pool WHERE initials IS NOT NULL)
    """).fetchall()
    all_rows = rows + extra
    print(f"总票数: {len(all_rows)}")

    inserted = 0
    for code, name, initials, initials_core, name_core, area, concepts in all_rows:
        name = name or ''
        initials = initials or ''
        initials_core = initials_core or initials
        name_core = name_core or name
        area = area or ''
        concepts_str = concepts or ''

        # 声母索引
        if initials:
            conn.execute("INSERT INTO assoc_index VALUES ('initials',?,?,?,'normal')",
                         [initials, code, name])
        if initials_core and initials_core != initials:
            conn.execute("INSERT INTO assoc_index VALUES ('initials_core',?,?,?,'normal')",
                         [initials_core, code, name])

        # 汉字索引 (name_core 里每个汉字, 排除噪音)
        for ch in name_core:
            if '\u4e00' <= ch <= '\u9fff' and ch not in NOISE_CHARS:
                sig = 'low_signal' if name_core in WEAK_WORDS else 'normal'
                conn.execute("INSERT INTO assoc_index VALUES ('char',?,?,?,?)",
                             [ch, code, name, sig])

        # 地域索引
        if area:
            conn.execute("INSERT INTO assoc_index VALUES ('area',?,?,?,'normal')",
                         [area, code, name])

        # 概念索引
        if concepts_str:
            for c in concepts_str.split(','):
                c = c.strip()
                if c:
                    conn.execute("INSERT INTO assoc_index VALUES ('concept',?,?,?,'normal')",
                                 [c, code, name])
        inserted += 1

    print(f"已索引 {inserted} 只票")

    # 建索引加速查询
    conn.execute("CREATE INDEX idx_attr ON assoc_index(attr_type, attr_value)")
    conn.execute("CREATE INDEX idx_code ON assoc_index(stock_code)")

    # 统计
    stats = conn.execute("""
        SELECT attr_type, COUNT(DISTINCT attr_value) as values, COUNT(*) as entries
        FROM assoc_index GROUP BY attr_type ORDER BY entries DESC
    """).fetchall()
    print("\n=== 倒排索引统计 ===")
    for t, v, e in stats:
        print(f"  {t:12s}: {v:>6} 个不同值, {e:>8} 条记录")

    # 泛化值分析(找出覆盖太广的低信号值)
    noisy = conn.execute("""
        SELECT attr_type, attr_value, COUNT(*) as cnt
        FROM assoc_index
        GROUP BY attr_type, attr_value
        HAVING cnt > 500
        ORDER BY cnt DESC LIMIT 20
    """).fetchall()
    if noisy:
        print("\n=== 高频泛化值 (>500 只票共享) ===")
        for t, v, c in noisy:
            print(f"  {t}/{v}: {c} 只票")


if __name__ == '__main__':
    db = DatabaseManager()
    build(db.conn)
    db.close()
    print("\n[OK] assoc_index 构建完成")
