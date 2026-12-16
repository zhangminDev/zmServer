"""正文抓取结束后自动跑 build_corpus。用 content_progress.json 新鲜度判活。"""
import sys, time, argparse, subprocess, pathlib
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
PY = sys.executable
PROG = pathlib.Path('D:/workspace/zmServer/data_store/tgb_raw/content_progress.json')
LOG = pathlib.Path('D:/workspace/zmServer/data_store/tgb_raw/auto_corpus.log')
BUILD = 'D:/workspace/zmServer/scripts/build_corpus.py'
STALE = 90


def log(m):
    s = time.strftime('%H:%M:%S ') + m
    print(s); LOG.open('a', encoding='utf-8').write(s + "\n")


def alive():
    if not PROG.exists():
        return True
    return (time.time() - PROG.stat().st_mtime) < STALE


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--extra', default='--only-trading')
    a = ap.parse_args()
    log("看门狗启动: 等正文抓取结束…")
    while alive():
        time.sleep(20)
    log("正文抓取已结束, 3s 后跑 build_corpus…")
    time.sleep(3)
    cmd = [PY, BUILD] + a.extra.split()
    log("执行: " + " ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8')
    log("退出码=%s" % p.returncode)
    log((p.stdout or '').strip()[-800:])
    if p.stderr:
        log("stderr尾: " + p.stderr.strip()[-500:])
    log("完成。")
