# -*- coding: utf-8 -*-
"""全局参数：名称只在一处定义（需求R17/方案第5节）。

所有阈值集中在此，试点期固定并写入来源链（R25）。
"""
import gzip
import json
from pathlib import Path

# ---- 路径（pathlib，Windows兼容）----
ROOT = Path(__file__).resolve().parent.parent  # harness_2d_reverse/
DXF_PATH = ROOT / "input" / "unpacked" / "yibiao.dxf"
QA_DIR = ROOT / "qa"
OUT_DIR = ROOT / "output"
CODE_DIR = ROOT / "code"
WORK_DIR = ROOT / "qa" / "work_tileA"  # 试点中间产物（像素图/骨架/OCR原始结果）

# ---- 渲染 ----
TILEA_BBOX = (26400.0, 550.0, 26800.0, 850.0)  # tileA 图纸坐标 (x1,y1,x2,y2)；仅 tileA 渲染/试点入口显式使用。像素->图纸换算一律显式传 bbox，不读全局（ACC-1，2026-12-07）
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

# ---- 第六轮阶段2版面分区（layout，GPT第五轮复审P0-4；像素值在概览
# 1px/单位尺度下，tile局部参数在8px/单位尺度下，均注明）----
# 整图概览渲染范围（图纸坐标，extents 25559~30669/-50~1139外扩取整）
OVERVIEW_BBOX = (25550.0, -60.0, 30680.0, 1150.0)
OVERVIEW_PX_PER_UNIT = 1.0      # 概览尺度（GPT P1-4全图概览0.5~1px/单位）
LAYOUT_CELL_PX = 64             # 概览分格边长（px=图纸单位）
LAYOUT_GRID_KERNEL_PX = 60      # 概览横/竖长线检测核长（px）
LAYOUT_GRID_DENSITY_MIN = 0.06  # 格内网格线密度（横竖合计）上限：说明格排除用
# 表格格判定（2026-12-02概览实测：大表/孔位小表 h≈0.16~0.22、v≈0.016~0.07、
# 横线行数10~14；排板路径/主干/保险盒 v≈0；三项同达标才判表格格）
LAYOUT_H_DENSITY_MIN = 0.08     # 格内长横线密度下限
LAYOUT_V_DENSITY_MIN = 0.006    # 格内长竖线密度下限（路径区实测为0，是关键区分项）
LAYOUT_HROWS_MIN = 4            # 格内横线行数（run数）下限
LAYOUT_TEXT_DENSITY_MIN = 0.01  # 格内文字笔画密度（全图-无字图差）>=此值判文字格
LAYOUT_NOTES_GEOM_MAX = 0.05    # 文字格的几何密度上限（说明区几何稀疏）
LAYOUT_EMPTY_DENSITY_MAX = 0.002  # 几何+文字密度都低于此值判空格
LAYOUT_CLOSE_CELLS = 1          # 同类格闭运算半径（格），连通相邻同类区（表格格用0，防桥接吞图）
LAYOUT_BIG_TABLE_MIN_UNITS2 = 8000  # 大表区最小面积（图纸单位²）
LAYOUT_NOTES_MIN_UNITS2 = 4000  # 技术要求区最小面积（图纸单位²）
LAYOUT_FORMBOARD_MIN_UNITS2 = 4000  # 排板区最小面积（图纸单位²）
LAYOUT_SPLIT_GAP_PX = 10        # 表格连通块按投影空列/空行切分的最小空隙（px）
LAYOUT_CAVITY_RING_FORM_FRAC = 0.5  # 表格块外围一格环内排板格占比>=此值判孔位小表（被排板区包围）
LAYOUT_TITLE_KERNEL_PX = 24     # 标题栏短核网格检测核长（px；标题栏线短，长核检不出）
LAYOUT_TITLE_SEARCH_H_FRAC = 0.15   # 标题栏搜索带：内容下界向上图高*此比例
LAYOUT_TITLE_SEARCH_W_FRAC = 0.25   # 标题栏搜索带：内容右界向左图宽*此比例
LAYOUT_TITLE_MIN_AREA_PX = 3000     # 标题栏候选最小面积（概览px²）
# 标题栏判定（特征规则，非写死位置）：大表块中底边贴内容下界、右边贴
# 内容右界、高<=图高比例、宽<=图宽比例者记标题栏候选
LAYOUT_TITLE_BOTTOM_BAND = 0.06   # 底边距内容下界<=图高*此比例
LAYOUT_TITLE_RIGHT_BAND = 0.06    # 右边距内容右界<=图宽*此比例
LAYOUT_TITLE_MAX_H_FRAC = 0.16    # 高<=图高*此比例
LAYOUT_TITLE_MAX_W_FRAC = 0.55    # 宽<=图宽*此比例
# 排板区内孔位小表（tile 8px/单位尺度）
LAYOUT_CAVITY_HLINE_PX = 48       # 横线检测核长（px，=6单位）
LAYOUT_CAVITY_CLOSE_PX = 9        # 网格闭运算核（px；25会把斜邻两表与连接器外形连成一片，
# 2026-12-02 tileA IP51/IP23实测；表格线在交叉点自连通，小核足够成块）
LAYOUT_CAVITY_MIN_AREA_PX = 6000  # 最小面积（px，≈94单位²）
LAYOUT_CAVITY_MIN_ROWS = 3        # 矩形内横线连通域下限
LAYOUT_CAVITY_FULLROW_FRAC = 0.8  # 整行横线须跨矩形宽度的比例
LAYOUT_CAVITY_MIN_FULLROWS = 3    # 整行横线条数下限（区别连接器外形）
LAYOUT_CAVITY_TEXT_DENSITY_MIN = 0.012  # 矩形内文字笔画密度下限（孔位表满是数字；
# 2026-12-02实测：真孔位表0.018~0.119，连接器外形误检0.0045~0.0084，取0.012分开）
LAYOUT_CAVITY_MAX_UNITS2 = 80000  # 概览级孔位小表面积上限（图纸单位²；超过判大表，
# 防环测把5张大表/底部长表误判成孔位小表，2026-12-02实测大表589824/底部长表147456）
# 风险区（tile 8px/单位尺度，需求R23）
LAYOUT_RISK_BAND_PX = 40          # 表区外扩风险带宽（px，=5单位）
LAYOUT_RISK_PATH_MIN_PX = 60      # 风险带/表区内疑似路径像素下限（触发风险记录）

