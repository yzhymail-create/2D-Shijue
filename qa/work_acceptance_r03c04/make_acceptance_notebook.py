# -*- coding: utf-8 -*-
"""生成 T_r03_c04 独立验收 Kaggle notebook（需求 R32，2026-12-07）。

产物：qa/work_acceptance_r03c04/kaggle_kernel/acceptance_notebook.ipynb
  + kernel-metadata.json（与 notebook 同目录，供 kernels/push 打包）。
设计：
- 代码与数据全部随 kernel zip 上传（code/*.py + 该块 full/geom 图 +
  manifest + layout + 冻真值 truth_T_r03_c04.json），不走外部下载，
  路径即项目内相对路径（config.ROOT 由 code/config.py 位置推导）。
- notebook 只做：环境探查 → pip 装 code/requirements.txt 精确 pin →
  校验真值 sha256 → cd code && python3 run_acceptance.py T_r03_c04
  （单块全链 + eval5/anchors 评价，写 acceptance_metrics_*.json）→
  打印指标与产物 sha256。
- 评价在 Kaggle 内完成；拉回后本地只对同一 params.json 重算核对
  （验算，不算第二次验收跑）。
"""
import json
from pathlib import Path

KERNEL_DIR = Path(__file__).resolve().parent / "kaggle_kernel"
TRUTH_SHA = "543382a260abf850c3ad0051ce379b5c7a2cbf6e535f9b61a378a79359e610d4"
PACK_URL = "https://muse.ai/files/1323333887531869/1833368711282002/fg021jq8sd6d5x2i940sw6ek/acceptance_pack_v6.zip"
PACK_SHA = "190cee965abdea5809e14c94fc850daf0144cd1bede3d4ca61137cac341ca2ac"
# 包有效期至 2026-12-09T23:19:51Z（Muse 临时存储，48 小时）；v6 包：
# ACC-1 修完后（bind.px_to_drawing 等换算 bbox 必传，config.BBOX 全局
# 默认值已删，run_tiling.recognize_tile 每块传 T["bbox"]），code/ 为修完
# 后的当前工作树。v4 包已作废。


def md(src):
    return {"cell_type": "markdown", "metadata": {}, "source": src}


def code(src):
    return {"cell_type": "code", "execution_count": None, "metadata": {},
            "outputs": [], "source": src}


