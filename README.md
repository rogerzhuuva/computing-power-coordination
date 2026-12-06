# 算电协同可核查研究报告

### 🌐 在线阅读：<https://rogerzhuuva.github.io/computing-power-coordination/>

[![site](https://github.com/rogerzhuuva/computing-power-coordination/actions/workflows/site.yml/badge.svg)](https://github.com/rogerzhuuva/computing-power-coordination/actions/workflows/site.yml)

一份每条结论都能追到原文、每个数字都能重算、随政策持续更新的算电协同研究报告。读者是要判断"项目放哪、用哪种模式、政策卡在哪"的行业决策者。

网站由这个仓库自动生成：每次合并到 `main`，自动流程校验资料库、生成页面并发布到上面的地址。

## 现在有什么

一期内容：

- [口径对账](https://rogerzhuuva.github.io/computing-power-coordination/reconcile/)：同一指标的几个公开取值并排比较。首个指标是 2025 年全国算力中心用电量。
- [各省绿电直连配套文件一览](https://rogerzhuuva.github.io/computing-power-coordination/gdl/)：逐省列出能打开官网原文的文件，并与官方公布的数量对照。
- [近期变化](https://rogerzhuuva.github.io/computing-power-coordination/changes/)：由提交历史自动生成。
- 每条记录的详情页、[资料库状况](https://rogerzhuuva.github.io/computing-power-coordination/status/)、[图例](https://rogerzhuuva.github.io/computing-power-coordination/legend/)、[数据下载](https://rogerzhuuva.github.io/computing-power-coordination/data/dataset.json)、[PDF 快照](https://rogerzhuuva.github.io/computing-power-coordination/snapshot/report.pdf)。

二期已有的页面：

- [微算力中心专题](https://rogerzhuuva.github.io/computing-power-coordination/micro/)：术语对照、逐份文件"提到了什么、没提到什么"、案例，以及"放进已建成的场站"一节（新能源场站、变电站、充换电站）。
- [三峡能源：场站与算电协同规则对照](https://rogerzhuuva.github.io/computing-power-coordination/ctg/)：按公开资料做的对照表，不是投资建议。

- [状态取值的判定标准](https://rogerzhuuva.github.io/computing-power-coordination/criteria/)：可做、试点、卡住、无明文四种取值各按什么定。
- [卡点雷达](https://rogerzhuuva.github.io/computing-power-coordination/radar/)：地区 × 机制的矩阵。最低覆盖目标的格子都已填上初步判断：由 AI 按判定标准填写，依据还没有人工核对，页面上标"初步"。
- [按规模筛选](https://rogerzhuuva.github.io/computing-power-coordination/scale/)：把带规模信息的政策条文、项目、状态记录按超大型、大型、中小型、微型四档分开看。政策条文要人工核对后才分档，现在各档基本是空的。

- [案例与模式图谱](https://rogerzhuuva.github.io/computing-power-coordination/modes/)：按"算力设施放在哪、电从哪来"把案例归进五种模式，每种列出条文写到的适用条件。现在只有四个案例，三种模式下还没有。

选址与接入指引还在二期后面；可重算的经济账在三期。

资料库里现有的记录都由 AI 代理读取原文后录入，还没有经过人工核对，页面上标"未核对"。

## 技能包：让 AI 助手直接用这份报告

除了网站和 PDF，这个仓库还带一个可以安装的技能包（`plugin/`），给 Claude Code 等支持技能的 AI 助手用。

在 Claude Code 里安装，依次输入两行：

    /plugin marketplace add rogerzhuuva/computing-power-coordination
    /plugin install cpc@computing-power-coordination

不用插件的环境，克隆仓库后运行 `sh scripts/install-skills.sh`（默认装到 `~/.claude/skills`，也可以给一个目标目录）。

| 技能 | 给谁 | 做什么 |
|---|---|---|
| `cpc:ask` | 读者 | 用报告的公开数据回答问题，每句带记录编号、证据等级和链接。不用克隆仓库 |
| `cpc:add-record` | 维护者 | 按规则录入一条记录：读原文、建记录、校验 |
| `cpc:checklist` | 维护者 | 生成给所有者的逐条核对清单（`scripts/make_checklist.py`） |
| `cpc:status-candidates` | 维护者 | 按判定标准给卡点雷达的格子提候选取值，只提候选，不录状态记录 |

读者技能只读网站上的[数据下载](https://rogerzhuuva.github.io/computing-power-coordination/data/dataset.json)，查不到就说没收录，不凭记忆补充，不给投资建议。

## 仓库里有什么

| 位置 | 内容 |
|---|---|
| `data/` | 资料库：一条记录一个 YAML 文件，分来源、数字、政策、项目、状态、对账六类；`data/registries/` 是登记表，`data/lists/` 是几个页面的清单文件 |
| `archive/` | 政府正式文件的原文副本（第三方作品，不适用本仓库的许可证） |
| `schema/records.yaml` | 字段、必填规则和允许取值 |
| `config.yaml` | 工作定义的数值和各种阈值 |
| `src/cpc/` | 校验和生成站点的工具 |
| `docs/designs/verifiable-living-report.md` | 设计定稿 |
| `docs/fields.md` | 字段参考（由 schema 生成） |
| `docs/examples/` | 每类记录一份完整示例 |
| `docs/errors.md` | 报错代码表 |
| `docs/manual.md` | 操作手册：分支规则、发版、更正、撤回、重跑 |
| `AGENTS.md` | 给 AI 编码代理的规则 |

## 本地运行（五分钟上手）

需要 Python 3.12 和 git。

    git clone https://github.com/rogerzhuuva/computing-power-coordination.git
    cd computing-power-coordination
    python -m venv .venv && . .venv/bin/activate
    pip install --require-hashes -r requirements.lock && pip install --no-deps -e .
    python -m cpc preview             # 生成站点并在本地预览，地址与线上的子路径一致

其他命令：

    python -m cpc validate            # 校验资料库，不联网
    python -m cpc build               # 生成站点到 _site/
    python -m cpc pdf --html-only     # 生成打印页；去掉参数则生成 PDF（需要 pango 等系统库）
    python -m cpc docs                # 改了 schema 后重新生成字段参考
    python -m pytest -q               # 测试

## 加一条记录

以一份省级文件为例，要加一条来源记录和一条政策记录。

1. 建模板：

        python -m cpc new source jiangsu-2025-gdl
        python -m cpc new policy jiangsu-2025-gdl

   模板在 `data/sources/` 和 `data/policies/` 下，带全部字段和说明。照原文填；不确定怎么填看 `docs/fields.md` 和 `docs/examples/`。
2. 在来源记录里填好 `url`，然后存档。政府正式文件（通知、方案、意见等）加 `--gov-document` 存副本；新闻报道、研究报告、发布会实录不加，只算校验值：

        python -m cpc archive src-jiangsu-2025-gdl --gov-document

   把命令打印的几行填进来源记录。网页抓不下来时，用浏览器另存后加 `--file <路径>`。
3. 校验并预览：

        python -m cpc validate
        python -m cpc preview

   报错里有文件、字段、代码和修法，代码的说明在 `docs/errors.md`。
   引用的指标、地区不在登记表（`data/registries/`）里时，照已有格式加一行。
4. 核对日期 `verification.verified_on` 只由所有者本人对照原文后填写，提交说明末尾加一行 `Verified-by: 名字`。没有对照的记录不填，页面如实标"未核对"。
5. 开分支、提交、开合并请求。合并后网站自动更新，近期变化页出现一条"新增"。

更正、删除、发版和出错时的处理见 `docs/manual.md`。

## 发现错误

请[提一个 issue](https://github.com/rogerzhuuva/computing-power-coordination/issues/new)，写明记录编号。暂不接受外部合并请求录入内容。

## 许可证

- 代码：MIT，见 [LICENSE](LICENSE)。
- 报告内容和资料库数据（`data/` 及生成的网站）：[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.zh-hans)，可转载，须署名。
- `archive/` 里的原文副本是第三方作品，不适用以上两种许可证。