# ---- 第六轮阶段3对象先行（objects，GPT第五轮复审P0-5；像素值均为
# 8px/单位基准，其他分辨率按比例缩放）----
# 对象判法（2026-12-02两块实测签名，先隔离对象再追踪，不调骨架阈值）：
# 路径网是一个连通域，填充率0.003/0.005（细线网）；连接器外形是独立
# 墨迹团，面积2902~41800、填充率0.04~0.14；卡扣详图/接地斜线/箭头
# 面积200~2000、填充率>0.02。判序：路径类（低填充或简单弧）优先，
# 防误遮真路径（需求R31误连优先，误遮路径=漏连同样有害）。
OBJ_PATH_FILL_MAX = 0.02        # 填充率(前景px/bbox面积)<=此值判路径类（实测路径网0.003/0.005，4倍余量）
OBJ_CONN_MIN_AREA_PX = 2000     # 连接器外形最小面积（px；实测最小真连接器IP83=2902）
OBJ_MIN_AREA_PX = 200           # 符号团最小面积（px；小于此留走廊，骨架小域过滤处理，如C1圈/⊙内圈）
OBJ_ARC_JPX_MAX = 6             # 简单弧救援：骨架分支像素数上限（被遮罩切断的路径桩骨架近乎单弧）
OBJ_ARC_EP_MAX = 3              # 简单弧救援：骨架端点数上限（箭头骨架端点>=4，不救援）
OBJ_LINE_MAXDIST_MAX = 2.0      # 简单弧救援：距离变换最大值上限（路径线半宽~1；箭头头/实心块>=3.5不救援）
# 长线救援（2026-12-03 T_r02_c05漏描修复）：线+压线符号同属一个连通域时
# 填充率被符号笔画抬过0.02、分支数也超简单弧上限，整线被误判连接器/符号团
# 遮掉（实测 comp99 填充0.044/分支679、comp27 填充0.021/分支122）。
# 判据：低填充+高长宽比+有端点+骨架有主导长弧（单弧贯通或两弧共线接续）。
# 表格边框两长弧是平行双边不共线、连接器视图填充>=0.05，均不救援（五块实测）。
OBJ_LINE_RESCUE_FILL_MAX = 0.05     # 长线救援：填充率上限（线+符号实测<=0.044，表格/视图>=0.052）
OBJ_LINE_RESCUE_ASPECT_MIN = 6.0    # 长线救援：bbox长宽比下限（线+符号实测7.6/12.7，视图<=3.2）
OBJ_LINE_RESCUE_ARC1_MIN_PX = 350   # 长线救援：最长弧绝对下限px（实测477/649；小视图轮廓弧<=360但填充先拦）
OBJ_LINE_RESCUE_SPAN_RATIO = 0.75   # 长线救援：单弧贯通比（最长弧/max(w,h)，实测comp27=0.82）
OBJ_LINE_RESCUE_TOP2_RATIO = 0.6    # 长线救援：两弧共线接续比（前二弧和/max(w,h)，实测comp99=0.83）
OBJ_LINE_RESCUE_COLLINEAR_PX = 12   # 长线救援：第二弧端点到第一弧弦线的距离上限px（平行双边相距~70不共线）
TABLE_INK_COMPLETE_RATIO = 0.5  # 表格墨迹补全：原始前景连通域像素落在表区矩形内的占比>=此值，
# 整域并入表区遮罩。layout表区矩形可能比表格墨迹小一圈（实测T_r03_c05 Z009底边差40px、
# 左边差7px），露在矩形外的边框/底行残存成低填充连通域被误判路径类进骨架（2026-12-03）
OBJ_MASK_DILATE_PX = 3          # 对象像素外扩遮罩（px，去抗锯齿残边；=0.375单位，不吃邻近路径）
OBJ_PORT_PROTECT_PAD_PX = 8     # ⊙端口保护盘外扩（px）：表区前景上检出的TERM锚点，
# 其圆盘（半径r+此值）与路径类像素相交（真端口有路径线接入）时，
# 盘内对象遮罩清除（⊙圆环可能与连接器外形墨迹相连成同一连通域，
# 2026-12-02 tileA IP80实测：不保护则⊙降级为N类洞、TERM漏检；
# 连接器内部假⊙不连路径，不保护，照遮）

# ---- 第六轮阶段4长度绑定（GPT第五轮复审P1-3；像素值均为8px/单位基准）----
# 旋转数字OCR：旋转角取自阶段3段方向（走廊骨架段两端连线方向，图像坐标
# atan2(dy,dx)归一(-90,90]）；整图按该角旋转后段向文字变水平再OCR。
# 实测（2026-12-02 tileA探针）：warp+50读出"82"（段向50.6°）、warp+30读出
# "140"（段向约30°），±90读出竖排"205/95/72"。符号约定：旋转角=段向角。
OCR_ROT_BIN_DEG = 5             # 段方向分箱粒度（度），同箱只跑一次旋转
OCR_ROT_AXIS_EXCLUDE_DEG = 10   # 段向距0/±90在此内不另加旋转（基线0°与±90已覆盖）
OCR_ROT_ALWAYS_DEG = (90, -90)  # 必跑旋转角（竖排数字）
OCR_DEDUPE_CENTER_PX = 24       # 合并去重：两条OCR中心距<=此值且框重叠才视为同一处文字
OCR_DEDUPE_IOU_MIN = 0.25       # 合并去重：AABB交并比下限（防上下叠排的两个真标签被误并，
# 2026-12-02实测：IP21/IPS04、C02/30中心距<24px但框不重叠）
# 多特征打分绑定（P1-3：不许只按最近邻）：总分=加权和，各子分[0,1]
LEN_SCORE_W_DIST = 0.35         # 到段距离分权重
LEN_SCORE_W_ANG = 0.30          # 字向与段向夹角分权重
LEN_SCORE_W_PROJ = 0.20         # 投影位置分权重（段长向中点附近加分）
LEN_SCORE_W_SIDE = 0.15         # 相对侧分权重（文字在段侧旁而非压线）
LEN_SCORE_MIN = 0.45            # 总分低于此不作候选
LEN_COMPETE_MARGIN = 0.08       # 最佳与次佳总分差小于此记竞争冲突拒识
LEN_TEXT_DIR_ASPECT_MIN = 1.3   # 文字框长宽比低于此方向不可靠，夹角分取中性0.5
LEN_SIDE_FULL_PX = 12           # 文字中心垂距>=此值相对侧分满分（px）
LEN_CONN_EXCLUDE_DILATE_PX = 0  # 孔位号排除：文字中心落在连接器外形框（阶段3对象，
# 外扩此值）内不作长度候选（GPT P1-3先排除孔位号；取0只排除框内，
# 框外紧邻的针脚号如tileA"17"/"35"仍会进候选，靠冲突/清单兜底）
# ---- 长度C字头污染修复（2026-12-02用户指出：长度数字前面加C是错误的）----
# 病根（像素核实）：卡扣标号Cxx/连接器IPxx被OCR只读出数字部分（C67→"67"、
# C66→"6"、IP75→"75"已绑错一段）、件号碎片（PP9124201→"4201"）、连接器
# 孔位号"1"被当长度。真长度是段旁光秃秃的大号整数。以下判据全在bind3
# 长度候选过滤里执行，逐条记排除原因，不静默丢弃。阈值均为8px/单位基准，
# 使用时按 px_per_unit/8 缩放。
LEN_LABEL_CENTER_PX = 30        # INT与标号类(C/N/IP/IPS)条目中心距<=此值视为
# 同一处文字的标号读数（数字是标号的一部分），排除。实测坏对d<=23、
# 好对（真长度贴标号旁）d>=39，取30居中。
LEN_TEXT_HEIGHT_MIN_PX = 30     # INT字高（box4短边）低于此值视为小字（标号/
# 孔位号/件号碎片均为小字，真长度为大号字）。实测坏<=27、好>=34。
LEN_TOKEN_PATTERNS = (r"[_:\-]", r"^[A-Z]{2,}\d{3,}")  # 长token碎片判据：
# INT中心落在含字母条目框内、INT文本是其子串、且该条目归一化文本匹配
# 任一模式（线号RF01_01/件号PP9114101/CLIP:PP…），视为长token碎片排除。
# 粘连误读（7C1470/N7215）不匹配模式，不误杀其中真长度。
LEN_EXCLUDE_MASKED_CATEGORIES = ("connector_outline", "connector_internal",
                                 "symbol_cluster", "cavity_table")
