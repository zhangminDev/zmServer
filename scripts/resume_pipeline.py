"""
fetch_daily v5 结束后自动接力剩余 5 步
(原 run_pipeline.py 的 orchestrator 树已被 kill, 这里做续跑)
"""
import sys, time, subprocess
from pathlib import Path
from datetime import datetime
import duckdb

ROOT = Path('D:/workspace/zmServer')
DB = ROOT / 'data_store' / 'limit_up.duckdb'
PY = str(ROOT / '.venv' / 'Scripts' / 'python.exe')
LOG = ROOT / 'logs' / 'pipeline2.log'
LOG.parent.mkdir(exist_ok=True)

STEPS = [
    ('build_sanzu_seats.py',     '三板组席位名单'),
    ('analyze_board_runs.py',    '连板后走势分析'),
    ('build_daily_sentiment.py', '每日短线情绪表'),
    ('detect_niun.py',           'N+N妖股结构识别'),
    ('recompute_initials.py',    '重算拼音首字母'),
]


def log(msg):
    line = f"{datetime.now():%H:%M:%S} | {msg}"
    print(line, flush=True)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(line + '\n')


def db_free():
    try:
        c = duckdb.connect(str(DB), read_only=True)
        c.close()
        return True
    except Exception:
        return False


def main():
    log("=== 续跑流水线启动, 等待 fetch_daily v5 释放数据库锁 ===")
    waited = 0
    while not db_free():
        time.sleep(20)
        waited += 20
        if waited % 300 == 0:
            log(f"仍在等待锁释放... 已等 {waited//60} 分钟")

    # 快速核对日线
    c = duckdb.connect(str(DB), read_only=True)
    try:
        n = c.execute("SELECT COUNT(DISTINCT trade_date) FROM daily_done").fetchone()[0]
        m = c.execute("SELECT COUNT(*) FROM daily_bars").fetchone()[0]
        log(f"日线就绪: daily_done={n} 交易日, daily_bars={m} 行")
    except Exception as e:
        log(f"核对日线失败(继续): {e}")
    c.close()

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
