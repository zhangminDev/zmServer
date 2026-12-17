#!/usr/bin/env bash
# 打包"上云训练所需资产" -> dist/zm_train_<时间戳>.tar.gz
# 只含小而关键的文件(数据集+配置+手册), 不含 1.4GB 数据库(回测另说, 见手册第6步)。
# 用法: bash pack_for_train.sh
set -euo pipefail

PROJ="${PROJ:-$(cd "$(dirname "$0")/.." && pwd)}"
SFT="$PROJ/data_store/sft"
SCR="$PROJ/scripts"
STAMP="$(date +%Y%m%d_%H%M)"
DIST="$PROJ/dist"
STAGE="$DIST/zm_train_$STAMP"

rm -rf "$STAGE"
mkdir -p "$STAGE/sft" "$STAGE/configs"

# 1) 数据集 + dataset_info
for f in dataset_info.json stage1.jsonl stage2.jsonl stage2_aug.jsonl sft_all.jsonl; do
  if [ -f "$SFT/$f" ]; then cp "$SFT/$f" "$STAGE/sft/"; else echo "!! 缺 $SFT/$f (先在本地跑 build_sft_dataset.py --augment)"; fi
done

# 2) 训练配置
for y in mixed_train.yaml stage1_train.yaml stage2_train.yaml; do
  [ -f "$SCR/$y" ] && cp "$SCR/$y" "$STAGE/configs/"
done

# 3) 手册(若在)
[ -f "$PROJ/TRAIN_ON_AUTODL.md" ] && cp "$PROJ/TRAIN_ON_AUTODL.md" "$STAGE/"

# 4) 生成清单
{
  echo "打包时间: $(date '+%F %T')"
  echo "内容:"
  find "$STAGE" -type f -printf '  %p  %s bytes\n' 2>/dev/null || find "$STAGE" -type f -exec ls -l {} \;
} > "$STAGE/MANIFEST.txt"

tar -czf "$DIST/zm_train_$STAMP.tar.gz" -C "$DIST" "zm_train_$STAMP"
SIZE=$(du -h "$DIST/zm_train_$STAMP.tar.gz" | cut -f1)
rm -rf "$STAGE"

echo
echo "已打包: $DIST/zm_train_$STAMP.tar.gz  ($SIZE)"
echo "上云:   scp -P <端口> $DIST/zm_train_$STAMP.tar.gz root@<实例>:/root/"
echo "训练机解包后, 把 sft/ 内容拷进 LLaMA-Factory/data/, configs/ 留在工作目录即可开训。"
echo "详见 TRAIN_ON_AUTODL.md"