# 长度排除对象类别：文字中心落在这些 masked 对象框内不作长度候选
# （原只排除connector_outline，扩到内部件/符号团/孔位表；实测已绑真长度
# 无一落入，仅连接器孔位号"1"落入symbol_cluster被正确排除）

# ---- 整图分块识别（2026-12-02用户指示：先分割成图片块再逐块识别）----
# 以 layout 主排板区（evidence.primary=true）为范围切规则网格：
# 块 400x300 图纸单位（与试点 tileA 同量级），步长=块长-重叠，
# 重叠 60 单位防路径被块边切断；末块回退对齐保证整块尺寸。
TILE_W_UNITS = 400.0            # 分块宽（图纸单位）
TILE_H_UNITS = 300.0            # 分块高（图纸单位）
TILE_OVERLAP_UNITS = 60.0       # 相邻块重叠边距（图纸单位）
TILE_MIN_INK_RATIO = 0.0005     # 概览无字图墨迹率低于此判空块（跳过识别，只登记）
TILE_DUP_TOL_UNITS = 25.0       # 跨块重复候选判定容差（图纸单位，与真值匹配容差同量级；
# 本轮只标注不合并，合并规则待用户定）

# ---- 边界接续数据 R53（2026-12-05 用户开工令：每块必记五项）----
BOUNDARY_MARGIN_PX = 2          # 骨架像素距图边 ≤ 此值算边界穿越候选
BOUNDARY_NEAR_PX = 40           # 弧/节点距图边 ≤ 此值算"边界附近"（R53④，8px/单位下=5单位）
BOUNDARY_ALIGN_TOL_PX = 5       # 相邻块交点对位核查容差（check_boundary_alignment 用）
BOUNDARY_CLUSTER_RUN_MIN_PX = 8  # 穿越簇像素数 > 此值记沿边起止范围（edge_run，
# 审查 Y-1 2026-12-05：长簇质心点沿边位置不确定量大，短簇保持单点）

# ---- 单图练习1（2026-12-02 对象定义与方法重整新链：卡扣详图成区+
# 标记登记擦除；像素值均为8px/单位基准，tileA实测签名）----
# 卡扣详图成区（第3步）：压线卡扣详图与路径同连通域，靠局部骨架
# 分支+端点密度成区。实测（61px窗）：卡扣详图区内(j+e)>=64，
# IPS方块maxS=25、N圈/分支点更低，取35分开（探针probe_practice1c）。
CLIP_ZONE_WINDOW_PX = 61        # 局部(j+e)计数窗边长（px）
CLIP_ZONE_JE_MIN = 35           # 窗内分支+端点像素数下限（成区阈值）
CLIP_ZONE_CLOSE_PX = 21         # 成区掩膜闭运算核（px，连成片）
CLIP_ZONE_DILATE_PX = 8         # 成区掩膜外扩（px，吃详图外围笔画）
CLIP_ZONE_MIN_AREA_PX = 500     # 区掩膜最小面积（px，小于此不作区）
CLIP_ZONE_CROSS_KERNEL_PX = 7   # 穿线进出点边界带外扩核（px，审查Y-3提入）
CLIP_ZONE_CROSS_MIN_AREA_PX = 2  # 穿界骨架簇最小面积（px，小于此不登记）
CLIP_CHANNEL_WIDTH_PX = 2       # 穿线通道线宽（px，与路径线宽同量级）
CLIP_CHANNEL_NEAR_PX = 12       # 挖区后骨架端点距区掩膜<=此值视为区断口
CLIP_CHANNEL_MIN_ARC_PX = 120   # 断口所在弧长>=此值才算穿线点（详图
# 笔画短桩弧长<此值不接，实测主干/分支弧长数百px）
CLIP_CHANNEL_ARC_CAP_PX = 400   # 断口弧长计算上限（px，够区分长弧/短桩即可）
CLIP_CHANNEL_ZONE_SEARCH_PX = 14  # 断口端点贴区判定搜索半径（px）
# 标记擦除（第4步，只擦不触线标记；压线标记N/IPS/⊙不擦只登记）：
# 孤立连通域分类（走廊前景上，主网除外）：
MARK_RING_MAX_BBOX_PX = 40      # 闭合圆环（C1圈/小圈）bbox边长上限（px；
# 实测C1圈33~34、小圈18，均j=0/e=0/maxdist=1.0）
MARK_SOLID_MAXDIST_MIN = 3.5    # 实心头判据：距离变换最大值下限（箭头头
# 实测4.4~5.0，路径线半宽~1）
MARK_ARROW_ASPECT_MIN = 2.5     # 箭头（引线+实心头）bbox长宽比下限
# （实测6.3；独立详图1.58归符号团候选）
MARK_LEADER_SKEL_MAX_PX = 150   # 引线候选骨架像素上限（细直孤立段，
# e=2/j=0/maxdist<=1.5；实测91/110）
MARK_THIN_MAXDIST_MAX = 1.5     # 细笔画判据：距离变换最大值上限（px，
# 圆环/引线共用，审查Y-3提入；路径线半宽~1）

