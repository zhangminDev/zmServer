#!/usr/bin/env bash
# 每日数据更新包装: 交易日守卫 + 重试 + 日志。供 crontab 调用。
#   涨停/断板增量 + 大盘指数(上证/深成/创业板)。数据收盘后约 15:30~17:00 才齐, 故建议跑两次。
# 用法: bash run_daily.sh
set -uo pipefail

PROJ="${PROJ:-/root/zmServer}"
PY="${PY:-$PROJ/.venv/bin/python}"
LOG_DIR="$PROJ/logs"
LOG="$LOG_DIR/daily_update.log"
mkdir -p "$LOG_DIR"

# 交易日守卫: 周六日直接跳过(法定节假日由数据源返回空自然跳过, 无需硬编码)
dow="$(date +%u)"   # 1..7
if [ "$dow" -ge 6 ]; then
  echo "[$(date '+%F %T')] 周末非交易日, 跳过" >> "$LOG"
  exit 0
fi

cd "$PROJ/scripts"
echo "===== [$(date '+%F %T')] 每日数据更新开始 =====" >> "$LOG"

for attempt in 1 2 3; do
  if "$PY" daily_update.py >> "$LOG" 2>&1; then
    echo "[$(date '+%F %T')] 更新成功 (第 $attempt 次)" >> "$LOG"
    exit 0
  fi
  echo "[$(date '+%F %T')] 第 $attempt 次失败, ${attempt}0s 后重试..." >> "$LOG"
  sleep $((attempt * 30))
done

echo "[$(date '+%F %T')] !! 每日更新连续3次失败, 需人工检查(cookie/token/网络)" >> "$LOG"
exit 1
