import subprocess, shutil, json, os
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
cwd = 'D:/workspace/zmServer/tools/tgb-cli'
env = dict(os.environ)
# 一个能取到回复的(布布路/延边) vs 取不到的(季韭)
cases = {
    '季韭(失败)': '2u7Ezgpt3Ui',
    '秋秋Q(失败)': '2mWTTA2zvbV',
}
# 从库里找一个成功的贴code
import sys
sys.path.insert(0, 'D:/workspace/zmServer/scripts')
for label, code in cases.items():
    p = subprocess.run([BUN, 'run', 'src/index.ts', 'topic', code, '--json', '-n', '50'],
                       cwd=cwd, capture_output=True, env=env)
    out = p.stdout.decode('utf-8', 'replace')
    try:
        d = json.loads(out)
    except Exception as e:
        print(label, 'parse fail', e); continue
    print('===', label, code, '===')
    print('keys:', list(d.keys()))
    print('topicType:', d.get('topicType'), '| replyCount:', d.get('replyCount'),
          '| page:', d.get('page'), '| totalPages:', d.get('totalPages'))
    for k in d:
        v = d[k]
        if isinstance(v, list) and k != 'replies':
            print('  list字段', k, 'len', len(v), repr(v[:1])[:200])
    print('  replies len', len(d.get('replies', [])))