# ---- 单图练习2（2026-12-02 用户定：有定位的卡扣，中心小圆就是节点，
# 要提取出来，不许挖区跳过；边界线全挖不描）----
# 卡扣中心小圆（眼圈）节点候选：在卡扣详图区内用圆环核相关找圆心
# （路径线从圆心穿过，圆内背景洞被线劈成两半，洞判法失效，故用
# 环核匹配环笔画）。实测（tileA，8px/单位）：6个完整卡扣眼圈均为
# r=17px、环覆盖率0.44~0.59（单环0.44~0.52，双环更高，CLN04实测
# 0.595）；假峰（齿纹小圈r=9）覆盖率<=0.30；贴边残卡扣CZ07无眼圈，
# 最高覆盖率0.25（产物JSON clip_zones_without_node.best_coverage可核；
# 原记0.29无仓内据，审查Y-1回写后按实测订正）。
# 取覆盖率>=0.40、r 12~22。
CLIP_EYELET_R_MIN_PX = 12       # 眼圈半径搜索下限（px）
CLIP_EYELET_R_MAX_PX = 22       # 眼圈半径搜索上限（px）
CLIP_EYELET_RING_HALF_PX = 1.2  # 环核半宽（px；环笔画宽~2px）
CLIP_EYELET_COV_MIN = 0.40      # 环覆盖率下限（实测真眼圈0.44~0.59）
CLIP_EYELET_SEARCH_MARGIN_PX = 45  # 圆心峰值搜索范围：区bbox外扩（px；
# 眼圈可位于区边缘外，CZ03实测圆心在bbox外25px）
CLIP_EYELET_CROP_PAD_PX = 70    # 相关计算裁剪外扩（px，须>=搜索外扩+
# 最大半径+环核半宽，防边缘截断压低覆盖率）
CLIP_EYELET_DEDUPE_PX = 10      # 两候选圆心距<=此值视为同一圆，留覆盖率高者
CLIP_EYELET_TOUCH_ANNULUS_PX = (2, 9)  # 环外触碰环带（距圆心 r+2~r+9px）：
# 路径线穿眼圈时环带内有线笔画（进/出两侧）；孤立C1圈环带内无笔画
CLIP_EYELET_TOUCH_MIN_COMP = 2  # 环带内前景连通域数下限（线进+线出）；
# 实测CZ03假峰（邻近C1圈）环带至多1域，真眼圈>=2域
CLIP_EYELET_TOUCH_MIN_AREA_PX = 3  # 环带连通域最小面积（px，去噪点）
CLIP_EYELET_PEAKS_PER_R = 3     # 每半径取峰值数（峰值抑制后逐个验触碰）
CLIP_EYELET_ONLINE_TOL_PX = 3.0  # "线穿圆心"判据（入口记账用）：圆心到
# 原骨架距离<=此值（px，带scale）记线穿圆心；实测穿心0~1px、不穿
# 16px（双环卡扣线只到内环），3.0取中间

# ---- 通道恢复整改（2026-12-03 GPT综合审核P0：挖区后通道恢复不完整；
# 像素值均为8px/单位基准，tileA实测签名）----
# 路径桩分类：挖区后贴区端点的区外弧，若弧长>=CLIP_CHANNEL_MIN_ARC_PX
# 或弧终点（分支/端点）距区掩膜>=此值，判路径进出桩；否则判卡扣笔画
# 桩。实测（tileA，通道恢复报告§1.2，000116）：卡扣笔画桩弧长
# <=69且终点距区<=45.6px（CZ03/04齿纹双环笔画）；路径桩弧长
# >=91（CZ05上桩91，旧阈值120误杀）且终点距区>=91.6px（CZ05
# 上桩终点为上方横竖交汇分支点）。双判据真实余量：弧长差22、
# 距区差46。取60分开。单图经验区间，跨图泛化待验（GPT v2 P0-3）。
CHANNEL_STUB_END_FAR_PX = 60    # 弧终点距区掩膜>=此值判路径桩（px）
CHANNEL_TANGENT_PX = 10         # 切线采样：端点沿弧走此像素取方向
# 配对（方向连续+共线，不以最近欧氏距离为唯一依据）：
# 两桩切线（各自沿弧离开区的方向）应近反向（直通线），且一桩应落
# 在另一桩切线延长线附近（垂距小）。角度差/垂距都达标且为唯一最优
# （与次优分差>=MARGIN）才接；否则多候选/待确认，不补线。
CHANNEL_PAIR_ANGLE_MAX_DEG = 30.0  # 切线反向角度差上限（度）
CHANNEL_PAIR_PERP_MAX_PX = 24   # 垂距上限（px，=3图纸单位）
CHANNEL_PAIR_MARGIN = 0.15      # 最优与次优配对分差下限（归一分[0,1]）
# 局部配对分 local_pair_score 定义（GPT R54 复审 P1-5，2026-12-05）：
#   dev = 两桩切线反向角度差（度，0=完美反向，见 run_channel_fix.pair_score）
#   perp_max = 两桩互落对方切线延长线的垂距最大值（px）
#   score = 0.5*(1 - dev/CHANNEL_PAIR_ANGLE_MAX_DEG)
#         + 0.5*(1 - perp_max/CHANNEL_PAIR_PERP_MAX_PX)，值域 [0,1]；
#   dev>30° 或 perp_max>24px 时 pair_score 返回 None（不配对）。
# score=1.0 仅表示 dev=0 且 perp_max=0（切线完美反向且共线），
# 是单块内两桩的局部几何分；禁止解释为跨块身份置信度或全图
# 接续置信度（跨块层另用候选组状态，见 compare_offset_pilot.py）。
# 唯一性另由 CHANNEL_PAIR_MARGIN 与 skel_utils.find_path_via_zone
# 的同路/多解判据把关，score 本身不决定接续。
LOCAL_PAIR_SCORE_SCOPE = "local_stub_pair_only_not_cross_tile_confidence"
# 跨块候选组容差（compare_offset_pilot.py 候选组输出，GPT R54
# 复审 P0-2：只生成候选组，不做最近邻贪心一对一身份判定）：
COMPARE_NODE_TOL_UNITS = 25.0   # 眼圈节点候选整图坐标距离上限（图纸单位）
COMPARE_ZONE_TOL_UNITS = 30.0   # 卡扣区候选中心整图坐标距离上限（图纸单位）
# 可归并边（compatible_edge）准入（GPT 候选组传递性复审 P0-3：
# 候选边只按中心距离宽松召回，可归并边须叠加尺寸/状态约束；
# 阈值按 2026-12-05 实测同物对分布定：节点对 16 个 r 差全 0、
# coverage 差 <=0.023；区对 21 个尺寸差 16 个为 0，tileA CZ07
# 残片对差 90/70px 须被拒）：
COMPARE_COMPAT_NODE_R_DIFF_MAX_PX = 3      # 节点半径差上限（px）
COMPARE_COMPAT_NODE_COV_DIFF_MAX = 0.10    # 节点 coverage 差上限
COMPARE_COMPAT_ZONE_W_DIFF_MAX_PX = 10     # 区 bbox 宽差上限（px）
COMPARE_COMPAT_ZONE_H_DIFF_MAX_PX = 10     # 区 bbox 高差上限（px）
# 交叠区骨架几何覆盖率容差（GPT R54 复审 P1-3：指标名固定为
# 「交叠区骨架几何覆盖率（2px 容差）」，不得称接续/拼接正确率）
COMPARE_SKEL_TOL_PX = 2         # 骨架覆盖率容差半径（px）；膨胀核
                                # 由此推导：核边长=2*容差+1（容差2→5x5
                                # 椭圆核），见 compare_offset_pilot
                                # .skel_tol_kernel（GPT 候选组传递性
                                # 复审 P1-6，禁止核尺寸写死）
CHANNEL_VERIFY_PAD_PX = 80      # 连通性核对窗口：区bbox外扩（px）
CHANNEL_WALK_CAP_PX = 4000      # walk_arc 区外弧长计算上限（px）
CHANNEL_CROSS_SEARCH_PX = 6     # 穿界点附近找原骨架像素的搜索半径上限（px）
CHANNEL_LINK_TOL_PX = 6         # 穿界点与断口桩位置关联容差（px）

