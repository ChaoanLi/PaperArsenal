# research-foundry（科研锻造台 `foundry`）

[![CI](https://github.com/ChaoanLi/research-foundry/actions/workflows/ci.yml/badge.svg)](https://github.com/ChaoanLi/research-foundry/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[English README](README.md) · [CI 强校验能力清单 (`CAPABILITIES.md`)](CAPABILITIES.md) · [智能体工作流协议 (`AGENTS.md`)](AGENTS.md) · [博导实战手册](handbook/SUPERVISOR_PLAYBOOK.md) · [生命周期破立大改手册](docs/LIFECYCLE_OVERHAUL_PLAYBOOK.md) · [L0–L5 六层单调棘轮](docs/LAYERED_WRITING_CONSTRAINTS.md) · [完整设计心法与资料库](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md) · [超算部署指南](docs/HPC_DEPLOYMENT.md)

`research-foundry`（终端直接输入 `foundry`）是一套**六合一全内置（All-in-One）的自主科研对话终端、三模型盲审互搏与顶刊论文锻造主机**。

**`v1.0.0` 已将全部 6 项核心技能物理内嵌于本仓库与安装包中**（`research-foundry`、`academic-writing`、`paper-workbench`、`paper-rigor`、`code-release`、`peer-anchor` —— 单仓克隆即完整闭环，零第三方 Python 强依赖，再也不会因缺兄弟仓库而漏跑校验）。在超算或本地终端直接输入 **`foundry`**，即可打开**中英双语交互式总控台**：无需手动分别调用三个外部 Agent，每次对话与后台常驻巡航（`/daemon start`，断掉 SSH 照常持续推进）都自动绑定 SQLite **10 项全流程质量清单（`C0`–`C9`）**，杜绝上下文压缩失忆，且**100% 锁死原稿零修改**（所有候选初稿、章节合并与补充材料 5 入口证明导航、数学减负方案、三模型圆桌盲评与离线阅读门户统一落入 `.foundry/candidates/`）。

---

## 两大元架构铁律：专治 AI 长线科研的“忘事偷懒”与“过度防御怪文”

1. **外部契约与冷启动任务珠（`foundry beads` + `foundry run`）—— 彻底根治长线失忆与跳步偷懒**
   - 融合 Anthropic 长程智能体契约、`Beads`（SQLite + JSONL 依赖图任务队列）与分波次 `ExecPlans`：所有需求写进执行者**无权删改**的契约表，拆成无需任何历史聊天上下文即可冷启动的原子任务珠（**Work Bead**）；干活的模型**无权自己打钩结项**，必须经独立校验器核验产物与哈希后才放行。
2. **反古德哈特双层治理（`foundry.agents.editorial` + `foundry.canon`）—— 拒绝“为了过门禁写出人类不写的怪胎”**
   - **只留 6 道无法作弊的硬真值门禁**：① 正文数字与代码产物 100% 溯源对齐；② 密封测试集只准开封一次；③ 每处引用必有真全文与逐字原话匹配；④ 主定理代入实验参数非空头、Lean 4 无 `sorryAx`；⑤ PDF 零 Type-3 字体且字号/重叠过关；⑥ 双盲与开源包零路径/密钥泄露。
   - **L0–L5 六层单调棘轮与双边张力包络（`foundry ratchet` + [`docs/LAYERED_WRITING_CONSTRAINTS.md`](docs/LAYERED_WRITING_CONSTRAINTS.md)）**：借鉴 LLVM `PreservedAnalyses` 编译趟失效机制与 `betterer` 逐项单调防回退棘轮，将所有论文写作与改稿划分为严格有序的六层（`L0` 投递与合规契约 $\rightarrow$ `L1` 证据与单一定理量词锁 $\rightarrow$ `L2` 叙事脊梁与贡献前向锚点 $\rightarrow$ `L3` 数学符号/假设/定理自包含卫生 $\rightarrow$ `L4` 逐节叙述、图表与礼貌引用 $\rightarrow$ `L5` 合法缩页与交稿红线预检）。在第 $k$ 层改稿时，任何破坏 $<k$ 层已验证不变量（账本存于 `.foundry/ratchet.sqlite`，严格置于 Overleaf `paper/` 之外）、突破 `[下限, 上限]` 双侧张力包络（既防小标题/摘要公式用力过猛，又防全篇免责废话泛滥）或触发 `A -> B -> A` 乒乓震荡的修改都会被自动拦截。

---

## 核心功能全景（造论文与改稿主机居 C 位，超算护航作底座）

1. **Stage 0–1 · 大白话选题、经费、合作与“一页纸斩杀”雷达（`foundry pitch`）**
   - 联动 OpenAlex 引文增速、NSF Awards v1 与 NIH RePORTER v2 获批项目、合作者论文明确留下的开放局限，生成零黑话海尔迈耶立项卡；内置**“一页纸归约斩杀测试”**（防烧算力做换皮题）与顶会最新 Oral 标题去 AI 浮夸词诊断。
2. **四大接活入口 + Overleaf 零冲突四视图目录（`new` · `adopt` · `retarget` · `revise`）**
   - **4-View 物理隔离**：`.foundry/` 隐藏机器账本与淘汰墓地（主分支拦截 `*PLAN*.md`/`*NOTES*.md` 过程垃圾）；`<20 MB` 纯净 `paper/` 双向同步 Overleaf（人写 `sections/`，机器只写 `generated/numbers.tex` 数值宏与图表，零合并冲突）；`experiments/`；`deliveries/`。
   - 全覆盖：**从零开荒（`new`）**、**半成品接棒（`adopt`，先打只读快照，盘点孤儿数字与论文-代码超参漂移）**、**完稿换刊（`retarget`，清旧宏切圈子）**、**AE/审稿人返修（`revise`，按 `主编 > AE > 多审稿人共识 > 单一审稿人` 排序，自动标出审稿人矛盾项并做回复信双向承诺核验）**。
3. **Stage 2–4 · Slurm 多路赛马、三模型信息不对称盲审与 Lean 4 核验（`run` · `formal`）**
   - 内置基线 4 步排错铁律、路线 A（压力测试下跌 $>3.5\times$ 标准误 + 理论预测全新边界）、路线 B（难例切片增益集中 + $2\times 2$ 消融防 A+B 硬拼）及赛马总次数 $M$ 统计。
   - 为 Astra 构造**物理剥离 `.git` 与正文故事的纯数据/公式盲审沙箱**，盲审封存后才准唯一一次开封测试集；支持零 `eval()` 安全 AST 定理非空头验算与 Lean 4 `#print axioms` 零 `sorryAx` 校验。
4. **Stage 5a · 100% 原文文献金库、Zotero 同步与 `.bib` 编译（`foundry cite`）**
   - 自动按 arXiv ID / DOI 拉取 TeX 源码包（兼容 `.tar.gz` 与单文件 `.gz`）或 OA PDF 入 SHA-256 去重库 `vault/`（无公开版自动入 `rf-inbox` 卡住提醒，绝不看摘要瞎编）；自动处理 PDF 连字（`ﬁ`）与跨行断词核对 $\le 40$ 词原话；`rebiber` 式 arXiv 升正式版时**自动失效旧引文强制重验**；支持 `pyzotero` 写回笔记、反扫代码锁文件防漏引、抓古董常识凑数与 `\citep/\citet` 语病。
5. **Stage 5b · 何恺明式对比表编译器 + 两级像素/色觉图表体检（`table-compile` · `fig-lint`）**
   - 一键把实验 JSON 编译为 `booktabs` 标准表（固定 `\small`、`\tabcolsep=4.5pt`、禁用 `\resizebox`：上半区公平同预算对手 + 固定种子配对 Bootstrap 置信区间并列加粗 + 诚实保留边界输列；下半区 `black!65` 灰字放 Oracle 行；消融表用 `gray!12` 标默认行；支持 *OR* 表后置）。
   - 推荐最优图种（禁拿 0 起点柱状图画准确率/覆盖率），导出 `tueplots` 1:1 栏宽样式，并对编译后 PDF 实测 Type-3 字体、`<7.5 pt` 渲染小字、**文字框重叠碰撞**、墨水密度、**黑白打印灰阶亮度差 $\Delta L^* \ge 15$** 与 **Machado (2009) 红绿色盲区分度**。
6. **Stage 5c–6 · 投稿潜规则杠杆、交稿洗包与“20 分钟向老板讲透”汇报台（`submission` · `brief` · `ui`）**
   - 按年份区分各刊规矩的 **Rebuttal 预制弹药库**（如 CVPR 1 页禁补新数提前塞附录打预防针 vs ICML/JASA 热权重备战）、双盲自引扎堆暴露预警、Cover Letter 起草、保留 `verbatim` 的 **`arxiv-latex-cleaner` 注释清洗** + 美东 `14:01 ET` 黄金提交清单、多语言信任封装（*JASA* `R/Rcpp`、*ICML/CVPR* `Gradio`、*MS/OR* `Julia JuMP`）、`release.toml` 白名单全新建库导出与 Nerfies 项目主页生成。
   - 交付 5 幕离线交互式 **`briefing.html`**（6 项真值绿标、关假设看断链黑板、**本文最脆弱软肋 + $M$ 次淘汰墓地 + 三模型品味分歧备忘**、5 道审稿人夺命追问、$\le 3$ 项拍板清单）、15 分钟脱稿讲稿 **`chalk_talk.md`**，以及零长驻守护进程的 **`marimo` + 文件模式 `MLflow` 多项目总控台（`foundry ui`）**。
7. **底层超算护航 · 配额防爆、自接力 Slurm 调度与四档无损文件管家（`init` · `doctor` · `controller-job` · `slurm-plan` · `storage`）**
   - 死保 `$HOME`（`<1.5 GB / <2,500` 文件）把缓存导流 `$SCRATCH` 并自动备份账本；Slurm 数组预留 20% `MaxSubmitJobs` 余量、Startup 90% 算力熔断、挂载 Pyxis/Enroot `.sqfs` 与节点 `$TMPDIR`、48h 到点前 `USR1` 自动存断点续排；优先调用 Lustre `lfs find --lazy` 与 `rmlint` 零破坏整理旧目录并出带 14 天后悔箱的四档瘦身单。

---

## `30 秒 / 3 分钟 / 30 分钟` 快速上手与阶段路由表

```bash
git clone https://github.com/ChaoanLi/research-foundry.git && cd research-foundry && python -m pip install -e .
# 一键初始化缓存导流，并将内置的全部 6 项技能安全挂载到 ~/.agents/skills、~/.claude/skills、~/.codex/skills
foundry init --apply-symlinks

# 【最省心用法：直接打开终端对话总控台】无需手动调其他 Agent，直接中文对话 + 10 项清单防遗忘！
foundry
# 进终端后常用一行指令（`v2.0.0` `autoresearch` + `ARIS` 自主科研团队：发现问题 -> 改候选主干/重画图/写新实验提超算 -> 换序盲审晋升或 Git 秒级回退）：
#   /register /path/to/stats-repo --venue JASA --design auto
#   /register /path/to/camera-ready-repo --venue ICML --scope layout_only
#   /peers stats-repo                                   # 自动拉取同刊 arXiv TeX 真论文做 23 维结构校准
#   /backlog stats-repo                                 # 查看按研究价值(EV)排序的任务池与 HOLD 自愈重试单
#   /loop all --cycles 20                               # 前台全闭环迭代（自动消费 HOLD 意见复审晋升，变差自动回退）
#   /diff stats-repo                                    # 一键查看 v0 原稿 -> 当前最优候选主干完整改动 Diff
#   /daemon start --cycles 100 --max-calls 300          # 开启断线常驻全闭环团队（某项目等超算时其他项目继续推进）
#   /portal                                             # 一键生成离线单文件《多项目总控与候选稿对照阅读门户》HTML

# 【30 秒六合一全量体检】内置全部 6 项技能，在 paper/ 外直出交互式 workbench.html 与检查点报告
foundry harmonize --project-dir ./my-paper-repo --venue ICML --draft
# 草稿阶段加 --draft 暂缓 AI 披露检查；定稿时去掉 --draft 并保留 --ai-assisted。
# --design observational 指定档案观测研究（自动剔除 Related Work 里提到的前人随机实验干扰）。

# 【3 分钟章节架构、补充材料 5 入口证明导航 & 数学符号减负体检】
foundry craft structure ./my-paper-repo/paper/main.tex --supplement ./my-paper-repo/paper/supplement.tex --venue jasa --out-navigator ./navigator.tex
foundry craft math-diet ./my-paper-repo/paper/main.tex
foundry craft preserve-theorems ./before.tex ./after.tex

# 【30 分钟闭环造文】卡迪夫 6 文件持久文献库 + Lean/反伪数学 6 大雷区 + 何恺明式配对种子表 + 交稿预检与 20 分钟老板汇报包
foundry lit init-protocol --project-dir . --question "Finite-sample conformal risk control under covariate shift" --design theoretical
foundry cite fetch --key lei2018 --arxiv 1604.04173
foundry formal check-bound --expr "4 * sqrt((p * log(2/delta)) / n)" --params-json '{"n":2000,"p":15,"delta":0.05}'
foundry formal anti-mathiness paper/main.tex
foundry table-compile ./results/table1.json --venue jasa
foundry fig-lint --venue jasa --tex paper/main.tex --palette "#0072B2" "#D55E00" "#64748B"
foundry submission preflight paper/main.tex --venue ICML --ai-assisted
foundry brief --spec-json deliveries/spec.json --out-dir deliveries/final
```

| 科研阶段 | 解决的核心痛点 | 对应命令 |
|---|---|---|
| **0–1 · 选题与一页纸斩杀** | OpenAlex + NSF/NIH 经费风向、当年 Oral 真标题四分位检验、代数退化**一页纸斩杀** + 5D 创新度 | `foundry pitch` |
| **2 · 读博长线证据矩阵** | 卡迪夫 6 文件协议、二手引用强制追原始 PDF（`trace_queue.jsonl`）、“单篇范围 $\neq$ 全领域空白”防吹牛锁、无历史冷会话逐段核查、跨项目复用 `litdb.sqlite` | `foundry lit` · `foundry cite` |
| **3–4 · 形式化数学与盲审** | 三模型剥离故事盲审、密封测试集单次开封、Lean 4 `@[megatheorem]` 与正文定理量词一致性校验、6 大伪数学雷区全扫 | `foundry run` · `foundry formal` |
| **5 · 顶刊图表与六层棘轮** | 同预算重跑 vs 原文汇报双轨 + 配对种子校验 + 诚实输一列换信任、同刊首图趋势提取、PyMuPDF 字体/碰撞/色盲体检、L0–L5 防回退棘轮 | `foundry table-compile` · `foundry fig-lint` · `foundry ratchet` |
| **6 · 五态改稿与冲刺洗包** | 先存档后破立、`v0` 双盲位置互换对决门、结合草稿假设的 Rebuttal 弹药库、无利益冲突 AE/审稿人提名、单核多语言封装（`R`/`Gradio`/`JuMP`）、美东 `14:01 ET` 洗注释、一键出 `workbench.html` | `foundry archive` · `foundry lifecycle` · `foundry submission` · `foundry harmonize` |
| **7 · 老板汇报与超算护航** | 5 幕交互汇报台、`marimo` 总控、`\$HOME` 防爆导流、FairShare/`USR1` 续排、四档后悔箱瘦身 | `foundry brief` · `foundry ui` · `foundry init` · `foundry doctor` · `foundry storage` |
