import os, re, subprocess, shutil, sys
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
CLI = 'D:/workspace/zmServer/tools/tgb-cli'
BUN = shutil.which('bun') or shutil.which('bun.cmd') or shutil.which('bun.exe')
ck = open('D:/workspace/zmServer/data_store/tgb_raw/ck.txt', encoding='utf-8').read().strip()
os.environ['TGB_COOKIE'] = ck
_GRAB = ('import { http } from "./src/http.ts";\n'
         'const html=await http.getText(process.env.GURL!,{referer:process.env.GREF!});\n'
         'await Bun.write(process.env.GOUT!,html);process.stdout.write(String(html.length));')
open(CLI + '/_grab3.ts', 'w', encoding='utf-8').write(_GRAB)


def grab(url):
    env = dict(os.environ)
    env['GURL'] = url; env['GREF'] = 'https://www.tgb.cn/blog/5894557'
    env['GOUT'] = CLI + '/_pp.html'
    subprocess.run([BUN, 'run', '_grab3.ts'], cwd=CLI, capture_output=True, env=env)
    return open(env['GOUT'], encoding='utf-8', errors='replace').read() if os.path.exists(env['GOUT']) else ''


for tag, tmpl in [('moreTopic', 'https://www.tgb.cn/user/blog/moreTopic?userID=5894557&pageNo={pg}'),
                  ('moreTopicMod', 'https://www.tgb.cn/user/blog/moreTopicMod?userID=5894557&pageNo={pg}')]:
    print(f"\n==== {tag} ====")
    for pg in [1, 2, 3, 20, 50]:
        h = grab(tmpl.format(pg=pg))
        codes = set(re.findall(r'/a/([A-Za-z0-9]+)', h))
        dates = re.findall(r'\d{4}-\d{2}-\d{2}', h)
        print(f'  pg{pg}: len={len(h)} 唯一/a/码={len(codes)} 日期范围={dates[0] if dates else "-"}~{dates[-1] if dates else "-"} 含blogTopic={"blogTopic" in h} 含article={"article" in h.lower()}')
