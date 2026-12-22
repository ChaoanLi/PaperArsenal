# PaperArsenal

**把 LaTeX 论文里的每一个数字对回原始数据，探索跳一跳就能驾驭的高性价比选题，离线审清每一处修订。**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-zh-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-zh-light.svg" width="100%">
</picture>

[English](README.md) · [浏览器在线检查（免安装）](https://chaoanli.com/PaperArsenal/#checker) · [10 秒体验内置样例](#10-秒零配置体验) · [实测检出基准 (`RESULTS.md`)](RESULTS.md) · [命令行参考](docs/CLI_REFERENCE.md)

## 重跑了一轮模拟实验，`main.tex` 表格里的数字真的全更对了吗？

| 检查位置 | `paper/main.tex` 文中数值 | `results/coverage.csv` 真实结果 | `arsenal check` 判定结果 |
| --- | ---: | ---: | --- |
| 表 1 `OLS (scale-contaminated)` 行 | `64.2%` | `0.5800` (`58.0%`, `290/500`) | **`CONTRADICTED`**（重跑后未同步旧数字，退出码 `2`） |
| 表 1 `Huber` 与 `Trimmed mean` 两行 | `95.2%` / `94.8%` | `0.9480` (`94.8%`) / `0.9520` (`95.2%`) | **`CONTRADICTED`**（跨行数字填反，退出码 `2`） |
| 引言交叉引用 | `Figure~\ref{fig:missing_diagnostics}` | 缺失对应 `\label` | **`must_fix`**（悬空引用 `[AW903]`，退出码 `2`） |

PaperArsenal 面向**统计学、机器学习、计量经济学、运筹与管理科学（OR/MS）及不确定性量化（UQ）**研究者打造。Python 命令行核心**零第三方运行时依赖**，默认绝不原地改动你的论文原稿，并将「纯本地确定性核验」与「多锚点选题孵化 / 多模型盲审与超算循环」清晰分层。

## 三种使用深度，按需取用

| 运行模式 | 需要大模型密钥？ | 是否联网外发？ | 核心作用 |
| --- | --- | --- | --- |
| **1. 浏览器在线速查**（[chaoanli.com/PaperArsenal](https://chaoanli.com/PaperArsenal/#checker)） | 不需要 | **零联网**（`connect-src 'none'`） | 免安装本地秒查百分比四舍五入硬错、悬空引用，支持一键切换「ML 顶会」与「统计/数学期刊（摘要公式免误报）」规范 |
| **2. 本地确定性核验**（`arsenal check`） | 不需要 | **默认完全离线** | 单元格坐标级 CSV/JSON 对表、定理非空头校验、参考文献体检、双盲路径防泄露扫描，输出离线 HTML 核查报告（发现硬伤退出码为 `2`） |
| **3. 多锚点选题孵化与闭环修订**（`arsenal synthesize`、`autopilot`、6 项技能） | 按需开启 | 仅在显式开启 `--online` 或调用已配置模型时联网 | 结合个人/合作者论文库、心仪论文与方向评估「驾驭难度 + 最佳投递刊会甜点」，生成带 Pilot 实验与 JASA `ACC_FORM` 的起点初稿，支持换序盲审与 Slurm 超算对账 |

## 10 秒零配置体验

在 Python 3.10+ 虚拟环境中安装后，直接运行内置稳健统计蒙特卡洛论文样例（无需任何 API 密钥，也不会碰你当前目录的文件）：

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal check --demo
arsenal check --demo --demo-fixed
```

- `arsenal check --demo` 会在临时沙盒中审计 [examples/simulation-demo](examples/simulation-demo/README.md)，当场抓出过期单元格、跨行填反与缺失图表引用，生成离线 **HTML 核查报告** 并返回退出码 `2`。
- `arsenal check --demo --demo-fixed` 验证修复后的对照版，0 阻塞通过并返回 `0`。完整正负对照基准见 [RESULTS.md](RESULTS.md)。

## 多锚点选题孵化、驾驭度评估与刊会甜点导航（`arsenal synthesize`）

你可以任意组合输入**你自己的历史论文/技能底盘**（`--me-bib`、`--my-skills`）、**导师或潜在合作者**（`--scholar`）、**你喜欢的标杆论文**（`--paper`）或**感兴趣的研究方向**（`--topic`），系统会基于科学学（SciSci）与文献发现（LBD）方法完成四件事：

1. **文献演进脉络链（Chain-of-Ideas）**：按时间演进顺序串联锚点文献的方法跃迁与遗留卡口（参考 `CoI-Agent` 与 `SciMuse`；开启 `--online` 时自动拉取 OpenAlex 四级 `Topics` 与 NSF 立项信号）。
2. **最近发展区驾驭度校准（Proximal Mastery）**：计算知识邻近度（$\omega$）、跨簇方法桥接与 Swanson `A-B-C` 文献知识发现路径，明确区分**「现成功底可直接驾驭」**、**「黄金跳一跳（1–2 周补学 1 个模块即可驾驭，附定向必读文献清单）」**与**「互补合作甜点」**。
3. **最高性价比刊会甜点路由**：综合证明深度、真实数据门槛、算力规模与历史发文圈子契合度，在 `JASA (T&M)`、`JASA (ACS)`、`AoS`、`Biometrika`、`Technometrics`、`SIAM/ASA JUQ`、`Management Science`、`Operations Research`、`AISTATS`、`ICML`、`NeurIPS`、`ACL`、`EJS` 中推荐首选主投刊、冲顶天花板与稳发保底刊。
4. **一键生成私密起点初稿工作区（`--scaffold 1|2|3`）**：默认在 gitignore 隔离的私密目录生成立项锁定书 `protocol.md`、符合 JASA 规范的 `ACC_FORM.md` 复现清单、可跑通的 Pilot 止损模拟脚本 `code/run_pilot.py`、行级绑定的 `trace.json`、目标刊风格 `paper/main.tex`（仅收录已核实真文献，未验证处严格标记 `[EVIDENCE NEEDED]` 并预留 15% 合作共创槽位）及 20 分钟零认知债吃透包 `briefing.html`。

```sh
arsenal synthesize --topic "conformal prediction under covariate shift" \
  --my-skills "empirical process, R, Python" --venue auto --scaffold 2 --lang zh
```

## 超算 SSH 终端看板与进度监控

针对高校 Slurm 超算纯 SSH 登录节点不便查看远程 HTML 的痛点，`arsenal top` 提供零依赖 5 标签终端看板（运行 `arsenal top --demo --once` 可立即预览）：

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/arsenal-top-preview-zh-dark.svg">
  <img alt="arsenal top 终端看板预览" src="docs/assets/arsenal-top-preview-zh.svg" width="100%">
</picture>

| 命令 | 可以查看的内容 |
| --- | --- |
| `arsenal top` | SSH 全屏 5 标签看板（`进度与待办`、`大版本记录`、`审稿意见`、`改稿前后对照`、`算力与队列`），按 `l` 键秒切中英文。 |
| `arsenal serve` | 带 192 位令牌保护的本地网页看板，默认仅监听 `127.0.0.1`。 |
| `arsenal progress` | 10 项门禁完成度、`v0 -> v1 -> v2` 版本演进里程碑与同刊同行胜率。 |
| `arsenal chat` | 基于 SQLite 持久化清单的交互式终端科研总控对话台（支持 `/synthesize`、`/steer`、`/loop`）。 |

## 安装智能体技能（Claude Code、Codex 与通用 `skills` CLI）

命令行工具可完全独立运行；如需在常用编程智能体中直接调用内置的 6 项科研技能：

### Claude Code 插件

```text
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

### Codex 插件（在本地仓库目录执行）

```sh
codex plugin marketplace add .
codex plugin add paper-arsenal@paper-arsenal
```

### 通用技能一键安装（`npx skills`）

```sh
npx skills add ChaoanLi/PaperArsenal
```

| 内置技能 | 功能 | 适用场景 |
| --- | --- | --- |
| [paper-rigor](skills/paper-rigor/SKILL.md) | 单元格坐标级 CSV/JSON 数字溯源与实证识别假设核查 | 重跑模拟或回归分析后核对正文与表格 |
| [academic-writing](skills/academic-writing/SKILL.md) | 梳理数学统计叙事、符号作用域与证明层次 | 打磨高密度定理证明与引言节奏 |
| [paper-workbench](skills/paper-workbench/SKILL.md) | 离线双栏 KaTeX 差异对照台、上下文哈希补丁与审稿回复信 | 期刊 R&R 大修与合作定稿 |
| [peer-anchor](skills/peer-anchor/SKILL.md) | 冻结目标刊会近期真论文对照组，测量双向盲评同行胜率 | 评估目标刊定位与改稿前后净提升 |
| [code-release](skills/code-release/SKILL.md) | Python/R 代码可复现性审查与双盲防泄露打包 | 投稿补充材料与 JASA ACC 复现审核 |
| [paper-arsenal](skills/paper-arsenal/SKILL.md) | 工作区对齐、多项目修订循环与 Slurm 预算调度 | 统筹多阶段长线研究项目 |

## 检查并纳管你自己的论文项目

```sh
arsenal check . --venue JASA
arsenal register . --venue JASA
arsenal progress --lang zh
```

- 核查报告统一输出在项目内 `.foundry/reports/` 下（若检测到 Overleaf Git 同步根目录则自动写入 `~/.foundry/reports/<项目名>`，绝不在上级父目录乱建文件夹）。
- 在 `arsenal autopilot --continuous` 模式下，所有候选改动均在 `.foundry/` 隔离分支试验，定理公式严格防漂移，执行模型不得自审（必须通过独立审阅模型的正反双向盲评；模型额度冷却自动等待，不误记为研究失败）。
- 多部门规则校验、交接回放、本地 SQLite FTS5 证据检索与 `stdio` MCP 服务详见 [docs/COMPANY_ARCHITECTURE.md](docs/COMPANY_ARCHITECTURE.md)。

## 局限说明

- 自动检查能大幅拦截常见低级翻车，但无法替代作者对数学证明实质、领域文献完整性与匿名细节的最终把关。
- 连续运行模式与 `--online` 选项会按需访问公开学术 API、调用已配置的服务商模型或提交 Slurm 作业，启动前请先确认权限与预算（`--max-agent-calls`、`--max-gpu-hours`）。
- 刊会契合指数、修订评分与同行胜率（需至少 6 份对照论文，思路参考 [P-Accept](https://github.com/mikutyan4/P-Accept)）均为辅助决策指标，不能预测实际录用概率。

[实测检出基准 (`RESULTS.md`)](RESULTS.md) · [智能体设置](AGENT_GUIDE.md) · [科研方法手册](handbook/SUPERVISOR_PLAYBOOK.md) · [Slurm 部署](docs/HPC_DEPLOYMENT.md) · [系统架构](docs/COMPANY_ARCHITECTURE.md) · [能力清单](CAPABILITIES.md) · [引用信息](CITATION.cff) · [MIT 许可](LICENSE)
