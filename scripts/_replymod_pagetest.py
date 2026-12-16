import subprocess, shutil, os, re
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
cwd = 'D:/workspace/zmServer/tools/tgb-cli'
ck = open('D:/workspace/zmServer/data_store/tgb_raw/ck.txt', encoding='utf-8').read().strip()
env = dict(os.environ); env['TGB_COOKIE'] = ck
ts = 'import { http } from "./src/http.ts";\nconst html=await http.getText(process.env.GURL!,{referer:"https://www.tgb.cn/blog/5894557"});\nawait Bun.write(process.env.GOUT!,html);console.log("len",html.length);'
open(cwd + '/_grab2.ts', 'w', encoding='utf-8').write(ts)
def grab(url, out):
    env['GURL'] = url; env['GOUT'] = out
    p = subprocess.run([BUN, 'run', '_grab2.ts'], cwd=cwd, capture_output=True, env=env)
    return p.stdout.decode().strip(), p.stderr.decode('utf-8','replace')[:120]
for pg in [1, 5, 20, 40]:
    url = f'https://www.tgb.cn/user/blog/moreReplyMod?userID=5894557&pageNo={pg}'
    o = f'{cwd}/_rm_p{pg}.html'
    so, se = grab(url, o)
    if not os.path.exists(o):
        print(f'pageNo={pg} 无文件 {se}'); continue
    html = open(o, encoding='utf-8', errors='replace').read()
    dates = re.findall(r'blogReply-date">([\d-]+ [\d:]+)', html)
    n = html.count('class="blogReply"')
    print(f'pageNo={pg} 条数{n} 首{dates[0] if dates else "-"} 末{dates[-1] if dates else "-"}')
