"""在11/19检查历史克来机电13板DNA的得分"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager
from scripts.check_monster_alert import (
    get_today_pool, get_prefix2, get_pool_pool_attrs_for_date,
    LOOKBACK_DAYS, W_PREV_MATCH, W_TARGET_FAMILY, W_AREA, W_CONCEPT,
    MATCH_THRESHOLD, score_dna
)

db = DatabaseManager()
conn = db.conn

for check_date in ['20261117', '20261118', '20261119', '20261120', '20261121']:
    today = get_today_pool(conn, check_date)
    # 只查克来机电13板 DNA
    row = conn.execute("""
        SELECT target_code, target_name, target_initials, target_initials_core,
               target_area, target_concepts, max_board, start_date,
               prev_initials, prev_chars, prev_areas, prev_concepts, post_pattern
        FROM monster_dna WHERE target_name = '克来机电' AND max_board >= 10
    """).fetchone()
    d = {
        'target_code': row[0], 'target_name': row[1],
        'target_initials': row[2], 'target_initials_core': row[3],
        'target_area': row[4], 'target_concepts': row[5],
        'max_board': row[6], 'start_date': row[7],
        'prev_initials': row[8], 'prev_chars': row[9],
        'prev_areas': row[10], 'prev_concepts': row[11],
        'post_pattern': row[12],
    }
    score, reasons = score_dna(d, today, conn, check_date)
    status = 'PASS' if score >= MATCH_THRESHOLD else 'FAIL'
    print(f"{check_date} (池{today['count']}只) 克来机电13板: {score:.3f} [{status}]")
    for r in reasons:
        print(f"    {r}")
    print()

db.close()