cells = [
    md("# 线束 2D 图独立验收 T_r03_c04（Kaggle 免费 CPU）\n"
       "\n"
       "验收区 T_r03_c04（需求 R32，Q3 已定 2026-12-06）。真值 "
       "`code/truth_T_r03_c04.json` 已在本地人工看图冻结（2026-12-07，"
       "本地提交 125c78a，sha256 见下），冻结后不改；本 notebook 只跑一次验收，"
       "参数不动、不为该块调参。代码为当前工作树原样（含 code/bind3.py、"
       "code/ocr_rot.py 两处 2026-12-02 预存未提交改动：C 字头污染修复）。"
       "代码与数据不随 kernel 上传（kernels/push 只传单个 notebook 文本），"
       "而是在 notebook 内从 Muse 临时存储下载代码数据包（48 小时有效）解压；"
       "包内即项目内相对路径（config.ROOT 由 code/config.py 位置推导）。"
       "\n"
       "设置：Accelerator = None（CPU），Internet = On（下载包 + pip 装包 + RapidOCR 模型）。"
       "\n"
       "产物（/kaggle/working）：`qa/tiles/T_r03_c04/params.json`、"
       "`qa/tiles/T_r03_c04/acceptance_metrics_*.json`、叠加图、ocr_*.json。"),
    code("import sys, os, shutil\n"
         "print('Python:', sys.version)\n"
         "print('CPU cores:', os.cpu_count())\n"
         "with open('/proc/meminfo') as f:\n"
         "    for line in f:\n"
         "        if line.startswith(('MemTotal', 'MemAvailable')):\n"
         "            print(line.strip())\n"
         "print('disk free /kaggle/working:', shutil.disk_usage('/kaggle/working').free // 1024**2, 'MB')"),
    code("!cd /kaggle/working && wget -q -O acceptance_pack.zip \"" + PACK_URL + "\" && \\\n"
         "echo \"" + PACK_SHA + "  acceptance_pack.zip\" | sha256sum -c - && \\\n"
         "unzip -o -q acceptance_pack.zip && ls -lh code/run_acceptance.py qa/tiles/T_r03_c04/"),
    code("!mkdir -p /home/hatch/workspace && ln -sfn /kaggle/working /home/hatch/workspace/harness_2d_reverse && ls -l /home/hatch/workspace/harness_2d_reverse/qa/tiles/T_r03_c04/\n"
         "# v4 教训：manifest.json 里存的是本机绝对路径\n"
         "# （/home/hatch/workspace/harness_2d_reverse/qa/tiles/...），\n"
         "# run_tiling 按原样读图，Kaggle 上无此路径即 FileNotFoundError。\n"
         "# 不改数据文件，用软链接在容器内重建同一路径树。"),
    code("import subprocess, sys\n"
         "# v1 教训：!pip ... | tail 藏住了安装失败（opencv pin 不存在），\n"
         "# 导致后一格 import 才报错。改 check=True，装不上立刻停。\n"
         "subprocess.run([sys.executable, '-m', 'pip', 'install', '-q',\n"
         "                '-r', 'code/requirements_kaggle.txt'], check=True)\n"
         "print('pip install done')"),
    code("import hashlib, site, urllib.request, zipfile\n"
         "# rapidocr_onnxruntime==1.4.4 声明 Requires-Python <3.13，Kaggle 跑\n"
         "# Python 3.13，pip 拒绝安装（v2 失败）。wheel 是纯 Python，版本与\n"
         "# 本地一致，校验 sha256 后直接解进 site-packages，绕过上限检查；\n"
         "# 它的依赖已在 requirements_kaggle.txt 里。运行期 import 验真。\n"
         "whl_url = ('https://files.pythonhosted.org/packages/ba/12/'\n"
         "           '1e5497183bdbe782dbb91bad1d0d2297dba4d2831b2652657f7517bfc6df/'\n"
         "           'rapidocr_onnxruntime-1.4.4-py3-none-any.whl')\n"
         "whl_sha = '971d7d5f223a7a808662229df1ef69893809d8457d834e6373d3854bc1782cbf'\n"
         "whl_path = '/tmp/rapidocr_onnxruntime-1.4.4-py3-none-any.whl'\n"
         "urllib.request.urlretrieve(whl_url, whl_path)\n"
         "h = hashlib.sha256(open(whl_path, 'rb').read()).hexdigest()\n"
         "assert h == whl_sha, 'rapidocr wheel sha mismatch: %s' % h\n"
         "sp = site.getsitepackages()[0]\n"
         "zipfile.ZipFile(whl_path).extractall(sp)\n"
         "print('rapidocr 1.4.4 extracted to', sp)\n"
         "import rapidocr_onnxruntime\n"
         "print('rapidocr import OK')"),
    code("import subprocess, sys\n"
         "# v3 教训：!pip freeze 与装包用的解释器未必同一份（v3 freeze 只见\n"
         "# opencv-python 4.14.0.94、未见 headless，而 import 的 numpy 2.1.3\n"
         "# 也与 freeze 的 2.5.4 对不上）；一律用 sys.executable -m pip。\n"
         "r = subprocess.run([sys.executable, '-m', 'pip', 'freeze'],\n"
         "                   capture_output=True, text=True, check=True)\n"
         "for l in r.stdout.splitlines():\n"
         "    if l.lower().startswith(('ezdxf', 'opencv-python', 'numpy', 'pillow',\n"
         "            'matplotlib', 'rapidocr-onnxruntime', 'onnxruntime',\n"
         "            'scikit-image', 'openpyxl')):\n"
         "        print(l)"),
    code("import cv2, numpy, PIL, rapidocr_onnxruntime, ezdxf, skimage, sys, subprocess\n"
         "print('exe', sys.executable)\n"
         "print('cv2', cv2.__version__, cv2.__file__)\n"
         "print('numpy', numpy.__version__, numpy.__file__)\n"
         "# v4 发现：notebook 进程启动时已预载 numpy 2.1.3，格内 import 看到\n"
         "# 的是缓存旧版；验收跑是全新子进程，从盘上读 2.5.4。用子进程核对。\n"
         "print(subprocess.run([sys.executable, '-c',\n"
         "    'import numpy, cv2; print(\"fresh numpy\", numpy.__version__);'\n"
         "    ' print(\"fresh cv2\", cv2.__version__)'],\n"
         "    capture_output=True, text=True).stdout)\n"
         "print('Pillow', PIL.__version__)\n"
         "print('ezdxf', ezdxf.__version__)\n"
         "print('scikit-image', skimage.__version__)\n"
         "print('imports OK')"),
    code("!echo \"" + TRUTH_SHA + "  code/truth_T_r03_c04.json\" | sha256sum -c -\n"
         "!sha256sum code/config.py code/bind3.py code/ocr_rot.py code/run_acceptance.py code/run_tiling.py"),
    code("import os, subprocess, sys\n"
         "# v3 教训：ocr_tile.py 要 visual_tracer/ocr.py（本地在项目上级\n"
         "# ~/workspace/visual_tracer/，包里随附 visual_tracer/ocr.py 拷\n"
         "# 贝）；缺省路径是项目上级，Kaggle 上项目上级是 /kaggle，不可\n"
         "# 写包外路径，改用环境变量 HARNESS_VISUAL_TRACER 指向包内副本。\n"
         "os.environ['HARNESS_VISUAL_TRACER'] = os.path.abspath('visual_tracer')\n"
         "r = subprocess.run([sys.executable, 'code/run_acceptance.py',\n"
         "                    'T_r03_c04'], capture_output=True, text=True)\n"
         "print(r.stdout[-6000:])\n"
         "print(r.stderr[-6000:], file=sys.stderr)\n"
         "r.check_returncode()"),
    code("!ls -lh qa/tiles/T_r03_c04/acceptance_metrics_*.json qa/tiles/T_r03_c04/params.json qa/tiles/T_r03_c04/stats.json\n"
         "!sha256sum qa/tiles/T_r03_c04/acceptance_metrics_*.json qa/tiles/T_r03_c04/params.json"),
    code("import json, glob\n"
         "m = json.load(open(sorted(glob.glob('qa/tiles/T_r03_c04/acceptance_metrics_*.json'))[-1], encoding='utf-8'))\n"
         "for tag in ('formal', 'candidate'):\n"
         "    x = m[tag]\n"
         "    print(tag, 'nodes P/R', x['node_precision'], '/', x['node_recall'],\n"
         "          'TP', x['node_tp'], 'FP', x['node_fp'], 'FN', x['node_fn'],\n"
         "          '| edges TP', x['edge_tp'], 'FP', x['edge_fp_false_connections'],\n"
         "          'FN', x['edge_fn'], 'comparable', x['comparable_truth_edges'],\n"
         "          '| len_bound', x['length_bound'], '/', x['length_edges_total'],\n"
         "          '| ocr', x['ocr_label_hit'], '/', x['ocr_label_total'])\n"
         "print('anchors coverage', m['anchors']['detection_coverage'],\n"
         "      'usable', m['anchors']['topology_usable_rate'])\n"
         "print('gates formal', m['formal']['gates'])\n"
         "print('refusal formal', m['formal']['refusal_truth_denominator'])"),
]

for _i, _c in enumerate(cells):
    _c["id"] = "cell-%02d" % _i

nb = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11.0"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

nb_path = KERNEL_DIR / "acceptance_notebook.ipynb"
nb_path.write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")

metadata = {
    "id": "yzhymail/harness-2d-acceptance-r03c04-20261207",
    "title": "Harness 2D Acceptance R03C04 20261207",
    "code_file": "acceptance_notebook.ipynb",
    "language": "python",
    "kernel_type": "notebook",
    "is_private": True,
    "enable_gpu": False,
    "enable_tpu": False,
    "enable_internet": True,
    "dataset_sources": [],
    "competition_sources": [],
    "kernel_sources": [],
}
(KERNEL_DIR / "kernel-metadata.json").write_text(
    json.dumps(metadata, ensure_ascii=False, indent=1), encoding="utf-8")
print("wrote", nb_path)
print("wrote", KERNEL_DIR / "kernel-metadata.json")
