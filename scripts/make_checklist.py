#!/usr/bin/env python3
"""生成给所有者用的逐条核对清单：还没有人工核对的记录按来源分组。在仓库根目录运行。

    python scripts/make_checklist.py [--date YYYY-MM-DD] [--out 路径]
"""
import argparse, datetime
ap=argparse.ArgumentParser()
ap.add_argument('--date',default=datetime.date.today().isoformat())
ap.add_argument('--out')
args=ap.parse_args()
OUT=args.out or f'docs/checklists/{args.date}-owner-verification.md'
import yaml,glob,os,collections
L=lambda p: yaml.safe_load(open(p,encoding='utf-8'))
src={d['id']:d for d in map(L,sorted(glob.glob('data/sources/*.yaml')))}
items=collections.defaultdict(list)   # source id -> [(record path, id, title, rows)]
n_rec=n_row=0
for kind in ('policies','numbers','projects'):
    for p in sorted(glob.glob(f'data/{kind}/*.yaml')):
        d=L(p)
        if d.get('tombstone') or (d.get('verification') or {}).get('verified_on'): continue
        rows=[]
        if kind=='policies':
            for pv in d.get('provisions',[]): rows.append((pv['key'],pv.get('where',''),pv.get('quote','')))
            head=f"文号：{d.get('doc_number') or '无'}；发布日期：{d.get('published','')}；效力状态：`{d.get('doc_status','')}`"
        elif kind=='numbers':
            lo=d.get('locator',{}); rows.append(('数值',lo.get('where',''),lo.get('quote','')))
            head=f"数值：**{d['value']} {d.get('unit','')}**（{d.get('year','')}）；记录里的原文写法：{d.get('original_text','')}"
        else:
            lo=d.get('locator',{}); rows.append(('定位',lo.get('where',''),lo.get('quote','')))
            st=d.get('station')
            if st: head=f"类型：{st.get('type_raw','')}；容量：{st.get('capacity_raw','')}；所在地：{st.get('location_raw','')}；并网或投产：{st.get('commissioned','未填')}"
            else: head=f"地区：`{d.get('region','')}`；规模：{(d.get('scale') or {}).get('raw','') if isinstance(d.get('scale'),dict) else d.get('scale','')}"
        n_rec+=1; n_row+=len(rows)
        for s in d.get('sources',[]): items[s].append((p,d['id'],d['title'],head,rows,len(d.get('sources',[]))))
def group(sid):
    s=src[sid]
    if sid.startswith('src-ctg'): return 4
    if s['source_type']=='secondary-report': return 3
    if any(r[0].startswith('data/policies') for r in items[sid]):
        return 1 if not any((L(r[0]).get('level')=='provincial') for r in items[sid]) else 2
    return 3
G={1:'一、国家层面的文件',2:'二、各省绿电直连配套文件',3:'三、数字和案例的其他来源',4:'四、三峡能源的年报、公告和官网新闻稿'}
out=[]
W=out.append
W(f'# 逐条核对清单（{args.date} 生成）\n')
W('这是给所有者用的草稿，由 AI 从资料库生成，**不代表任何一条已经核对**。下面列的都是还没有人工核对的记录。\n')
W(f'共 {n_rec} 条记录、{n_row} 处原句，分属 {len(items)} 份来源。按来源分组：打开一份原文，就能把引用它的记录一起核完。\n')
W('## 怎么用\n')
W('1. 点"原文链接"打开原文。仓库里存了副本的，也可以打开副本对照（副本是抓取当天的样子）。\n2. 按"位置"找到那句话，和"记录里的原句"逐字比对；再看记录文件里的其他字段（数值、单位、日期、文号、地区）是不是和原文一致。\n3. 一致：在记录文件的 `verification` 下加一行 `verified_on: "核对当天的日期"`，把 `method` 改成 `human`（字段写法见 `docs/fields.md`）。\n4. 不一致：改正记录；改的是值就同时填 `corrections`（见 `docs/manual.md`）。\n5. 提交说明末尾加一行 `Verified-by: 你的名字`。这一行只能由你本人写。\n6. 打不开原文、或原文已经改动的，不要填核对日期，在合并请求里说明。\n')
W('一条记录引用多份来源时，会在每份来源下各出现一次，标有"（这条记录共引用 N 份来源）"；几份都看过再填核对日期。\n')
W('建议先核第二组（各省配套文件）和第一组里的 650 号文（国家层面的绿电直连文件），因为状态记录要靠它们：每条状态记录至少要有一条依据经过人工核对。\n')
for g in (1,2,3,4):
    sids=sorted([s for s in items if group(s)==g], key=lambda s:(src[s].get('published',''),s))
    W(f'\n## {G[g]}（{len(sids)} 份来源）\n')
    for sid in sids:
        s=src[sid]; a=s.get('archive',{})
        W(f"\n### {s['title']}\n")
        W(f"- 原文链接：<{s['url']}>")
        W(f"- 发布者：{s.get('publisher','')}；发布日期：{s.get('published','')}；来源类型：`{s['source_type']}`"+('（二手报道，不是原文；核对时最好找到原始文件）' if s['source_type']=='secondary-report' else ''))
        W(f"- 仓库副本：`{a['path']}`" if a.get('path') else '- 仓库副本：无（只存链接和校验值）')
        W(f"- 来源记录：`data/sources/{sid}.yaml`\n")
        for p,rid,title,head,rows,ns in items[sid]:
            W(f"- [ ] **{title}**　`{p}`"+(f'（这条记录共引用 {ns} 份来源）' if ns>1 else ''))
            W(f"  - {head}")
            for key,where,quote in rows:
                W(f"  - {'条文 `'+key+'`　' if key not in ('数值','定位') else ''}位置：{where}")
                W(f"    > {quote}")
open(OUT,'w',encoding='utf-8').write('\n'.join(out)+'\n')
print(f'已写入 {OUT}：{n_rec} 条记录、{n_row} 处原句、{len(items)} 份来源。')
