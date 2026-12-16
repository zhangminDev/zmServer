"""用 subprocess 干净调 tgb-cli, 验证 --posts 列表 与 --all 回复条数"""
import sys, json, subprocess, shutil
sys.stdout.reconfigure(encoding='utf-8')

BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
CLI = [BUN, 'run', 'src/index.ts']
CWD = 'D:/workspace/zmServer/tools/tgb-cli'

def run(args):
    p = subprocess.run(CLI + args, cwd=CWD, capture_output=True, shell=False)
    out = p.stdout.decode('utf-8', 'ignore')
    err = p.stderr.decode('utf-8', 'ignore')
    return out, err, p.returncode

def parse_json(txt):
    s = txt.find('{'); a = txt.find('[')
    st = min(x for x in (s, a, len(txt)) if x != -1)
    try:
        return json.loads(txt[st:], strict=False)
    except Exception as e:
        return {'__err__': str(e), '__head__': txt[:200]}

# 1) user --posts
out, err, rc = run(['user', '5894557', '--posts', '--json'])
print(f"user --posts rc={rc} stdoutLen={len(out)}")
j = parse_json(out)
if isinstance(j, dict):
    print("  keys:", list(j.keys()))
    for k, v in j.items():
        if isinstance(v, list):
            print(f"  {k}: list[{len(v)}]  sample_keys={list(v[0].keys()) if v and isinstance(v[0],dict) else '-'}")
    prof = j.get('profile') or {}
    print("  userName:", prof.get('userName'))
else:
    print("  非dict:", str(j)[:200])
if rc != 0:
    print("  stderr:", err[:200])

# 2) topic --all 回复条数
out2, err2, rc2 = run(['topic', '2xy25NYlp38', '--all', '--json'])
print(f"\ntopic --all rc={rc2} stdoutLen={len(out2)}")
t = parse_json(out2)
if isinstance(t, dict):
    print("  keys:", list(t.keys()))
    print("  title:", t.get('title'))
    for k in ('replies', 'comments', 'followList', 'replyList', 'list'):
        if isinstance(t.get(k), list):
            print(f"  回复字段 {k}: {len(t[k])} 条")
            r0 = t[k][0]
            if isinstance(r0, dict): print("    item keys:", list(r0.keys()))
            break
else:
    print("  err:", str(t)[:200])
