#!/bin/bash
# 轮询 kernel 状态，最多 45 分钟，每 3 分钟查一次；COMPLETE/ERROR 即停。
for i in $(seq 1 15); do
  S=$(python3 kaggle_kernel_api.py status yzhymail harness-2d-acceptance-r03c04-20261207 2>&1)
  echo "$(date -u +%H:%M:%S) poll#$i: $S" | tr '\n' ' '; echo
  case "$S" in
    *COMPLETE*|*ERROR*) echo "FINAL: $S"; exit 0;;
  esac
  sleep 180
done
echo "TIMEOUT after 15 polls"
