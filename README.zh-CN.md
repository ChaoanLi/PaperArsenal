<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="PaperArsenal — Autonomous Research, Scientific Evidence, Narrative & Audit Loop" src="docs/assets/hero-light.svg" width="100%">
</picture>

<br/>

[![在线交互展示](https://img.shields.io/badge/Interactive_Showcase-GitHub_Pages-8E1B24?style=flat-square)](https://chaoanli.github.io/PaperArsenal/)
[![Agent 接入指南](https://img.shields.io/badge/丢链接即用-AGENT__GUIDE.md-101C32?style=flat-square)](AGENT_GUIDE.md)
[![内置六大技能](https://img.shields.io/badge/Unified_Skills-6_合_1_全内置-B8933A?style=flat-square)](#单仓内置六大专业科研技能无需额外克隆任何子库)
[![36 项门禁锁定](https://img.shields.io/badge/Verified_Capabilities-36_项_CI_硬校验-1F7A4C?style=flat-square)](CAPABILITIES.md)
[![CI](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/PaperArsenal/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-4B5873?style=flat-square)](LICENSE)

**[在线交互主页](https://chaoanli.github.io/PaperArsenal/)** · **[Agent 零死板接入协议 (`AGENT_GUIDE.md`)](AGENT_GUIDE.md)** · **[完整命令速查](docs/CLI_REFERENCE.md)** · **[36 项能力契约表 (`CAPABILITIES.md`)](CAPABILITIES.md)** · **[English (`README.md`)](README.md)**

</div>

---

**PaperArsenal**（**ARSENAL** — *Autonomous Research, Scientific Evidence, Narrative & Audit Loop*）是一套**零第三方 Python 依赖**的跨平台自主科研、学术叙事打磨与硬核真值审计系统，原生支持 **Windows、macOS、Linux 工作站与 Slurm 超算集群**，可同时协同调度 **Claude Code (Opus)**、**Codex (Astra)** 与 **Antigravity (Carbon)**。

市面上的 AI 科研工具往往走向两个极端：要么**幻觉频发**（编造引文、偷偷四舍五入改数字 `6.3% -> 6.4%`、满屏小标题与模板腔），要么**规则死板**（强迫特定目录结构与集群路径，一跑就把原项目搞乱）。**PaperArsenal** 将**「灵活的苏格拉底式对话对齐」**与**「写死在代码里的科学诚信铁律」**彻底解耦：

- **丢一个链接就能对齐，绝不强迫改目录**：把仓库链接丢给超算或电脑上的任意 Agent，Agent 自动只读探测操作系统、Slurm 分区、工具链与现有稿件阶段，最多提 **5 个带默认预填的贴心问题**，生成一屏对齐契约 `ALIGNMENT.md`（默认提供纯只读 `advise` 档，绝不触碰任何原文件）。
- **原稿与原始数据 100% 零改动锁死**：`.arsenal/` 与 `.foundry/` 之外的所有用户文件每轮前后均校验 SHA-256 目录树哈希；一切改稿、重画图与补实验均在隔离 Git 候选仓（`autoresearch`）内演进——换序双盲互审胜出才 `git commit` 晋升，变差或违规当场 `git reset --hard` 回退。
- **专为 SSH 终端打造的三栖实时观测**：彻底解决「超算 SSH 终端看不了 HTML」的痛点——终端内直接运行 **`arsenal top`** 即可打开全屏 5 标签实时看板（含 `results.tsv` 分数曲线 `▁▃▄▆▇█` 与彩色 Diff）；或运行 **`arsenal serve`** 启动带 **192 位随机 Token 保护**的 `127.0.0.1` 实时网页总控台（VS Code / Cursor Remote-SSH 自动一键转发，且对同一登录节点上的其他超算用户完全隔离）。

---

## 把一条链接丢给 Agent（60 秒零门槛上手，无需改目录）

无论是在超算登录节点还是本地 Windows / Mac 上，只需把下面两行话复制给你的 AI Agent（**Claude Code**、**Codex**、**Antigravity** 或 **Cursor**）：

```text
请先阅读 https://github.com/ChaoanLi/PaperArsenal 中的 AGENT_GUIDE.md，在不改动我任何现有文件的前提下，
自动探测我当前的环境与课题目录，并通过简短提问帮我完成项目规划与 PaperArsenal 套件对齐。
```

Agent 会按 [`AGENT_GUIDE.md`](AGENT_GUIDE.md) 自动执行五步协议：
1. 无损安装 `paper-arsenal`（纯 Python 3.10+ 标准库，**0 第三方 pip 依赖**，绝不污染超算 `$HOME` 配额）并自动挂载全部 6 个专业技能；
2. 执行 `arsenal align --dir . --discover --json`（100% 只读）自动识别操作系统、Slurm 队列、GPU、LaTeX/R/Julia/Lean 环境与课题文稿；
3. 用自然中文向你确认最多 **5 个预填问题**（纳管课题与近期目标、目标期刊/顶会、欣赏的文风标杆论文、自动化档位 `advise` 只读顾问 / `copilot` 协同候选 / `overnight` 预算内全闭环自主推进、严禁触碰的保护边界），落盘 `.arsenal/ALIGNMENT.md`。

---

## 三栖实时观测系统：SSH 终端、VS Code 转发与离线 HTML 无缝切换

<div align="center">
  <img src="docs/assets/arsenal-top-preview.svg" alt="arsenal top SSH 终端五标签实时科研看板" width="100%">
</div>

| 观测入口 | 启动命令 | 最佳适用场景 | 核心体验 |
|---|---|---|---|
| **5 标签全屏终端看板** | `arsenal top` | 纯 SSH 终端、`tmux`、Windows PowerShell | 零外部依赖；键盘 `[1-5]` 切换总览门禁、`results.tsv` 晋升曲线（`▁▃▄▆▇█`）、`ARIS` 审稿弱点追踪、彩色 `v0 -> incumbent` Diff 与 `squeue` 作业 |
| **滚动流式监控** | `arsenal watch` | `tmux` 分屏常驻、Slurm 日志追踪 | 不清屏追加输出各课题晋升进度，支持 `--once` 与 `--ascii` |
| **Token 保护实时网页桥** | `arsenal serve` | VS Code / Cursor Remote-SSH 或本地浏览器 | 默认仅绑定 `127.0.0.1` + 按用户名哈希分配独立端口（`8700..8949`）+ 强制校验 **192-bit `?token=...`**，防止超算共享登录节点他人窥探 |
| **单文件离线对照门户** | `arsenal check` / `arsenal portal` | 合作者离线审阅与版本对照 | 单文件内嵌 KaTeX 公式渲染的双栏改稿对照卡片（`aw.review/2`）、修改理由、回应信与 5 分钟复盘页 |

---

## 全闭环自主进化架构（`autoresearch` × `ARIS` × 确定性真值门禁）

PaperArsenal 深度融合 **`karpathy/autoresearch`**（Git 隔离分支晋升/回退与 `results.tsv` 实验账本）、**`ARIS`**（`REVIEW_STATE.json` 跨模型多轮追责互审）与 **36 项确定性科研门禁**：

```mermaid
flowchart LR
    A["苏格拉底式对齐<br/>(ALIGNMENT.md + v0 哈希锁)"] --> B["工作区执行智能体<br/>(隔离 Git Worktree 改稿/画图/补实验)"]
    B --> C["6 大确定性真值门禁<br/>(小数精度/引文原文/定理锁定/PDF像素)"]
    C -- "拦截项 > 0 (HOLD)" --> D["自动转为最高优修复任务<br/>+ git reset --hard"]
    D --> B
    C -- "0 硬伤" --> E["两家异构只读盲审裁判<br/>(A/B 与 B/A 交换顺序双盲对决)"]
    E -- "双向一致胜出" --> F["git commit (keep) 晋升主干<br/>更新 results.tsv 与终端看板"]
    E -- "打平或退化" --> D
    F --> G["双盲净室投稿包<br/>与五段式复盘简报"]
```

---

## 每一句结论都必须有据可查（PaperArsenal 绝不放行的七类学术硬伤）

自动化档位决定 Agent 可以*尝试执行什么*，但写死在代码里的确定性门禁决定系统*绝不允许什么带病通关*（全部绑定在 [`CAPABILITIES.md`](CAPABILITIES.md) 并由 CI 每次提交自动核验）：

| 真实论文常见翻车点 | PaperArsenal 代码级硬门禁 | 对应模块 |
|---|---|---|
| **误改原稿或污染原始数据目录** | `.arsenal/` 与 `.foundry/` 外全目录树前后 SHA-256 校验，零原地覆盖 | `foundry.autopilot.worktree` (`P-30`, `P-33`) |
| **小数四舍五入漂移（`6.34%` 写成 `6.4%`）或统计分母口径错位** | `Decimal` 精确溯源核对 JSON/CSV 产物 + `--shuffle-verify` 打乱输入顺序独立复算 | `foundry.autopilot.engine` & `paper-rigor` (`P-30`, `P-31`) |
| **编造文献、“论文真但没说过这话”、二手转引或乱挂 19 世纪古董常识引用** | Cardiff 六文件证据库、原文原话+页码硬核对、`PRIMARY_SOURCE_REQUIRED` 溯源队列与 DOI 校验 | `foundry.scholar.evidence_matrix` (`P-16`..`P-19`, `P-25`) |
| **空头定理（代入 $n=1000$ 上界比 1 还大）或改叙述时偷偷弱化/夸大定理条件** | AST 安全数值上界代入器、Lean 4 `#print axioms` 对齐校验与定理数学表达式加密锁 | `foundry.formal.lean_bridge` & `foundry.craft` (`P-06`, `P-20`, `P-28`) |
| **一眼 AI 模板味（摘要塞未定义公式、满篇 `Why...` 小标题与连续设问）** | 先下载同刊 $K=5..10$ 篇真论文 `.tex` 提取 23 维结构指纹，结合陶哲轩 / Z-Lab / 何恺明规范 | `foundry.canon.tex_fingerprint` & `academic-writing` (`P-01`..`P-09`) |
| **Matplotlib Type-3 字体秒拒、折线图存发糊 PNG、色盲撞色、末页孤立单表** | LaTeX + PyMuPDF 字体/DPI/Okabe-Ito 色盲安全双层扫描与 PDF 末页孤立浮动体检测 | `foundry.visuals.fig_lint` & `foundry.craft` (`P-21`, `P-22`, `P-27`) |
| **双盲包残留 `/scratch/用户名`、论文与代码默认超参不一致、`except: pass` 吞报错** | 6 类核心超参一致性核对、AST 静默假数据回退拦截与净室匿名导出器 | `foundry.submission.release` & `code-release` (`P-13`, `P-23`) |

---

## 单仓内置六大专业科研技能（无需额外克隆任何子库）

原 `academic-writing` 四技能套件与 `peer-anchor` 现已**100% 统一整合进 `ChaoanLi/PaperArsenal` 单一旗舰仓库**：

| 内置技能 | 路径 | 核心职责 |
|---|---|---|
| **`paper-arsenal`** | [`skills/paper-arsenal/`](skills/paper-arsenal/SKILL.md) | 苏格拉底对齐总控、`autoresearch` + `ARIS` 自主科研循环、Cardiff 文献证据库、Lean 4 校验与超算配额管家 |
| **`academic-writing`** | [`skills/academic-writing/`](skills/academic-writing/SKILL.md) | 去 AI 腔数学/统计/机器学习学术写作、同刊 `.tex` 指纹校准与 L0–L5 单调棘轮 |
| **`paper-workbench`** | [`skills/paper-workbench/`](skills/paper-workbench/SKILL.md) | 单文件离线 KaTeX 双栏改稿对比与审稿回复工作台（`aw.review/2`）、精确哈希打补丁与 `latexdiff` |
| **`paper-rigor`** | [`skills/paper-rigor/`](skills/paper-rigor/SKILL.md) | `Decimal` 精确数值溯源与实证因果识别设计（`did` / `iv` / `rdd` / `rct` / `observational`）核查 |
| **`code-release`** | [`skills/code-release/`](skills/code-release/SKILL.md) | 随机种子锁定、论文-代码超参对齐、R / pip / Julia 多语言信任封装与双盲净室洗包 |
| **`peer-anchor`** | [`skills/peer-anchor/`](skills/peer-anchor/SKILL.md) | 同刊 $K=10$ 篇真论文双盲定位、刊会品味卡、TPMS 分稿预演与 `v0` vs `Overhaul` 双盲晋升门 |

---

## 三行快速安装（Windows / macOS / Linux / Slurm 超算通用）

仅需 **Python 3.10+**（零第三方运行时依赖）：

```bash
# 一行命令直接安装（零第三方依赖，亦可 git clone 后 pip install -e ./PaperArsenal）
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal init --apply-symlinks    # 自动向 ~/.agents/skills、~/.claude/skills、~/.codex/skills 挂载全部 6 项技能

# 进入任意论文目录，零参数一键生成只读体检报告与离线 HTML 双栏对照台
cd /path/to/your/paper
arsenal check

# 或对齐多课题工作区并打开 5 标签终端实时看板（直接输入 `arsenal` 可进入双语对话总控台）
arsenal align
arsenal top
```

也支持通过 **Claude Code / Codex 插件市场**一键安装：

```bash
/plugin marketplace add ChaoanLi/PaperArsenal
/plugin install paper-arsenal@paper-arsenal
```

---

## 引用（Citation）

```bibtex
@software{li2026paperarsenal,
  author  = {Li, Chaoan},
  title   = {{PaperArsenal}: Autonomous Research, Scientific Evidence, Narrative and Audit Loop},
  year    = {2026},
  version = {2.1.0},
  url     = {https://github.com/ChaoanLi/PaperArsenal}
}
```

## 开源许可与致谢

本项目基于 [MIT License](LICENSE) 开源。
*项目命名致敬作者最喜爱的足球俱乐部；PaperArsenal 为独立学术开源研究工具，与阿森纳足球俱乐部（Arsenal FC）无任何商业或官方关联。*