# ---- GPT 第三轮整改（2026-12-03）----
# P0-3 桩分类三分类：path 判据不变（弧长>=CLIP_CHANNEL_MIN_ARC_PX
# 或终点距区>=CHANNEL_STUB_END_FAR_PX）；clip_stroke 须弧长与距区
# 同时低于下限（实测三块笔画桩弧长<=69、距区<=51.6，取75/55留
# 余量）；两者之间为临界带，输出 pending 不强制二分（真值集见
# code/truth_stubs.json，混淆矩阵见 code/eval_stubs.py）。
CHANNEL_STUB_STROKE_ARC_MAX_PX = 75   # 笔画桩弧长上限（px）
CHANNEL_STUB_STROKE_DIST_MAX_PX = 55  # 笔画桩终点距区上限（px）
# P0-2 补线：沿真实有序路径画；弦线只许在真实路径对弦最大垂距
# <=此值时作简化（实测 tileA 4 对垂距 1.0-1.7px，取 3.0）。
CHANNEL_CHORD_MAX_DEV_PX = 3.0  # 弦线简化允许的最大垂距（px）
# GPT 第三轮复核 P0-2：单垂距不足以判等价（回折路径垂距 0 但
# 几何被改，探针实测长弦比 1.60/投影非单调仍放行）。三判据同
# 达标才许弦线：垂距（有限线段距）+ 路径长/弦长比 + 投影回退量。
CHANNEL_CHORD_MAX_LEN_RATIO = 1.15  # 路径长度/弦长上限（回折实测1.60）
CHANNEL_CHORD_MAX_BACKTRACK_PX = 2.0  # 投影沿弦方向允许回退量上限（px）
CHANNEL_CHORD_MIN_LEN_PX = 8.0  # 弦长低于此值退化（端点近重合）禁简化
# P0-1 多路径唯一性：通道定义为最短骨架路径；备选路只有与主
# 路径并列（长度不超主路径+ALT_TIE_LEN、弦垂距不超主路径+
# ALT_TIE_DEV，且偏离主路径>ALT_ROUTE_DEV）才算真多解→待确认。
# 更长或更弯的绕行（实测详图笔画贴线绕行偏离5-25px、长+0~7px、
# 弦垂距4.4-17.5 vs 主路径1.0-1.7）只记证据不阻断。
# 注：实测为 tileA/val/T_r04_c01 三块样本量级，未跨图验证；
# 判据冻结不动，新样本只记余量不调参（自家审查 Y-2，2026-12-03）。
CHANNEL_ALT_ROUTE_DEV_PX = 3.0  # 备选路线偏离主路径的判定阈值（px）
CHANNEL_ALT_TIE_LEN_PX = 2      # 备选路长度并列容差（px）
CHANNEL_ALT_TIE_DEV_PX = 1.0    # 备选路弦垂距并列容差（px）

# ---- 第五轮v4整改（锚点一对一评价，需求R43/指标规范2.4）----
# 锚点与真值对应对象的一对一匹配容差（图纸单位）：与节点匹配容差同口径
# （指标规范2.4：容差25单位，与2.1一致）。
ANCHOR_MATCH_TOL_UNITS = 25.0
# 距离并列判定：同一真值对象两个候选锚点距离差小于此值（图纸单位）记
# 待确认冲突，都不配（指标规范2.4：差<1单位）。
ANCHOR_TIE_DIFF_UNITS = 1.0

