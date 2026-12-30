# Olist 原始数据画像（自动生成）

> 由 `scripts/profile_raw.py` 用 DuckDB 对 `data/raw` 实际计算生成；请勿手工改数字，重跑脚本即可复现。

## 1. 数据来源与校验

- 数据集：Brazilian E-Commerce Public Dataset by Olist
- 许可：CC BY-NC-SA 4.0
- 来源：https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
- 压缩包 SHA-256：`967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784`
- 原始数据准备时间（UTC）：2026-12-28T12:18:45+00:00
- 画像生成时间（UTC）：2026-12-28T12:20:26+00:00

## 2. 原始表清单

| 表（视图名） | 行数 | 列数 |
|---|---|---|
| customers | 99,441 | 5 |
| geolocation | 1,000,163 | 5 |
| order_items | 112,650 | 7 |
| order_payments | 103,886 | 5 |
| order_reviews | 99,224 | 7 |
| orders | 99,441 | 8 |
| products | 32,951 | 9 |
| sellers | 3,095 | 4 |
| category_translation | 71 | 2 |

## 3. 字段类型与空值

### customers

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| customer_id | VARCHAR | 0 | 0.0000 |
| customer_unique_id | VARCHAR | 0 | 0.0000 |
| customer_zip_code_prefix | VARCHAR | 0 | 0.0000 |
| customer_city | VARCHAR | 0 | 0.0000 |
| customer_state | VARCHAR | 0 | 0.0000 |

### geolocation

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| geolocation_zip_code_prefix | VARCHAR | 0 | 0.0000 |
| geolocation_lat | DOUBLE | 0 | 0.0000 |
| geolocation_lng | DOUBLE | 0 | 0.0000 |
| geolocation_city | VARCHAR | 0 | 0.0000 |
| geolocation_state | VARCHAR | 0 | 0.0000 |

### order_items

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| order_id | VARCHAR | 0 | 0.0000 |
| order_item_id | BIGINT | 0 | 0.0000 |
| product_id | VARCHAR | 0 | 0.0000 |
| seller_id | VARCHAR | 0 | 0.0000 |
| shipping_limit_date | TIMESTAMP | 0 | 0.0000 |
| price | DOUBLE | 0 | 0.0000 |
| freight_value | DOUBLE | 0 | 0.0000 |

### order_payments

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| order_id | VARCHAR | 0 | 0.0000 |
| payment_sequential | BIGINT | 0 | 0.0000 |
| payment_type | VARCHAR | 0 | 0.0000 |
| payment_installments | BIGINT | 0 | 0.0000 |
| payment_value | DOUBLE | 0 | 0.0000 |

### order_reviews

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| review_id | VARCHAR | 0 | 0.0000 |
| order_id | VARCHAR | 0 | 0.0000 |
| review_score | BIGINT | 0 | 0.0000 |
| review_comment_title | VARCHAR | 87,656 | 88.34 |
| review_comment_message | VARCHAR | 58,247 | 58.70 |
| review_creation_date | TIMESTAMP | 0 | 0.0000 |
| review_answer_timestamp | TIMESTAMP | 0 | 0.0000 |

### orders

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| order_id | VARCHAR | 0 | 0.0000 |
| customer_id | VARCHAR | 0 | 0.0000 |
| order_status | VARCHAR | 0 | 0.0000 |
| order_purchase_timestamp | TIMESTAMP | 0 | 0.0000 |
| order_approved_at | TIMESTAMP | 160 | 0.1609 |
| order_delivered_carrier_date | TIMESTAMP | 1,783 | 1.79 |
| order_delivered_customer_date | TIMESTAMP | 2,965 | 2.98 |
| order_estimated_delivery_date | TIMESTAMP | 0 | 0.0000 |

### products

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| product_id | VARCHAR | 0 | 0.0000 |
| product_category_name | VARCHAR | 610 | 1.85 |
| product_name_lenght | BIGINT | 610 | 1.85 |
| product_description_lenght | BIGINT | 610 | 1.85 |
| product_photos_qty | BIGINT | 610 | 1.85 |
| product_weight_g | BIGINT | 2 | 0.0061 |
| product_length_cm | BIGINT | 2 | 0.0061 |
| product_height_cm | BIGINT | 2 | 0.0061 |
| product_width_cm | BIGINT | 2 | 0.0061 |

### sellers

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| seller_id | VARCHAR | 0 | 0.0000 |
| seller_zip_code_prefix | VARCHAR | 0 | 0.0000 |
| seller_city | VARCHAR | 0 | 0.0000 |
| seller_state | VARCHAR | 0 | 0.0000 |

### category_translation

| 字段 | DuckDB 推断类型 | 空值数 | 空值率% |
|---|---|---|---|
| product_category_name | VARCHAR | 0 | 0.0000 |
| product_category_name_english | VARCHAR | 0 | 0.0000 |

## 4. 质量检查结果

### 4.1 主键 / 候选键唯一性

| key_name | rows_n | distinct_n |
|---|---|---|
| orders.order_id | 99,441 | 99,441 |
| customers.customer_id | 99,441 | 99,441 |
| customers.customer_unique_id | 99,441 | 96,096 |
| order_items(order_id, order_item_id) | 112,650 | 112,650 |
| order_payments(order_id, payment_sequential) | 103,886 | 103,886 |
| order_reviews.review_id | 99,224 | 98,410 |
| order_reviews.order_id | 99,224 | 98,673 |
| products.product_id | 32,951 | 32,951 |
| sellers.seller_id | 3,095 | 3,095 |
| geolocation.zip_prefix | 1,000,163 | 19,015 |
| geolocation(lat,lng) | 1,000,163 | 718,463 |
| category_translation.category | 71 | 71 |

