# Kaggle 批量包（2026-12-05，未上传）
状态：本机无 kaggle CLI、无 ~/.kaggle 凭据，未上 Kaggle。本包为待凭据就绪后上传的准备件。
内容：code/requirements.txt（Windows/Linux 通用 pin）、待跑块清单 inventory_20261205_1944.json（49 块，试点后剩 47）、run_batch65.py（逐块调 run_channel_fix，断点续跑）。本包仅清单与 requirements 已备，runner 的路径/目录布局待上 Kaggle 时适配（本机 ROOT 由脚本位置推导，Kaggle notebook 布局不同，不能原样跑）。
上 Kaggle 前还需：①用户提供 Kaggle 账号凭据（kaggle.json 走安全卡，不进聊天）；②上传 code/*.py + qa/tiles/<块>/geom 图（全 65 块约 152MB，geom 图单块约 40KB-1MB，geom 合计远小于全量，建议只传 geom+manifest）；③适配 runner 路径后，Kaggle notebook 里 pip install -r requirements.txt 再跑（默认串行；并行须显式放行并注意 manifest 竞态，见 runner 注释），产物 qa/work_*/ 回传。
本机已先行跑完：49/49 成功，进度 qa/work_batch65/progress.json。
