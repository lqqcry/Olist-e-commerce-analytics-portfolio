# 分层数仓设计、口径与验证结果

> 工具：DuckDB 2.0.1 + dbt-core 1.12.8 + dbt-duckdb 1.12.0。
> 数据源：Olist 真实公开数据（CC BY-NC-SA 4.0）；金额单位为巴西雷亚尔 BRL。
> 本文所有数字均来自本仓库模型的实跑结果。

## 1. 为什么这样分层

```text
data/raw/*.csv
    │  scripts/build_raw_db.py（物化、类型推断、行数校验）
    ▼
raw（9 张贴源表，已在 data/olist.duckdb 中）
    │  staging：只做改名、类型显式化、轻清洗，保留原始行数
    ▼
staging（9 个视图）
    │  intermediate：先统一到订单粒度，避免多对多；沉淀可复用派生规则
    ▼
intermediate（4 个视图）
    │  marts：维度、事实、面向决策的汇总集市
    ▼
marts（9 张表）
    ├── dim_customers / dim_products / dim_sellers / dim_dates
    ├── fct_orders（订单粒度）/ fct_order_items（行项目粒度）
    └── mart_daily_operations / mart_category_performance / mart_seller_performance
```

核心设计原则：

1. **先统一粒度再 join**：订单明细、支付、评论原始表都不是订单粒度，先在 intermediate 聚合/去重，再进 `fct_orders`，防止金额与订单数被成倍放大。
2. **清洗与业务范围分离**：staging/intermediate/fct 保留全部订单状态；经营汇总明确只看 `delivered`（已实现口径），取消与未完成不混入。
3. **口径写在模型里而不是报告里**：延迟、评分、真实客户等易错定义固化为可测试的模型字段。
4. **金额以明细为准**：GMV、运费来自 `order_items`；支付表只做支付结构/对账参考。

## 2. 模型清单（22 个模型）

### raw（9 张表，由 Python 物化）

orders、customers、order_items、order_payments、order_reviews、products、sellers、geolocation、category_translation。

### staging（9 个视图）

| 模型 | 作用 | 关键处理 |
|---|---|---|
| stg_orders | 订单头 | 时间戳显式 TIMESTAMP；保留全部状态与缺失 |
| stg_customers | 买家档案 | 保留 customer_id → customer_unique_id 映射 |
| stg_order_items | 订单行项目 | 金额 round 后转 DECIMAL(18,2) |
| stg_order_payments | 支付流水 | 支付序号/期数转整数，保留全部支付行 |
| stg_order_reviews | 评论原始行 | 不去重；评论数/订单数非唯一 |
| stg_products | 商品 | 修正 `lenght` 拼写为 length，保留空值 |
| stg_sellers | 卖家 | 标准化州代码大写 |
| stg_category_translation | 品类翻译 | 葡语→英文 |
| stg_geolocation_zip | 邮编坐标 | **先按邮编聚合取经纬度中位数**，1,000,163 行压成 19,015 行 |

### intermediate（4 个视图）

| 模型 | 粒度 | 核心逻辑 |
|---|---|---|
| int_order_items_aggregated | 1 行/订单 | 汇总件数、商品数、卖家数、商品 GMV、运费 |
| int_order_payments_aggregated | 1 行/订单 | 汇总支付行数、方式数、最大分期、支付合计 |
| int_order_reviews_scored | 1 行/有评论订单 | 按 `review_answered_at DESC, review_created_at DESC, review_id DESC` 取最新一条为主评分；保留评论数、均分、冲突标记 |
| int_orders_delivery_metrics | 1 行/订单 | 各阶段时长、延迟布尔值、时间戳异常标记；不过滤订单 |

### marts（9 张表）

| 模型 | 粒度 | 行数（实测） | 说明 |
|---|---|---:|---|
| dim_customers | 1 行/真实客户 customer_unique_id | 96,096 | 位置用众数，仅描述用；122 位客户有跨城市/州记录 |
| dim_products | 1 行/商品 | 32,951 | 品类英文→葡语原值→unknown |
| dim_sellers | 1 行/卖家 | 3,095 | 含全部卖家 |
| dim_dates | 1 行/日期 | 774 | 覆盖 2016-09-04 至 2018-10-17 所有下单日期 |
| fct_orders | 1 行/订单 | 99,441 | 全状态订单事实，合并明细/支付/评论聚合与履约指标 |
| fct_order_items | 1 行/订单行项目 | 112,650 | `order_item_key=order_id:order_item_id`；品类/卖家分析底座 |
| mart_daily_operations | 1 行/下单日 | 612 | 仅 delivered 订单；GMV/订单/客单价/延迟率/低评分率 |
| mart_category_performance | 1 行/展示品类 | 74 | 仅 delivered 明细；73 个原品类 + unknown |
| mart_seller_performance | 1 行/卖家 | 2,970 | 仅 delivered 明细；有成交的卖家，不归因订单级评分/延迟 |

