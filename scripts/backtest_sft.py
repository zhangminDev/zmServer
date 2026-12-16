"""
时间隔离回测 — 在 OOS 段(eval_days.json, 2026-10~11)逐交易日评候选榜命中质量。

指标(对每策略):
  Precision@N  选中票里真≥PEAK板的比例(均值)
  Recall       当日真≥PEAK板被捞到的比例(仅统计有 winners 的日)
  命中日占比    "至少命中 1 只≥PEAK板" 的天数 / 有 winners 天数
  被选平均峰值  所选票后续真实峰值板数的均值

基线对照: strength(盘面强度排序) / board_desc(板高排序) / random(随机N)。
model 走 screener(--backend mock 时无真模型, 等价占位; 训练完用 openai 指向 vLLM)。

用法:
  python backtest_sft.py                       # 默认 mock, 打通并出基线对照
  python backtest_sft.py --backend openai --base-url http://127.0.0.1:8001/v1
产出: data_store/sft/backtest_daily.csv, backtest_summary.json
"""
import sys, json, csv, random, argparse, pathlib
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')
sys.path.insert(0, 'D:/workspace/zmServer/scripts')
from src.data.db import DatabaseManager
from render_board import board_rows
from build_sft_dataset import strength_key
from screener_daily import screen

OUT = pathlib.Path('D:/workspace/zmServer/data_store/sft')


def metrics(sel_codes, winners, peakmap):
    sel = sel_codes
    hits = [c for c in sel if c in winners]
    prec = len(hits) / len(sel) if sel else 0.0
    rec = (len(hits) / len(winners)) if winners else None
    any_hit = 1 if hits else 0
    avg_peak = sum(peakmap.get(c, 0) for c in sel) / len(sel) if sel else 0.0
    return dict(n_sel=len(sel), n_hit=len(hits), precision=prec, recall=rec,
                any_hit=any_hit, avg_peak=avg_peak)


def eval_day(conn, d, top, peak, backend, base_url, model, api_key, seed):
    board = board_rows(conn, d, with_label=True)
    if not board:
        return None
    peakmap = {b['code']: (b.get('peak') or 0) for b in board}
    winners = {c for c, p in peakmap.items() if p >= peak}

    strat = {}
    r = screen(conn, d, top, backend, base_url, model, api_key)
    strat['model'] = [c['code'] for c in r['candidates']]
    strat['strength'] = [b['code'] for b in sorted(board, key=strength_key, reverse=True)][:top]

    def _seal_int(x):
        t = x['seal_time']
        return int(t.replace(':', '')) if t and t != '-' and t.replace(':', '').isdigit() else 2359
    strat['board_desc'] = [b['code'] for b in sorted(
        board, key=lambda x: (-(x['board'] or 0), _seal_int(x)))][:top]
    rnd = random.Random(f"{d}-{seed}")
    strat['random'] = rnd.sample([b['code'] for b in board], min(top, len(board)))

    rows = {}
    for name, codes in strat.items():
        m = metrics(codes, winners, peakmap)
        m.update(date=d, strategy=name, n_winners=len(winners))
        rows[name] = m
    return rows


def aggregate(all_rows, peak):
    agg = {}
    for name in ['model', 'strength', 'board_desc', 'random']:
        rs = [r for r in all_rows if r['strategy'] == name]
        if not rs:
            continue
        days_with_w = [r for r in rs if r['n_winners'] > 0]
        precs = [r['precision'] for r in rs]
        recs = [r['recall'] for r in days_with_w]
        hitdays = [r['any_hit'] for r in days_with_w]
        peaks = [r['avg_peak'] for r in rs]
        agg[name] = dict(
            days=len(rs), days_with_winners=len(days_with_w),
            precision_at_n=round(sum(precs) / len(precs), 4),
            recall=round(sum(recs) / len(recs), 4) if recs else None,
            hit_day_rate=round(sum(hitdays) / len(hitdays), 4) if hitdays else None,
            avg_peak_selected=round(sum(peaks) / len(peaks), 3))
    return agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--top', type=int, default=5)
    ap.add_argument('--peak', type=int, default=5)
    ap.add_argument('--backend', choices=['openai', 'mock'], default='mock')
    ap.add_argument('--base-url', default='')
    ap.add_argument('--model', default='ybian-qwen2.5-7b')
    ap.add_argument('--api-key', default='')
    ap.add_argument('--seed', default='42')
    a = ap.parse_args()

    eval_days = json.loads((OUT / 'eval_days.json').read_text(encoding='utf-8'))
    conn = DatabaseManager().conn

    all_rows = []
    for d in eval_days:
        rows = eval_day(conn, d, a.top, a.peak, a.backend, a.base_url, a.model, a.api_key, a.seed)
        if rows:
            all_rows.extend(rows.values())

    if not all_rows:
        print('OOS 段无可回测交易日'); return

    agg = aggregate(all_rows, a.peak)
    print(f"=== OOS 回测 (日={len(eval_days)}, top@{a.top}, 峰值阈值>={a.peak}板, backend={a.backend}) ===")
    hdr = f"{'strategy':10} {'days':>4} {'winD':>4} {'P@N':>7} {'Recall':>7} {'HitDay%':>8} {'AvgPeak':>7}"
    print(hdr); print('-' * len(hdr))
    for name in ['model', 'strength', 'board_desc', 'random']:
        s = agg.get(name)
        if not s:
            continue
        rec = f"{s['recall']:.3f}" if s['recall'] is not None else '  -  '
        hd = f"{s['hit_day_rate']*100:.1f}" if s['hit_day_rate'] is not None else '-'
        print(f"{name:10} {s['days']:>4} {s['days_with_winners']:>4} "
              f"{s['precision_at_n']:>7.3f} {rec:>7} {hd:>8} {s['avg_peak_selected']:>7.2f}")

    # 落盘
    with (OUT / 'backtest_daily.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['date', 'strategy', 'n_winners', 'n_sel', 'n_hit', 'precision', 'recall', 'any_hit', 'avg_peak'])
        for r in all_rows:
            w.writerow([r['date'], r['strategy'], r['n_winners'], r['n_sel'], r['n_hit'],
                        round(r['precision'], 4), '' if r['recall'] is None else round(r['recall'], 4),
                        r['any_hit'], round(r['avg_peak'], 3)])
    (OUT / 'backtest_summary.json').write_text(json.dumps(
        dict(params=dict(top=a.top, peak=a.peak, backend=a.backend, n_days=len(eval_days)), summary=agg),
        ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n落盘 → {OUT}\\backtest_daily.csv, backtest_summary.json")
    print("※ 仅供量化研究, 非投资建议。")


if __name__ == '__main__':
    main()