# ---- R55 拼接原型（2026-12-05，stitch_pilot.py）----
# 中心/端点距离只做候选召回；可归并须叠加曲线级双向距离、切线
# 方向、边界穿越方向、同 tile 互斥与反证检查（GPT 完整方案复审
# P0-2）。阈值均为试点值，待跨块真值带标定，不作验收门槛。
STITCH_USE_SPATIAL_INDEX = True       # 空间索引候选召回开关（2026-12-05
# GPT 方案审核 P0-2 落地：只替换召回不改判据，oracle 对照测试
# test_spatial_index.py 要求新旧候选集合完全相等；False=旧全对扫描）
STITCH_NODE_RECALL_TOL_UNITS = 25.0   # 节点观测候选召回距离上限（图纸单位）
STITCH_ARC_RECALL_TOL_UNITS = 6.0     # 弧观测候选召回：端点距离上限（图纸单位）
STITCH_JUNCTION_TOL_UNITS = 2.0       # 弧端点（交点）归并距离上限（图纸单位）
STITCH_JUNCTION_DEGREE_DIFF_MAX = 1   # 交点归并度数差上限：度数相等或差<=此值
# 才可归并（交点是点、无曲线可比，compatible=距离+度数一致性把关；
# 自家审查 R55 Y-2，2026-12-05。试点值，未标定）
STITCH_CURVE_SAMPLE_STEP_PX = 4       # 曲线双向距离采样步长（px，8px/单位）
STITCH_CURVE_CHAMFER_MAX_PX = 3.0     # 对称 Chamfer 均值上限（px）
STITCH_CURVE_HAUSDORFF_MAX_PX = 8.0   # Hausdorff 上限（px）
STITCH_TANGENT_MAX_DEG = 25.0         # 端点切线方向差上限（度，方向无关取锐角）
STITCH_MIN_OVERLAP_LEN_PX = 16        # 两弧重叠采样长度下限（px），不足不判同弧
STITCH_BX_MATCH_TOL_UNITS = 2.0       # 边界穿越点配对距离上限（图纸单位）
STITCH_BX_TANGENT_MAX_DEG = 25.0      # 边界穿越切线方向差上限（度）
STITCH_BX_ARC_ASSOC_TOL_UNITS = 2.0   # BX 与局部弧端点关联距离上限（图纸单位）；
# 亦作对侧弧穿过 BX 点的投影距离上限（GPT R55 第二轮复核 P0-1，试点值未标定）
STITCH_NODE_COMPAT_DIST_MAX_UNITS = 2.0  # 节点 compatible 中心距离上限（图纸单位）；
# 召回仍用 STITCH_NODE_RECALL_TOL_UNITS，compatible 须距离+半径差+coverage 差
# 三项全过（GPT R55 第二轮复核 P1-1；本图同物对实测距离 0.0，试点值未标定）
STITCH_NODE_ATTACH_MAX_UNITS = 3.0    # 节点挂弧最大关联距离（图纸单位）：节点中心
# 到弧折线最近投影距离超此值记 unattached 不强挂（GPT R55 第二轮复核 P1-2；
# 双环卡扣眼圈中心离骨架约 16px=2 单位，试点值未标定）
STITCH_MIN_ARC_LEN_PX = 8             # 短于此的弧只登记不参与跨块归并（px）
STITCH_CONT_DEDUP_POS_TOL_PX = 16     # 接续边去重附着位置容差（px，代表弧弧长坐标）：
# 同一全局弧对在两侧弧长位置均在此容差内才视为同一物理接续合并，
# 不同位置保留为不同 relation（GPT a0cf9ff 复核 P1-1；试点值未标定）
STITCH_VJ_END_SNAP_PX = 16            # through_arc 投影点距代表弧端点在此 px 内
# 吸附为端点附着、不建虚拟节点（GPT a0cf9ff 复核 P0-1；试点值未标定）；
# 亦作 VirtualJunction 内部附着位置聚类容差：簇内任意两位置差
# （complete-link）须 <=此值，不许相邻点链式扩张（GPT 第三轮复核
# P1-1；试点值未标定）
STITCH_COVER_FRAC_MIN = 0.95          # 弧重叠关系判定：被对方覆盖长度占自身
# 几何长度比例 >=此值视为完全包含（covered-by/duplicate）；试点值未标定
STITCH_ZONE_RECALL_TOL_UNITS = 25.0   # 卡扣区观测候选召回：中心距离上限
# （图纸单位；与节点召回同量级。R2 全局卡扣区，GPT R55 第二轮复核
# P0-2；试点值未标定）
STITCH_ZONE_IOU_MIN = 0.5             # 区对应 compatible：两区整图 bbox
# 交并比下限（完整观测间实测同物 IoU=1.0；试点值未标定）
STITCH_ZONE_CONTAIN_MIN = 0.8         # 区对应 compatible（碎片对完整）：
# 交集占较小 bbox 面积比例下限（碎片被完整区包含实测 1.0；试点值未标定）
STITCH_ZONE_SIZE_DIFF_MAX_PX = 10     # 区对应 compatible：bbox 宽/高差
# 上限（px；任一侧为贴 tile 边碎片时豁免。沿用 compare 实测同物
# 尺寸差多为 0 的量级；试点值未标定）
STITCH_ZONE_NEAR_TOL_UNITS = 3.0      # 区-弧关系「仅靠近」：弧折线到区
# bbox 最小距离上限（图纸单位；与节点挂弧上限同量级；试点值未标定）
STITCH_ZONE_CONT_TANGENT_MAX_DEG = 25.0  # 经区候选接续：两侧弧端切线
# 方向差上限（度，方向无关取锐角；试点值未标定）
STITCH_CONT_CONFLICT_POS_TOL_PX = 16  # 跨 BX 全局冲突裁决（GPT 第三轮复核
# P1-4）：同一全局弧内部附着位置差 <=此值视为同一接入位置竞争（端点附着
# 按 (弧, 端) 判同，不用位置）；不同位置的真实多接入不互斥。试点值未标定。
# 标定计划（GPT P1-4 全面复核 P1-2，本轮不调值）：扩块后建跨块真值带——
# 人工标注同一物理接入点在多块中的附着弧长位置（正样本）与相邻不同接入点
# 位置（负样本），统计正样本位置差分布与负样本最小间隔，取二者分界（并留
# 安全边际）定值；同时对 8/12/16/24/32px 做敏感性扫描，报冲突组数/降级数/
# 误降（真多接入被误判竞争）随阈值变化，标定集与验收集分开。真值带未建前
# 保持 16px，不得凭单图经验改值。
# ---- Q5~Q11 语义定版（2026-12-05 用户语音看图定，需求 v8）----
# Q5：节点条件=线汇合/交叉在一起的点（不是圆心即节点）；带 N 编号的
# 度数2点（如 N58/N7）保留作分段点。Q8：IPS=SPLICE 分段点切段。
# Q9：卡扣是分段点拆段（R34 改版）。Q11：数字=两点间段长、单位 mm
# （Q2 随之已答）；端头余量含否 v8 当时未确认（v9 已定不含，见下），
# 长度转确定仍须人工确认。
# ---- 逐图确认 8 项定版（2026-12-05 21:15-21:29 用户逐图答，需求 v9）----
# 依据 docs/待确认队列_给图确认_20261205.md 每项「状态：已答」：
# ①一点两名：IP21/IPS04 同指一个小圈=一个点两个名字；查 10 个 IP
#   都有小圈，没找到真没圈的，有圆认圆心、没圆仍待确认（Q6 未全开）。
# ②接地两种画法都算终点：M6 圆环认孔心（N55→G-FM-1_T1=100）、
#   小圈认圆心（N17→G-FM-3_T2=55）。③段长不含点外余量（IP76 向上
#   无线，205=N4→IP76）。④IP 点数现场判断、名称没规律（N11→IP65=20
#   一个小圈）。⑤N58/N7 分段因两边包覆不一样。⑥C65 切斜线
#   IP63B→C65→N20。⑦圈内 C 与 C1 是两种包覆代码。⑧C02 线与卡扣眼
#   叠加同一位置算分段点（N58→C02→IP80；拼接层 GN002 仍因两弧
#   竞争拒识未切，残留见落地报告）。
SEM_Q5_CONVERGENCE_NODE = True        # Q5 已定：汇合/交叉点判节点
SEM_N_DEGREE2_RETAIN = True           # Q5 已定：带 N 编号度数2保留分段点
SEM_IPS_SEGMENT_POINT = True          # Q8 已定：IPS 切段建分段点
SEM_CLIP_SEGMENT_POINT = True         # Q9 已定：卡扣切段建分段点
SEM_COVER_CODES_NO_CUT = ("C", "C1")  # 包覆物代码两种（Q1，2026-12-05
# 21:28 定 C 与 C1 是两种包覆），都不作卡扣切段；卡扣标号 Cxx 带数字
# （如 C67）不在此列，不受影响。圈内单字 C 的 OCR 文本 "C" 现行
# classify 不归 C 类，此处双保险防其它路径误切。
LENGTH_UNIT = "mm"                    # Q2/Q11 已定：段长单位 mm
LENGTH_CALIBER = "两点间段长"          # Q11 已定口径
LENGTH_END_ALLOWANCE_CONFIRMED = True   # 余量口径已定（2026-12-05 21:21：
# IP76 小圈向上无线，205 就是 N4→IP76 段长）
LENGTH_INCLUDES_END_ALLOWANCE = False   # 口径定版：不含点外余量
SEM_Q6_PORT_BASIS_CONFIRMED = False   # Q6 未全定：有小圈认圆心已定（10 个
# IP 都有小圈），没小圈情况未找到、未定版，仍标待确认，门控不全开
SEM_Q7_PORT_COUNT_CONFIRMED = True    # Q7 判法已定（2026-12-05 21:25：
# 按图上实际小圈/线数现场判断，IP 名称没有规律、不按名字推断点数；
# 例 N11→IP65=20 一个小圈）。Port 状态仍受 Q6 未全定门控待确认
SEM_ONE_POINT_TWO_NAMES = True        # 一点两名已定（2026-12-05 21:16：
# IP21/IPS04 同一小圈只建一个节点、两名都记）
SEM_GROUND_RING_TERMINAL = True       # 接地画法一已定（2026-12-05 21:20：
# M6 圆环端子认孔心，如 N55→G-FM-1_T1=100）
SEM_GROUND_SMALL_CIRCLE = True        # 接地画法二已定（同上：小圈⊙认
# 圆心，如 N17→G-FM-3_T2=55）
SEM_CLIP_LABEL_ON_ARC_PX = 120        # C标签文字中心到弧量距容差（px，实测偏移26~97，审查🟡R-3）
SEM_ANCHOR_LABEL_BIND_MAX_PX = 160    # IPS/C标签绑锚点切点节点半径（px，审查🟢R-1）
SEM_CUT_END_MARGIN_PX = 5             # 切段点距弧端像素数下限（太近端不切，
# 与 trace4 TERM 切弧 pi<5 同口径，8px/单位基准，scale 缩放）

