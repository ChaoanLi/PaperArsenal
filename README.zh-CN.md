# PaperArsenal

修订 LaTeX 论文，追溯结论背后的数据，再与目标期刊或会议近期发表的论文做盲评对照。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-zh-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-zh-light.svg" width="100%">
</picture>

[English](README.md) · [试用浏览器检查器](https://chaoanli.com/PaperArsenal/#checker) · [安装](#安装) · [命令行参考](docs/CLI_REFERENCE.md)

## 可以做什么

[研究部门](docs/COMPANY_ARCHITECTURE.md)通过命令行和 MCP 共享按任务筛选的检查规则、可核验的交接记录、本地证据检索和经 PI 批准的改进。

### 写作与修订

梳理证明思路，统一符号用法。在离线工作台中并排查看修改前后的文本，选择要采纳的改动，生成逐条答复审稿意见的回复信。

### 证据核查

从表格中的数字追溯到 CSV 的具体行或 JSON 中的原始值，核对舍入结果。用 `arsenal lit` 记录引文和出处，用 `arsenal check` 一并检查文章结构、参考文献、图表和代码。

### 评审与迭代

`peer-anchor` 从**目标期刊或会议**近期发表的论文中选出一组对照论文，后续各版沿用同一组。支持 JASA、AoS、Management Science、SIAM/ASA JUQ、ICML、NeurIPS 和 ICLR 等。评审基金申请书时，可选取 NSF 或 NIH 对应资助计划下的获资助项目作为参照。

智能体平台组织盲评，分别对研究价值和证据可信度进行排序，并交换展示顺序做两两比较。**同行胜率（peer win-share）**表示稿件在这两项排名中分别超过了多大比例的对照论文。两两比较报告会列出影响评审结论的关键意见。

若目标刊会有相应的校准模型，还会给出 P(Accept) 估计值。目前内置的 [ICLR 模型](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md)仅作示例。盲评对照的思路来自 [P-Accept](https://github.com/mikutyan4/P-Accept)。

### 发布与监控

用 `arsenal submission check-reuse --project-dir .` 检查代码复用说明。按清单导出文件，扫描可能暴露身份的路径和密钥。在终端或浏览器中查看评审意见、版本差异和 Slurm 作业。

## 内置技能

| 技能 | 功能 | 适用场景 |
| --- | --- | --- |
| [academic-writing](skills/academic-writing/SKILL.md) | 润色文字，梳理符号和证明结构 | 撰写定理或解释实验 |
| [paper-workbench](skills/paper-workbench/SKILL.md) | 并排展示差异，应用已批准的修改 | 返修并回复审稿意见 |
| [paper-rigor](skills/paper-rigor/SKILL.md) | 对照结果文件和代码核查论文中的数字 | 重新运行分析后核对结果 |
| [peer-anchor](skills/peer-anchor/SKILL.md) | 用固定的一组同行论文或获资助项目做盲评对照 | 判断投稿方向或比较修订效果 |
| [code-release](skills/code-release/SKILL.md) | 审查 Python 和 R 代码，检查泄露风险并打包 ZIP | 准备双盲评审补充材料 |
| [paper-arsenal](skills/paper-arsenal/SKILL.md) | 协调项目设置、修订和实验 | 管理研究工作区 |

## 安装

### 用 pip 安装命令行工具

准备好 Git 和 Python 3.10 或更高版本，激活虚拟环境。

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
```

命令行工具可以独立使用。如需在智能体平台中使用这六项技能，再安装对应插件。

### Claude Code 插件

在 Claude Code 中运行以下命令。

```text
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

### Codex 插件

使用支持 `codex plugin add` 的 Codex CLI，在本仓库的本地副本根目录运行以下命令。

```sh
codex plugin marketplace add .
codex plugin add paper-arsenal@paper-arsenal
codex plugin list
```

## 快速上手

在含有 `paper/main.tex` 或 `main.tex` 的可信项目目录下运行本地检查，无需智能体或集群。

```sh
arsenal --version
arsenal check
```

1. 打开终端输出的 **HTML Diff（双栏对照台）** 路径。主稿为 `paper/main.tex` 时，报告在 `.foundry/reports/workbench.html`。主稿在项目根目录时，报告在与项目目录同级的 `.foundry_<project>/reports/` 下。
2. 核对自动识别的投稿目标。无法识别时默认为 ICML，可用 `arsenal check --venue JASA` 指定。检查通过时退出码为 `0`，有阻塞项或检查失败时为 `2`。
3. 如需跟踪修订，将 JASA 换成目标刊会，运行 `arsenal register --venue JASA`，再运行 `arsenal progress`。注册时会保存基线快照，并在 SQLite 中登记项目。

## 修订循环如何工作

```text
arsenal register -> 基线快照与 SQLite 台账
                            |
arsenal autopilot --continuous
        |
        v
    选择任务 -> 执行者准备候选版本
        ^                 |
        |       +---------+----------+
        |       |                    |
        |    修改检查             实验审核
        |    双向盲评          本地 CPU 或 Slurm
        |       |                    |
        +-- 记录结果（保留、放弃或暂缓）
```

- **检查修改。** 核对定理中的公式和事实性陈述。文风检查默认拦截引言中新增的问句、以 `Why...` 开头的小标题，以及全文中新增的指定套话。若目标刊会规则或同行写作惯例要求纯文本摘要，还会拦截摘要中新增的行内公式。
- **交换顺序盲评。** 执行者不能评审自己的修改。每个评审单元都要按 A/B 和 B/A 两种顺序展示，候选版本两次都胜出才算通过。长稿采用多尺度评审，分别检查整体结构和局部段落的变动。
- **运行实验。** 可设置智能体调用次数和 GPU 时数预算。系统跟踪 Slurm 作业并收集结果。遇到可识别的配额耗尽或基础设施故障时，任务暂缓，不计为研究失败。
- **回看历史。** `.foundry/` 下的独立 Git 仓库提交保留的版本，回滚放弃的修改。两类决定都记在 `.foundry/results.tsv` 中。将改动合入源文件前，请先审阅差异。

如需从选题到发布逐阶段检查，可使用 `arsenal run`。

## 进度与监控

| 命令 | 可以查看的内容 |
| --- | --- |
| `arsenal top` | 通过 SSH 查看实时终端看板，跟踪评审、版本差异和计算作业。加 `--once` 可输出一帧。 |
| `arsenal serve` | 受令牌保护的网页看板，默认只监听 `127.0.0.1`。 |
| `arsenal progress` | 检查清单、阻塞项、修订里程碑，以及与投稿目标匹配的同行评审结果。 |

## 局限

- 自动检查可能漏掉证明错误、引用问题和可识别身份的信息。
- 连续运行模式可能向服务商发送文本、执行代码或提交作业。请先配置智能体命令行工具、权限和预算。
- 修订评分是启发式指标。计算同行胜率至少需要六份可用的对照材料。两项指标都不能预测录用结果。

[智能体设置](AGENT_GUIDE.md) · [研究流程](handbook/SUPERVISOR_PLAYBOOK.md) · [Slurm](docs/HPC_DEPLOYMENT.md) · [检查与测试](CAPABILITIES.md) · [引用](CITATION.cff) · [MIT 许可](LICENSE)
