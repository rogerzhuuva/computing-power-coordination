# 算电协同可核查研究报告

### 🌐 在线阅读：<https://rogerzhuuva.github.io/computing-power-coordination/>

[![site](https://github.com/rogerzhuuva/computing-power-coordination/actions/workflows/site.yml/badge.svg)](https://github.com/rogerzhuuva/computing-power-coordination/actions/workflows/site.yml)

一份每条结论都能追到原文、每个数字都能重算、随政策持续更新的算电协同研究报告。读者是要判断"项目放哪、用哪种模式、政策卡在哪"的行业决策者。

网站由这个仓库自动生成：每次合并到 `main`，自动流程校验资料库、生成页面并发布到上面的地址。

## 现在有什么

网站还在建设中（一期）。目前上线的是首页骨架、每条记录的详情页和资料库状况页。口径对账页、各省绿电直连文件一览页、近期变化页和 PDF 快照在一期后续几步上线；卡点雷达、案例图谱、微算力专题在二期；可重算的经济账在三期。

资料库里现有的记录都由 AI 代理读取原文后录入，还没有经过人工核对，页面上标"未核对"。

## 仓库里有什么

| 位置 | 内容 |
|---|---|
| `data/` | 资料库：一条记录一个 YAML 文件，分来源、数字、政策、项目、状态、对账六类 |
| `archive/` | 政府正式文件的原文副本（第三方作品，不适用本仓库的许可证） |
| `schema/records.yaml` | 字段、必填规则和允许取值 |
| `config.yaml` | 工作定义的数值和各种阈值 |
| `src/cpc/` | 校验和生成站点的工具 |
| `docs/designs/verifiable-living-report.md` | 设计定稿 |
| `docs/errors.md` | 校验报错代码表 |
| `AGENTS.md` | 给 AI 编码代理的规则 |

## 本地运行

需要 Python 3.12。

    python -m venv .venv && . .venv/bin/activate
    pip install --require-hashes -r requirements.lock && pip install --no-deps -e .

    python -m cpc validate            # 校验资料库，不联网
    python -m cpc build               # 生成站点到 _site/
    python -m cpc preview             # 本地预览，地址与线上的子路径一致
    python -m cpc new policy <短名>   # 新建一条记录的模板
    python -m pytest -q               # 测试

## 发现错误

请[提一个 issue](https://github.com/rogerzhuuva/computing-power-coordination/issues/new)，写明记录编号。暂不接受外部合并请求录入内容。

## 许可证

- 代码：MIT，见 [LICENSE](LICENSE)。
- 报告内容和资料库数据（`data/` 及生成的网站）：[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.zh-hans)，可转载，须署名。
- `archive/` 里的原文副本是第三方作品，不适用以上两种许可证。
