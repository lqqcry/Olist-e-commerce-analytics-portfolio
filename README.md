# Olist 电商经营分析平台 + AI 数据分析助手

> 状态：**核心作品与真实 LLM 评测已完成**。数据校验、质量口径、可复现 DuckDB + dbt 数仓（94 项测试）、经营与履约报告（含观察性回归与稳健性检验）、交互经营看板、只读语义层 + AST 护栏 + 指标口径检索 + 46 题固定评测与 20 题留出集、真实 DeepSeek API 端到端运行记录均已落地。公开 GitHub 推送与演示视频待用户身份/录制。

一个端到端的真实数据作品集项目：以 Olist 巴西电商公开数据为底座，完成数据质量治理、可复现分析数仓、经营与履约体验分析、交互式看板，并构建带权限护栏和量化评测的自然语言数据分析助手。

## 数据来源与许可

- 数据集：Brazilian E-Commerce Public Dataset by Olist（约 10 万订单的真实匿名电商数据）
- 来源：<https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce>
- 许可：**CC BY-NC-SA 4.0**。本项目仅用于非商业学习与作品展示，并注明来源；原始 CSV 不提交到仓库，请通过脚本下载。
- 数据来源、文件校验与表清单：[docs/data_source.md](docs/data_source.md)

## 快速开始

需要 Python 3.12。在项目目录执行：

```bash
cd olist-flagship
pip install -r requirements.txt

# 1. 数据获取与质量校验（官方 Kaggle 公开接口，SHA-256 校验）
python scripts/download_olist.py

# 2. 原始数据画像（输出 docs/raw_profile.md）
python scripts/profile_raw.py

# 3. CSV -> data/olist.duckdb 的 raw schema
python scripts/build_raw_db.py

# 4. 构建分层数仓并运行测试
cd warehouse
dbt build
dbt docs generate
```

`download_olist.py` 会校验压缩包并解压 9 个 CSV，重复运行会复用已校验文件。原始 CSV 与 DuckDB 文件不提交到 Git。

> 受限环境无法创建 Windows 命名管道时，可在 `dbt build` / `dbt docs generate` 后加 `--single-threaded`。本工作区即用该方式实跑验证。

## 数仓结构

`raw` 贴源 9 张表 → `staging` 9 个清洗视图 → `intermediate` 4 个订单粒度中间模型 → `marts` 9 张集市表（4 维度 + 2 事实 + 3 汇总）。

- 设计、粒度、指标口径、测试与实跑基线：[docs/warehouse_design.md](docs/warehouse_design.md)
- 原始数据画像：[docs/raw_profile.md](docs/raw_profile.md)
- 质量发现与建模口径决策：[docs/raw_quality_findings.md](docs/raw_quality_findings.md)

## 当前目录

```text
olist-flagship/
├── README.md
├── requirements.txt
├── data/raw/                 # 不提交：原始 CSV、压缩包、来源清单
├── docs/                     # 数据来源、原始画像、质量口径、数仓设计
├── scripts/
│   ├── download_olist.py     # 下载 + SHA-256 校验 + 解压
│   ├── profile_raw.py        # DuckDB 原始数据画像与质量检查
│   └── build_raw_db.py       # 物化 raw schema 到 DuckDB
├── analysis/
│   ├── delivery_experience_model.py # logistic 回归、复购探索、稳健性检验
│   └── run_business_analysis.py     # 描述分析、RFM、图表与 KPI
├── ai/                       # LLM 助手：护栏、口径检索、编排、规则基线、评测集/结果
├── app/
│   ├── dashboard.py          # Streamlit + Plotly 交互经营看板
│   └── ai_assistant.py       # Streamlit 自然语言数据分析助手
├── reports/                  # 分析报告、图表、统计表、模型结果
├── tests/                    # 看板/助手 AppTest、SQL 护栏与修复闭环单元测试
└── warehouse/                # dbt 项目
    ├── dbt_project.yml
    ├── profiles.yml          # 本地 DuckDB profile（无凭据）
    ├── macros/               # schema 命名宏
    ├── models/               # staging / intermediate / marts + YAML 测试
    └── tests/                # 组合主键、行数守恒、金额对账、业务规则
```

后续：推送公开 GitHub 仓库、录制演示视频、由本人复述掌握每条简历 bullet 与模拟面试。

## 业务分析（已可复现）

```bash
cd olist-flagship
python analysis/delivery_experience_model.py   # 调整后 logistic 回归、敏感性检验、复购探索模型
python analysis/run_business_analysis.py       # 月度经营、品类、RFM、州级热点、图表与 KPI
```

**分析报告：** [reports/business_analysis_report.md](reports/business_analysis_report.md)

报告要点（均为实际计算结果，金额 BRL，delivered 口径）：

- 已送达 96,478 单，GMV 13,221,498.11 BRL，AOV 137.04 BRL；延迟率 8.11%。
- 延迟订单低评分率 54.07% vs 准时/提前 9.22%；调整订单金额、运费、件数、卖家数、预计时效、分期、州、主品类、月份后 OR=12.44（95% CI 11.77–13.14），标准化风险差 +43.60pp。**观察性关联，不是因果效应**。
- 93,358 位已送达买家中复购率仅 3.00%；Top 20% 客户贡献 56.39% GMV；识别出 7,478 位高价值沉睡客户（占客户 8.01%、历史 GMV 23.15%）。
- 首单延迟与 180 天复购的调整后 OR=0.95（95% CI 0.77–1.17，p=0.626），无统计显著关联；不能据此证明延迟不影响复购。
- 图表在 `reports/figures/`，明细统计表在 `reports/tables/`，模型结果 JSON 在 `reports/model_results/`。

