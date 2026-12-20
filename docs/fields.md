# 字段参考

这份文档由 `schema/records.yaml`（版本 2）生成，命令是 `python -m cpc docs`。不要手改；改字段先改 schema。

一条记录一个 YAML 文件，文件名就是编号。所有取值按文字读入，日期和数字建议加引号。每类记录的完整示例在 `docs/examples/`。

网站提供的数据下载（`data/dataset.json`）里，每条记录除了下表的字段，还有汇编时算出的字段：`type`、`type_label`、`deleted`、`checked_on`、`stale`，数字、政策、项目三类另有 `evidence_level`、`evidence_label`、`agent_read`，项目另有 `derived_scale`。

## 来源（`source`）

目录 `data/sources/`，编号以 `src-` 开头。

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |
| `title` | 标题 | 必填 | 文字 |
| `source_type` | 来源类型 | 必填 | 选项：`original` 原始文件；`gov-repost` 政府网站转载的文件全文；`third-party-copy` 第三方站点所存的文件全文；`secondary-report` 二手报道 |
| `publisher` | 发布机构 | 必填 | 文字 |
| `published` | 发布日期 | 必填 | 日期（年、月或日精度，可带 ~ 表示约） |
| `url` | 原文链接 | 必填 | 网址 |
| `retrieved_on` | 获取日期 | 必填 | 日期（具体到日） |
| `archive` | 存档 | 必填 | 一组字段 |
| `archive.kind` | 存档种类 | 必填 | 选项：`repo-copy` 仓库内副本；`link-only` 不存副本 |
| `archive.path` | 副本路径（repo-copy 必填） | 可空 | 文字 |
| `archive.sha256` | 内容校验值 | 必填 | SHA-256 校验值 |
| `archive.reason` | 不存副本的原因（link-only 必填） | 可空 | 文字 |
| `archive.public_archive_url` | 公共存档链接（附加佐证） | 可空 | 网址 |

## 数字（`number`）

目录 `data/numbers/`，编号以 `num-` 开头。

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |
| `title` | 标题 | 必填 | 文字 |
| `metric` | 指标 | 必填 | 引用登记表 `metrics` 里的编号 |
| `region` | 地区（数字只对一个地区成立时填） | 可空 | 引用登记表 `regions` 里的编号 |
| `value` | 数值 | 必填 | 数字 |
| `qualifier` | 限定词 | 可空 | 选项：`approx` 约；`over` 超过；`at-least` 不低于；`at-most` 不高于 |
| `original_text` | 原文写法 | 必填 | 文字 |
| `unit` | 单位 | 必填 | 文字 |
| `year` | 统计年份或截止日期 | 必填 | 日期（年、月或日精度，可带 ~ 表示约） |
| `scope_note` | 口径说明 | 必填 | 文字 |
| `sources` | 所属来源 | 必填 | 列表，至少 1 项，每项是引用一条 source 记录的编号 |
| `locator` | 来源内定位 | 必填 | 一组字段 |
| `locator.where` | 页码或章节 | 必填 | 文字 |
| `locator.quote` | 原文摘录 | 必填 | 文字 |
| `verification` | 核对信息 | 可空 | 一组字段 |
| `verification.verified_on` | 核对日期（只认人工对照） | 可空 | 日期（具体到日） |
| `verification.method` | 核对方式 | 可空 | 选项：`human` 人工对照；`agent` 代理读取 |
| `verification.agent_read_on` | 代理读取日期 | 可空 | 日期（具体到日） |

## 政策（`policy`）

目录 `data/policies/`，编号以 `pol-` 开头。

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |
| `title` | 标题 | 必填 | 文字 |
| `doc_number` | 文号（原文没有时写"原文未见"） | 必填 | 文字 |
| `level` | 层级 | 必填 | 选项：`national` 国家；`provincial` 省级 |
| `region` | 地区 | 必填 | 引用登记表 `regions` 里的编号 |
| `published` | 发布日期 | 必填 | 日期（年、月或日精度，可带 ~ 表示约） |
| `doc_status` | 文件性质 | 必填 | 选项：`draft` 征求意见稿；`trial` 试行；`in-force` 现行；`expired` 有效期已满；`repealed` 已废止或被替代 |
| `original_terms` | 原文用词 | 可空 | 列表，每项是文字 |
| `provisions` | 条文列表 | 必填 | 列表，至少 1 项，每项是一组字段（见下） |
| `provisions[].key` | 条文子编号 | 必填 | 文字 |
| `provisions[].where` | 来源内定位 | 必填 | 文字 |
| `provisions[].quote` | 原文摘录 | 必填 | 文字 |
| `provisions[].mechanisms` | 涉及的机制（不涉及机制清单里任何一项时留空） | 可空 | 列表，每项是引用登记表 `mechanisms` 里的编号 |
| `provisions[].stated_scale_tiers` | 条文写明的规模档 | 必填 | 列表，至少 1 项，每项是选项：`hyperscale`；`large`；`small-medium`；`micro`；`any`；`undetermined` |
| `provisions[].host_site_types` | 条文写明的场站类型（人工核对后才填） | 可空 | 列表，每项是引用登记表 `site-types` 里的编号 |
| `sources` | 所属来源 | 必填 | 列表，至少 1 项，每项是引用一条 source 记录的编号 |
| `verification` | 核对信息 | 可空 | 一组字段 |
| `verification.verified_on` | 核对日期（只认人工对照） | 可空 | 日期（具体到日） |
| `verification.method` | 核对方式 | 可空 | 选项：`human` 人工对照；`agent` 代理读取 |
| `verification.agent_read_on` | 代理读取日期 | 可空 | 日期（具体到日） |

