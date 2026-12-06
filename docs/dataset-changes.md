# 数据下载的结构变更

网站的数据下载（`data/dataset.json`）带一个结构版本号 `schema_version`，与 `schema/records.yaml` 的版本一致。新版本只加字段，不改旧字段的含义；改了含义会在这里写明。

## 版本 2（2026-12-06）

相对版本 1 新增的内容。旧字段的含义都没有变。

记录的字段：

- 项目记录：`kind`（算力项目或场站）、`host_site_type`、`owner_company`、`station`（场站信息）；`mode`（主模式，原来是自由文字、一直没有用过，现在是模式登记表里的编号）、`mode_basis`、`mode_note`、`also_modes`（也够得上的模式）、`practices`、`power_supply`、`stage`。
- 场站信息里的 `category`：场站归类，取值 `wind`（风电）、`solar`（光伏）、`storage`（储能）、`other`（其他，例如风光同场的基地）。按原文用词归。
- 政策记录的 `doc_status` 多了一个取值 `expired`（有效期已满）。原有四个取值的含义没有变。
- 状态记录多了 `judgment`：只有一个取值 `preliminary`（初步判断），表示依据都还没有人工核对。没有这个字段的是正式判断，含义和以前一样。`radar.preliminary_count`、`radar.target.preliminary`、`radar.target.missing_national` 是对应的计数。
- 数字记录多了可选的 `region`（数字只对一个地区成立时填）。
- 新增记录类型"情景"（`records.scenario`，文件在 `data/scenarios/`）：只写公式编号和每个参数的来历，不陈述事实，没有核对信息。
- 新增 `economics`：经济账页面的汇编结果（每个情景的参数、默认值、禁用脚本时的静态结果，以及页面脚本用的 `page_data`）。没有情景记录时是 `null`。
- 政策条文：`host_site_types`；`mechanisms` 可以为空。
- 状态记录：`host_site_type`。

顶层的键：

- `registries` 多了 `site-types`、`companies`、`modes`、`practices`。
- `micro_topic`、`ctg`、`scale_filter`、`radar`、`modes_map`：各专题页用的汇编结果。
- `modes_map.modes[].also_cases`：主模式在别处、但也够得上这一种的案例。
- `status_review_days`：状态记录的复核提示天数。
- `lists`：每份清单文件挂在哪一页、判断日期、是否已过复核期；`stats.stale_lists` 是其中已过期的。
- `ctg.station_by_category`：按归类分开的场站数和容量。`ctg.station_capacity_mw`、`station_capacity_wan_kw`、`station_share_pct` 现在只算发电装机，不含储能电站。
- `changes` 里多了一种 `kind: list`：清单文件的改动，`fields` 是改了的顶层键，`href` 是对应页面。

## 版本 1

一期的结构：来源、数字、政策、项目、状态、对账六类记录，以及一览页、对账页、近期变化的汇编结果。
