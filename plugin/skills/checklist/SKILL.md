---
name: checklist
description: 为《算电协同可核查研究报告》生成给所有者用的逐条核对清单：还没有人工核对的记录按来源分组，每条带原文链接、位置和记录里的原句。录入了一批记录、所有者准备对照原文核对时使用；或输入 /cpc:checklist。只适用于已经克隆了仓库的维护者。
---

# 生成核对清单

资料库里的记录只有所有者本人对照原文后才算"已核对"。这份清单把还没核对的记录按来源排好，让所有者打开一份原文就能把引用它的记录一起核完。

## 怎么做

    python scripts/make_checklist.py                 # 写到 docs/checklists/<今天>-owner-verification.md
    python scripts/make_checklist.py --date 2026-12-06
    python scripts/make_checklist.py --out /别处/清单.md

脚本读 `data/` 下的记录，跳过已有核对日期的和已删除的，输出记录数、原句数、来源数。

## 规矩

- 清单是草稿，不代表任何一条已经核对。不要因为生成了清单就去填 `verified_on`，那一行只能所有者本人填，提交说明末尾要有 `Verified-by:`。
- 生成后看一眼开头的三个数，和 `python -m cpc validate` 报的记录数对得上再交。
- 旧的清单不删。同一天重新生成会覆盖同名文件。
- 所有者核对时发现不一致的，由所有者或在所有者指示下改正记录；改值要填 `corrections`。
