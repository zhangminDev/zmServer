import subprocess, shutil, json, os
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
cwd = 'D:/workspace/zmServer/tools/tgb-cli'
env = dict(os.environ)
for code in ['2u7Ezgpt3Ui', '2mWTTA2zvbV']:
    p = subprocess.run([BUN, 'run', 'src/index.ts', 'topic', code, '--all', '--json'],
                       cwd=cwd, capture_output=True, env=env)
    out = p.stdout.decode('utf-8', 'replace')
    try:
        d = json.loads(out)
    except Exception as e:
        print(code, 'JSON解析失败', e, 'len', len(out))
        print(out[:300])
        continue
    print('===', code, '===')
    print('replyCount', d.get('replyCount'), 'page', d.get('page'), 'totalPages', d.get('totalPages'))
    reps = d.get('replies', [])
    print('len replies', len(reps))
    for r in reps[:3]:
        print(' ', repr(r)[:180])
