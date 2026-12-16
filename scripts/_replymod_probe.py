import subprocess, shutil, os
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
cwd = 'D:/workspace/zmServer/tools/tgb-cli'
ck = open('D:/workspace/zmServer/data_store/tgb_raw/ck.txt', encoding='utf-8').read().strip()
env = dict(os.environ); env['TGB_COOKIE'] = ck
ts = r'''
import { http } from "./src/http.ts";
const url = process.env.GURL!;
const html = await http.getText(url, { referer: "https://www.tgb.cn/blog/5894557" });
await Bun.write(process.env.GOUT!, html);
console.log("len", html.length);
'''
open(cwd + '/_grab2.ts', 'w', encoding='utf-8').write(ts)
url = 'https://www.tgb.cn/user/blog/moreReplyMod?time=2026-12-15&userID=5894557&pageNo=1'
out = cwd + '/_replymod.html'
env['GURL'] = url
env['GOUT'] = out
p = subprocess.run([BUN, 'run', '_grab2.ts'], cwd=cwd, capture_output=True, env=env)
print('stdout:', p.stdout.decode('utf-8','replace').strip())
print('STDERR FULL:', p.stderr.decode('utf-8','replace'))
print('exists:', os.path.exists(out))
if os.path.exists(out):
    html = open(out, encoding='utf-8', errors='replace').read()
    print('len', len(html))
    # 找重复出现的结构容器类名
    import re
    for kw in ['moreReply', 'reply-item', 'blog-reply', 'list', 'item', '来自', '跟帖', '发布于', '/a/', 'useful', 'zan']:
        print(f'  {kw:12s} {html.count(kw)}')
