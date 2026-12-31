<!-- translated-from: README.md@4a2abcf0 -->
<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-hero-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-hero.webp" alt="projectops：从 Issue 到发布，只管写代码" width="100%">
</picture>

**一次安装，从 Issue → 分支 → 发布 PR → 部署，每一步都有 Agent Skills 配合驱动。**

**所有工作都通过 issue 处理，证据留在 issue 上。**

面向在 GitHub 上发布应用或服务的个人开发者和小团队，无需手动搭建版本管理、发布说明和 CI/CD。

[한국어](README.ko.md) | [English](../../README.md) | **简体中文** | [日本語](README.ja.md)

[![npm](https://img.shields.io/npm/v/projectops?label=npm)](https://www.npmjs.com/package/projectops) [![Release](https://img.shields.io/github/v/release/Cassiiopeia/projectops?label=release)](https://github.com/Cassiiopeia/projectops/releases) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../../LICENSE) [![Docs](https://img.shields.io/badge/docs-site-4f46e5)](https://cassiiopeia.github.io/projectops/)

</div>

## 开始使用

```bash
npx projectops
```

| 我想要… | 运行 |
|---|---|
| 加入到现有项目 | `npx projectops`（交互式向导，无需事先安装） |
| 开始新项目 | 在 GitHub 上点击 **Use this template**（约 1 分钟自动配置） |
| 仅安装 Agent Skills | `npx projectops --mode skills` |
| 在 Claude 应用（claude.ai、桌面版）中使用技能 | 添加插件市场 `Cassiiopeia/projectops`，无需终端（[方法](#在-claude-应用claudeai桌面版中使用)） |
| 检查安装状态（只读） | `npx projectops --mode doctor` |

需要 Node.js 20.12+ 和 Git（Agent Skills 还需要 Python 3）。npm 的 `latest` 与 `main` 分支完全一致。全部选项：[CLI 参考](https://cassiiopeia.github.io/projectops/cli)（英文）。

![npx projectops 交互式向导](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/cli-wizard.gif)

## 一个改动如何发布

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-cycle-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-cycle.webp" alt="Issue #1155、分支指引评论、feat 提交、39 秒合并的发布 PR #1156、标签 v4.102.0 和 npm 发布" width="100%">
</picture>

上面每张卡片都是本仓库的真实记录。你打开一个 Issue（或由 `/pro-github` 创建），机器人评论分支名和提交模板；`/pro-commit` 写提交；`/pro-changelog-deploy` 打开发布 PR。发布 PR 根据提交标题决定版本（`feat` → minor），写好说明，自动合并并打标签。

**在本仓库实测。** 2026-11-07 至 2026-11-13 期间从 develop 向 main 打开的 29 个发布 PR，从打开到完成版本决定、CHANGELOG 与 README 更新、创建标签并合并，中位数为 **30 秒**（最快 25 秒，最慢 50 秒）。打开之后无人干预。自行验证：比较已合并发布 PR 的 `created_at` 和 `merged_at`（`GET /repos/Cassiiopeia/projectops/pulls?state=closed&base=main`）。

**正在为六个公开仓库做发布：已合并发布 PR 314 个，其中四个仓库从打开到合并的中位数为 30 至 38 秒。**

| 仓库 | 发布内容 | 已合并的发布 PR | 中位数（打开 → 合并） | 未合并即关闭 |
|---|---|---|---|---|
| [EarLocAlert](https://github.com/Cassiiopeia/EarLocAlert/pulls?q=is%3Apr+base%3Amain) | Flutter 应用（Android、iOS） | 自 2026-08-04 起 123 个（最近 [#506](https://github.com/Cassiiopeia/EarLocAlert/pull/506)） | 30 秒（12 秒 至 31 分钟） | 0 |
| [gbrain-dock](https://github.com/Cassiiopeia/gbrain-dock/pulls?q=is%3Apr+base%3Amain) | Node 应用 | 自 2026-12-04 起 86 个（最近 [#650](https://github.com/Cassiiopeia/gbrain-dock/pull/650)） | 36 秒（24 秒 至 70 秒） | 1 |
| [ProKaTalk](https://github.com/Cassiiopeia/ProKaTalk/pulls?q=is%3Apr+base%3Amain) | Python CLI | 自 2026-12-11 起 57 个（最近 [#280](https://github.com/Cassiiopeia/ProKaTalk/pull/280)） | 38 秒（23 秒 至 83 秒） | 2 |
| [secbrief](https://github.com/Cassiiopeia/secbrief/pulls?q=is%3Apr+base%3Amain) | React Native Expo 应用 + Spring 服务端 | 自 2026-11-21 起 37 个（最近 [#416](https://github.com/Cassiiopeia/secbrief/pull/416)） | 30 秒（24 秒 至 53 秒） | 2 |
| [suh-logger](https://github.com/Cassiiopeia/suh-logger/pulls?q=is%3Apr+base%3Amain) | Spring Boot 库 | 自 2026-10-08 起 6 个（最近 [#107](https://github.com/Cassiiopeia/suh-logger/pull/107)） | 61 秒（25 秒 至 4 分钟） | 1 |
| [suh-api-log](https://github.com/Cassiiopeia/suh-api-log/pulls?q=is%3Apr+base%3Amain) | Spring Boot 库 | 自 2026-10-13 起 5 个（最近 [#63](https://github.com/Cassiiopeia/suh-api-log/pull/63)） | 53 秒（24 秒 至 11 分钟） | 0 |

六个仓库均属同一所有者（统计于 2026-12-25）。

<details>
<summary>实际运行：Issue、PR 摘要和发布（在示例仓库录制，角落计时器为真实时间）</summary>

**打开 Issue**，带有分支名和提交模板的评论随即出现。

![创建 Issue 后自动出现指引评论](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-issue.gif)

**打开 PR**，会发布根据提交生成的变更摘要，每次推送都会更新同一条评论。

![打开 PR 后出现变更摘要评论](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-pr-summary.gif)

**打开发布 PR**，会自动写说明、决定版本、合并并创建标签。

![发布 PR 自动合并并生成标签](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-release.gif)

</details>

## 你能得到什么

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-features-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-features.webp" alt="GitHub Actions：每个 Issue 的分支名、根据提交标题决定版本、适合你技术栈的 CI/CD。Agent Skills：你风格的 Issue 与提交、真正运行来验证、可点击的设计稿" width="100%">
</picture>

| 传统方式 | 使用 projectops |
|---|---|
| 手动升级版本、打标签、写变更日志 | 发布 PR 根据提交标题决定版本，写说明并打标签 |
| 从零搭建 CI/CD | Spring、Flutter、React、Python、Node 工作流安装即用 |
| 每次手动整理 Issue 和提交信息格式 | `/pro-github` 和 `/pro-commit` 按团队格式撰写 |
| 每次代码审查和分析都要重新输入提示词 | 18 个 Skills 提供一致的结果，无需重复输入 |

**可以点击的设计稿。** `/pro-ui-design` 用仓库的设计令牌和字体制作设计稿，并在本地地址上展示。下面的例子中两个画面共享同一状态：左侧下单后，订单立即出现在右侧的厨房画面。同一次运行还可以把这个 GIF 发布到 Issue。

![顾客应用下的订单出现在厨房画面的两个联动设计稿](https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/feature-ui-design.gif)

## Agent Skills

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-skills-dark.webp">
  <img src="https://raw.githubusercontent.com/Cassiiopeia/projectops/main/docs/images/readme-skills.webp" alt="18 个技能分为开发周期、构建与验证、设计·媒体·维护三组" width="100%">
</picture>

**Agent Skills**（18 个）可在 Claude Code、Codex CLI、Gemini CLI、Cursor、GitHub Copilot、omp（oh-my-pi）中运行，并按你的风格书写（`~/.projectops/config/config.json`，见 [Skills 指南](https://cassiiopeia.github.io/projectops/skills)（英文））。设计、规划与实现交给 `superpowers`（brainstorming → writing-plans → executing-plans）。

### 在 Claude 应用（claude.ai、桌面版）中使用

无需终端。添加一次插件市场后，技能会随你的账号出现在聊天（网页、桌面、手机）、Cowork 和 Claude Code 中。

1. 在浏览器中打开 [claude.ai/plugins/marketplaces](https://claude.ai/plugins/marketplaces)，或在桌面应用中打开 **Customize > Plugins**。
2. 选择 **Add > Add marketplace > Add from a repository**，输入 `Cassiiopeia/projectops`。
3. 打开 **Sync automatically**，然后添加 `projectops`，需要的话再添加 `projectops-extras`。

手机应用没有这个菜单，请在浏览器中操作一次。**Add custom connector** 是填写 MCP 服务器地址的窗口，填在这里会出现 https 错误。安装时“包含会运行代码的组件”的提示指的是插件的 hooks，hooks 只在 Cowork 和 Claude Code 中、在你的电脑上运行。需要 git 或 GitHub 令牌的技能仍然需要 Claude Code：[聊天中可用的功能](https://cassiiopeia.github.io/projectops/skills#claude-app-claudeai-desktop-mobile-and-cowork)（英文）。

```bash
# Claude Code
claude plugin marketplace add Cassiiopeia/projectops
claude plugin install projectops@projectops-marketplace --scope user
# Gemini CLI
gemini extensions install https://github.com/Cassiiopeia/projectops
# Codex CLI
codex plugin marketplace add Cassiiopeia/projectops
codex plugin add projectops@projectops
# 核心插件也带有 hook (设备保护、会话结束清理): 在 Codex 中用 /hooks 批准之前不会启用
# 可选 (它的 hook 同样需要用 /hooks 批准)
# codex plugin add projectops-extras@projectops
# omp (oh-my-pi)
omp plugin marketplace add Cassiiopeia/projectops
omp plugin install projectops@projectops-marketplace
# 设计与规划技能 (brainstorming, writing-plans)
omp plugin marketplace add obra/superpowers
omp plugin install superpowers@superpowers-dev
# Antigravity CLI
agy plugin install https://github.com/Cassiiopeia/projectops
# GitHub Copilot CLI
copilot plugin marketplace add Cassiiopeia/projectops
copilot plugin install projectops@projectops-marketplace
# Cursor、GitHub Copilot 和完整菜单
npx projectops --mode skills
```

<details>
<summary>查看全部 18 个 Agent Skills 及安装方法</summary>

| 分组 | 技能 | 用途 |
|---|---|---|
| 周期 | `/pro-github` | Issue（一句话 → 模板）、PR、标签、评论、仓库浏览、Actions 与 Secret |
| 周期 | `/pro-init-worktree` | 创建 Git worktree 并复制所需的本地文件 |
| 周期 | `/pro-commit` | 根据 Issue 上下文按你的格式完成提交信息（预设或模板） |
| 周期 | `/pro-review` | 从 6 个角度审查，按 Critical / Major / Minor 分类 |
| 周期 | `/pro-report` | git diff → 带流程图的实现报告，以评论发布 |
| 周期 | `/pro-changelog-deploy` | 推送 develop → 向 main 的发布 PR + 发布说明 + 自动合并 |
| 构建与验证 | `/pro-launch` | 启动、操作、截图应用、网页与服务器；模拟空列表和失败响应 |
| 构建与验证 | `/pro-agent-test` | 真正运行应用的 QA，报告复现步骤、证据与严重程度 |
| 构建与验证 | `/pro-testcase` | Issue → QA 检查清单 |
| 构建与验证 | `/pro-figma` | Figma 设计 → 代码 → 像素比对 |
| 构建与验证 | `/pro-desktop-control` | 安装向导、系统对话框、桌面应用的操作，安装前先确认 |
| 构建与验证 | `/pro-ssh` | 通过 SSH 在服务器上执行命令（EC2、群晖 NAS、Linux） |
| 设计与维护 | `/pro-ui-design` | 在本地地址比较、点击、挑选的设计稿，或给设计师的需求单 |
| 设计与维护 | `/pro-image` | 符合项目画风的图片素材，真正的透明背景 |
| 设计与维护 | `/pro-presentation` | 制作 HTML 演示稿，出声排练与指导，导出 PDF 和 PPT |
| 设计与维护 | `/pro-code-consult` | 按你的编码规范让 AI 写的代码保持可维护 |
| 设计与维护 | `/pro-oss-consult` | 以开源项目标准为仓库打分，只修改你批准的内容 |
| 设计与维护 | `/pro-skill-creator` | 创建、审查、改进技能 |

**高级功能**（可选插件 `projectops-extras`，`npx projectops` 安装技能后会显示安装命令）：`/pro-synology-expose`、`/pro-skill-bug`（在任意会话中报告疑似技能缺陷）、`/pro-disk-cleanup`（安全清理磁盘空间）、`/pro-remote-link`（按需提供从外部打开 Orca・Paseo 的链接）、`/pro-project-blueprint`（按惯用的结构、分支、公开仓库密钥和部署方式启动新项目）、`/pro-brain`（按 Issue、变更集或合并为团队知识库写知识笔记，两个问题即可设置）、`/pro-gbrain`（一个问题即可把仓库接入 GBrain：仓库、服务器知识库、同步、注册表和端到端验证）、`/pro-usage-guard`（读取每个工具和配置的用量上限，按你的规则回答能否继续派发任务）、`/pro-orchestra`（一个负责人加多个工作者，跨账号和工具分工：任务台账、按任务类型分配、租约、额度用尽前交接负责人）。安装：`claude plugin install projectops-extras@projectops-marketplace --scope user`

</details>

## 与其他工具对比

如果你只需要其中一部分，更小的工具可能更合适（[完整对比](https://cassiiopeia.github.io/projectops/compare)，英文）。

如果代码不在 GitHub 上、无法使用 GitHub Actions，或希望每个发布 PR 都手动合并，本工具并不适合（发布 PR 会自动合并）。

| | projectops | release-please | semantic-release | changesets |
|---|---|---|---|---|
| 版本依据 | 提交标题 | Conventional Commits | Conventional Commits | changeset 文件 |
| 发布步骤 | 发布 PR，自动合并 | 需手动合并的发布 PR | 推送即发布 | "Version Packages" PR |
| 按项目类型的 CI/CD | 有 | 无 | 无 | 无 |
| 驱动完整周期的 Agent Skills | 有 | 无 | 无 | 无 |
| 向仓库添加的内容 | 约 60 个文件 | 工作流 + 配置 | 配置 + CI 步骤 | `.changeset/` + CI 步骤 |

## 不适合的情况

- **仅支持 GitHub。** 依赖 GitHub Actions 以及 Issue 和 PR。
- **发布分支。** 新安装时，从默认分支到 `deploy` 的 PR 就是发布。如果让默认分支负责部署，工作汇总到 `develop`，`develop` → `main` 的 PR 就是发布（本仓库采用这种方式）。分支名在 `version.yml` 中设置。
- **约 60 个文件**会加入你的仓库（工作流、辅助脚本、模板）。
- **发布频繁。** `npx projectops@latest` 获取最新版本；`npx projectops@<version>` 安装该版本的模板。
- **服务器部署假定有可通过 SSH 访问的 Docker 主机。** 个人访问令牌是可选的（[设置](https://cassiiopeia.github.io/projectops/getting-started)）。

支持的类型：<!-- generated: project-types:types-list -->`flutter`、`spring`、`python`、`react`、`react-native`、`react-native-expo`、`node`、`rust`、`basic`<!-- /generated -->（`react` 含 Next.js）。`@projectops server build`、`@projectops build app` 等评论命令：[PR Preview](https://cassiiopeia.github.io/projectops/pr-preview)、[Flutter 构建](https://cassiiopeia.github.io/projectops/flutter-test-build-trigger)、[Issue 自动化](https://cassiiopeia.github.io/projectops/issue-automation)。

## 卸载

从仓库中删除（先查看 `git status`；`.github/scripts` 和 `.github/config` 里如有自己的文件请保留）：

```bash
git rm -r .github/workflows/PROJECT-*.yaml .github/scripts .github/config version.yml .github/PROJECTOPS-SETUP-GUIDE.md
git rm -r --ignore-unmatch .github/.projectops .coderabbit.yaml
rm -rf .github/.projectops   # git 未跟踪的运行日志
```

同时删除 README 中的 `AUTO-VERSION-SECTION` 区块；不需要的话也删除 `.github/` 里的 Issue、PR、Discussion 模板。已注册的 GitHub Secret 和创建的分支会一直保留，直到你手动删除。

从电脑中删除（`~/.projectops` 保存着你的设置和 GitHub 令牌）：

```bash
npx projectops --mode skills   # 选择删除：Cursor、Codex 等其他工具
claude plugin uninstall projectops@projectops-marketplace
claude plugin uninstall projectops-extras@projectops-marketplace   # 仅在已安装时
claude plugin marketplace remove projectops-marketplace
rm -rf ~/.projectops
```

## 社区

- **第一次贡献？** 选一个 [`good first issue`](https://github.com/Cassiiopeia/projectops/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22)，单独一行评论 `/assign`，机器人会把它分配给你 7 天。
- [CONTRIBUTING.md](../../CONTRIBUTING.md) · [ROADMAP.md](../../ROADMAP.md) · [ARCHITECTURE.md](../../ARCHITECTURE.md) · [CODE_OF_CONDUCT.md](../../CODE_OF_CONDUCT.md) · [SECURITY.md](../../SECURITY.md)（请私下报告安全漏洞）
- 缺陷和需求请提 [Issues](https://github.com/Cassiiopeia/projectops/issues)，问题请到 [Discussions](https://github.com/Cassiiopeia/projectops/discussions)。完成的 Issue 会加上 `status: done` 标签，并在发布合并时关闭。

## 文档

全部内容见 **[文档站点](https://cassiiopeia.github.io/projectops/)**（英文和韩文）：[快速开始](https://cassiiopeia.github.io/projectops/getting-started) · [CLI](https://cassiiopeia.github.io/projectops/cli) · [Agent Skills](https://cassiiopeia.github.io/projectops/skills) · [版本管理](https://cassiiopeia.github.io/projectops/version-control) · [变更日志](https://cassiiopeia.github.io/projectops/changelog-automation) · [SSH + Docker 部署](https://cassiiopeia.github.io/projectops/ssh-docker-deployment-guide) · [Flutter CI/CD](https://cassiiopeia.github.io/projectops/flutter-cicd-overview) · [故障排查](https://cassiiopeia.github.io/projectops/troubleshooting)

完整版本历史：[CHANGELOG.md](../../CHANGELOG.md)

---

<div align="center">

**MIT License** · README 图片由 [`docs/recording/readme_assets/`](../recording/readme_assets/) 渲染生成

</div>
