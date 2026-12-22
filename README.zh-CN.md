# PaperArsenal

**面向定量学科论文的自主研究与确定性核验工具套件。**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-zh-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-zh-light.svg" width="100%">
</picture>

[English](README.md) · [浏览器在线速查（零联网）](https://chaoanli.com/PaperArsenal/#checker) · [10 秒零配置体验](#10-秒零配置体验) · [实测检出基准 (`RESULTS.md`)](RESULTS.md) · [命令行参考](docs/CLI_REFERENCE.md)

PaperArsenal（命令 `arsenal`）面向**统计学、机器学习、数学、计量经济学、运筹与管理科学（OR/MS）及不确定性量化（UQ）**研究者打造。核心基于 Python 3.10+ 标准库实现（**零第三方 `pip` 运行时依赖**），默认绝不直接改动你的原稿工作区。

你可以按需使用它的两条主线：
1. **核验与打磨现有 LaTeX 论文**：离线把正文与表格里的每一个数字逐格对回 CSV/JSON 原始结果；核对参考文献真伪（遇到付费墙论文默认不卡进度，下载 PDF 后免改名拖入 `pdf_inbox/` 自动匹配）；对照目标刊会真实录用 `.tex` 源码校准文风与图表；在离线双栏 KaTeX 对比台 `workbench.html` 中审阅修改与 R&R 回复信。
2. **在原生 Git 分支上跑自主研究闭环**：结合你的过往论文、技能或合作者探索“跳一跳就能驾驭”的题目与最佳投稿刊会（`arsenal synthesize`）；在本地或 Slurm 超算运行预注册实验并做乱序独立复算；用 **Lean 4** 编译器验算新推导的引理与定理（零 `sorryAx`）；通过多模型换序盲审后自动提交到原生 `arsenal/<项目名>` Git 分支，`main` 主分支始终保持干净。

## 10 秒零配置体验

在虚拟环境中安装后直接运行内置稳健统计蒙特卡洛样例（无需配置任何大模型密钥、零联网、不改动当前目录）：

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal check --demo
arsenal check --demo --demo-fixed
```

`arsenal check --demo` 的真实终端输出（当场抓出重跑后未更新的旧单元格、两行填反的方法结果以及悬空图表引用 `\ref`，返回退出码 `2`）：

```text
$ arsenal check --demo
=== PaperArsenal v2.2.0 · Manuscript Audit (`arsenal check`) ===
  Manuscript  : paper/main.tex  |  Venue: JASA
  Readiness   : █████░░░░░░░░░ 33%  |  Revision score: 2.2%  (must_fix=4, total_findings=4)
  Gates       : academic_writing_audit=FAIL | paper_rigor_design=FAIL | code_release_audit=PASS
  Top Blockers:
    - [number_provenance] [CONTRADICTED] tab1_ols_heavy (58.0\%): Bound table cell (row='OLS (scale-contaminated)'...
    - [number_provenance] [CONTRADICTED] tab1_huber_clean (94.8\%): Bound table cell (row='Huber M-estimator'...
    - [number_provenance] [CONTRADICTED] tab1_trimmed_clean (95.2\%): Bound table cell (row='Trimmed mean (10%)'...
    - [broken_reference] [AW903] Line 25: Reference to undefined label 'fig:missing_diagnostics' across project...
```

运行 `arsenal check --demo --demo-fixed` 可验证修复后的对照稿（`7/7` 项模拟数值全部精确对齐，`0` 阻塞项，退出码 `0`）。完整正负对照基准见 [RESULTS.md](RESULTS.md)。

## 用法一：核验与精修现有论文稿件

在任意 LaTeX 论文目录下直接离线运行：

```sh
arsenal check . --venue JASA
arsenal formal scaffold paper/main.tex --out-dir formal
arsenal fig-lint --tex paper/main.tex --pdf paper/main.pdf --venue JASA
```

- **单元格坐标级数字溯源**：完整解析跨文件 `\input`、无表头表格、`\multicolumn` 与转义下划线的 LaTeX `tabular`，用 `Decimal` 精确核对四舍五入与 R/IEEE-754 银行家舍入。
- **付费墙文献“先干活不阻塞 + `pdf_inbox/` 免改名拖入”**：公开 arXiv `.tex` 与 OA PDF 自动拉取；无公开全文的付费论文自动记为 `PROVISIONAL_METADATA`（默认采信元数据与当前理解继续推进所有实验与写稿，绝不卡停流水线）。作者随时把下载好的 PDF **免改文件名**拖进 `<项目>/pdf_inbox/`，下次运行 `arsenal check` 或 `arsenal cite ingest-inbox` 即自动按 DOI 或标题匹配 `.bib` 并补齐原文校验。
- **同刊 `.tex` 文风与两层图表体检**：区分 ML 顶会纯文本摘要与统计顶刊（`JASA / AoS`）行内公式习惯，单调硬禁往摘要和引言乱加反问句 `?` 或 `Why...` 豆腐块小标题，检查 `booktabs` 表格、PDF Type-3 字体、文字重叠与色盲区分度。
- **R&R 双栏审阅与回复信对账**：生成单文件离线 `workbench.html`，自动追踪大改前后的定理/章节编号映射（Crosswalk）并核对回复信与 `latexdiff`。

## 用法二：基于原生 Git 分支与 Lean 4 的自主研究循环

从研究方向、你自己的 `.bib` 与技能、标杆论文或合作者论文库出发：

```sh
# 1. 评估最近发展区驾驭度、目标刊会甜点位，并一键生成带同样本 Pilot 止损实验的私密初稿工作区
arsenal synthesize --topic "conformal prediction under covariate shift" \
  --my-skills "empirical process, R, Python" --venue auto --scaffold 2 --lang zh

# 2. 注册项目并启动自主研究闭环（强制要求新增/修改数学定理由 Lean 4 编译验算通过）
arsenal register . --id conformal-shift --venue JASA
arsenal autopilot --project conformal-shift --continuous --lean-mode require \
  --max-agent-calls 120 --max-gpu-hours 12

# 3. 直接用你最熟悉的标准 Git 命令查看和合并演进分支（main 主分支始终零改动）
git log --oneline main..arsenal/conformal-shift
git diff main..arsenal/conformal-shift
```

- **Lean 4 数学推导死保险（`--lean-mode require|auto`）**：参考 `leanblueprint` 与 DeepMind `formal-papers`，经典教科书定理隔离为 `@[megatheorem]` 已知前提，而自动研究新推或改动的每条引理/定理都必须通过 Lean 4 `#print axioms`（零 `sorryAx`）及 LaTeX-Lean 量词等价对齐校验才准晋升。
- **预注册实验与开源求解器支持**：实验前先冻结估计量、分母与种子，支持本地或 Slurm 阵列调度（运筹优化默认对接开源 `HiGHS / SciPy / CVXPY`，零商业求解器依赖），跑完强制打乱输入顺序独立复算。
- **执行与盲审严格分权**：执行模型不得自审，必须经两位独立审阅模型的正反换序盲评通过才会写入原生 `arsenal/<项目名>` 分支；模型额度 `429` 耗尽自动进入冷却等待，绝不误判为研究退步。

## 超算 SSH 终端看板与本地网页桥

在纯 SSH 登录节点不便打开远程网页时，可直接用 `arsenal progress` 或零依赖 5 标签 `arsenal top` 实时查看进度与版本记录：

```text
$ arsenal register . --id robust-ci-sim --venue JASA && arsenal top --once --no-color
 PAPERARSENAL v2.2.0 · Progress, Revision score & Version History
 Background: ○ STANDBY (zero idle burn)  |  Models: carbon, astra, opus  |  Original Files: UNTOUCHED
 [1] Progress & Next  [2] Versions (v0->vk)  [3] Review Critique  [4] Manuscript Diff  [5] Compute & Slurm
  PROJECT             VENUE           VER   READINESS         REVISION SCORE       ETA       TREND   STATUS
> robust-ci-sim       JASA            v0    █░░░░░░░░ 10%     7.7% (+0.0%)         ~13m      ▅       Ready
```

| 命令 | 作用 |
| --- | --- |
| `arsenal top` | SSH 全屏 5 标签终端看板（按 `l` 键实时切换中英文）。 |
| `arsenal progress` / `history` | 纯文本进度条、待解决阻塞项与 `v0 -> vk` 大版本演进记录。 |
| `arsenal serve` | 默认仅监听 `127.0.0.1` 并带 192 位随机令牌保护的本地网页看板（配合 SSH 端口转发）。 |
| `arsenal chat` / `steer` | 终端交互式总控台与运行时引导（`--pause`、`--guidance`、`--executor`）。 |

## 编程智能体插件与规范化仓库结构

除独立命令行外，内置的 6 项科研技能（`paper-rigor`、`academic-writing`、`paper-workbench`、`peer-anchor`、`code-release`、`paper-arsenal`）可直接接入 Claude Code、Codex 等智能体：

```sh
# Claude Code:
#   /plugin marketplace add ChaoanLi/PaperArsenal
#   /plugin install paper-arsenal@paper-arsenal

# Codex（在本地仓库目录执行）:
codex plugin marketplace add . && codex plugin add paper-arsenal@paper-arsenal

# 通用 skills CLI:
npx skills add ChaoanLi/PaperArsenal
```

仓库遵循 PyPA 标准 `src/` 目录规范：
- `src/paper_arsenal/` — 零依赖核心 Python 包（`radar`、`scholar`、`formal`、`craft`、`visuals`、`lifecycle`、`autopilot`、`submission`、`company`、`hpc`）。
- `skills/` — 6 项内置智能体技能的单一真源目录。
- `examples/simulation-demo/` — 支撑 `arsenal check --demo` 的完整可复现蒙特卡洛论文与实验数据。
- `docs/` 与 `tests/` — 详细参考文档及 300+ 项确定性单元、对抗与打包测试。

## 局限说明

- 自动核验能大幅拦截数据、引文、形式化推导与排版硬伤，但研究实质创新、领域文献完整度与最终双盲检查仍需作者亲自把关。
- `--online` 与 `--continuous` 模式仅在显式开启时访问公开学术 API、调用已配置模型或提交 Slurm 作业；启动长循环前请设置 `--max-agent-calls` 与 `--max-gpu-hours` 预算上限。
- 刊会契合度、修订评分与冻结对照组同行胜率（需 $\ge 6$ 篇对照论文，思路参考 [P-Accept](https://github.com/mikutyan4/P-Accept)）均为相对比较辅助指标，不代表实际录用概率预测。

[实测检出基准 (`RESULTS.md`)](RESULTS.md) · [智能体设置](AGENT_GUIDE.md) · [科研方法手册](docs/SUPERVISOR_PLAYBOOK.md) · [命令行参考](docs/CLI_REFERENCE.md) · [Slurm 部署](docs/HPC_DEPLOYMENT.md) · [系统架构](docs/COMPANY_ARCHITECTURE.md) · [能力清单](CAPABILITIES.md) · [引用信息](CITATION.cff) · [MIT 许可](LICENSE)
