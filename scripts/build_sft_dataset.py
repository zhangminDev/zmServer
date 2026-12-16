"""
SFT 数据集构造 — 两段式(复现型 Stage1 + 命中型 Stage2), 严格时间隔离, 内置泄露自检。

产出目录 D:/workspace/zmServer/data_store/sft/:
  stage1.jsonl  复现型: input=当日涨停榜(无未来) → output=延边当日主贴正文(clean)
  stage2.jsonl  命中型: input=涨停榜(无未来)+延边当日摘录 → output=前瞻候选榜(真≥峰值票,不含未来数字)
  eval_days.json OOS 回测交易日清单
  dataset_stats.json  样本量/天数/泄露统计, 供阈值决策

铁律: 任何"后续峰值/★/主升标签/> T 的日期"绝不进 input; 仅在 target 内部用真值(且用前瞻口吻,不写结果数字)。
用法: python build_sft_dataset.py [--peak 5] [--author 延边刺客] [--stage2-k 5]
     python build_sft_dataset.py --dry  # 只跑统计与自检, 不写文件
"""
import sys, re, json, argparse, pathlib, datetime
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')
sys.path.insert(0, 'D:/workspace/zmServer/scripts')
from src.data.db import DatabaseManager
from render_board import render_board, board_rows, clean, norm_date
from assoc_context import assoc_context

OUT = pathlib.Path('D:/workspace/zmServer/data_store/sft')

# ---- 时间隔离(紧凑 YYYYMMDD 比较) ----
TRAIN = ('20230101', '20260630')
VAL   = ('20260701', '20260930')
OOS   = ('20261001', '20261130')   # CUT=20261130, 保证候选连板序列已走完

# ---- 提示词 ----
INSTR1 = ("你是淘股吧游资“延边刺客”。下面给出当日A股涨停榜(仅含截至当日的盘面信息)。"
          "请像你做复盘直播那样, 逐板块/逐梯队拆解当日盘面, 点出强弱与主线。只依据给定信息, 不臆测未来。")
INSTR2 = ("你是淘股吧游资“延边刺客”。下面给出当日涨停榜与你自己当天的实时点评(均不含未来信息)。"
          "请从榜单中挑出你认为最具主升潜力(有望继续连板走高)的候选票, 逐条给出资深读盘理由。"
          "只依据当日及以前的盘面与你的判断, 不得引用任何事后结果。")
INSTR2J = ("你是淘股吧游资“延边刺客”。给定当日涨停榜、关联边与当日点评(均无未来信息)。"
           "请判断【目标票】是否具备继续连板走高的主升潜力, 以“判定:入选/不入选 + 当日盘面理由”作答。"
           "只依据当日及以前信息, 不得引用任何事后结果。")

# 泄露禁用词(input 内绝不允许出现)
BAN_WORDS = ['峰值', '★', '后续', '主升标签', '后来涨', '事后']
DATE_RE = re.compile(r'(20\d{2})[-/]?(\d{2})[-/]?(\d{2})')


def in_split(dcompact, span):
    return span[0] <= dcompact <= span[1]


def future_dates_in(text, tcompact):
    """返回 text 中出现的 > T 的日期串(用于泄露判定)。"""
    hits = []
    for m in DATE_RE.finditer(text or ''):
        ds = m.group(1) + m.group(2) + m.group(3)
        if ds > tcompact:
            hits.append(ds)
    return hits


def leak_check(text, tcompact):
    """返回违规列表; 空表示安全。"""
    v = []
    for w in BAN_WORDS:
        if w in text:
            v.append(f'禁词:{w}')
    fd = future_dates_in(text, tcompact)
    if fd:
        v.append(f'未来日期:{fd[:3]}')
    return v


def sanitize_excerpt(text, tcompact):
    """逐行剔除含禁词/未来日期的摘录行, 保证 input 无泄露。"""
    keep = []
    for ln in (text or '').splitlines():
        if leak_check(ln, tcompact):
            continue
        if ln.strip():
            keep.append(ln.strip())
    return keep


def stock_aliases(b):
    """一个票的可匹配别名集合 + 纯数字代码。"""
    name = b['name'] or ''
    core = b.get('name_core') or ''
    al = set()
    if name:
        al.add(name)
        # 保守去后缀
        for suf in ['股份', '集团', '控股', '实业']:
            if name.endswith(suf) and len(name) - len(suf) >= 2:
                al.add(name[:-len(suf)])
    if len(core) >= 2:
        al.add(core)
    digits = re.sub(r'\D', '', b['code'] or '')
    return al, digits


