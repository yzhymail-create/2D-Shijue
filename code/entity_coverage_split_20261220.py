# -*- coding: utf-8 -*-
"""覆盖复查: 按9列列组拆小范围重提全部171组, 与旧86表/总表对比。"""
import json,re
from collections import Counter
from pathlib import Path
import ezdxf
ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/"qa/tilewise_pilot_20261216"
NODE_HDR=['Cav ID','Wire ID','Color','Size','Material','Option','Terminal','Seal','Multicore ID']
def clean(t):
    t=re.sub(r'\\[A-Za-z][^;]*;','',t);t=t.replace('\\o\\l','').replace('\\o','').replace('\\l','')
    return t.replace('{','').replace('}','').replace('\\P',' ').strip()
doc=ezdxf.readfile(str(ROOT/"input/unpacked/yibiao.dxf"))
texts=[]
for e in doc.modelspace().query('TEXT MTEXT'):
    t=clean(e.dxf.text if e.dxftype()=='TEXT' else e.plain_text())
    if t: texts.append((e.dxf.insert.x,e.dxf.insert.y,t))
def row_cells(cols,cy,x_lo,x_hi):
    if not cols: return ['','']
    cells=['']*len(cols)
    for x,y,t in texts:
        if x_lo<x<x_hi and abs(y-cy)<2.0:
            c=min(range(len(cols)),key=lambda i:abs(cols[i]-x))
            if abs(cols[c]-x)<9:
                cells[c]=(cells[c]+' '+t).strip() if cells[c] else t
    return cells
cavs=sorted([(x,y) for x,y,t in texts if t=='Cav ID'],key=lambda g:(round(g[1],1),g[0]))
groups=[]
for x,y in cavs:
    nxt=[xx for xx,yy in cavs if abs(yy-y)<1.5 and xx>x+10]
    x_hi=min(nxt) if nxt else x+110
    hdr=sorted((xx,tt) for xx,yy,tt in texts if abs(yy-y)<1.5 and x-2<xx<min(x_hi,x+110))
    seq=[tt for _,tt in hdr]
    # 取表头前9列(或截断变体全部), 校验是NODE_HDR前缀
    n=0
    while n<len(seq) and n<9 and seq[n]==NODE_HDR[n]: n+=1
    old_hdr=[tt for xx,yy,tt in sorted(texts) if abs(yy-y)<1.5 and x-2<xx<x+100]
    groups.append(dict(x=x,y=y,x_hi=x_hi,cols=[xx for xx,_ in hdr[:n]],ncol=n,old_ok=(old_hdr==NODE_HDR)))
print('groups',len(groups),'old_ok',sum(g['old_ok'] for g in groups),'ncol dist',Counter(g['ncol'] for g in groups))
# cluster tables gap<130 same y
tables=[]
for g in groups:
    if tables and abs(g['y']-tables[-1][0]['y'])<1.5 and g['x']-tables[-1][-1]['x']<130:
        tables[-1].append(g)
    else: tables.append([g])
print('tables',len(tables))
def title(tab):
    x_lo,x_hi,y=tab[0]['x']-10,tab[-1]['x']+110,tab[0]['y']
    for dy in (20,32):
        c=[(x,t) for x,yy,t in texts if y+2<yy<y+dy and x_lo-20<x<x_hi+20
           and re.fullmatch(r'(IP[S0-9][A-Za-z0-9\-]*|G-[A-Za-z0-9\-_]+)',t)]
        if c: return sorted(c)[-1][1]
    return None
rows=[];tabinfo=[]
for ti,tab in enumerate(tables):
    name=title(tab) or f'UNTITLED#{ti}'
    tabinfo.append(dict(ti=ti,name=name,groups=len(tab),old_groups=sum(g['old_ok'] for g in tab)))
    r,empty=1,0
    while r<=80:
        cy=tab[0]['y']-4.25*r
        got=[row_cells(g['cols'],cy,g['x']-6,min(g['x_hi'],g['x']+110)) for g in tab]
        if all(not c[0] and not (len(c)>1 and c[1]) for c in got):
            empty+=1
            if empty>=2: break
        else:
            empty=0
            for gi,cells in enumerate(got):
                if cells[0] or (len(cells)>1 and cells[1]):
                    rows.append(dict(table=name,ti=ti,group=gi,row=r,cav=cells[0],
                                     wire=cells[1] if len(cells)>1 else '',
                                     old_group=tab[gi]['old_ok']))
        r+=1
d=json.load(open(OUT/'entity_full_compare_20261220.json'))
ms=set(m['wire'] for m in d['master']); ns_old=set(r['wire'] for r in d['all_node_rows'] if r['wire'])
ns=set(r['wire'] for r in rows if r['wire'])
print('rows',len(rows),'with wire',sum(1 for r in rows if r['wire']),'unique',len(ns))
print('match old',len(ms&ns_old),'match split-all',len(ms&ns))
print('only master old',len(ms-ns_old),'split',len(ms-ns))
print('only node old',len(ns_old-ms),'split',len(ns-ms))
print('names added by split',len(ns-ns_old),'in master',len((ns-ns_old)&ms))
print('tables fully missed old (0 old groups)',sum(1 for t in tabinfo if t['old_groups']==0))
print('tables partial',sum(1 for t in tabinfo if 0<t['old_groups']<t['groups']))
print('missed/partial table names',[t['name'] for t in tabinfo if t['old_groups']<t['groups']])
# master completeness: per block wire col count + row101 check
heads=sorted((x,y) for x,y,t in texts if t=='Wire ID' and x>28500 and 900<y<940)
for bi,(hx,hy) in enumerate(heads):
    col=sorted([(round((hy-y)/5),t) for x,y,t in texts if abs(x-hx)<9 and 0<(hy-y)/5<=110])
    idx=[i for i,_ in col]
    print('master block',bi,'wire texts rows1-110',len(col),'maxidx',max(idx) if idx else None,
          'missing',[i for i in range(1,(max(idx) if idx else 0)+1) if i not in idx])
json.dump(dict(tables=tabinfo,rows=rows),open(OUT/'entity_coverage_split_20261220.json','w'),ensure_ascii=False,indent=1)