# ---- Q3/Q4 定版（用户 2026-12-06 18:11 看图答）----
# Q3：独立验收区选 T_r03_c04（用户「R03 C04这份区域」，图
# qa/confirm_q34_20261206/Q3_65tiles_pick_20261206_095129.png）。
# 验收块编号只在此一处定义；冻真值流程见需求 R32（v10）。
# 2026-12-07 真值已冻结（code/truth_T_r03_c04.json，本地提交锁定，
# 人工看图逐条标注、算法运行前冻结）；冻结后不改真值迁就结果，
# 改真值须新版本并记录原因（R29）。验收只跑一次（本轮）。
ACCEPTANCE_TILE_ID = "T_r03_c04"      # Q3 已定：独立验收区块号（唯一定义）
ACCEPTANCE_TRUTH_FROZEN = True        # 验收区真值已冻结（2026-12-07）
# 验收数据完整性口径（GPT 第十三轮任务 C，2026-12-10）：
# anchor_topology_errors 三态，定义见 code/eval5.anchor_topology_errors
# docstring——正式拓扑 not_applicable（结构上无吸附/切段，计数 0）；
# 候选拓扑有 filter_stats 才 assessed（复算清单），缺失/不完整则
# not_assessed（清单与计数全 None，绝不输出空清单冒充 0 错误）。
# filter_stats 持久化位置：qa/tiles/<块>/params.json 的
# candidate_topology.anchor_filter_stats（run_tiling S4 写，
# run_steps5/run_stage4 同款字段名）；旧 params.json 缺字段时读作
# None，走 not_assessed，不崩。
# Q4：中文功能名称要提取；技术要求文字不提取（图
# qa/confirm_q34_20261206/Q4_chinese_names_20261206_095129.png）。
SEM_Q4_FUNCTION_NAME_EXTRACT = True   # Q4 已定：中文功能名纳入识别范围
# （活开关：False 时 bind2 不绑功能名，Connector.function_name
# 保持未识别；OCR 分类证据照常记录）
SEM_Q4_TECH_REQ_EXTRACT = False       # Q4 已定：技术要求文字不提取
# （活开关：False 时命中技术要求特征词的中文归 TECHREQ 不绑定；
# True 时按普通中文候选处理（「技术要求」本身也会成候选）——
# 当前定版为 False，将来开此开关须知此后果）
# 功能名绑定判据（bind2._bind_function_names）：中文 OCR 认出且
# 近 IP 标签、且第二近的不同 IP 标签明显更远才绑到该 IP 的
# Connector.function_name；太远/两 IP 相近/同 IP 多个候选一律
# 不绑、记 pending、function_name 保持「未识别」，不猜。
# 实测（tileA ocr_7，2026-12-06）：4 个功能名到最近 IP 标签
# 63~186px，非功能中文（尺寸测量点/出线方向）353~373px；
# 上限取 250px 留余量，未跨块标定，试点值。
FUNC_NAME_BIND_MAX_PX = 250           # 功能名到 IP 标签距离上限（px）
FUNC_NAME_CLOSE_RATIO = 1.5           # 第二近不同 IP 标签须 >= 最近距
# ×此倍数才算唯一，否则待确认（与编号绑定 CANDIDATE_CLOSE_RATIO
# 同思路，功能名标签更稀疏取 1.5）
FUNC_NAME_MIN_CJK = 2                 # 功能名至少含汉字数：单汉字
# OCR 碎片（忆/表/电等，tileA ocr_7 实测多处）是碎片不是功能名，
# 不归 FUNCNAME
FUNC_NAME_SAME_TEXT_PX = 120          # 同一印刷文字重复读的中心距
# 上限（无 OCR 框时的兜底判据：文本互为包含且中心距 <=此值，
# 或中心距 <=此值一半且同行；实测同行碎片中心距 53~72px，如
# 电子助力/专向B/电子助力转向B）；合并后仍多组才算冲突
FUNC_NAME_BOX_OVERLAP_MIN = 0.5       # 同一印刷文字主判据：两候选
# OCR 框（aabb）交叠面积占较小框面积的下限（实测同行碎片框
# 交叠 75%~96%，两处不同印刷框不交叠）；以最长文本为锚、与锚
# 交叠才并入，防链式扩张（双审复审 2026-12-06）
# 技术要求文字排除词（Q4：明确不提取）：命中即归 TECHREQ 类，
# 不参与任何绑定，只留 OCR 分类证据。只列技术要求区特征词，
# 不扩成通用中文黑名单。「包覆」「不得」为双审反例补入
# （「线束包覆采用波纹管」类技术要求行不含原四词，2026-12-06）。
TECH_REQ_KEYWORDS = ("技术要求", "未注公差", "技术条件", "GB/T",
                     "包覆", "不得")
# 非功能标注词（本图实测的图面标注语，不是连接器功能名）：
# 命中归 OTHER 不提取。只列已实测出现的标注词，不扩成黑名单。
FUNC_NAME_EXCLUDE_KEYWORDS = ("出线方向", "尺寸测量点", "剪口方向")

# ---- 拼接入口 eligibility 门禁（GPT 第三轮复审 P1-05，2026-12-06）----
STITCH_ELIGIBILITY_MANIFEST_REL = "qa/stitch_pilot/stitch_eligibility_manifest.json"
# 本地↔远程提交结构化映射（GPT 第六轮复审 P1-09，2026-12-06）：
# 门禁实际消费的机器可读映射（相对项目根）。放 qa/stitch_pilot/
# 不进 code/ 树（映射更新不得改变 code 树指纹，否则与冻结树
# 相等要求自相矛盾）；冻结版本锚定在本地 commit 对象缺失时走
# 此映射（唯一条目+code_tree_sha 对象标识+树对象本地存在），
# 缺失/歧义/不匹配 fail-closed。生成端 stitch_eligibility.py
# 与门禁端 stitch_pilot.py 共用同一文件，名称只在此一处定义。
COMMIT_MAPPING_REL = "qa/stitch_pilot/commit_mapping.json"
# 65 块拼接结果权威文件名（GPT 第九轮 P2-02，2026-12-06）：与旧
# 4 块 stitch_result.json 同名歧义消除；stitch_result.json 只留
# 指向权威文件的存根说明，不再承载数据。
STITCH_RESULT_65_REL = "qa/stitch_pilot/stitch_result_65tiles.json"
STITCH_RESULT_14TILES_BASELINE_REL = \
    "qa/stitch_pilot/stitch_result_14tiles_baseline.json"  # 历史基线（CZ07 回归用）


def load_stitch_14tiles_baseline(project_root):
    """读 14 块拼接基线 JSON（CI 数据策略 B，2026-12-14）。

    优先读原始 .json（本地完整数据）；仓库里只存 gzip 压缩版
    （同名 .json.gz，约 628KB，原始 10.3MB 不进仓库历史），
    无原始文件时读压缩版，解压内容与原始逐字节一致（SHA-256
    见 docs/CI真实数据清单_20261214.md）。两者都缺失直接抛错，
    不合成、不冒充。
    """
    raw = Path(project_root) / STITCH_RESULT_14TILES_BASELINE_REL
    if raw.exists():
        return json.loads(raw.read_text(encoding="utf-8"))
    gz = raw.parent / (raw.name + ".gz")
    if gz.exists():
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    raise FileNotFoundError(
        "14 块拼接基线缺失：%s 与 %s 都不存在" % (raw, gz))