## 项目（`project`）

目录 `data/projects/`，编号以 `prj-` 开头。

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |
| `title` | 标题 | 必填 | 文字 |
| `kind` | 记录的是什么（不填按算力项目） | 可空 | 选项：`compute` 算力项目；`station` 场站 |
| `region` | 地区 | 必填 | 引用登记表 `regions` 里的编号 |
| `mode` | 主模式（本项目归类；只用于算力项目，按原文归，归不了填 unclear） | 可空 | 引用登记表 `modes` 里的编号 |
| `mode_basis` | 归类依据（主模式不是 unclear 时必填） | 可空 | 一组字段 |
| `mode_basis.where` | 页码或章节 | 必填 | 文字 |
| `mode_basis.quote` | 原文摘录 | 必填 | 文字 |
| `mode_note` | 归类说明（为什么归不了，或者还够得上哪一种） | 可空 | 文字 |
| `also_modes` | 也够得上的模式（原文写明了才填；主模式仍取靠前的一种） | 可空 | 列表，每项是引用登记表 `modes` 里的编号 |
| `practices` | 附加做法（原文写明参与了才填） | 可空 | 列表，每项是引用登记表 `practices` 里的编号 |
| `power_supply` | 电从哪来（原文写法；没有披露写"未披露"） | 可空 | 文字 |
| `stage` | 进展阶段（按原文写的判） | 可空 | 选项：`approved` 已批复；`under-construction` 在建；`operating` 已投运；`signed-or-planned` 已签约或规划；`unknown` 不明 |
| `host_site_type` | 场站类型（算力项目放进的场站，或场站记录本身的类型） | 可空 | 引用登记表 `site-types` 里的编号 |
| `owner_company` | 所属企业 | 可空 | 引用登记表 `companies` 里的编号 |
| `locality` | 所在市县（本记录的原文摘录里写明了才填，填最细的一级） | 可空 | 引用登记表 `localities` 里的编号 |
| `locality_basis` | 市县的依据（已有摘录没写到市县、原文别处写了时填） | 可空 | 一组字段 |
| `locality_basis.where` | 哪份来源的哪一处 | 必填 | 文字 |
| `locality_basis.quote` | 原文摘录 | 必填 | 文字 |
| `station` | 场站信息（场站记录必填，照公开披露的精度写） | 可空 | 一组字段 |
| `station.type_raw` | 类型的原文用词（如"陆上风电""渔光互补"） | 必填 | 文字 |
| `station.category` | 归类（本项目按原文用词归；合计时分开算） | 必填 | 选项：`wind` 风电；`solar` 光伏；`storage` 储能电站；`other` 原文没有写电源种类 |
| `station.capacity_raw` | 容量的原文写法（未披露时写"未披露"） | 必填 | 文字 |
| `station.capacity_mw` | 容量（兆瓦） | 可空 | 数字 |
| `station.location_raw` | 所在地的原文写法（未披露时写"未披露"） | 必填 | 文字 |
| `station.commissioned` | 并网或投产时间 | 可空 | 日期（年、月或日精度，可带 ~ 表示约） |
| `scale` | 规模（披露的原始数量和单位；算力项目必填） | 可空 | 一组字段 |
| `scale.raw` | 原文写法（未披露时写"未披露"） | 必填 | 文字 |
| `scale.racks` | 标准机架数 | 可空 | 数字 |
| `scale.kw` | 千瓦数 | 可空 | 数字 |
| `scale.kw_kind` | 千瓦数指什么 | 可空 | 选项：`it-load` 算力设备用电功率；`grid-capacity` 接入容量；`unspecified` 原文未说明 |
| `original_terms` | 原文用词 | 可空 | 列表，每项是文字 |
| `progress` | 进展 | 必填 | 文字 |
| `sources` | 所属来源 | 必填 | 列表，至少 1 项，每项是引用一条 source 记录的编号 |
| `locator` | 来源内定位 | 必填 | 一组字段 |
| `locator.where` | 页码或章节 | 必填 | 文字 |
| `locator.quote` | 原文摘录 | 必填 | 文字 |
| `verification` | 核对信息 | 可空 | 一组字段 |
| `verification.verified_on` | 核对日期（只认人工对照） | 可空 | 日期（具体到日） |
| `verification.method` | 核对方式 | 可空 | 选项：`human` 人工对照；`agent` 代理读取 |
| `verification.agent_read_on` | 代理读取日期 | 可空 | 日期（具体到日） |

