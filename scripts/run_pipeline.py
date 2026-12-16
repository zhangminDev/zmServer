"""
龙虎榜后续流水线编排器
1. 轮询等待 fetch_dragon_tiger 释放 DuckDB 文件锁
2. 依次执行: fetch_daily → build_sanzu_seats → analyze_board_runs → build_daily_sentiment
3. 每步失败即停并报错; 全程写 logs/pipeline.log
"""
import sys
import time
import subprocess
from pathlib import Path
from datetime import datetime

import duckdb

ROOT = Path('D:/workspace/zmServer')
DB = ROOT / 'data_store' / 'limit_up.duckdb'
PY = str(ROOT / '.venv' / 'Scripts' / 'python.exe')
LOG = ROOT / 'logs' / 'pipeline.log'
LOG.parent.mkdir(exist_ok=True)

STEPS = [
    ('fetch_daily.py',        '日线OHLC补采'),
    ('build_sanzu_seats.py',  '三板组席位名单'),
    ('analyze_board_runs.py', '连板后走势分析'),
    ('build_daily_sentiment.py', '每日短线情绪表'),
    ('detect_niun.py',        'N+N妖股结构识别'),
    ('recompute_initials.py', '重算拼音首字母'),
]


def log(msg):
    line = f"{datetime.now():%H:%M:%S} | {msg}"
    print(line, flush=True)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def db_free():
    """尝试只读打开, 成功即代表锁已释放"""
    try:
        c = duckdb.connect(str(DB), read_only=True)
        c.close()
        return True
    except Exception:
        return False


def main():
    log("=== 流水线启动, 等待龙虎榜采集释放数据库锁 ===")
    waited = 0
    while not db_free():
        time.sleep(15)
        waited += 15
        if waited % 120 == 0:
            log(f"仍在等待数据库锁释放... 已等 {waited//60} 分钟")

    # 锁已释放: 确认龙虎榜完成情况
    c = duckdb.connect(str(DB), read_only=True)
    try:
        ndone = c.execute("SELECT COUNT(DISTINCT trade_date) FROM lhb_done").fetchone()[0]
        ninst = c.execute("SELECT COUNT(*) FROM dragon_tiger_inst").fetchone()[0]
    except Exception as e:
        ndone, ninst = -1, -1
        log(f"读取龙虎榜状态失败(继续): {e}")
    c.close()
    log(f"数据库已空闲。龙虎榜完成交易日 {ndone} 个, 席位明细 {ninst} 行")

    for script, desc in STEPS:
        path = ROOT / 'scripts' / script
        log(f"\n>>> 开始 [{desc}] {script}")
        t0 = time.time()
        r = subprocess.run([PY, str(path)], cwd=str(ROOT),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding='utf-8', errors='ignore')
        dur = int(time.time() - t0)
        tail = '\n'.join((r.stdout or '').strip().splitlines()[-25:])
        log(f"[{desc}] 退出码={r.returncode} 耗时={dur}s\n----- 输出尾部 -----\n{tail}\n------------------")
        if r.returncode != 0:
            log(f"!!! {script} 失败, 流水线中止。请手动排查。")
            sys.exit(1)

    log("\n=== 全部流水线完成 ===")


if __name__ == '__main__':
    main()
