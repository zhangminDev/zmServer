#!/usr/bin/env bash
# 每周重训编排 (供 crontab 调用; 在能访问数据+LLaMA-Factory 的环境运行)
#   1) 重建 SFT 数据集(含 --augment 单票增广)
#   2) 把产出 jsonl 快照到带日期目录, 防止覆盖丢失
#   3) 打印本次样本统计 + 本次应在 GPU 上执行的训练命令
#
# 说明: 本脚本不做实际训练(GPU 上的 llamafactory-cli 才做)。它负责"每周把数据备好",
#       训练由你在突发租的 GPU 机器上按最后打印的命令执行(几十分钟即可完成)。
#
# 用法: bash weekly_retrain.sh
set -euo pipefail

# ── 按你的实际部署改这几行 ──
PROJ="${PROJ:-/root/zmServer}"                       # 云上项目根
PY="${PY:-$PROJ/.venv/bin/python}"                   # Python 解释器
SFT_DIR="$PROJ/data_store/sft"
SNAP_DIR="$PROJ/train_data/weekly"
STAMP="$(date +%Y%m%d_%H%M)"

cd "$PROJ/scripts"

echo "[$(date '+%F %T')] 周训①: 重建 SFT 数据集(单票增广)..."
"$PY" build_sft_dataset.py --augment --neg-per-day 2

echo "[$(date '+%F %T')] 周训②: 快照数据集 -> $SNAP_DIR/$STAMP"
mkdir -p "$SNAP_DIR/$STAMP"
for f in stage1.jsonl stage2.jsonl stage2_aug.jsonl sft_all.jsonl dataset_stats.json; do
  [ -f "$SFT_DIR/$f" ] && cp "$SFT_DIR/$f" "$SNAP_DIR/$STAMP/"
done

# 读样本统计(若 python 可用)
echo "---- 本次数据集统计 ----"
[ -f "$SFT_DIR/dataset_stats.json" ] && cat "$SFT_DIR/dataset_stats.json" || echo "(无 stats 文件)"
echo

cat <<EOF
==== 周训③: 在租的 GPU 机器上执行(从底座重训, 别在旧 adapter 上续训) ====
# 1) 上传快照数据集到训练机 LLaMA-Factory/data/ (dataset_info.json 已注册 ybian_all)
# 2) 混采训练(推荐一步到位): 
llamafactory-cli train stage1_train.yaml      # 或直接用混合集:
#   把 dataset 改为 ybian_all 后:
llamafactory-cli train stage2_train.yaml
# 3) 训完导出 adapter -> 回测过 mock 基线(strength P@N≈0.40)才收; 存版本 adapter-$STAMP
========================================================================
EOF

echo "[$(date '+%F %T')] 周训数据准备完成。快照: $SNAP_DIR/$STAMP"
