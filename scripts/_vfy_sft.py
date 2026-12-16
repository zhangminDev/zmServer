import sys, json, re
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
OUT = 'D:/workspace/zmServer/data_store/sft/'
DATE_RE = re.compile(r'(20\d{2})[-/]?(\d{2})[-/]?(\d{2})')
BAN = ['峰值', '★', '后续', '主升标签', '后来涨']

def scan(fn):
    n = bad = 0
    for line in open(OUT + fn, encoding='utf-8'):
        r = json.loads(line); n += 1
        inp = r['input']; d = str(r['meta']['date'])
        v = [w for w in BAN if w in inp]
        fd = [m.group(0) for m in DATE_RE.finditer(inp)
              if (m.group(1)+m.group(2)+m.group(3)) > d]
        if v or fd:
            bad += 1
            if bad <= 3:
                print('LEAK', fn, d, v, fd[:2])
    print(f'{fn}: {n} 条, 泄露 {bad}')

scan('stage1.jsonl')
scan('stage2.jsonl')
scan('stage2_aug.jsonl')
scan('sft_all.jsonl')
print('\n--- stage2_aug 首条 OUTPUT ---')
for line in open(OUT+'stage2_aug.jsonl', encoding='utf-8'):
    r = json.loads(line)
    print('[', r['meta']['kind'], ']')
    print('TARGET LINE:', r['input'].splitlines()[-1])
    print(r['output'])
    break
