<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-zh-light.svg">
  <img alt="PaperArsenal — LaTeX 手稿数字溯源、同刊文风校准与超算科研工作流" src="docs/assets/hero-zh-light.svg" width="100%">
</picture>

<br/>

**[在线 `.tex` 手稿对账器](https://chaoanli.com/PaperArsenal/)** · **[Agent 接入协议 (`AGENT_GUIDE.md`)](AGENT_GUIDE.md)** · **[完整命令手册](docs/CLI_REFERENCE.md)** · **[36 项能力契约 (`CAPABILITIES.md`)](CAPABILITIES.md)** · **[English (`README.md`)](README.md)**

[![CI](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml)

</div>

---

**PaperArsenal** 是一套**零第三方 Python 依赖**的学术论文核验、改稿演进与超算科研管理工具，主要面向**数学、统计学、运筹优化与机器学习**手稿，原生兼容 **Windows、macOS、Linux 与 Slurm 超算集群**。

用 AI 辅助写代码和顺稿子很快，但常会留下隐蔽硬伤：把 `6.34%` 悄悄进位成 `6.4%`、把 `190/200` 算成 `94.8%`、把一页半的引言切成七个 `\paragraph{Why...}` 粗体小标题、在摘要里塞满正文才定义的数学符号，或是引用了原文根本没证过的结论。PaperArsenal 从日常实际使用出发做了三件事：

- **原稿与数据 100% 零改动保护**：`.arsenal/` 与 `.foundry/` 之外的所有原始文件每步均校验 SHA-256 目录树哈希；改稿与补充实验只在隔离 Git 分支内演进——换序双盲评审胜出才晋升，退化自动回滚。
- **不刷冗长日志，一眼看懂进度与大版本提升**：没人想翻几百行运行日志。通过 `arsenal progress --lang zh` 或 `arsenal top --lang zh`，直接回答最关心的四个问题：**当前完成度到百分之多少（`0–100%`）、离可投稿还差哪几步、预估接收率 `P(Accept)` 提升了多少、每个大版本（`v0 → v1 → v2`）具体改了什么与怎么验证的**（自动折叠被拦截回滚的废案）。
- **中英文界面严格单语隔离**：支持 `--lang zh`（纯中文）与 `--lang en`（纯英文），在 `arsenal top` 终端看板内按 `l` 键或网页端一键切换，绝不中英混杂。

---

## 30 秒快速上手

### 方式一：命令行一键安装（仅需 `Python 3.10+` 标准库，0 第三方依赖）

```bash
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal init --apply-symlinks    # 自动挂载全部 6 个专业技能

# 进入任意论文目录：零参数只读体检 + 生成离线双栏 HTML 审阅台
cd /path/to/your/paper
arsenal check --lang zh

# 锁定 v0 原稿快照，追踪完成度 %、预估接收率 P(Accept) 曲线与大版本记录
arsenal register
arsenal progress --lang zh
arsenal top --lang zh
```

### 方式二：把一条链接丢给 Agent 自动对话对齐

在本地或超算上，直接把下面两句话发给 **Claude Code**、**Codex**、**Antigravity** 或 **Cursor**：

```text
请先阅读 https://github.com/ChaoanLi/PaperArsenal 中的 AGENT_GUIDE.md，在不改动我任何现有文件的前提下，
自动探测我当前的环境与课题目录，并通过几个简短问题帮我对齐工作流。
```

*(也可以无需安装任何软件，直接打开浏览器本地运行的 **[在线 `.tex` 手稿对账器](https://chaoanli.com/PaperArsenal/)** 拖入草稿即刻体验，手稿零上传。)*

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
| `arsenal progress --lang zh` | 快速查看进展与历史 | 投稿完成度进度条、**距可投稿还差哪几步**、`P(Accept)` 变化曲线，以及干净的 **`v0 → v1 → v2` 大版本改稿摘要**（自动隐藏回滚废案） |
| `arsenal top --lang zh` | 超算 SSH / `tmux` / PowerShell | 零依赖全屏五标签看板（`[1–5]` 切标签、`[j/k]` 选课题、`[l]` 中英切换、`[q]` 退出） |
| `arsenal serve --lang zh` | VS Code Remote-SSH / 本地浏览器 | 严格绑定 `127.0.0.1:<用户专属端口>/?token=<192位密钥>`，在共享超算登录节点上与他人的会话完全隔离 |

---

## 代码级确定性核查清单（拒绝带病通关）

以下所有门禁均由确定性代码强制核查，并在每次提交时经跨平台 CI 检验（[`CAPABILITIES.md`](CAPABILITIES.md)）：

| 论文常见翻车点 | PaperArsenal 确定性核查机制 | 对应模块 |
|---|---|---|
| **误改原稿或污染原始数据目录** | `.arsenal/` 与 `.foundry/` 外全目录树前后 SHA-256 哈希锁死 | `foundry.autopilot.worktree` |
| **小数舍入漂移（`6.34%` 写成 `6.4%`）或比例算错（`190/200` 写成 `94.8%`）** | `Decimal` 精确回溯 JSON/CSV 实验产物 + `--shuffle-verify` 乱序独立复算 | `foundry.autopilot.engine` & `paper-rigor` |
| **二手转引（原文根本没证过该结论）或伪造 DOI** | 全文 SHA-256 文献库、原文原话+页码校验、一手文献溯源队列与 Crossref 核对 | `foundry.scholar.evidence_matrix` |
| **空头定理上界，或顺叙述时偷偷改动定理假设量词** | AST 安全数值上界代入器、Lean 4 `#print axioms` 对齐与定理数学式加密锁定 | `foundry.formal.lean_bridge` & `foundry.craft` |
| **AI 模板腔（满屏 `Why...` 小标题、连续设问、摘要堆砌未定义符号）** | 下载目标刊会 $K=5..10$ 篇已录用真论文 `.tex` 提取 23 维结构指纹逐项校准 | `foundry.canon.tex_fingerprint` & `academic-writing` |
| **Matplotlib Type-3 字体秒拒、发糊 PNG 折线图、色盲撞色、末页孤立单表** | LaTeX + PyMuPDF 字体/像素/Okabe-Ito 色觉安全双层扫描与末页浮动体检测 | `foundry.visuals.fig_lint` |
| **双盲包残留 `/scratch/用户名` 或论文与代码默认超参不一致** | 6 类超参一致性扫描、随机种子核查、R/pip/Julia 信任封装与双盲净室导出 | `foundry.submission.release` & `code-release` |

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
