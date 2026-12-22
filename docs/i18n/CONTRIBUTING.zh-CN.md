# 为 projectops 做贡献

感谢你的帮助。本指南有意保持简短：它只包含把一个改动从想法推进到已合并 PR 所需的内容。
英文原文是 [CONTRIBUTING.md](../../CONTRIBUTING.md)。两份文档不一致时，以英文版为准。

本项目遵循[行为准则](../../CODE_OF_CONDUCT.md)。参与即表示你同意该准则。

## 这个项目是什么

projectops 是一个模板兼安装器（`npx projectops`），它向仓库添加 GitHub Actions 工作流、版本管理、
issue/PR 模板和代理技能。如果想了解各部分如何协同，请从
[docs/en/npx-wizard.md](../en/npx-wizard.md) 和 [docs/en/skills.md](../en/skills.md) 开始。
代码结构图和分步指南（添加项目类型、CLI 参数、`version.yml` 选项、工作流、
发布说明提供方、语言、技能）请阅读 [ARCHITECTURE.md](../../ARCHITECTURE.md)。

## 贡献方式

- **报告 bug 或提出功能请求**：请提交 issue。使用 issue 表单；安装器问题请附上你的 projectops 版本、
  操作系统和运行日志（见下文）。
- **提问**：请使用 [Discussions](https://github.com/Cassiiopeia/projectops/discussions)，而不是 issue。
- **修复小问题**：查找带 `good first issue` 或 `help wanted` 标签的 issue。
- **查看计划**：[ROADMAP.md](../../ROADMAP.md)。
- **动手前先认领 issue**：在 `good first issue` 或 `help wanted` issue 上单独一行评论 `/assign`，
  机器人就会把它分配给你（`/unassign` 可交还），这样就不会有两个人修同一个问题。机器人的回复会写明
  释放时间（UTC）：如果到时还没有关联的 pull request（7 天；draft pull request 也算），分配会被
  释放，issue 重新空出。第 5 天你会收到一次提醒，且认领不会在提醒后 2 天内被释放。
  请向 `develop` 发起 pull request，并在描述中写上 `Fixes #<number>`。
  - 在你的第一个 pull request 被合并之前，最多可持有 **1** 个没有关联 pull request 的认领，之后为 **2** 个。
    超过上限时，机器人会列出你的认领；请为其中一个发起 pull request，或先 `/unassign` 一个。
  - 带 `needs triage`、`status: on hold` 或 `status: feedback` 标签的 issue 尚未就绪，不能认领。
  - 如果机器人已经两次从你这里释放同一个 issue，它就不会再分配给你；请改为向维护者提出请求。
  - pull request 发起后，在等待评审期间认领一直保留。如果是在等你处理（draft、要求修改且此后你没有推送或评论，
    或检查失败），而你连续 14 天没有推送提交，也没有发表评论，机器人会打上 `stale` 标签；
    该通知发出 7 天后仍无动静，它会关闭 pull request 并释放 issue。发表评论会立即移除该标签，
    推送则在下一次每日检查时移除。未合并就关闭的 pull request 会在下一次每日检查时释放 issue。
  - 没有先认领就发起了 pull request？如果它针对一个空闲的 `good first issue` 或
    `help wanted` issue 写了 `Fixes #<number>`，且你没有超过上限，机器人会在下一次每日检查时把 issue 分配给你。如果
    该 issue 已被认领、你超过了上限或此前被取消过该 issue 的分配，pull request 会被打上 `needs issue assignment` 标签并保持打开；
    另一方的认领释放后，它就会获得该 issue。机器人从不因为缺少认领而关闭 pull request。
- **更大的改动**（新项目类型、新工作流、行为变更）：请先提交 issue，等维护者
  确认方向后再写代码。

## 环境准备

你需要 Node.js 20.12 或更高版本、Python 3.12（用于脚本和技能测试）以及 Git。

```bash
git clone https://github.com/<you>/projectops.git
cd projectops
git remote add upstream https://github.com/Cassiiopeia/projectops.git
python3 -m venv .venv
. .venv/bin/activate
python -m pip install pytest pyyaml
```

在使用 Homebrew Python 的 macOS 和较新的 Linux 发行版上需要虚拟环境：直接 `pip install` 会以 "externally-managed-environment" 停止（PEP 668）。
在 Windows 上，请用 `python` 代替 `python3`（`python3` 可能是 Microsoft Store 的占位程序），并用 `.venv\Scripts\activate` 激活。
之后打开了新终端？运行检查前请再执行一次 `activate` 那一行。

本项目没有运行时 npm 依赖，因此无需安装其他内容。

## 运行检查

```bash
npm test                                                  # guard checks (skill list, options schema)
python3 -m pytest scripts/tests/ .github/scripts/test/ -q # guard checks (skill docs, Korean line budget, workflow permissions)
python3 .github/util/flutter/_shared/check-consistency.py   # only if you touched a Flutter wizard
```

不要提交新的测试：本仓库只保留五个守护测试（见 `CLAUDE.md`）。请通过实际运行来检查你的改动，或使用事后删除的一次性测试。

CI 会针对 `develop` 的推送和 PR 在 Linux 上运行这些检查。在 `main` 上还会在 Linux、macOS 和 Windows 上运行 CLI 冒烟测试。
安装器必须能在 macOS（bash 3.2、BSD 工具）和 Windows 上持续工作，因此请不要在 `.sh` 文件中使用仅限 Linux 的 shell 特性。

要在临时项目上试用安装器：

```bash
mkdir /tmp/try && cd /tmp/try && git init
node /path/to/projectops/src/bin/projectops.js --lang en
```

## 翻译

添加新语言靠的是添加文件，而不是写代码。见 [docs/en/translating.md](../en/translating.md)。

## 从 fork 贡献

你不需要遵循下一节描述的分支名和提交格式。它们服务于维护者的
自动化（issue 助手、版本升级），而不是你的 pull request。

- 分支名任意。
- 提交信息请按 [Conventional Commits](https://www.conventionalcommits.org/) 编写（`fix: handle an empty version.yml`）。
- PR 标题也以相同的类型开头（`fix:`、`feat:`、`docs:`）。维护者合并时会 squash PR，并把
  标题改写为本项目的格式。该标题决定下一个版本号，因此只有当现有用户的设置或 CLI 参数会失效时
  才写 `feat!:`。

## 分支与提交（维护者）


- 在名为 `YYYYMMDD_#<issue number>_<short title>` 的分支上工作（issue 助手机器人会在你的 issue 中发布确切名称）。
- `develop` 汇集已完成的工作。`main` 是发布分支，只能通过发布 PR 更新。
- 请向 `develop` 发起 PR。
- 提交信息格式：`<issue title> : <type> : <what changed> <issue URL>`
  - `type` 是 `feat`、`fix`、`docs`、`chore`、`refactor`、`test` 之一。
  - `feat` 使下一次发布成为次版本，`feat!` 为主版本，其他一律为修订版本。
    只有当现有用户的设置或 CLI 参数会失效时才使用 `!`。
- 合并针对 `main` 发起的 fork PR（维护者）：把它的目标分支改为 `develop`，然后在 squash 合并前检查
  "Files changed" 列表。从 `main` 切出的分支会把仅存在于 `main` 的发布提交（版本行、
  插件清单、`package.json`）带进 squash。如果出现超出其改动的内容，请让贡献者 rebase 到
  `develop`。

## 发布

- npm 的 `latest` 就是 `main` 上的内容。推送到 `main` 会立即将其发布为 `latest`，没有等待期，也没有晋升排期。`develop` 从不发布到 npm，因此 `latest` 上只会有维护者决定发布的版本。版本发布的频率取决于维护者何时选择推送到 `main`。
- 发布 PR 的标题为 `🚀 Deploy <date>-v<version>`。要在 PR 列表中隐藏它们，请用 `is:pr -head:develop` 过滤。
- 本项目处于积极维护中。pull request 由 `.github/CODEOWNERS` 中列出的代码所有者评审。

## Pull request

发起 PR 之前：

- [ ] 有描述该改动的 issue，且 PR 已关联它。
- [ ] 本地检查通过，并且你实际运行过该改动。不要提交新的测试。
- [ ] 面向用户的文字使用英文，并经由 `src/i18n/`（CLI）或英文优先的文档。韩文放在 `ko` 目录中。工作流和脚本发布到用户仓库的消息经由 `.github/scripts/i18n/`（见 [docs/en/translating.md](../en/translating.md)）。
- [ ] 如果修改了共享工作流，两份副本都已修改：`.github/workflows/` 和 `.github/workflows/project-types/common/`。
- [ ] 工作流声明了 `permissions:`，新工作流带有 `workflow_dispatch` 和 `concurrency`。

## 代码约定

- **安装器（`src/`）**：ES 模块，仅用标准库。交互提示经由 `src/ui/`，消息经由 `src/i18n/`。
- **注释**（所有代码）：按所在文件的风格，说明代码现在做什么或为什么这样做。不写 issue 或 PR
  编号，不写代码的修改历史，不写与 AI 工具对话的记录。这些内容放在提交信息或
  PR 中。CI 会拒绝注释中新增的 issue 编号（`docs/architecture/rules/no-issue-ref-comment.rule`）。
- **脚本和技能（Python）**：优先使用标准库。技能 CLI 输出 JSON，输入来自命令行参数或
  环境变量，绝不来自 heredoc 或临时文件。
- **新增或重命名技能**：在 `scripts/skill-catalog.json` 中添加或修改一个条目，然后运行
  `node scripts/build_skill_catalog.mjs`；它会重写路由表和所有技能计数。清单的其余部分
  见 `ARCHITECTURE.md`（"How to add a skill"）。
- **工作流**：已发布的工作流，未在 `src/core/migrations/registry.js` 中登记前不要重命名或删除，
  否则现有安装会保留旧文件。
- 只在本仓库内有意义的文件，必须在 `src/core/exclusions.js` 和 `.github/scripts/template_initializer.py`
  两处都从用户安装中排除。

## AI 辅助的贡献

欢迎使用 AI 工具。你要对自己提交的内容负责：

- 发起 PR 前阅读并理解每一行，并亲自运行测试。
- 如果改动的很大一部分由代理编写，请在 PR 描述中说明。
- 保持 PR 聚焦。没有事先 issue 的大型生成式重构会被关闭。
- 以下自动化 PR 会不经评审直接关闭：issue 未用 `/assign` 认领、改动了 issue
  没有要求的文件，或描述中声称运行了实际并未运行的检查。这是维护者的规则：认领
  机器人本身只会给没有认领的 pull request 打标签，从不因此关闭它。

## 报告安装器问题

每次 `full` 和 `workflows` 运行都会在 `.github/.projectops/logs/` 写入日志（不受 git 跟踪）。
删除其中的私密信息后，请把 `.log` 文件附到你的 issue 上。

## 安全

请不要为漏洞提交公开 issue。见 [SECURITY.md](../../SECURITY.md)。

## 许可证

参与贡献即表示你同意你的贡献按 [MIT License](../../LICENSE) 授权。
