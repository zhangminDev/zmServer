"""
语料对齐 (方案A 轻量版) — 论坛发言 + 当天主贴正文 + 盘面/后续结果 拼成 LLM 训练样本
按 (作者, 日期) 聚合: 一条样本 = 当天主贴正文 + 当天涨停榜(每票带后续峰值板数) + 当天全部跟帖。
不硬解析昵称,整张榜附上让模型自行联想。所有文本做表情/HTML 清洗。

依赖表: tgb_self_reply / tgb_post(content) / limit_up_pool
须在采集&正文抓取结束后运行(它们持 DuckDB 独占锁)。
用法: python build_corpus.py [--authors 延边刺客] [--min-replies 1] [--only-trading]
"""
import sys, re, json, html, argparse, pathlib
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, 'D:/workspace/zmServer')
from src.data.db import DatabaseManager

conn = DatabaseManager().conn


def build_streak_peak():
    """每只票在其所属连板序列中的峰值板数 → 供结果标签(是否≥5板主升)"""
    conn.execute("""CREATE TEMP TABLE IF NOT EXISTS _streak_peak AS
        WITH s AS (
          SELECT stock_code, trade_date, board_count,
                 SUM(CASE WHEN board_count=1 THEN 1 ELSE 0 END)
                   OVER (PARTITION BY stock_code ORDER BY trade_date) sid
          FROM limit_up_pool WHERE board_count>=1),
        p AS (SELECT stock_code, sid, MAX(board_count) peak FROM s GROUP BY 1,2)
        SELECT s.stock_code, s.trade_date, p.peak
        FROM s JOIN p ON s.stock_code=p.stock_code AND s.sid=p.sid""")


def clean(s, keep_nl=False):
    """去表情图/HTML标签, 反转义; keep_nl=True 保留正文换行"""
    if not s:
        return ''
    s = re.sub(r'<img[^>]*>', '', s)
    s = re.sub(r'<[^>]+>', '', s)
    s = html.unescape(s)
    if keep_nl:
        s = re.sub(r'[ \t]+', ' ', s)
        s = re.sub(r'\n{3,}', '\n\n', s)
    else:
        s = re.sub(r'\s+', ' ', s)
    return s.strip()


def fmt_seal(t):
    t = (t or '').strip()
    if not t or t.lower() == 'nan':
        return '-'
    d = t.replace(':', '').zfill(6)[:6]
    if len(d) >= 4 and d.isdigit():
        return f"{d[:2]}:{d[2:4]}"
    return t


def day_board(trade_date):
    rows = conn.execute("""
        SELECT l.stock_code, l.stock_name, l.board_count, l.first_seal_time,
               l.open_times, l.turnover_rate, l.seal_amount, l.float_mv, sp.peak
        FROM limit_up_pool l LEFT JOIN _streak_peak sp
          ON l.stock_code=sp.stock_code AND l.trade_date=sp.trade_date
        WHERE l.trade_date=?
        ORDER BY l.board_count DESC, l.first_seal_time ASC""", [trade_date]).fetchall()
    board = []
    for code, name, bc, fst, ot, to, seal, fmv, peak in rows:
        ratio = round(seal / fmv * 100, 2) if (seal and fmv) else None
        board.append(dict(code=code, name=name, board=bc, seal_time=fmt_seal(fst),
                          open_times=ot, turnover=to, seal_mv_pct=ratio,
                          peak=peak, musheng=bool(peak and peak >= 5)))
    return board


def day_posts(author, rdate):
    """该作者当天发布且有正文的主贴"""
    rows = conn.execute("""SELECT title, content FROM tgb_post
        WHERE author_name=? AND substr(published_at,1,10)=?
          AND content IS NOT NULL AND trim(content)<>''""", [author, rdate]).fetchall()
    return [dict(title=clean(t) or '(无标题)', content=clean(c, keep_nl=True)) for t, c in rows]


def render(date, author, board, replies, posts):
    lines = [f"【日期】{date}"]
    if posts:
        lines.append(f"【{author} 当日主贴】共{len(posts)}篇")
        for p in posts:
            lines.append(f"  《{p['title']}》")
            for ln in p['content'].split("\n"):
                if ln.strip():
                    lines.append(f"    {ln}")
    lines.append(f"【当日涨停榜】共{len(board)}只")
    for b in board:
        tag = '★主升' if b['musheng'] else ''
        lines.append(f"  {b['name']} {b['code']} {b['board']}板 "
                     f"首封{b['seal_time']} 封/流{b['seal_mv_pct'] if b['seal_mv_pct'] is not None else '-'}% "
                     f"开板{b['open_times']}次 换手{b['turnover'] if b['turnover'] is not None else '-'}% "
                     f"→后续峰值{b['peak']}板 {tag}".rstrip())
    lines.append(f"【{author} 当日跟帖】共{len(replies)}条")
    for r in replies:
        lines.append(f"  {r['time']} {r['text']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='D:/workspace/zmServer/data_store/corpus/corpus.jsonl')
    ap.add_argument('--authors', help='逗号分隔 author_name; 默认全部')
    ap.add_argument('--min-replies', type=int, default=1)
    ap.add_argument('--only-trading', action='store_true')
    a = ap.parse_args()

    out = pathlib.Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    build_streak_peak()

    names = a.authors.split(',') if a.authors else None
    wsql, params = '', []
    if names:
        wsql = "WHERE author_name IN (" + ",".join("?" * len(names)) + ")"
        params = names

    # 跟帖: 按 (作者,日期) 聚合成 {time,text}
    rsql = """SELECT author_name, reply_date,
           LIST({'time': substr(reply_time,12,5), 'text': content} ORDER BY reply_time)
             FILTER (WHERE content IS NOT NULL AND trim(content) <> '') AS replies
        FROM tgb_self_reply """ + wsql + " GROUP BY 1,2"
    rmap = {}
    for author, rdate, replies in conn.execute(rsql, params).fetchall():
        rmap[(author, rdate)] = [dict(time=r['time'], text=clean(r['text']))
                                 for r in (replies or []) if clean(r['text'])]

    # 主贴: 按 (作者,日期) 聚合有正文的
    psql = """SELECT author_name, substr(published_at,1,10) d,
           LIST({'title': title, 'content': content} ORDER BY published_at) AS posts
        FROM tgb_post WHERE content IS NOT NULL AND trim(content)<>'' """ \
        + ("AND author_name IN (" + ",".join("?" * len(names)) + ")" if names else "") + " GROUP BY 1,2"
    pkeys = conn.execute(psql, names or []).fetchall()
    pmap = {(au, d): n for au, d, n in pkeys}

    keys = sorted(set(rmap) | set(pmap))
    n = skipped = 0
    txt = []
    with out.open('w', encoding='utf-8') as f:
        for key in keys:
            author, rdate = key
            replies = rmap.get(key, [])
            posts = day_posts(author, rdate) if key in pmap else []
            if len(replies) < a.min_replies and not posts:
                continue
            board = day_board((rdate or '').replace('-', ''))
            if a.only_trading and not board:
                skipped += 1; continue
            text = render(rdate, author, board, replies, posts)
            f.write(json.dumps(dict(date=rdate, author=author, board=board,
                                    replies=replies, posts=posts, text=text), ensure_ascii=False) + "\n")
            n += 1
            if n <= 2:
                txt.append(text)
    pathlib.Path(str(out) + '.sample.txt').write_text("\n\n====\n\n".join(txt), encoding='utf-8')
    print(f"完成: 样本{n} 跳过(非交易日){skipped} → {out}")
    print(f"抽检样例 → {out}.sample.txt")


if __name__ == '__main__':
    main()