> `mart_daily_operations` 最后一天 2018-08-29 早于原始下单最大日期 2018-10-17，这是**已送达口径的右删失**：靠近数据截止时间的订单尚未送达，因此时间趋势分析必须注意末端不完整，不能把 2018 年 8–10 月直接解读为经营暴跌。

## 3. 最终指标口径与实测基线

分析范围 v1：`order_status = 'delivered'`（已实现经营口径），金额 BRL，GMV = 订单明细 `SUM(price)`（不含运费）。

| 指标 | 口径 | 实测结果 |
|---|---|---:|
| 已送达订单数 | delivered 订单 | 96,478 |
| 有效送达时间订单 | delivered 且实际送达时间非空 | 96,470（8 单缺失，不参与延迟率分母） |
| 商品 GMV | delivered 明细 `SUM(price)` | 13,221,498.11 BRL |
| 运费 | delivered 明细 `SUM(freight_value)` | 2,198,275.64 BRL |
| 商品件数 | delivered 明细行数 | 110,197 |
| 客单价 AOV（商品口径） | GMV / 已送达订单数 | 137.04 BRL |
| 买家数 | delivered 订单去重 `customer_unique_id` | 93,358 |
| 延迟订单 | 实际送达时间 > 预计送达时间 | 7,826 |
| 延迟率 | 延迟订单 / 有效送达时间订单 | 8.11% |
| 有评论已送达订单 | 有最新评论评分的 delivered 订单 | 95,832（646 单无评论） |
| 平均评分 | 订单级最新评论加权平均 | 4.156 |
| 低评分率（≤2 星） | 低评分订单 / 有评论已送达订单 | 12.81%（12,273 单） |
| 多卖家订单 | delivered 订单中不同卖家数 >1 | 1,275 |
| 缺失品类归入 unknown | delivered 订单 / GMV | 1,392 单 / 170,726.63 BRL（占 GMV 1.29%） |

品类 GMV Top 5（delivered 明细，原始事实描述）：health_beauty 1,233,131.72 BRL（9.33%）、watches_gifts 1,166,176.98（8.82%）、bed_bath_table 1,023,434.76（7.74%）、sports_leisure 954,852.55（7.22%）、computers_accessories 888,724.61（6.72%）。

卖家集中度（delivered 明细）：2,970 个有成交卖家中，Top 10 卖家贡献 GMV 13.27%，Top 100 贡献 45.52%。这只描述集中度，不代表卖家质量或因果。

## 4. 数据质量与对账（dbt tests）

`dbt build --single-threaded` 实际结果：**PASS=116，WARN=0，ERROR=0，SKIP=0**（22 个模型 + 94 项数据测试）。

测试覆盖四类：

1. **结构测试**：主键唯一/非空、枚举值合法、事实到维度的 relationships（订单→客户、明细→商品、明细→卖家）。
2. **组合主键 singular tests**：`(order_id, order_item_id)` 与 `(order_id, payment_sequential)` 无重复。
3. **粒度与守恒对账**：
   - `fct_orders` 行数 = `stg_orders` 99,441 行（所有 child join 未造成膨胀）；
   - 中间层件数与商品/运费总额 = staging 明细总额；
   - 每日汇总的订单数、件数、GMV、运费、延迟单数、有效时效单数、有评论单数 = delivered 订单事实汇总；
   - 品类集市与卖家集市的件数、GMV、运费均互相等于 delivered 行项目明细。
4. **业务规则**：延迟布尔值必须与“实际送达时间 − 预计送达时间”的符号一致；比率必须在 0–100%；有效 delivered 订单的送达天数不能为负。

非平凡数据质量事实（细节见 [raw_quality_findings.md](raw_quality_findings.md)）：

- 547 个订单有多条评论，202 单评分冲突 → 采用“最新回复”主口径并保留 `average_review_score`、`has_conflicting_review_scores` 做敏感性。
- 8 个 delivered 订单缺失送达时间 → 不计入延迟率分母。
- 原始评论 `review_id` 非唯一、`order_id` 非唯一；原始地理表邮编多对多 → 都已建模治理。

## 5. 复现命令

```bash
cd olist-flagship
python scripts/download_olist.py
python scripts/build_raw_db.py
cd warehouse
dbt build --single-threaded       # 普通本机可省略 --single-threaded
dbt docs generate --single-threaded
```

生成的 `warehouse/target/` 包含 manifest、catalog、run_results 与血缘；不提交到 Git，按需重建。本地环境验证时使用了工作区隔离依赖与受限环境兼容参数，项目代码本身为标准 dbt + DuckDB。
