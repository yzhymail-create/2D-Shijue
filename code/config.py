# -*- coding: utf-8 -*-
"""全局参数：名称只在一处定义（需求R17/方案第5节）。

所有阈值集中在此，试点期固定并写入来源链（R25）。
"""
from pathlib import Path

# ---- 路径（pathlib，Windows兼容）----
ROOT = Path(__file__).resolve().parent.parent  # harness_2d_reverse/
DXF_PATH = ROOT / "input" / "unpacked" / "yibiao.dxf"
QA_DIR = ROOT / "qa"
OUT_DIR = ROOT / "output"
CODE_DIR = ROOT / "code"
WORK_DIR = ROOT / "qa" / "work_tileA"  # 试点中间产物（像素图/骨架/OCR原始结果）

# ---- 渲染 ----
BBOX = (26400.0, 550.0, 26800.0, 850.0)  # 图纸坐标 (x1,y1,x2,y2)
PX_PER_UNIT = 8.0       # 主跑分辨率
PX_PER_UNIT_ALT = 4.0   # 稳定性对比分辨率（R22）
OFF_LAYERS = ()         # 本图无背景装饰层需关；图层开关只许在此声明
RENDER_MARGIN = 20.0    # 预过滤边距（图纸单位）

# ---- 遮表（zone）----
TABLE_MIN_AREA_PX = 20000       # 表格矩形最小面积（8px/单位下）
TABLE_MIN_ROWS = 4              # 矩形内水平线条数下限（区分连接器外形）
TABLE_HLINE_LEN = 80            # 水平线检测核长（px）

# ---- 追踪（trace）----
MIN_COMPONENT_PX = 40           # 小于此的前景连通域视为文字碎片/噪点剔除
SPUR_PRUNE_PX = 18              # 骨架毛刺剪除长度（px）
JUNCTION_CLUSTER_PX = 12        # 分支像素聚类半径（px）
MIN_ARC_PX = 25                 # 小于此的骨架段丢弃（记入报告）
ALT_THRESHOLD = 170             # 稳定性对比的固定阈值（主跑用Otsu）

# ---- OCR绑定（bind）----
OCR_CONF_MIN = 0.5              # 低于此置信度记低置信→待确认（R24）
LABEL_BIND_MAX_PX = 320         # 编号字绑定骨架点的最大距离（px，≈40单位）
LENGTH_BAND_PX = 160            # 长度字到段的最大距离（px，≈20单位）
LENGTH_ANGLE_MAX_DEG = 30.0     # 字向与段向最大夹角
CANDIDATE_CLOSE_RATIO = 1.5     # 两候选距离比小于此视为相近→待确认

# ---- 真值匹配（truth）----
MATCH_TOL_UNITS = 25.0          # 节点匹配容差（图纸单位）
