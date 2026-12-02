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

# ---- 第四轮锚点（S4a，像素值均为8px/单位基准；2026-12-02两块实测签名）----
# N小圆：背景洞面积700~920、圆度>=0.85、洞内前景<=5px、环外骨架触碰>=1
# （触碰=0的是C1覆盖圈，忽略计数；实测N洞A≈845、r≈16.4、触碰2~5）
ANCHOR_N_HOLE_AREA = (700, 920)
ANCHOR_N_CIRC_MIN = 0.85
ANCHOR_N_INNER_FG_MAX = 5
# 连接器出线点⊙：外环洞面积520~680、洞内有内圈前景>=35px、圆度>=0.55
# （实测A≈590、内圈前景54~60）；或内圈小洞面积170~230、圆度>=0.9（外环洞被线打破时）
ANCHOR_TERM_HOLE_AREA = (520, 680)
ANCHOR_TERM_INNER_FG_MIN = 35
ANCHOR_TERM_CIRC_MIN = 0.55
ANCHOR_TERM_INNER_HOLE_AREA = (170, 230)
ANCHOR_TERM_INNER_CIRC_MIN = 0.9
# IPS黑方块：距离变换实心核（dist>=6.5）面积100~200、extent>=0.9、边长8~20
# （实测两块共9个核全为12x12/A144/extent1.0/maxd12.0，线宽2px的核dist仅~1）
ANCHOR_IPS_CORE_DIST = 6.5
ANCHOR_IPS_CORE_AREA = (100, 200)
ANCHOR_IPS_EXTENT_MIN = 0.9
ANCHOR_IPS_SIDE = (8, 20)
# 锚点吸附逻辑节点半径（px，=25图纸单位，与真值匹配容差同量级；
# IP83的⊙距骨架端点163px，取200覆盖，吸附距离逐个记录可复查）
ANCHOR_SNAP_PX = 200
# 未吸附⊙落在已保留弧上（距弧像素<=此值）则切弧建端头节点
ANCHOR_ON_ARC_PX = 24
# 弱端头兜底：度数<=2逻辑节点经长弧连向锚点/分支/边界且弧长>=此值时保留
# （⊙漏检时防误删真端头，如tileA IP23端头带57px短桩故度数2；短桩<200px仍按锚点规则丢弃）
ANCHOR_WEAK_MIN_ARC_PX = 200
# 边界端点：距图像边缘<=此值视为出框端（主干出框）
ANCHOR_BORDER_PX = 4
# S4a验收门槛（v4已停用）：旧一对多覆盖率下限，只供第四轮历史入口
# run_steps4.py引用；v4起锚点评价改一对一分类指标（需求R43/指标规范2.4），
# 不设达标线，只报数（门槛数值待工程师冻结，指标规范8.3）。
ANCHOR_COVERAGE_MIN = 0.75

# ---- 第六轮渲染可靠性（GPT第五轮复审P0-2字体映射）----
# 字体一律运行时按family名探测（matplotlib字体库扫描系统字体目录，
# Windows/Linux通用），不写死任何字体文件路径。
# CJK回退候选（按顺序探测，第一个找到的作回退字体）：
FONT_CJK_FALLBACK_FAMILIES = (
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Noto Sans CJK TC",
    "Noto Sans CJK", "Microsoft YaHei", "SimSun", "NSimSun", "SimHei",
    "FangSong", "KaiTi", "Songti SC", "PingFang SC",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback",
)
# 样式名/原字体名关键词 -> 候选family（按顺序探测；覆盖检查不过再回退CJK）。
# SHX样式（字体名.shx/.shp结尾或带bigfont）与无规则命中的样式直接走CJK回退候选。
STYLE_FONT_RULES = (
    (("仿宋", "fangsong", "simfang"), ("FangSong", "STFangsong")),
    (("宋体", "simsun", "nsimsun", "新宋体", "songti"), ("SimSun", "NSimSun", "Songti SC")),
    (("雅黑", "yahei"), ("Microsoft YaHei",)),
    (("黑体", "simhei"), ("SimHei",)),
    (("楷体", "kaiti", "simkai"), ("KaiTi",)),
    (("arial",), ("Arial", "Liberation Sans", "DejaVu Sans")),
    (("times",), ("Times New Roman", "Liberation Serif", "DejaVu Serif")),
    (("calibri",), ("Calibri", "Carlito", "DejaVu Sans")),
)
# MTEXT内嵌字体名同义词：注册指向CJK回退字体文件（内嵌\fSimSun等解析不到时兜底）
INLINE_FONT_SYNONYMS = (
    "simsun.ttf", "simsun", "nsimsun.ttf", "nsimsun", "fangsong.ttf",
    "simfang.ttf", "simhei.ttf", "msyh.ttf", "kaiti.ttf", "simkai.ttf",
)

# ---- 第五轮v4整改（锚点一对一评价，需求R43/指标规范2.4）----
# 锚点与真值对应对象的一对一匹配容差（图纸单位）：与节点匹配容差同口径
# （指标规范2.4：容差25单位，与2.1一致）。
ANCHOR_MATCH_TOL_UNITS = 25.0
# 距离并列判定：同一真值对象两个候选锚点距离差小于此值（图纸单位）记
# 待确认冲突，都不配（指标规范2.4：差<1单位）。
ANCHOR_TIE_DIFF_UNITS = 1.0
