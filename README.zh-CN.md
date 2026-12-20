<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-zh-light.svg">
  <img alt="PaperArsenal — LaTeX 手稿数字溯源、同刊文风校准与超算科研工作流" src="docs/assets/hero-zh-light.svg" width="100%">
</picture>

<br/>

**[在线 `.tex` 论文核查工具](https://chaoanli.com/PaperArsenal/?lang=zh)** · **[Agent 接入协议 (`AGENT_GUIDE.md`)](AGENT_GUIDE.md)** · **[五级信息权重与自主恢复 (`AUTHORITY_HIERARCHY`)](docs/AUTHORITY_HIERARCHY.md)** · **[十支柱方法论 (`DESIGN_PLAYBOOK`)](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md)** · **[命令手册](docs/CLI_REFERENCE.md)** · **[能力契约](CAPABILITIES.md)** · **[English (`README.md`)](README.md)**

[![CI](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml)

</div>

---

**PaperArsenal**（**A**utonomous **R**esearch, **S**cientific **E**vidence, **N**arrative & **A**udit **L**oop）是一套**零第三方 Python 依赖**的学术论文核验、改稿演进与超算科研管理工具，主要面向**数学、统计学、运筹优化与机器学习**手稿，原生兼容 **Windows、macOS、Linux 与 Slurm 超算集群**。

用 AI 辅助写代码和顺稿子很快，但常会留下隐蔽硬伤：把 `6.34%` 悄悄进位成 `6.4%`、把 `190/200` 算成 `94.8%`、把一页半的引言切成七个 `\paragraph{Why...}` 粗体小标题、在摘要里塞满正文才定义的数学符号，或是引用了原文根本没证过的结论。PaperArsenal 从日常实际使用出发做了三件事：

- **原稿与数据 100% 零改动保护**：`.arsenal/` 与 `.foundry/` 之外的所有原始文件每步均校验 SHA-256 目录树哈希；改稿与补充实验只在隔离 Git 分支内演进——换序双盲评审胜出才晋升，退化自动回滚。
- **不刷冗长日志，一眼看懂进度与大版本提升**：没人想翻几百行运行日志。通过 `arsenal progress --lang zh` 或 `arsenal top --lang zh`，直接回答最关心的四个问题：**当前完成度到百分之多少（`0–100%`）、离可投稿还差哪几步、预估接收率 `P(Accept)` 提升了多少、每个大版本（`v0 → v1 → v2`）具体改了什么与怎么验证的**（自动折叠被拦截回滚的废案）。
- **纯英文专业文档与自然学术中文双模**：主文档与 `--lang en` 保持 100% 纯正英文规范；`--lang zh` 采用符合科研习惯的自然中文表达，保留 `P(Accept)`、`Lean 4`、`Overleaf`、`Related Work`、`Rebuttal`、`booktabs` 等通用英文术语，在 `arsenal top` 内按 `l` 键或网页右上角即可切换。

---

## 30 秒快速上手

### 方式一：命令行一键安装（仅需 `Python 3.10+` 标准库，0 第三方依赖）

```bash
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal init --apply-symlinks    # 自动挂载全部 6 个专业技能

# 进入任意论文目录：零参数只读体检 + 生成离线双栏 HTML 审阅台
cd /path/to/your/paper
arsenal check --lang zh

# 锁定 v0 原稿快照，追踪准备进度 %、P(Accept) 曲线、预估剩余时间 (ETA) 与大版本记录
arsenal register
arsenal progress --lang zh
arsenal top --lang zh              # 或运行 arsenal top --demo --lang zh 直接体验四课题完整演示看板

# 提取 LaTeX 定理生成 Lean 4 形式化蓝图，以及日常 Git / Overleaf / $SCRATCH 备份安全巡检
arsenal formal scaffold paper/main.tex --out-dir formal
arsenal git status --lang zh
arsenal git sync-overleaf . --out ../overleaf_bundle
```

### 方式二：把一条链接丢给 Agent 自动对话对齐

在本地或超算上，直接把下面两句话发给 **Claude Code**、**Codex**、**Antigravity** 或 **Cursor**：

```text
请先阅读 https://github.com/ChaoanLi/PaperArsenal 中的 AGENT_GUIDE.md，在不改动我任何现有文件的前提下，
自动探测我当前的环境与课题目录，并通过几个简短问题帮我对齐工作流。
```

*(也可以无需安装任何软件，直接打开浏览器本地运行的 **[在线 `.tex` 论文核查工具](https://chaoanli.com/PaperArsenal/)** 拖入草稿即刻体验，手稿零上传。)*

---

## 一眼看清完成度、`P(Accept)` 爬升与大版本演进（原生适配超算 SSH）

纯 SSH 终端很难查看 HTML 报告，而在多人共享的 Slurm 登录节点随便开网页端口又容易被同节点用户访问。PaperArsenal 提供纯终端五标签看板（`arsenal top`）、极简进度摘要（`arsenal progress`）与 192 位随机 Token 隔离的本地网页桥（`arsenal serve`）：

<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/arsenal-top-preview-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/arsenal-top-preview-zh.svg">
  <img src="docs/assets/arsenal-top-preview-zh.svg" alt="arsenal top 中文看板：展示完成度百分比、P(Accept) 接收率爬升与 v0 到 v3 大版本改稿摘要" width="100%">
</picture>
</div>

| 常用命令 | 适用场景 | 呈现的核心信息 |
|---|---|---|
| `arsenal check --lang zh` | 单篇草稿即刻体检 | 自动推断目标刊会，输出当前完成度 `%`、预估接收率 `P(Accept)`、优先必改项，并生成单文件双栏公式对比 `workbench.html` |
| `arsenal progress --lang zh` | 快速查看进展、ETA 与历史 | 投稿准备进度条、**预计剩余时间 (`ETA`)**、**距可投稿还差哪几步**、`P(Accept)` 变化，以及 **`v0 → v1 → v2` 主要版本修改摘要**（自动折叠回滚尝试） |
| `arsenal top --lang zh` | 超算 SSH / `tmux` / PowerShell | 零配置预览当前论文目录（无需先注册）或 `--demo` 演示数据；上方预览 SVG 由真实 `render_tui_frame()` 输出直接导出，与终端实际显示 100% 一致 |
| `arsenal serve --lang zh` | VS Code Remote-SSH / 本地浏览器 | 绑定 `127.0.0.1:<专属端口>/?token=<192位密钥>`，在共享超算登录节点上与他人的会话完全隔离 |
| `arsenal formal scaffold` / `check-lean` | Lean 4 形式化数学验证 | 自动提取 LaTeX 假设、引理与定理生成 `leanblueprint` + `@[megatheorem]` Lean 4 工程，执行 `#print axioms`（拦截 `sorryAx`）与量词对齐检查 |
| `arsenal git status` / `sync-overleaf` | Git、Overleaf 与 `$SCRATCH` 代码管理 | 检查未推送至远端的 `$SCRATCH` 提交与双盲仓库泄密风险、写入 `.git/info/exclude` 人机隔离规则、导出 `<20 MB` 纯净 Overleaf 手稿树，并在快照保护下合入候选改稿 |

---

## 代码级确定性核查清单（拒绝带病通关）

以下所有门禁均由确定性代码强制核查，并在每次提交时经跨平台 CI 检验（[`CAPABILITIES.md`](CAPABILITIES.md)）：

| 论文常见翻车点 | PaperArsenal 确定性核查机制 | 对应模块 |
|---|---|---|
| **误改原稿或污染原始数据目录** | `.arsenal/` 与 `.foundry/` 外全目录树前后 SHA-256 哈希锁死 | `foundry.autopilot.worktree` |
| **小数舍入漂移（`6.34%` 写成 `6.4%`）或比例算错（`190/200` 写成 `94.8%`）** | `Decimal` 精确回溯 JSON/CSV 实验产物 + `--shuffle-verify` 乱序独立复算 | `foundry.autopilot.engine` & `paper-rigor` |
| **二手转引（原文根本没证过该结论）或伪造 DOI** | 全文 SHA-256 文献库、原文原话+页码校验、一手文献溯源队列与 Crossref 核对 | `foundry.scholar.evidence_matrix` |
| **平凡定理上界，或顺叙述时偷偷改动定理假设量词** | AST 安全非平凡数值界代入器、Lean 4 `#print axioms` 对齐与定理数学式加密锁定 | `foundry.formal.lean_bridge` & `foundry.craft` |
| **AI 模板腔（满屏 `Why...` 小标题、连续设问、摘要堆砌未定义符号）** | 下载目标刊会 $K=5..10$ 篇已录用真论文 `.tex` 提取 23 维结构指纹逐项校准 | `foundry.canon.tex_fingerprint` & `academic-writing` |
| **Matplotlib Type-3 字体秒拒、发糊 PNG 折线图、色盲撞色、末页孤立单表** | LaTeX + PyMuPDF 字体/像素/Okabe-Ito 色觉安全双层扫描与末页浮动体检测 | `foundry.visuals.fig_lint` |
| **双盲包残留 `/scratch/用户名` 或论文与代码默认超参不一致** | 6 类超参一致性扫描、随机种子核查、R/pip/Julia 信任封装与双盲净室导出 | `foundry.submission.release` & `code-release` |

---

## 站在巨人的肩膀上：十支柱学术规范、写作与图表指南、开源项目及方法来源

PaperArsenal 将数学统计与计算机领域公认的写作建议、图表规范、仓库管理标准及主流自主科研仓库沉淀为可执行的代码检查（每一环节对应的 3–5 个成熟方案详见 [`docs/DESIGN_PLAYBOOK_AND_REFERENCES.md`](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md)）：

| 科研环节（十大支柱） | 吸收与致敬的经典指南、论文及开源项目（每项 3–5 个成熟方案） | 对应命令入口 |
|---|---|---|
| **1. 选题品味与一页纸归约测试** | Hamming (*You and Your Research*)、Uri Alon、Lipton & Steinhardt、[`HKUSTDial/Supervisor-Skills`](https://github.com/HKUSTDial/Supervisor-Skills)、[`ScientistTwo`](https://scientist-two.github.io/)、[`Panniantong/Agent-Reach`](https://github.com/Panniantong/Agent-Reach) | `arsenal pitch` |
| **2. 文献协议与 100% 全文核验库** | PRISMA 2020、Cochrane Handbook、Cardiff 六文件证据协议、Codex 跨课题持久 `litdb.sqlite`、[`google-gemini/demolab`](https://github.com/google-gemini/demolab/tree/main/skills/deep-research)、Zotero 7 / Better BibTeX / [`rebiber`](https://github.com/yuchenlin/rebiber) | `arsenal lit`, `arsenal cite` |
| **3. 形式化数学与 Lean 4 校验** | Patrick Massot [`leanblueprint`](https://github.com/PatrickMassot/leanblueprint)、Google DeepMind [`formal-papers`](https://github.com/google-deepmind/formal-papers) (`@[megatheorem]`)、[`mathlib4`](https://github.com/leanprover-community/mathlib4)、[`LeanArchitect`](https://github.com/hanwenzhu/LeanArchitect) | `arsenal formal scaffold`, `check-lean`, `check-bound` |
| **4. 实证因果识别与模拟复算** | [`brycewang-stanford/Auto-Empirical-Research-Skills`](https://github.com/brycewang-stanford/Auto-Empirical-Research-Skills) (DID/IV/RDD/RCT)、Morris et al. (2019 ADEMP)、Dwork Reusable Holdout、[`google-research/rliable`](https://github.com/google-research/rliable) | `arsenal check --design ...` |
| **5. 学术叙述与同刊 `.tex` 校准** | Terence Tao (*On Writing*)、Knuth–Larrabee–Roberts、Halmos、Higham (*SIAM*)、Gopen & Swan、Simon Peyton Jones、Princeton [`zlab-princeton-internal/writing-guide`](https://github.com/zlab-princeton-internal/writing-guide) | `arsenal calibrate-tex`, `arsenal craft` |
| **6. 两层图表规范与色觉/字体扫描** | Princeton [`zlab-princeton-internal/figure-guide`](https://github.com/zlab-princeton-internal/figure-guide)、何恺明 MAE `booktabs`+`siunitx` 表格语法、Claus Wilke、Rougier、Okabe-Ito 色盲安全配色、[`tueplots`](https://github.com/pnkraemer/tueplots)、[`SciencePlots`](https://github.com/garrettj403/SciencePlots) | `arsenal table-compile`, `arsenal fig-lint` |
| **7. 五态生命周期大改与 R&R 审阅台** | Belcher & Cayley 逆向提纲、Whitesides、Noble (*10 Simple Rules for R&R*)、CTAN `latexdiff` & `thmtools`、LLVM/`betterer` `L0–L5` 防退化棘轮 | `arsenal archive`, `arsenal lifecycle`, `arsenal revise` |
| **8. 投稿定位、分稿预演与 `P(Accept)`** | [`mikutyan4/P-Accept`](https://github.com/mikutyan4/P-Accept)、OpenReview Expertise / TPMS / SPECTER 路由、[`zch6a/submit-check`](https://github.com/zch6a/submit-check)、Haque & Ginsparg arXiv `14:01 ET` 提交窗口 | `arsenal progress`, `arsenal submission` |
| **9. Git、Overleaf 同步与双盲发布** | Overleaf Git 同步规范、Patrick Mineault ([*Good Research Code*](https://goodresearch.dev/))、NeurIPS 代码完整性清单、Wickham *R Packages* (JASA AER)、[`arxiv-latex-cleaner`](https://github.com/google-research/arxiv-latex-cleaner)、Nerfies 项目主页 | `arsenal git`, `arsenal submission export-release` |
| **10. 长线防失忆闭环与超算 SSH 观测** | [`karpathy/autoresearch`](https://github.com/karpathy/autoresearch)、[`wanshuiyin/Auto-claude-code-research-in-sleep`](https://github.com/wanshuiyin/auto-claude-code-research-in-sleep) (`ARIS`)、Anthropic 长程 Agent 架构、[`steveyegge/beads`](https://github.com/steveyegge/beads)、[`marimo`](https://github.com/marimo-team/marimo)、Patrick Winston 汇报结构 | `arsenal autopilot`, `arsenal top`, `arsenal serve`, `arsenal brief` |

---

## 单仓内置六大专业科研技能

| 内置技能 | 路径 | 职责说明 |
|---|---|---|
| **`paper-arsenal`** | [`skills/paper-arsenal/`](skills/paper-arsenal/SKILL.md) | 环境对齐、隔离 Git 改稿循环、完成度与 `P(Accept)` 追踪、全文文献库与超算配额工具 |
| **`academic-writing`** | [`skills/academic-writing/`](skills/academic-writing/SKILL.md) | 去 AI 腔数学/统计/ML 学术写作、同刊 `.tex` 指纹校准与 L0–L5 单调质量棘轮 |
| **`paper-workbench`** | [`skills/paper-workbench/`](skills/paper-workbench/SKILL.md) | 单文件离线 KaTeX 双栏对比审阅台（`workbench.html`）、精确上下文补丁与 `latexdiff` |
| **`paper-rigor`** | [`skills/paper-rigor/`](skills/paper-rigor/SKILL.md) | `Decimal` 实验数值溯源与实证因果识别设计（`did` / `iv` / `rdd` / `rct` / `observational`）核查 |
| **`code-release`** | [`skills/code-release/`](skills/code-release/SKILL.md) | 随机种子锁定、论文-代码超参对齐、R / pip / Julia 多语言封装与双盲净室洗包 |
| **`peer-anchor`** | [`skills/peer-anchor/`](skills/peer-anchor/SKILL.md) | 同刊 $K=10$ 篇真论文双盲对照定位、刊会口味画像、分稿预演与 `v0` vs 新稿晋升门 |

支持 Claude Code 插件市场直接安装：

```bash
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

---

## 引用（Citation）

```bibtex
@software{li2026paperarsenal,
  author  = {Li, Chaoan},
  title   = {{PaperArsenal}: LaTeX Manuscript Verification and Research Workflow Suite},
  year    = {2026},
  version = {2.1.0},
  url     = {https://github.com/ChaoanLi/PaperArsenal}
}
```

## 开源许可

基于 [MIT License](LICENSE) 开源发布。
*项目命名致敬作者最喜爱的足球俱乐部；PaperArsenal 为独立学术开源工具，与阿森纳足球俱乐部（Arsenal FC）无商业或官方关联。*