def match_flagged(day_text, board):
    """board 中被当日文本点到的票。"""
    flagged, unmatched = [], []
    for b in board:
        al, digits = stock_aliases(b)
        hit = any(a in day_text for a in al) or (digits and digits in day_text)
        (flagged if hit else unmatched).append(b)
    return flagged, unmatched


def rationale(b):
    """当日盘面理由(无未来): 板高/身份/首封/封流/换手/概念。"""
    lead = '一字' if (b['open_times'] == 0 and (b['seal_pct'] or 0) >= 5) else ''
    seg = f"{b['board']}板"
    if lead:
        seg += f"({lead})"
    seg += f" 首封{b['seal_time']}"
    if b['seal_pct'] is not None:
        seg += f" 封/流{b['seal_pct']}%"
    if b['turnover'] is not None:
        seg += f" 换手{b['turnover']}%"
    if b['concepts']:
        seg += f" 概念[{b['concepts']}]"
    return seg


def neg_rationale(b):
    """不入选理由(仅当日盘面特征, 不碰未来)。"""
    rs = []
    if (b['open_times'] or 0) >= 3:
        rs.append(f"反复开板{b['open_times']}次封不住")
    if b['seal_pct'] is not None and b['seal_pct'] < 0.6:
        rs.append(f"封单薄(封/流{b['seal_pct']}%)")
    if b['turnover'] is not None and b['turnover'] > 25:
        rs.append(f"换手过热({b['turnover']}%)")
    if (b['board'] or 0) <= 1:
        rs.append("仅首板身位低")
    return "; ".join(rs) or "承接/板块呼应不足"


def strength_key(b):
    """候选排序: 板高优先, 再看封单/流通比与首封早晚。"""
    st = (b['board'] or 0,
          b['seal_pct'] if b['seal_pct'] is not None else -1,
          -(int(b['seal_time'].replace(':', '')) if b['seal_time'] and b['seal_time'] != '-' else 2359))
    return st


def load_author(conn, author):
    posts = {}   # 'YYYY-MM-DD' -> [(title, content)]
    for d, t, c in conn.execute(
            """SELECT substr(published_at,1,10), title, content FROM tgb_post
               WHERE author_name=? AND content IS NOT NULL AND trim(content)<>''""", [author]).fetchall():
        posts.setdefault(d, []).append((clean(t) or '(无标题)', clean(c, keep_nl=True)))
    replies = {}  # 'YYYY-MM-DD' -> [(time, text)]
    for d, tm, c in conn.execute(
            """SELECT reply_date, substr(reply_time,12,5), content FROM tgb_self_reply
               WHERE author_name=? AND content IS NOT NULL AND trim(content)<>''
               ORDER BY reply_date, reply_time""", [author]).fetchall():
        txt = clean(c)
        if txt:
            replies.setdefault(d, []).append((tm, txt))
    return posts, replies


