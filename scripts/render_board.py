"""
无未来涨停榜渲染器 — 训练与推理共用的唯一入口 (防泄露)。

设计:
- render_board(conn, trade_date, with_label=False) 返回 dict(date, board[list], text[str])。
- 每票行: 名称 代码 板高 首封 封/流% 开板次 换手% [概念]。
- with_label=True 仅用于回测/造 target(附带后续峰值); 进模型输入的 text 一律用 with_label=False。
- 连板序列 peak 口径与 build_corpus.py / dna_musheng.py 完全一致:
  SUM(CASE WHEN board_count=1 ...) OVER(PARTITION BY stock_code ORDER BY trade_date) 归组, 取组内 MAX。

本模块自包含(自带 clean/fmt_seal), 不 import build_corpus, 避免同进程重复开 DuckDB 连接。
用法(自检): python render_board.py 20261113
"""
import sys, re, html

# ---------- 文本清洗 ----------
def clean(s, keep_nl=False):
    """去表情图/HTML标签, 反转义; keep_nl=True 保留正文换行。"""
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
    """首封时间归一为 HH:MM; 缺失/异常返回 '-'。"""
    t = (t or '').strip()
    if not t or t.lower() == 'nan':
        return '-'
    d = t.replace(':', '').zfill(6)[:6]
    if len(d) >= 4 and d.isdigit():
        return f"{d[:2]}:{d[2:4]}"
    return t


def norm_date(d):
    """'2026-11-13' / '20261113' / date 对象 → 'YYYYMMDD'。"""
    s = str(d).replace('-', '').replace('/', '').strip()
    return s[:8]


# ---------- 连板峰值(供 with_label) ----------
_PEAK_TMP = "_rb_streak_peak"


def ensure_peak(conn):
    """建(或复用)临时表 _rb_streak_peak: (stock_code, trade_date, peak)。"""
    conn.execute(f"""CREATE TEMP TABLE IF NOT EXISTS {_PEAK_TMP} AS
        WITH s AS (
          SELECT stock_code, trade_date, board_count,
                 SUM(CASE WHEN board_count=1 THEN 1 ELSE 0 END)
                   OVER (PARTITION BY stock_code ORDER BY trade_date) sid
          FROM limit_up_pool WHERE board_count>=1),
        p AS (SELECT stock_code, sid, MAX(board_count) peak FROM s GROUP BY 1,2)
        SELECT s.stock_code, s.trade_date, p.peak
        FROM s JOIN p ON s.stock_code=p.stock_code AND s.sid=p.sid""")


def _top_concepts(c, k=4):
    if not c:
        return ''
    parts = [x.strip() for x in str(c).split(',') if x.strip()]
    return ','.join(parts[:k])


def board_rows(conn, trade_date, with_label=False):
    """返回当日涨停榜 list[dict], 字段: code,name,board,seal_time,seal_pct,open_times,turnover,concepts[,peak,musheng]。"""
    d = norm_date(trade_date)
    if with_label:
        ensure_peak(conn)
        rows = conn.execute(f"""
            SELECT l.stock_code, l.stock_name, l.board_count, l.first_seal_time,
                   l.open_times, l.turnover_rate, l.seal_amount, l.float_mv, l.concepts,
                   l.name_core, sp.peak
            FROM limit_up_pool l LEFT JOIN {_PEAK_TMP} sp
              ON l.stock_code=sp.stock_code AND l.trade_date=sp.trade_date
            WHERE l.trade_date=?
            ORDER BY l.board_count DESC, l.first_seal_time ASC""", [d]).fetchall()
    else:
        rows = conn.execute("""
            SELECT l.stock_code, l.stock_name, l.board_count, l.first_seal_time,
                   l.open_times, l.turnover_rate, l.seal_amount, l.float_mv, l.concepts,
                   l.name_core
            FROM limit_up_pool l
            WHERE l.trade_date=?
            ORDER BY l.board_count DESC, l.first_seal_time ASC""", [d]).fetchall()

    out = []
    for r in rows:
        code, name, bc, fst, ot, to, seal, fmv, cpt, ncore = r[:10]
        peak = r[10] if with_label else None
        ratio = round(seal / fmv * 100, 2) if (seal and fmv) else None
        item = dict(code=code, name=clean(name) or code, board=bc,
                    seal_time=fmt_seal(fst), seal_pct=ratio,
                    open_times=ot, turnover=to, concepts=_top_concepts(cpt),
                    name_core=clean(ncore) if ncore else '')
        if with_label:
            item['peak'] = peak
            item['musheng'] = bool(peak and peak >= 5)
        out.append(item)
    return out


def render_board(conn, trade_date, with_label=False):
    """统一渲染。返回 dict(date, board, text)。text 为可直接喂模型的涨停榜文本块。"""
    board = board_rows(conn, trade_date, with_label=with_label)
    lines = [f"【{norm_date(trade_date)} 涨停榜】共{len(board)}只"]
    for b in board:
        seg = (f"{b['name']} {b['code']} {b['board']}板 "
               f"首封{b['seal_time']} 封/流{b['seal_pct'] if b['seal_pct'] is not None else '-'}% "
               f"开板{b['open_times'] if b['open_times'] is not None else 0}次 "
               f"换手{b['turnover'] if b['turnover'] is not None else '-'}%")
        if b['concepts']:
            seg += f" 概念[{b['concepts']}]"
        if with_label:
            tag = ' ★主升' if b.get('musheng') else ''
            seg += f" →后续峰值{b.get('peak')}板{tag}"
        lines.append("  " + seg)
    return dict(date=norm_date(trade_date), board=board, text="\n".join(lines))


if __name__ == '__main__':
    sys.path.insert(0, 'D:/workspace/zmServer')
    from src.data.db import DatabaseManager
    d = sys.argv[1] if len(sys.argv) > 1 else '20261113'
    conn = DatabaseManager().conn
    print("=== 无未来(模型输入) ===")
    print(render_board(conn, d, with_label=False)['text'][:1200])
    print("\n=== 带标签(仅回测/target) ===")
    print(render_board(conn, d, with_label=True)['text'][:1200])
