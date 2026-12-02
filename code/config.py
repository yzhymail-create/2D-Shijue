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
# 第三轮（render3双图）：无字图在渲染时跳过的文字实体类型。
# 禁止整层关1filament（该层含LINE/CIRCLE几何，整层关会丢几何，
# 2026-12-02实测）；按实体类型跳过对tileA与验证区同理，非单块调参。
SKIP_TEXT_TYPES = ("TEXT", "MTEXT", "ATTRIB")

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

# ---- 第二轮改进（trace2/bind2，像素值均为8px/单位基准，其他分辨率按比例缩放）----
TEXT_ERASE_EXPAND = 1.15        # OCR文字框擦除时绕中心放大倍数
TEXT_ERASE_PAD_PX = 3           # 擦除掩膜膨胀像素
TEXT_BREAK_NEAR_PX = 16         # 端点距擦除区<=此值记文字擦除断口待确认
MIN_SKEL_COMP_PX = 120          # 骨架连通域小于此视为符号碎片/小圈剔除
BLOB_FILL_MAX = 0.03            # 骨架连通域填充率(骨架px/包围盒面积)高于此且分支/端点多->符号团
BLOB_JPX_MIN = 30               # 符号团判定：分支像素数下限
BLOB_EP_MIN = 4                 # 符号团判定：端点数下限
BLOB_JDENSITY_MAX = 0.22        # 分支像素密度高于此->符号团
SHORT_ARC_CONTRACT_PX = 64      # 两分支簇间弧长<=此值收缩为一个逻辑节点（符号团收束）
CLUSTER_CONTRACT_DIST_PX = 56   # 分支簇中心距<=此值并为一个复杂分支区（N圈上下分叉合并，实测56/72/88结果相同取最小）
PATH_SAMPLE_STEP = 5            # 段走向点列抽稀步长