def build(conn, author, peak, stage2_k, dry, augment=False, neg_per_day=2):
    posts, replies = load_author(conn, author)
    active_dates = sorted(set(posts) | set(replies))

    stats = dict(author=author, peak=threshold_label(peak), stage1=0, stage2=0,
                 stage2_days=0, stage2_pos=0, stage2_neg=0,
                 days_active=len(active_dates),
                 days_with_posts=len(posts), days_with_winners=0, days_winners_flagged=0,
                 days_winners_p4=0, leak_hits=[], unmatched_winners=[])

    s1, s2, sj = [], [], []
    for d in active_dates:
        dc = norm_date(d)
        if not in_split(dc, TRAIN):
            continue
        rb = render_board(conn, dc, with_label=False)
        if not rb['board']:
            continue  # 非交易日
        assoc = assoc_context(conn, dc)  # 无未来关联边上下文(同日簇+回指接力+概念热度)
        board_lbl = board_rows(conn, dc, with_label=True)
        winners = [b for b in board_lbl if b.get('peak') and b['peak'] >= peak]
        w4 = [b for b in board_lbl if b.get('peak') and b['peak'] >= 4]
        if w4:
            stats['days_winners_p4'] += 1

        # 当日文本(用于匹配 + 摘录)
        ptxt = "\n".join(f"{t}\n{c}" for t, c in posts.get(d, []))
        rtxt = "\n".join(f"{tm} {tx}" for tm, tx in replies.get(d, []))
        day_text = ptxt + "\n" + rtxt

        # ---------- Stage1 复现型 ----------
        if d in posts:
            body = "\n\n".join(f"《{t}》\n{c}" for t, c in posts[d]).strip()
            if body:
                inp = rb['text'] + ("\n" + assoc if assoc else "")
                v = leak_check(inp, dc)  # 仅检 input(榜单+关联边均无未来), 提示词不参与扫描
                if v:
                    stats['leak_hits'].append(dict(date=d, stage=1, viol=v)); continue
                s1.append(dict(instruction=INSTR1, input=inp, output=body,
                               meta=dict(date=dc, author=author, kind='stage1')))
                stats['stage1'] += 1

        # ---------- Stage2 命中型 ----------
        if winners:
            stats['days_with_winners'] += 1
            flagged, _ = match_flagged(day_text, board_lbl)
            fset = {b['code'] for b in flagged}
            inter = [b for b in winners if b['code'] in fset]
            if inter:
                stats['days_winners_flagged'] += 1
            for b in winners:
                if b['code'] not in fset:
                    stats['unmatched_winners'].append(dict(date=dc, code=b['code'], name=b['name'], peak=b['peak']))

            # target 素材: 先 winners∩flagged, 不足补 winners 强度前 K
            picked = sorted(inter, key=strength_key, reverse=True)
            if len(picked) < stage2_k:
                fill = [b for b in sorted(winners, key=strength_key, reverse=True) if b not in picked]
                picked = (picked + fill)[:stage2_k]
            else:
                picked = picked[:stage2_k]

            # input = 榜单(无未来) + 延边当日摘录(净化后)
            exc = sanitize_excerpt(day_text, dc)
            exc_txt = "\n".join(exc[:40])
            inp = rb['text'] + ("\n" + assoc if assoc else "") + ("\n【我当日相关点评】\n" + exc_txt if exc_txt else "")
            v = leak_check(inp, dc)  # 仅检 input; 摘录已逐行净化
            if v:
                stats['leak_hits'].append(dict(date=d, stage=2, viol=v)); continue

            # output = 前瞻候选榜(不含结果数字)
            lines = ["候选榜:"]
            for i, b in enumerate(picked, 1):
                note = ''
                hitln = [x for x in exc if b['name'] in x or (b.get('name_core') and b['name_core'] in x)]
                if hitln:
                    note = "; 延边当日: " + hitln[0][:60]
                lines.append(f"{i}. {b['name']} {b['code']} — {rationale(b)}{note}")
            out = "\n".join(lines)
            s2.append(dict(instruction=INSTR2, input=inp, output=out,
                           meta=dict(date=dc, author=author, kind='stage2',
                                     winners=[b['code'] for b in winners],
                                     picked=[b['code'] for b in picked],
                                     flagged=[b['code'] for b in flagged])))
            stats['stage2'] += 1
            stats['stage2_days'] += 1

            # ---------- 单票增广(逐票判定: 正例=winners, 负例=强而不胜) ----------
            if augment:
                for b in winners:
                    ti = inp + f"\n【目标票】{b['name']} {b['code']}"
                    if leak_check(ti, dc):
                        continue
                    hitln = [x for x in exc if b['name'] in x or (b.get('name_core') and b['name_core'] in x)]
                    note = ("; 延边当日: " + hitln[0][:60]) if hitln else ""
                    outp = f"判定:入选 — {b['name']} {b['code']} 具备主升潜质。{rationale(b)}{note}"
                    sj.append(dict(instruction=INSTR2J, input=ti, output=outp,
                                   meta=dict(date=dc, author=author, kind='stage2_pos',
                                             target=b['code'], peak=b['peak'])))
                    stats['stage2_pos'] += 1
                strong_fail = [b for b in board_lbl if (b.get('peak') or 0) < peak and
                               ((b['board'] or 0) >= 3 or (b['seal_pct'] or 0) >= 3)]
                for b in sorted(strong_fail, key=strength_key, reverse=True)[:neg_per_day]:
                    ti = inp + f"\n【目标票】{b['name']} {b['code']}"
                    if leak_check(ti, dc):
                        continue
                    outn = f"判定:不入选 — {b['name']} {b['code']} 主升概率低。{neg_rationale(b)}"
                    sj.append(dict(instruction=INSTR2J, input=ti, output=outn,
                                   meta=dict(date=dc, author=author, kind='stage2_neg',
                                             target=b['code'], peak=b['peak'])))
                    stats['stage2_neg'] += 1

    return s1, s2, sj, stats


def threshold_label(peak):
    return f">={peak}板"


