"""
数据库快照备份 — 把 1.4GB 的 limit_up.duckdb 安全备份, 防丢失。

为什么需要: 代码在 GitHub, 但数据(涨停/指数/语料/关联边)故意没入库, 丢了要重爬。
本脚本产出一个自校验的压缩快照, 你再手动传网盘/OSS 即可。

流程(安全第一, 避免拷贝到写了一半的库):
  1) 以读写方式独占打开 -> CHECKPOINT 把 WAL 合并回主文件 -> 关闭
  2) 复制主 .duckdb -> gzip 压缩为 data_store/backup/limit_up_YYYYmmdd_HHMM.duckdb.gz
  3) 记录 md5 / 大小 / 表行数 到 manifest.jsonl (可用于恢复前校验)
  4) 保留最近 N 份(默认14), 更旧的自动删除
  可选 --parquet: 额外把核心表导出成 parquet(跨版本可读, 便于对象存储/他人共享)

用法:
  python backup_data.py                     # 整库快照 + 校验 + 清理旧份
  python backup_data.py --parquet           # 另导出核心表 parquet
  python backup_data.py --verify <快照.gz>   # 校验某历史快照的 md5
  python backup_data.py --keep 7            # 只保留最近 7 份
"""
import sys
import json
import gzip
import time
import shutil
import hashlib
import argparse
from pathlib import Path
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
sys.path.insert(0, str(Path(__file__).parent.parent))

import duckdb
from loguru import logger

from config import DB_PATH, DATA_DIR, LOG_DIR

BACKUP_DIR = DATA_DIR / "backup"
CHUNK = 1024 * 1024 * 8  # 8MB

# 核心表(缺表自动跳过): 覆盖采集/指数/语料/关联/SFT 关键产物
CORE_TABLES = [
    "limit_up_pool", "broken_board", "stock_info", "stock_holders",
    "daily_bars", "index_daily",
    "tgb_post", "tgb_reply", "tgb_self_reply",
    "assoc_edges", "patterns", "daily_signals",
]


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, 'rb') as f:
        for blk in iter(lambda: f.read(CHUNK), b''):
            h.update(blk)
    return h.hexdigest()


def _checkpoint_source() -> Path:
    """读写方式打开做 CHECKPOINT, 把 WAL 落回主文件, 保证复制的是完整一致状态。"""
    db = Path(DB_PATH)
    if not db.exists():
        raise SystemExit(f"数据库不存在: {db}")
    con = duckdb.connect(str(db))  # 独占; 若被其他进程占用会抛错 -> 让 cron 感知
    try:
        con.execute("CHECKPOINT")
    finally:
        con.close()
    return db


def _list_tables(con) -> set:
    """列出库内所有表名(DuckDB 默认 schema=main, 不能按 public 过滤)。"""
    return {r[0] for r in con.execute(
        "SELECT table_name FROM duckdb_tables()"
    ).fetchall()}


def _table_counts(db: Path) -> dict:
    con = duckdb.connect(str(db), read_only=True)
    counts = {}
    try:
        have = _list_tables(con)
        for t in CORE_TABLES:
            if t in have:
                try:
                    counts[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                except Exception:
                    counts[t] = -1
    finally:
        con.close()
    return counts


def _gzip_copy(src: Path, dst: Path):
    with open(src, 'rb') as fin, gzip.open(dst, 'wb', compresslevel=4) as fout:
        shutil.copyfileobj(fin, fout, length=CHUNK)


def _prune(keep: int):
    snaps = sorted(BACKUP_DIR.glob("limit_up_*.duckdb.gz"), key=lambda p: p.stat().st_mtime)
    if len(snaps) <= keep:
        return 0
    removed = 0
    for old in snaps[:len(snaps) - keep]:
        try:
            old.unlink()
            removed += 1
            logger.info(f"删除旧快照: {old.name}")
        except Exception as e:
            logger.warning(f"删除 {old.name} 失败: {e}")
    return removed


def do_snapshot(keep: int, parquet: bool) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    db = _checkpoint_source()
    size0 = db.stat().st_size
    counts = _table_counts(db)

    dst = BACKUP_DIR / f"limit_up_{stamp}.duckdb.gz"
    logger.info(f"快照中: {db.name} ({size0/1024/1024:.1f}MB) -> {dst.name}")
    t0 = time.time()
    _gzip_copy(db, dst)
    md5 = _md5(dst)
    dur = time.time() - t0

    rec = dict(
        snapshot=dst.name, ts=datetime.now().isoformat(timespec='seconds'),
        src_bytes=size0, gz_bytes=dst.stat().st_size,
        md5=md5, seconds=round(dur, 1), table_rows=counts,
    )
    with open(BACKUP_DIR / 'manifest.jsonl', 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')

    if parquet:
        _export_parquet(db, BACKUP_DIR / f"parquet_{stamp}", counts)

    n = _prune(keep)
    logger.info(f"完成: {dst.name} {rec['gz_bytes']/1024/1024:.1f}MB md5={md5[:12]} "
                f"(用时{dur:.0f}s, 清理旧份{n})")
    print(f"\n快照: {dst}")
    print(f"大小: {rec['gz_bytes']/1024/1024:.1f} MB (原 {size0/1024/1024:.1f} MB)")
    print(f"MD5 : {md5}")
    print(f"表行数: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    if parquet:
        print(f"parquet: {BACKUP_DIR / ('parquet_' + stamp)}")
    return dst


def _export_parquet(db: Path, outdir: Path, counts: dict):
    outdir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db), read_only=True)
    try:
        have = _list_tables(con)
        for t in CORE_TABLES:
            if t in have:
                out = outdir / f"{t}.parquet"
                con.execute(f"COPY {t} TO '{out.as_posix()}' (FORMAT PARQUET)")
                logger.info(f"导出 {t} -> {out.name} ({out.stat().st_size/1024/1024:.1f}MB)")
    finally:
        con.close()


def do_verify(target: Path):
    if not target.exists():
        raise SystemExit(f"文件不存在: {target}")
    md5 = _md5(target)
    # 从 manifest 查记录
    mf = BACKUP_DIR / 'manifest.jsonl'
    matched = None
    if mf.exists():
        for ln in mf.read_text(encoding='utf-8').splitlines():
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if r.get('snapshot') == target.name:
                matched = r
    print(f"文件: {target.name}")
    print(f"实际 MD5: {md5}")
    if matched:
        ok = (md5 == matched.get('md5'))
        print(f"清单 MD5: {matched['md5']}  =>  {'✓ 校验通过' if ok else '✗ 不一致(文件可能损坏)'}")
    else:
        print("清单中无此快照记录(可能是外部/历史文件), 仅输出 MD5")


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='数据库快照备份')
    ap.add_argument('--keep', type=int, default=14, help='保留最近 N 份快照')
    ap.add_argument('--parquet', action='store_true', help='额外导出核心表为 parquet')
    ap.add_argument('--verify', metavar='SNAP_GZ', help='校验指定快照文件的 md5')
    a = ap.parse_args()

    if a.verify:
        do_verify(Path(a.verify))
    else:
        do_snapshot(keep=a.keep, parquet=a.parquet)
