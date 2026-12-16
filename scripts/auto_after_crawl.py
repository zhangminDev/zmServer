"""
采集完成自动触发语料对齐 (看门狗)
轮询检测 tgb_replies.py 进程: 一旦不在(5位全下完/或异常退出), 立即运行 build_corpus.py。
本进程不碰 DuckDB, 只做进程探测 + 触发, 可在采集运行期间安全启动。

用法: python auto_after_crawl.py [--authors 延边刺客,...] [--extra "--only-trading"]
"""
import sys, time, argparse, subprocess, pathlib, shutil
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

PY = sys.executable
BUILD = 'D:/workspace/zmServer/scripts/build_corpus.py'
PROG = pathlib.Path('D:/workspace/zmServer/data_store/tgb_raw/progress.json')
LOG = pathlib.Path('D:/workspace/zmServer/data_store/tgb_raw/auto_pipeline.log')
STALE = 300   # progress.json 超过此秒数未更新 → 认定采集结束/卡死


def log(msg):
    line = time.strftime('%Y-%m-%d %H:%M:%S ') + msg
    print(line)
    with LOG.open('a', encoding='utf-8') as f:
        f.write(line + "\n")


def crawl_alive():
    """用 progress.json 新鲜度判活(采集器每页重写),避开 PowerShell 引号坑"""
    if not PROG.exists():
        return True                      # 尚未产出, 继续等
    return (time.time() - PROG.stat().st_mtime) < STALE


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--authors')
    ap.add_argument('--extra', default='--only-trading')
    ap.add_argument('--interval', type=int, default=30)
    a = ap.parse_args()

    log("看门狗启动: 等待采集结束(progress.json 静默>%ds)…" % STALE)
    while crawl_alive():
        time.sleep(a.interval)
    log("采集进程已结束, 释放DB锁。3 秒后启动 build_corpus…")
    time.sleep(3)

    cmd = [PY, BUILD]
    if a.authors:
        cmd += ['--authors', a.authors]
    if a.extra:
        cmd += a.extra.split()
    log("执行: " + " ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8')
    log("build_corpus 退出码=%s" % p.returncode)
    if p.stdout:
        log("stdout:\n" + p.stdout.strip())
    if p.stderr:
        log("stderr(尾):\n" + p.stderr.strip()[-800:])
    log("流水线完成。")