def build_eval(conn, author):
    """OOS 段内有涨停榜的交易日, 供回测。"""
    dates = [d for (d,) in conn.execute(
        "SELECT DISTINCT trade_date FROM limit_up_pool WHERE trade_date BETWEEN ? AND ? ORDER BY trade_date",
        [OOS[0], OOS[1]]).fetchall()]
    return dates


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--peak', type=int, default=5)
    ap.add_argument('--author', default='延边刺客')
    ap.add_argument('--stage2-k', type=int, default=5)
    ap.add_argument('--augment', action='store_true', help='启用单票增广(正例+对比负例)')
    ap.add_argument('--neg-per-day', type=int, default=2, help='每日最多几张强而不胜负例')
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()

    conn = DatabaseManager().conn
    s1, s2, sj, stats = build(conn, a.author, a.peak, a.stage2_k, a.dry,
                              augment=a.augment, neg_per_day=a.neg_per_day)
    eval_days = build_eval(conn, a.author)

    print("=== 数据集统计 ===")
    print(f"作者={stats['author']}  峰值阈值={stats['peak']}")
    print(f"活跃日={stats['days_active']}  有主贴日={stats['days_with_posts']}")
    print(f"Stage1 样本={stats['stage1']}")
    print(f"含winners日={stats['days_with_winners']}  winners∩点名日={stats['days_winners_flagged']}  (peak>=4日={stats['days_winners_p4']})")
    print(f"Stage2 样本={stats['stage2']} (覆盖{stats['stage2_days']}日)")
    if a.augment:
        tot = stats['stage1'] + stats['stage2'] + stats['stage2_pos'] + stats['stage2_neg']
        ratio = (stats['stage2_neg'] / stats['stage2_pos']) if stats['stage2_pos'] else 0
        print(f"单票增广: 正例={stats['stage2_pos']}  负例={stats['stage2_neg']}  (负/正≈{ratio:.2f})")
        print(f"→ 混采总样本≈{tot}")
    print(f"泄露违规={len(stats['leak_hits'])}  未被点名winners={len(stats['unmatched_winners'])}")
    print(f"OOS 回测交易日={len(eval_days)}")
    if stats['leak_hits'][:3]:
        print("违规样例:", stats['leak_hits'][:3])
    if stats['stage2'] < 300:
        print("\n[!] Stage2 高质量样本 < 300: 建议放宽 peak>=4 或启用单票增广(见计划里程碑2)。")

    if a.dry:
        print("\n[dry] 未写文件。")
        return

    # 硬断言: 任何 input 泄露即刻中止(计划铁律)
    if stats['leak_hits']:
        raise SystemExit(f"[中止] 检测到 {len(stats['leak_hits'])} 条 input 泄露, 样例: {stats['leak_hits'][:5]}")

    OUT.mkdir(parents=True, exist_ok=True)
    files = [('stage1.jsonl', s1), ('stage2.jsonl', s2)]
    if a.augment:
        files.append(('stage2_aug.jsonl', sj))
        files.append(('sft_all.jsonl', s1 + s2 + sj))  # 混采一键训练集
    for name, data in files:
        with (OUT / name).open('w', encoding='utf-8') as f:
            for r in data:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (OUT / 'eval_days.json').write_text(json.dumps(eval_days, ensure_ascii=False), encoding='utf-8')
    (OUT / 'dataset_stats.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    (OUT / 'unmatched_winners.json').write_text(json.dumps(stats['unmatched_winners'], ensure_ascii=False, indent=2), encoding='utf-8')

    # 抽检
    (OUT / 'stage1.sample.txt').write_text("\n\n====\n\n".join(
        f"INSTRUCTION:\n{r['instruction']}\n\nINPUT:\n{r['input'][:800]}\n\nOUTPUT:\n{r['output'][:800]}" for r in s1[:2]), encoding='utf-8')
    (OUT / 'stage2.sample.txt').write_text("\n\n====\n\n".join(
        f"INSTRUCTION:\n{r['instruction']}\n\nINPUT:\n{r['input'][:1200]}\n\nOUTPUT:\n{r['output']}" for r in s2[:2]), encoding='utf-8')
    if a.augment and sj:
        pos = [r for r in sj if r['meta']['kind'] == 'stage2_pos'][:1]
        neg = [r for r in sj if r['meta']['kind'] == 'stage2_neg'][:1]
        (OUT / 'stage2_aug.sample.txt').write_text("\n\n====\n\n".join(
            f"[{r['meta']['kind']}] INSTRUCTION:\n{r['instruction']}\n\nINPUT:\n{r['input'][:1400]}\n\nOUTPUT:\n{r['output']}"
            for r in pos + neg), encoding='utf-8')
    print(f"\n写出 → {OUT}\\ stage1.jsonl stage2.jsonl" + (" stage2_aug.jsonl sft_all.jsonl" if a.augment else ""))


if __name__ == '__main__':
    main()
