import subprocess, shutil, json, os
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
cwd = 'D:/workspace/zmServer/tools/tgb-cli'
ck = open('D:/workspace/zmServer/data_store/tgb_raw/ck.txt', encoding='utf-8').read().strip()
env = dict(os.environ); env['TGB_COOKIE'] = ck
def run(args):
    p = subprocess.run([BUN,'run','src/index.ts']+args, cwd=cwd, capture_output=True, env=env)
    return p.stdout.decode('utf-8','replace'), p.stderr.decode('utf-8','replace')
# 10263242 档案
out, err = run(['user','10263242','--json'])
try:
    d = json.loads(out); prof = d.get('profile', {})
    print('profile:', prof.get('userName'), '| 粉丝', prof.get('fansCount'), '| 主贴', prof.get('topicCount'), '|', (prof.get('description') or '')[:40])
except Exception as e:
    print('profile parse fail', e, out[:200], err[:150])
# 主贴列表
out, err = run(['user','10263242','--posts','--json'])
try:
    d = json.loads(out); items = d.get('items') or d.get('posts') or d.get('topics') or []
    print('posts len', len(items))
    for x in items[:5]: print('  ', x.get('newTopicId'), (x.get('title') or '')[:24])
except Exception as e:
    print('posts parse fail', e, out[:200])
