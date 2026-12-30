# 数据来源与原始表清单

## 来源与许可

| 项目 | 内容 |
|---|---|
| 数据集 | Brazilian E-Commerce Public Dataset by Olist |
| 简介 | 约 10 万笔订单，包含商品、客户、评论、支付、卖家与地理位置信息 |
| 官方页面 | <https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce> |
| 下载接口 | `https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce` |
| 许可 | **CC BY-NC-SA 4.0**（署名—非商业性使用—相同方式共享） |
| Kaggle 元数据更新时间 | 2021-10-01 |
| 本地获取日期 | 2026-12-28（Asia/Shanghai） |
| 压缩包大小 | 44,717,580 bytes |
| 压缩包 SHA-256 | `967e41e04fc306fe604e2a693f488995a8b41e5047418f8a5c8e4abd6deca784` |

> 说明：Kaggle 元数据写的 `totalBytes` 是解压后的数据规模（约 126 MB），不等于下载压缩包大小。原始数据不再分发到公开仓库，由 `scripts/download_olist.py` 重建；使用和展示时须注明来源与许可，且仅用于非商业目的。

## 原始文件清单（实际下载校验结果）

| 原始文件 | 行数（不含表头） | 列数 | 业务粒度（待第一关进一步验证） |
|---|---:|---:|---|
| `olist_customers_dataset.csv` | 99,441 | 5 | 一行一个订单级 customer_id；`customer_unique_id` 才代表真实回购客户 |
| `olist_geolocation_dataset.csv` | 1,000,163 | 5 | 一行一条邮编地理位置记录，存在重复邮编，需要聚合后再关联 |
| `olist_order_items_dataset.csv` | 112,650 | 7 | 一行一个订单中的一个商品行项目（order_id + order_item_id） |
| `olist_order_payments_dataset.csv` | 103,886 | 5 | 一行一笔支付（order_id + payment_sequential），一笔订单可多次支付 |
| `olist_order_reviews_dataset.csv` | 99,224 | 7 | 评论记录；需验证 review_id 与 order_id 是否唯一对应 |
| `olist_orders_dataset.csv` | 99,441 | 8 | 一行一个订单，含状态与多个履约时间戳 |
| `olist_products_dataset.csv` | 32,951 | 9 | 一行一个商品，含品类、尺寸、重量等 |
| `olist_sellers_dataset.csv` | 3,095 | 4 | 一行一个卖家 |
| `product_category_name_translation.csv` | 71 | 2 | 葡语品类名到英文品类名的映射；文件含 UTF-8 BOM |

以上行数由 `scripts/download_olist.py` 流式计数得到；压缩包已经通过 `zipfile.testzip()` 完整性校验和 SHA-256 校验，9 个 CSV 全部成功解压。

## 第一关需要自己验证的问题

以下只是待验证清单，不是结论：

1. 每张表的主键/组合主键是否唯一？空值集中在哪些字段？空值业务含义是什么？
2. `order_status` 各状态有多少订单？未完成订单的时间字段和金额如何参与营收/履约口径？
3. 订单明细的 `price + freight_value` 合计与支付表的 `payment_value` 合计能否对账？差异来自哪里？
4. 评论表是否一单多评？若有重复，评分分析应按什么粒度处理？
5. `customer_id` 与 `customer_unique_id` 的区别是什么？复购率和 RFM 应使用哪个字段？
6. 订单时间顺序是否都合理：购买 → 审核 → 发货 → 送达，以及预计送达时间与实际送达时间的关系？
7. 地理位置表邮编是否重复？关联到客户/卖家前如何避免多对多造成金额膨胀？
8. 商品品类缺失、翻译缺失有多少？会影响哪些品类分析？

**复现方式**

```bash
cd olist-flagship
python scripts/download_olist.py
```