STITCH_REDRAW_14TILES_BASELINE_REL = \
    "qa/stitch_pilot/stitch_redraw_14tiles_baseline.png"  # 14 块基线回绘图
# 远程映射未校验降级开关（GPT 第七轮复审 P2-10/P2-11，
# 2026-12-06）：默认 False=fail-closed——映射条目登记了
# remote_sha 或 frozen_tree_witness_remote_sha 但本机对象库
# 缺该对象（shallow/过滤克隆）时锚定拒绝，不得静默跳过；
# remote_sha 与见证均为空的纯映射信任路径同样拒绝。仅当
# 显式置 True 时才允许降级通过，且降级状态必须在锚定
# detail、eligibility manifest 与反馈报告中记录，不得与
# 远程校验成功同状态。
ALLOW_UNVERIFIED_REMOTE_MAPPING = False
# stitch_pilot 入口 fail-closed preflight 默认消费的 eligibility
# 清单（相对项目根）；--eligibility-manifest 可改路径但不可跳过
# 门禁。清单由 code/stitch_eligibility.py 生成（65 块逐块门禁）。

STITCH_OVERLAP_TANGENT_MAX_DEG = 60.0  # 弧重叠投影切向一致性（GPT P1-4
# 全面复核 P1-4）：源采样点局部方向与目标折线投影段切线方向差（方向无关
# 取锐角）超过此值视为投影落到交叉分支、不算覆盖。骨架 8 邻域步进方向
# 量化为 45° 倍数，45° 是同物重叠的正常阶梯抖动（真实数据实测被拒样本
# 全为 45.0°，2026-12-05），门须 >45°；取 60° 拒近垂直交叉投影、放行
# 阶梯步进与弯折处方向差。试点值未标定，标定方法同上（真值带统计同物
# 重叠段切线差分布后定值）

# ---- T5 门禁口径（GPT 第十一轮独立复审 P1-01/P1-02/G-02，2026-12-08；
# 第十二轮 P1-01/P1-02/P2-01/P2-02，2026-12-08）----
# 状态机只有两个值：完成/失败（step_record，run_stage4.py:48 /
# run_tiling.py 同款）。T5 不再用“非空即通过”，按步骤白名单校验。
# 口径参数只在此一处定义；判据实现在 code/test_bbox_regression.py
# 的 t5_gate_tile()，改口径只改这里，两处须同口径。
# 合法空块（逐块记原因，不再“只报数不判 fail”）：
#   S2b 失败仅当走廊 px==0 且该块节点数为 0；
#   S4 失败仅当正式弧==0、候选弧==0、两套 segments 为空且
#   formal/candidate 节点均为 0；
#   S5+S6 失败仅当 OCR==0 且节点数为 0；
#   S5b 失败仅当合并 OCR==0 且节点数为 0。
# 步骤唯一性：steps 中任何步骤名重复即 fail（后写不覆盖前写）；缺
# step 字段、非字符串/空步骤名等畸形记录即 fail，给可追溯原因。
# 对象框：缺 bbox_drawing/空值/长度错/非数值/反向框即 fail，与连接器口径
# 一致（65 块 2835 个对象实测全有框，收紧不影响真实数据）。
# 证据解析：同一字段只许出现一次，数字后须跟字段边界（串尾/空白/
# ()[]，、；;:/,：之一），尾缀字母/小数点/负数/重复字段一律 fail-closed。
# 另有一类实施时从真实数据发现的空块（2026-12-08）：T_r03_c06 的
# S4 记为“完成”但正式弧 0、候选弧 0、节点 0（仅毛刺弧、无主干），与
# 39 块 S4 失败空块同属无主干空块，单列原因，不判 fail；证据串逐块
# 留痕。params.json 不存 arcs 列表，segments 为弧的落盘结构（40/40
# 真实 0 节点块 segments 全空，2026-12-08 实测）。
# 65/65 表述口径：仅指批量运行器完成并产出结果文件，不得表述为
# 65 块所有识别阶段均成功（v6 边 Precision 0.273、误连接 16 条）。
T5_BBOX_TOL_MM = 1.0  # 节点/对象/连接器框入框校验容差，单位 mm（与 T4 一致）
T5_EXPECTED_STEPS = ("S1", "S2", "S2b", "S4", "S5+S6", "S5b",
                     "S6b-formal", "S6b-candidate")
T5_MUST_COMPLETE_STEPS = ("S1", "S2", "S6b-formal", "S6b-candidate")
T5_CONDITIONAL_STEPS = ("S2b", "S4", "S5+S6", "S5b")
T5_FAILURES_JSON_PREFIX = "T5_failures_"  # T5 失败明细 JSON 文件名前缀，放 qa/tiles/

# ---- 冲突证据卡（GPT 第十三轮复审任务 B，2026-12-10；只供
# code/make_conflict_evidence_cards.py 读，不参与生产算法与阈值）----
# 每组一张证据卡：两侧相邻块局部裁剪（边界两侧上下文）+ 叠加示意图
# + 逐 CE 结构化 JSON。上下文取 60 图纸单位（8px/单位下 = 480px），
# 高于 GPT 要求的边界两侧各 40–80px 下限；裁剪图按面板宽度等比显示
#（实测倍率见各 JSON 的 window_note，随窗口大小而变）。
CONFLICT_EVIDENCE_CONTEXT_UNITS = 60.0  # 焦点外扩上下文（图纸单位/每侧）
CONFLICT_EVIDENCE_CARD_WIDTH_PX = 2400   # 证据卡画布宽（px）
CONFLICT_EVIDENCE_SOURCE_JSON = "qa/stitch_pilot/stitch_result_65tiles.json"
# v2（2026-12-12，GPT 第十四轮补充核验 §2）：证据字段口径规范化 +
# 新增③焦点放大图。v1 目录 conflict_evidence_cards_20261210 为原始
# 证据，不覆盖、不删除；v2 只写新目录。
CONFLICT_EVIDENCE_OUT_DIRNAME = "qa/stitch_pilot/conflict_evidence_cards_20261212"
CONFLICT_EVIDENCE_OUT_DIRNAME_V1 = "qa/stitch_pilot/conflict_evidence_cards_20261210"
CONFLICT_EVIDENCE_FOCUS_MARGIN_UNITS = 10.0  # 焦点放大图：焦点包围盒外扩/侧
CONFLICT_EVIDENCE_FOCUS_MIN_SPAN_UNITS = 20.0  # 焦点窗口最小边长（图纸单位）
CONFLICT_EVIDENCE_FOCUS_MAX_HEIGHT_PX = 1400  # 焦点放大图高度封顶（px）
CONFLICT_EVIDENCE_TRUTH_OPTIONS = ("未标注", "合法连接", "同一多分支节点",
                                    "重复观测", "错误连接", "无法判断")
