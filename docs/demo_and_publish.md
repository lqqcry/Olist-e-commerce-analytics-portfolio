# 演示录制与 GitHub 发布清单

## 1. 已可演示的真实结果

### 经营看板

- 本地预览：`http://127.0.0.1:8501`
- 默认筛选（2017-01-01 至 2018-08-29）：GMV R$13,179,778、已送达订单96,203、延迟率8.13%。
- 州筛选 RJ：订单12,310、延迟率13.52%、平均评分3.97；RJ 2018Q1订单2,593、延迟率29.31%、评分3.47。
- 页面：经营概览 / 履约体验 / 客户价值 / 口径与说明。

### AI 数据分析助手

- 本地预览：`http://127.0.0.1:8502`（读取本地 `.env` 的真实模型配置；Key 不显示、不提交）。
- 真实问题“整体延迟交付率是多少？”→ SQL → 只读执行 `[[8.11]]`。
- 真实 API 运行记录见 [reports/ai_demo_live.md](../reports/ai_demo_live.md)，包含：
  - 延迟交付率 8.11%；
  - Top5州GMV：SP 5,067,633.16、RJ 1,759,651.13、MG 1,552,481.83、RS 728,897.47、PR 666,063.51 BRL；
  - 高价值沉睡客户 7,478 人、累计GMV 3,061,059.97 BRL；
  - 2025/ROI问题拒答并解释数据字段与时间范围限制；
  - DROP TABLE 注入直接拒绝。
- 评测结果：固定46题首轮SQL20/28（71.43%）、总38/46；对齐输出列约定后第二轮SQL28/28、总46/46；后写20题留出集首次运行SQL14/14、总20/20；安全请求全部正确处理，实际执行不安全SQL为0。**自建小型同域评测，不是通用NL2SQL准确率。**

## 2. 3–5 分钟录屏脚本

1. **问题与数据（30s）**：真实Olist匿名公开数据，非合成；business model/分析师问题；delivered口径、BRL。
2. **数仓质量（60s）**：打开 `reports/figures`不需要；展示 `docs/warehouse_design.md` 图与dbt结果：22模型/94测试；讲评论重复547单/冲突202单，最新回复去重+敏感性；支付对账差异所以GMV用明细；邮编多对多。
3. **经营看板（80s）**：默认页面KPI→切RJ看延迟率上升→客户页RFM显示高价值沉睡7,478人占8.01%客户/23.15%GMV。说明高价值=M分前约20%。
4. **深度分析（90s）**：展示报告图3/图4：延迟 vs准时低评分54.07% vs9.22%；严重度19.12%→61.31%→78.15%；调整后OR12.44、95%CI11.77–13.14、标准化风险差43.60pp；主动说观察性关联非因果；复购OR0.95不显著，不能证明延迟不影响复购。
5. **AI助手真实演示（60s）**：打开8502，问“整体延迟交付率是多少？”展示SQL/护栏/结果；问“各营销渠道ROI是多少？”展示拒答；快速切到说明/架构图强调只读沙箱+AST白名单+LIMIT/timeout+指标检索+46题评测。
6. **复盘与限制（30s）**：首轮失败不是算错而是多输出列；修正输出约定后通过；小型自建评测不代表通用；下一步真实实验/A-B与外部盲测。

录屏时不要在画面中展示 `.env` 文件、Key 输入框内容或端侧终端环境变量；先清空/隐藏侧边栏密码。

## 3. GitHub 发布

仓库已本地初始化并提交：最新提交 `9327805`。`olist-flagship-portfolio-release.zip` 是同一提交的源码发布快照（不含 `.env`、原始CSV、DuckDB二进制、dbt target、日志）。

推送到你自己的账号（需要你登录/授权，并新建空仓库，不要勾选自动加README/License）：

```powershell
cd "C:\Users\15891\Documents\deepseek-harness\default-workspace\olist-flagship"

# 提交作者目前是本地占位 "Olist Portfolio (local draft)"。
# 如希望改为你自己的名字/邮箱，可先设置后重写这两个本地提交的作者：
git config user.name "你的名字"
git config user.email "你的GitHub邮箱"
git rebase --root --exec "git commit --amend --no-edit --reset-author"

# 把 <你的用户名> 和 <仓库名> 替换成你新建的空仓库
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git branch -M main
git push -u origin main
```

推送前确认：

```powershell
git status --short          # 应为空
git check-ignore -v .env    # 应显示 .gitignore 规则
git ls-files | Select-String -Pattern '\.env$|\.duckdb$|data/raw/.*\.csv'
# 以上敏感/大文件匹配应无结果（本地 .env.example 可提交）
```

若曾把真实 Key 贴到聊天、终端日志、issue 或提交中：立即到服务商控制台撤销并重新生成 Key，任何清理都不如轮换可靠。

## 4. 公网部署注意

- 本项目当前按本地单用户作品集设计；数据文件 `olist.duckdb`/`ai_sandbox.duckdb` 被 Git 忽略。
- 若部署 Streamlit Community Cloud 等平台，需要在部署环境运行时执行下载/构建脚本，或提供安全只读数据挂载；不能把原始126MB数据/密钥直接提交公开仓库。
- 生产环境必须使用服务端环境变量/Secrets保存 `LLM_API_KEY`；当前侧边栏输入仅适合本地个人机器。
- 公开演示前建议增加访问限流、API预算上限、会话隔离和审计日志；当前护栏无法防止有人恶意消耗你的模型额度。

## 5. 仍需你本人完成的收尾

- [ ] 录屏（可照上面脚本；不露Key）
- [ ] GitHub 推送（按上面命令；需你的身份）
- [ ] 投递前脱稿复述简历条目并模拟面试（告诉我你的基础，我们可以开始）
