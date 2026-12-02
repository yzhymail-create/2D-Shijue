# -*- coding: utf-8 -*-
"""骨架追踪第三轮：吃无字图（渲染时已隐藏文字），不再做OCR框擦除。

与第二轮 trace2 的唯一差别：输入像素里没有文字笔画，故
- 不调用 erase_text（第二轮靠OCR框擦除，会擦断穿过文字区的路径，
  如 tileA 的 IP83 被“170”擦断）；
- 无文字擦除断口（text_breaks 恒空）；
其余（二值/细化/符号团过滤/短弧收缩/簇合并）与 trace2 完全一致，
参数一字未改，保证第三轮与第二轮只差“文字去除方式”一个变量。
不许 import ezdxf；只吃 PNG 像素 + 遮罩。
"""
import trace2


def trace3(gray_notext, mask=None, fixed_threshold=None, scale=1.0):
    """第三轮主追踪：trace2 管线但 ocr_items=None（不擦除）。

    返回结构同 trace2.trace2（erase_mask 全零、text_breaks 为空）。
    """
    return trace2.trace2(gray_notext, mask=mask, ocr_items=None,
                         fixed_threshold=fixed_threshold, scale=scale)