### 4.2 订单状态分布

| order_status | orders_n | pct |
|---|---|---|
| delivered | 96,478 | 97.02 |
| shipped | 1,107 | 1.11 |
| canceled | 625 | 0.6300 |
| unavailable | 609 | 0.6100 |
| invoiced | 314 | 0.3200 |
| processing | 301 | 0.3000 |
| created | 5 | 0.0100 |
| approved | 2 | 0.0000 |

### 4.3 各状态订单的时间戳空值

| order_status | orders_n | null_approved | null_carrier | null_delivered | delivered_status_missing_date |
|---|---|---|---|---|---|
| delivered | 96,478 | 14 | 2 | 8 | 8 |
| shipped | 1,107 | 0 | 0 | 1,107 | 0 |
| canceled | 625 | 141 | 550 | 619 | 0 |
| unavailable | 609 | 0 | 609 | 609 | 0 |
| invoiced | 314 | 0 | 314 | 314 | 0 |
| processing | 301 | 0 | 301 | 301 | 0 |
| created | 5 | 5 | 5 | 5 | 0 |
| approved | 2 | 0 | 2 | 2 | 0 |

### 4.4 参考完整性（孤儿行数，全部应为 0）

| relationship | orphan_rows |
|---|---|
| orders.customer_id -> customers.customer_id | 0 |
| order_items.order_id -> orders.order_id | 0 |
| order_items.product_id -> products.product_id | 0 |
| order_items.seller_id -> sellers.seller_id | 0 |
| order_payments.order_id -> orders.order_id | 0 |
| order_reviews.order_id -> orders.order_id | 0 |

### 4.5 订单子表覆盖情况

| orders_total | orders_with_items | orders_with_payments | orders_with_reviews |
|---|---|---|---|
| 99,441 | 98,666 | 99,440 | 98,673 |

### 4.6 评论重复模式（按订单聚合）

| reviews_per_order | orders_n | orders_with_conflicting_scores | orders_with_multiple_review_ids |
|---|---|---|---|
| 1 | 98,126 | 0 | 0 |
| 2 | 543 | 200 | 543 |
| 3 | 4 | 2 | 4 |

### 4.7 订单明细金额范围（商品售价 price 与运费 freight_value）

| rows_n | min_price | max_price | price_le0 | min_freight | max_freight | freight_lt0 | zero_freight_rows |
|---|---|---|---|---|---|---|---|
| 112,650 | 0.8500 | 6,735.00 | 0 | 0.0000 | 409.68 | 0 | 383 |

### 4.8 支付类型与金额范围

| payment_type | rows_n | orders_n | min_val | max_val | val_le0 | max_installments |
|---|---|---|---|---|---|---|
| credit_card | 76,795 | 76,505 | 0.0100 | 13,664.08 | 0 | 24 |
| boleto | 19,784 | 19,784 | 11.62 | 7,274.88 | 0 | 1 |
| voucher | 5,775 | 3,866 | 0.0000 | 3,184.34 | 6 | 1 |
| debit_card | 1,529 | 1,528 | 13.38 | 4,445.50 | 0 | 1 |
| not_defined | 3 | 3 | 0.0000 | 0.0000 | 3 | 1 |

### 4.9 订单级金额对账：支付合计 vs 商品售价+运费

| orders_in_both | equal_within_1_cent | payments_higher | payments_lower | min_diff | max_diff | mean_abs_diff |
|---|---|---|---|---|---|---|
| 98,665 | 98,285 | 291 | 89 | -51.62 | 182.81 | 0.0300 |

### 4.10 时间戳先后异常（全量订单，NULL 比较视为不满足）

| orders_n | approved_before_purchase | carrier_before_purchase | carrier_before_approval | delivered_before_purchase | delivered_before_carrier | estimate_before_purchase |
|---|---|---|---|---|---|---|
| 99,441 | 0 | 166 | 1,359 | 0 | 23 | 0 |

### 4.11 已送达且实际送达日期有效订单的时效概况

| delivered_valid | late_n | late_pct | avg_delivery_days | avg_days_vs_estimate |
|---|---|---|---|---|
| 96,470 | 7,826 | 8.11 | 12.56 | -11.20 |

### 4.12 评论评分分布

| review_score | rows_n | pct |
|---|---|---|
| 1 | 11,424 | 11.51 |
| 2 | 3,151 | 3.18 |
| 3 | 8,179 | 8.24 |
| 4 | 19,142 | 19.29 |
| 5 | 57,328 | 57.78 |

### 4.13 商品维度缺失与品类翻译缺口

| products_n | missing_category_n | distinct_nonnull_categories | categories_without_translation |
|---|---|---|---|
| 32,951 | 610 | 73 | 2 |

### 4.14 邮编地理位置表覆盖

| geo_distinct_zips | customer_zips | customer_zips_matched | seller_zips | seller_zips_matched |
|---|---|---|---|---|
| 19,015 | 14,994 | 14,837 | 2,246 | 2,239 |
