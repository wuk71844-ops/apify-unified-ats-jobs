# Apify Store 3 分钟零成本上架操作指南（4 合 1 欧美企业招聘情报抓取器）

> **核心说明**：这套工具（`unified-ats-job-intelligence`）已通过 Greenhouse、Lever、Ashby、Workday 四大平台实测与本地单元测试。你**不需要在本地装 Docker**，只需把文件夹推到你的 GitHub（新建公开或私有仓库均可），Apify 云端会自动帮你构建、托管并面向全球企业和 AI 开发者按次收费！

---

## 第 1 步：免费注册 Apify 账号（1 分钟，\$0）
1. 打开：`https://console.apify.com/sign-up`
2. 直接点击 **Continue with GitHub**（用你现有的 GitHub 账号 `wuk71844-ops` 一键登录最省事，顺便直接打通代码导入）。
3. 进入控制台后，确认免费账号默认自带 **\$5/月 免费额度**（足够你测试上架，\$0 投入）。

---

## 第 2 步：导入代码并一键云端构建（1 分钟）
*(如果你希望我帮你直接 `git push` 到新建的 GitHub 仓库，告诉我仓库地址就行；也可以直接上传！)*

1. 在 GitHub（`https://github.com/new`）新建一个仓库，命名：`apify-unified-ats-jobs`（建议设为 Public 方便公开引流，或 Private 均可）。
2. 把 `D:\ai-revenue-lab\engine6_apify_ats_jobs\` 里的代码推送到该仓库（你可以直接在对话里告诉我仓库名，我一条命令帮你推上去）。
3. 回到 Apify Console 左侧菜单 → **Actors → My Actors → Create new → Link Git repository**：
   * 粘贴刚才的 GitHub 仓库地址（如 `https://github.com/wuk71844-ops/apify-unified-ats-jobs`）
   * 分支填 `main`
   * 点击 **Create** → 点击右上角 **Build**（等待约 1–2 分钟，看到绿色 **`Succeeded`** 即构建完成！）。
4. **必做 1 次在线自测（约 15 秒）**：
   * 构建成功后，直接点绿色 **Start** 按钮（输入框里已经预填好了 Anthropic + Palantir + Linear 的默认测试链接）。
   * 跑完点 **Output / Dataset** 标签，确认能看到漂亮的表格（含公司、职位、薪资区间、远程状态、技能词），并确认 **Storage → Key-Value Store** 里生成了 `SUMMARY` 报告。

---

## 第 3 步：设置按次收费定价（Pay-Per-Event）与上架商店（1 分钟）
1. 在你的 Actor 页面点击 **Monetization（变现）** 标签 → 点击 **Set up monetization**：
   * 收费模式选择：**Pay per event（按事件收费）**
   * 添加计费事件（**事件名必须完全一致，复制粘贴下面这行**）：
     * **Event name**: `job-extracted`
     * **Event title**: `Extracted job listing (matched & enriched)`
     * **Price per event**: `0.0012` USD（即 **\$1.20 / 1,000 条岗位**；比竞品 \$1.40–\$2.50 便宜且毛利极高！）
     * 勾选设为 **Primary event**（商店卡片上会直接展示 `\$1.20 / 1,000 results`）。
   * *(可选)*：不要勾选高额启动费，零门槛让客户先用免费 \$5 试用额度跑起来最容易转化！
2. 点击 **Publication（发布到商店）** 标签，直接复制以下信息：
   * **Title**: `Unified ATS Job Scraper — Greenhouse, Lever, Ashby & Workday (AI-Ready)`
   * **URL slug**: `unified-ats-job-intelligence`
   * **Categories**: 选择 `Jobs`、`Business`、`AI`
   * **Description**:
     > Scrape, normalize, and enrich live jobs from Greenhouse, Lever (US & EU), Ashby, and Workday in one unified API. Auto-detects ATS from bare company names, extracts structured salaries, remote/hybrid work mode, seniority, tech skills, and AI-Agent ready Markdown. Pay only for matched jobs.
   * **Visibility**: 切换为 **Public** → 点击 **Publish to Apify Store**！

---

## 第 4 步：绑定 PayPal 收款（随时可做，提现前必须完成）
1. 左侧菜单进入 **Development → Insights → Payouts**（或在设置里找到 Creator Payouts）：
   * 点击 **Verify identity** 完成基础实名 KYC；
   * 收款方式选择 **PayPal**，填写你已验证的中国大陆 PayPal 邮箱（与 Fiverr / itch.io / Payhip 共用同一个即可）。
2. **结算规则**：
   * 开发者拿 **80% 净分成**；
   * **满 \$20 美元**即可按月结算打入 PayPal（未满自动滚存到下月）；
   * 每月约 14 号审核上月账单并放款。

---

## 第 5 步：发完后的“3 步诊断法”观察指标（1 月 5 日起复盘）
在 **Development → Insights** 里只盯 3 个数字：
1. **Store views（页面浏览）**：前 14 天如果浏览 < 50 → 优化 Title/关键词并在 GitHub/DEV.to 发一篇“如何给 AI Agent 接入 4 大企业招聘接口”的免费教程引流；
2. **Trial runs（免费试跑次数）**：如果浏览高但试跑少 → 检查默认预填案例和 README 首屏样表是否够直观；
3. **Paid runs / 复购率（付费运行）**：如果试跑多且报错率 > 5% → 立刻看运行日志修 Bug，6–12 小时内修好是最容易拿 5 星好评和企业长期定时任务复购的秘诀！
