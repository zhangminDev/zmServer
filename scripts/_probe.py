import os, time, subprocess
base = "D:/workspace/zmServer/data_store"
wal = os.path.join(base, "limit_up.duckdb.wal")
main = os.path.join(base, "limit_up.duckdb")
def sz(p):
    try: return os.path.getsize(p)
    except Exception as e: return -1
a, ma = sz(wal), sz(main)
time.sleep(20)
b, mb = sz(wal), sz(main)
print(f"WAL {a//1024}KB -> {b//1024}KB  delta={ (b-a)//1024 }KB/20s")
print(f"MAIN {ma//1024//1024}MB -> {mb//1024//1024}MB")
# 进程检查
try:
    out = subprocess.run(["tasklist", "/FI", "PID eq 37680"], capture_output=True, text=True).stdout
    alive = "37680" in out
    print("fetch_daily PID 37680 alive:", alive)
except Exception as e:
    print("proc check err", e)
# 列出所有 python 进程
try:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq python.exe", "/FO", "CSV"],
                         capture_output=True, text=True).stdout
    print(out)
except Exception as e:
    print("list err", e)
# pipeline 日志尾部
try:
    with open("D:/workspace/zmServer/logs/pipeline.log", "rb") as f:
        data = f.read()
    print("=== pipeline tail ===")
    print(data[-600:].decode("utf-8", "ignore"))
except Exception as e:
    print("log err", e)
