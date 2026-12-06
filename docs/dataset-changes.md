# 数据下载的结构变更

网站的数据下载（`data/dataset.json`）带一个结构版本号 `schema_version`，与 `schema/records.yaml` 的版本一致。新版本只加字段，不改旧字段的含义；改了含义会在这里写明。

## 版本 2（2026-12-06）

相对版本 1 新增的内容。旧字段的含义都没有变。

记录的字段：

- 项目记录：`kind`（算力项目或场站）、`host_site_type`、`owner_company`、`station`（场站信息）；`mode`（主模式，原来是自由文字、一直没有用过，现在是模式登记表里的编号）、`mode_basis`、`mode_note`、`practices`、`power_supply`、`stage`。
- 政策条文：`host_site_types`；`mechanisms` 可以为空。
- 状态记录：`host_site_type`。

顶层的键：

- `registries` 多了 `site-types`、`companies`、`modes`、`practices`。
- `micro_topic`、`ctg`、`scale_filter`、`radar`、`modes_map`：各专题页用的汇编结果。
- `status_review_days`：状态记录的复核提示天数。

## 版本 1

一期的结构：来源、数字、政策、项目、状态、对账六类记录，以及一览页、对账页、近期变化的汇编结果。
