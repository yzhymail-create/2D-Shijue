# 总表身份与独立提取核查 2026-12-20

## 411行表是不是总回路表
- 全图文字实体18608条。`Wire ID`表头176个：171个带`Cav ID/Multicore ID`（节点表列组），只剩5个无Cav ID，即我们提的表。`Length/From/To/Size / Gauge/Terminal 1`各只出现5次，全在这5栏。图纸里没有第二张导线清单大表。
- 位置：图纸右侧，5栏并排，表头y=921.7，Wire ID列x=28610.7/28820.1/29024.4/29230.8/29432.8，行距5.0，100+100+100+100+11=411行，末行y=421.7。
- 表头原文（亲眼核裁切图 wirelist_header_title_20261220.png）：`Wire ID | Color | Size / Gauge | Length | From | Pin | Loc | To | Pin | Loc | Terminal 1 | Seal 1 | Terminal 2 | Seal 2`。表上方无印刷标题（y>925该区只有图框分区号40-56与右侧技术要求文字x≥29747.9），「总回路表/导线清单」是我们叫法，图上没印这个标题。
- 右侧x>29700是技术要求/图例/标题栏文字（750条），不是导线表。

## 独立性
- 我们：code/wirelist_entity_pilot_20261220.py + entity_full_compare_20261220.py，直接ezdxf.readfile(input/unpacked/yibiao.dxf)读原文实体，表头x定列、行距5定行，产出master_entity_20261220.json（411名）。时间2026-12-20 08:44-08:52 CST。
- 吉米整份版：公开链接下载整份yibiao.dxf（32257386字节、SHA256 f35038e0…与原文一致），自写extract_wire_ids.py，plain_text()去格式、按y坐标提取，与我们方法细节不同（我们14列全格归位，他Wire ID列+Color/Size/Length计数校验），产出411名逐个同序一致。文件gimi_whole_dxf_20261220/，09:28 CST。
- 未共用中间结果：吉米没拿到我们的json/名单/代码；我们名单08:49先于吉米09:28。子集版（gimi_original_20261220，09:09）发的是我们裁的总表区域子集DXF，不算全独立，已被整份版取代。
- 缺口如实：发吉米的提示词原文未存档，无法证明提示里没提411预期数；他回复里预期字节/SHA是我们给的（校验用）。要铁证独立，须重跑一轮：提示不给行数/表位置、存档提示词原文。