## 状态（`status`）

目录 `data/statuses/`，编号以 `sta-` 开头。

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |
| `title` | 标题 | 必填 | 文字 |
| `region` | 地区 | 必填 | 引用登记表 `regions` 里的编号 |
| `mechanism` | 机制 | 必填 | 引用登记表 `mechanisms` 里的编号 |
| `scale_tier` | 规模档 | 必填 | 选项：`hyperscale`；`large`；`small-medium`；`micro`；`any` |
| `host_site_type` | 场站类型（不填表示不分场站） | 可空 | 引用登记表 `site-types` 里的编号 |
| `value` | 取值 | 必填 | 选项：`feasible` 可做；`pilot` 试点；`blocked` 卡住；`no-provision` 无明文 |
| `basis` | 依据列表 | 必填 | 列表，至少 1 项，每项是一组字段（见下） |
| `basis[].provision` | 条文引用（政策编号#条文子编号） | 可空 | 文字 |
| `basis[].project` | 项目引用 | 可空 | 引用一条 project 记录的编号 |
| `basis[].threshold_note` | 门槛备注 | 可空 | 文字 |
| `basis[].search` | 检索记录 | 可空 | 一组字段 |
| `basis[].search.terms` | 检索词 | 必填 | 列表，至少 1 项，每项是文字 |
| `basis[].search.searched_on` | 检索日期 | 必填 | 日期（具体到日） |
| `basis[].search.policies` | 检索过的政策记录 | 必填 | 列表，至少 1 项，每项是引用一条 policy 记录的编号 |
| `judgment` | 判断性质（依据都还没有人工核对时必须填） | 可空 | 选项：`preliminary` 初步判断 |
| `judged_on` | 判断日期 | 必填 | 日期（具体到日） |
| `rationale` | 理由 | 必填 | 文字 |

## 对账（`reconciliation`）

目录 `data/reconciliations/`，编号以 `rec-` 开头。

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |
| `title` | 标题 | 必填 | 文字 |
| `metric` | 指标 | 必填 | 引用登记表 `metrics` 里的编号 |
| `numbers` | 所依据的数字记录 | 必填 | 列表，至少 2 项，每项是引用一条 number 记录的编号 |
| `breakdown` | 差异分解 | 必填 | 文字 |
| `conclusion_type` | 结论类型 | 必填 | 选项：`recommended` 给推荐值；`range` 给区间；`undetermined` 目前无法判定 |
| `recommended_value` | 推荐值 | 可空 | 数字 |
| `range_low` | 区间下限 | 可空 | 数字 |
| `range_high` | 区间上限 | 可空 | 数字 |
| `rationale` | 理由 | 必填 | 文字 |
| `judged_on` | 判断日期 | 必填 | 日期（具体到日） |

## 情景（`scenario`）

目录 `data/scenarios/`，编号以 `scn-` 开头。

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `id` | 编号，与文件名相同 | 必填 | 小写字母、数字和连字符 |
| `title` | 标题 | 必填 | 文字 |
| `code` | 页面上的编号（如 S1） | 必填 | 文字 |
| `mode` | 对应的主模式 | 必填 | 引用登记表 `modes` 里的编号 |
| `formula` | 公式编号（只能取代码里登记过的；记录里的文字不会被当作公式执行） | 必填 | 文字 |
| `baseline` | 是不是对照用的基准情景 | 可空 | 选项：`yes` 是 |
| `summary` | 这个情景说的是什么 | 必填 | 文字 |
| `note` | 前提和没有覆盖的情况 | 必填 | 文字 |
| `params` | 参数的来历（公式要的每个参数各一项） | 必填 | 列表，至少 1 项，每项是一组字段（见下） |
| `params[].key` | 参数名（公式里登记的） | 必填 | 文字 |
| `params[].origin` | 默认值从哪来 | 必填 | 选项：`number` 数字记录；`reader` 读者自己填；`definition` 本项目的设定 |
| `params[].numbers` | 默认值所用的数字记录（分地区的每个地区一条） | 可空 | 列表，每项是引用一条 number 记录的编号 |
| `params[].reason` | 为什么没有默认值（读者自己填的必填） | 可空 | 文字 |
| `params[].references` | 只作参考、不进默认值的数字记录 | 可空 | 列表，每项是引用一条 number 记录的编号 |

## 每类记录都可以带的字段

| 字段 | 含义 | 必填 | 取值 |
|---|---|---|---|
| `corrections` | 更正说明 | 可空 | 列表，每项是一组字段（见下） |
| `corrections[].date` | 更正日期 | 必填 | 日期（具体到日） |
| `corrections[].field` | 被更正的字段 | 必填 | 文字 |
| `corrections[].old_value` | 原值 | 必填 | 文字 |
| `corrections[].reason` | 原因 | 必填 | 文字 |
| `tombstone` | 删除说明（墓碑） | 可空 | 一组字段 |
| `tombstone.deleted_on` | 删除日期 | 必填 | 日期（具体到日） |
| `tombstone.reason` | 原因 | 必填 | 文字 |