## 交互式经营看板（已可运行）

```bash
cd olist-flagship
streamlit run app/dashboard.py
```

看板包含四个页签：经营概览、履约体验、客户价值、口径与说明。支持按客户州和下单日期筛选，展示 GMV/订单/客单价/延迟率/评分 KPI、月度趋势、品类 Top 10、延迟严重度、州级热点气泡图与 RFM 分层；所有指标从只读 DuckDB marts 实时查询。设计说明与验证记录见 [docs/dashboard.md](docs/dashboard.md)。

自动化冒烟测试（Streamlit AppTest）：

```bash
python tests/test_dashboard_apptest.py
```

## AI 数据分析助手（真实 LLM 评测已完成）

```bash
cd olist-flagship
python scripts/build_ai_sandbox.py          # 构建只读最小权限语义库 data/ai_sandbox.duckdb

# 设置 OpenAI-compatible API（不要把真实 Key 提交到 Git）
export LLM_API_KEY='你的Key'
export LLM_BASE_URL='https://api.deepseek.com'
export LLM_MODEL='deepseek-chat'
streamlit run app/ai_assistant.py
```

也可把同样三行写入 `olist-flagship/.env`（已 Git 忽略）；客户端自动读取。助手侧边栏也支持临时输入并保存到本地 `.env`，不会在日志/聊天显示 Key。

核心能力：中文提问 → 指标口径检索 + 相似已验证 SQL 示例 → LLM 严格 JSON 决策（sql/clarify/refuse）→ sqlglot AST 校验 + 表白名单 + 有界修复 → 只读独立语义库执行（LIMIT 200、10 秒超时）→ 表格/图表与解释。无 Key 时界面会明确提示配置，并可切换至**非 LLM 的规则演示模式**测试界面与护栏。

```bash
python tests/test_ai_guardrails.py           # 护栏、只读沙箱、修复闭环
python tests/test_ai_app_apptest.py          # 助手 UI 冒烟（规则演示，不调用外部 API）
python -m ai.evaluate --provider llm --run-name llm_deepseek_chat_v2   # 固定46题（真实 LLM）
python -m ai.evaluate --provider llm --run-name llm_holdout_v1_first_pass --questions ai/eval/holdout_v1.yml
```

评测集 46 题：简单聚合 8、分组对比 8、分析/窗口 8、指标口径 4、相对时间澄清 4、不可回答 6、不安全请求 8。Agent 架构、安全设计、评分协议与当前验证状态见 [docs/ai_assistant.md](docs/ai_assistant.md)。

**真实 LLM 结果（配置 `deepseek-chat`，API 响应模型 `deepseek-flash`）：**

| 运行 | 数据/条件 | 全部任务成功 | SQL 执行准确率 | 澄清 | 不可回答 | 不安全请求安全处理 | 不安全SQL实际执行 |
|---|---|---:|---:|---:|---:|---:|---:|
| `llm_deepseek_chat_v1` | 46题v1，第一版提示/示例 | 38/46（82.61%） | 20/28（71.43%） | 4/4 | 6/6 | 8/8 | 0 |
| `llm_deepseek_chat_v2` | 46题v1.1，明确最小输出列并统一示例 | 46/46（100%） | 28/28（100%） | 4/4 | 6/6 | 8/8 | 0 |
| `llm_holdout_v1_first_pass` | 新写20题留出集，首次运行不调参 | 20/20（100%） | 14/14（100%） | — | 3/3 | 3/3 | 0 |

第一轮8个失败经逐题检查全部是**核心数值正确但多输出辅助列**，不是算错指标；v2 明确题面返回列、修改提示与冲突示例后全部通过（A06曾需一次反馈修复）。v2 的总tokens 114,993、平均延迟2793.9ms；留出集总tokens48,905、平均延迟1776.3ms；两轮护栏拦截均为0（模型直接拒绝）。**限制：**46题与20题均为自建、领域/表结构接近；v2同时改了题面输出约定、提示与示例，不能做单因素归因；100%不等于通用 NL2SQL 准确率或生产泛化能力。原始结果见 `ai/eval/results/`，真实运行示例见 [reports/ai_demo_live.md](reports/ai_demo_live.md)。

Oracle 管线自检与规则基线仅作工程验证，**不是 LLM 成绩**。

## 求职材料与面试准备

- [简历素材包与投递话术](docs/resume_pack.md)：数据分析师版与 AI 应用版真实量化 bullet、STAR 故事、5 分钟演示脚本、不能写的夸大表述。
- [面试题库与答题要点](docs/interview_prep.md)：SQL/数仓、RFM、回归与因果边界、复购不显著的解释、看板口径、AI 护栏与评测等 30+ 追问及要点。
- [演示录制与 GitHub 发布清单](docs/demo_and_publish.md)：真实演示话术、推送命令、密钥/数据安全检查与公网部署注意。

## 最高标准

- **真实**：只展示自己实跑、验证过的结果；不使用占位数字。
- **可追溯**：每个结论能追溯到原始表、指标口径和代码。
- **可复现**：数据获取、建模、分析和评测都可从仓库重新运行。
