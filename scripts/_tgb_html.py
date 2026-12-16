import subprocess, shutil, os, re, json
# 用 CLI 自己的 http 栈抓原始HTML(它处理了WAF/UA/cookie)。跑一段内联TS。
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
cwd = 'D:/workspace/zmServer/tools/tgb-cli'
ts = r'''
import { http } from "./src/http.ts";
import { BASE_URL } from "./src/constants.ts";
const id = process.argv[2];
const html = await http.getText(`${BASE_URL}/a/${id}`, { referer: `${BASE_URL}/a/${id}` });
await Bun.write(process.argv[3], html);
console.log("len", html.length);
'''
open(cwd + '/_grab.ts', 'w', encoding='utf-8').write(ts)
for code in ['2u7Ezgpt3Ui', '2mWTTA2zvbV']:
    out = cwd + f'/_page_{code}.html'
    p = subprocess.run([BUN, 'run', '_grab.ts', code, out], cwd=cwd, capture_output=True, env=dict(os.environ))
    print(code, p.stdout.decode('utf-8','replace').strip(), p.stderr.decode('utf-8','replace')[:200])
    if os.path.exists(out):
        html = open(out, encoding='utf-8', errors='replace').read()
        # 统计候选回复容器类名出现次数
        for pat in ['comment-data', 'comment', 'reply', 'floor', 'user-name', 'pcyclspan',
                    'lookReply', 'topic-reply', 'plaza', 'live', 'zhibo', 'roll']:
            print(f'   {pat:14s} {html.lower().count(pat.lower())}')
