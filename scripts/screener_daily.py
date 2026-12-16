"""
每日潜在主升候选榜 — 推理入口。
给定交易日, 渲染"无未来"涨停榜 → 交给微调模型(vLLM/OpenAI 兼容)生成候选榜 → 解析票名回代码 → 前 N。

两种后端:
  --backend openai  调用 OpenAI 兼容 /chat/completions(默认 base_url 取 env LLM_BASE_URL 或 config)
  --backend mock    不接模型, 用当日盘面强度排序占位(打通链路/回测基线对照用)

用法:
  python screener_daily.py --date 20261113 --top 5
  python screener_daily.py --date 20261113 --backend mock
输出: 终端可读 + 可选 --json 落盘。所有结果附免责声明(仅研究用途)。
"""
import sys, re, json, argparse, urllib.request
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')
sys.path.insert(0, 'D:/workspace/zmServer/scripts')
from src.data.db import DatabaseManager
from render_board import render_board, norm_date
from assoc_context import assoc_context
from build_sft_dataset import INSTR2, strength_key

DISCLAIMER = "※ 仅供量化研究, 非投资建议。模型输出为语料风格复现, 不构成任何买卖依据。"


def _aliases(b):
    name = b['name'] or ''
    core = b.get('name_core') or ''
    al = {name}
    for suf in ['股份', '集团', '控股', '实业']:
        if name.endswith(suf) and len(name) - len(suf) >= 2:
            al.add(name[:-len(suf)])
    if len(core) >= 2:
        al.add(core)
    return al


def call_openai(base_url, model, instruction, user, api_key='', timeout=120):
    url = base_url.rstrip('/') + '/chat/completions'
    payload = dict(model=model, temperature=0.7, top_p=0.9, max_tokens=1024,
                   messages=[{"role": "user", "content": instruction + "\n\n" + user}])
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'),
                                 headers={'Content-Type': 'application/json',
                                          'Authorization': f'Bearer {api_key}'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read().decode('utf-8'))
    return d['choices'][0]['message']['content']


def parse_candidates(gtext, board):
    """从模型输出里回指当日榜单: 按出现顺序收集被点到的票。"""
    pos = []
    seen = set()
    for b in board:
        first = None
        for a in _aliases(b):
            i = gtext.find(a)
            if i >= 0 and (first is None or i < first):
                first = i
        if first is not None and b['code'] not in seen:
            seen.add(b['code']); pos.append((first, b))
    pos.sort(key=lambda x: x[0])
    out = []
    for _, b in pos:
        # 抽该票所在行作为理由
        reason = ''
        for ln in gtext.splitlines():
            if any(a in ln for a in _aliases(b)):
                reason = ln.strip(); break
        out.append(dict(code=b['code'], name=b['name'], board=b['board'], reason=reason))
    return out


def screen(conn, date, top=5, backend='openai', base_url='', model='', api_key=''):
    d = norm_date(date)
    rb = render_board(conn, d, with_label=False)
    board = rb['board']
    result = dict(date=d, backend=backend, candidates=[], raw='', n_board=len(board))
    if not board:
        result['note'] = '当日无涨停榜(非交易日或未入库)'
        return result

    if backend == 'mock':
        ranked = sorted(board, key=strength_key, reverse=True)
        result['candidates'] = [dict(code=b['code'], name=b['name'], board=b['board'],
                                     reason='(mock:当日盘面强度排序占位)') for b in ranked[:top]]
        result['raw'] = '\n'.join(f"{i+1}. {b['name']} {b['code']}" for i, b in enumerate(ranked[:top]))
        return result

    try:
        user = rb['text'] + "\n" + assoc_context(conn, d)
        gtext = call_openai(base_url, model, INSTR2, user, api_key)
    except Exception as e:
        result['error'] = f'模型调用失败: {e}'
        ranked = sorted(board, key=strength_key, reverse=True)
        result['candidates'] = [dict(code=b['code'], name=b['name'], board=b['board'],
                                     reason='(回退:盘面强度排序)') for b in ranked[:top]]
        return result

    result['raw'] = gtext
    result['candidates'] = parse_candidates(gtext, board)[:top]
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', required=True)
    ap.add_argument('--top', type=int, default=5)
    ap.add_argument('--backend', choices=['openai', 'mock'], default='openai')
    ap.add_argument('--base-url', default='')
    ap.add_argument('--model', default='ybian-qwen2.5-7b')
    ap.add_argument('--api-key', default='')
    ap.add_argument('--json', help='结果落盘路径')
    a = ap.parse_args()

    base_url = a.base_url or __import__('os').environ.get('LLM_BASE_URL', 'http://localhost:8001/v1')
    conn = DatabaseManager().conn
    r = screen(conn, a.date, a.top, a.backend, base_url, a.model, a.api_key)

    print(f"=== {r['date']} 潜在主升候选榜 (backend={r['backend']}, 当日榜{r['n_board']}只) ===")
    if r.get('note'):
        print(r['note'])
    for i, c in enumerate(r['candidates'], 1):
        print(f"{i}. {c['name']} {c['code']}  [{c['board']}板]  {c['reason']}")
    if r.get('error'):
        print('[warn]', r['error'])
    print('\n' + DISCLAIMER)
    if a.json:
        open(a.json, 'w', encoding='utf-8').write(json.dumps(r, ensure_ascii=False, indent=2))
        print('落盘 →', a.json)


if __name__ == '__main__':
    main()
