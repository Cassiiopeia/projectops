# 安全策略

## 漏洞报告

安全漏洞**请不要提交公开 issue**，请通过 GitHub 私密报告。

- [私密报告漏洞](https://github.com/Cassiiopeia/projectops/security/advisories/new)

报告中包含以下信息有助于我们更快确认：

- 受影响的文件或工作流名称，以及 projectops 版本
- 复现步骤
- 预期影响（例如：密钥泄露、任意命令执行）

## 支持的版本

只有最近发布的版本会获得安全修复。如果您使用的是旧版本，请通过 `npx projectops` 更新到最新版本。

## 范围

本项目会向其他仓库安装 GitHub Actions 工作流和脚本。尤其欢迎以下范围的报告：

- 处理 SSH 凭据、PAT、密钥库等敏感信息的工作流和脚本
- 工作流 `permissions` 权限过高，或将外部输入拼接进 shell 命令
- `npx projectops` 向导写入目标仓库的文件和设置
