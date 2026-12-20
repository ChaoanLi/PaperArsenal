# PaperArsenal

核对 LaTeX 论文中的论据，审阅每次修改，并整理可供读者复用的代码。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-zh-dark.svg">
  <img alt="PaperArsenal" src="docs/assets/hero-zh-light.svg" width="100%">
</picture>

[English](README.md) · [在浏览器中试用](https://chaoanli.com/PaperArsenal/) · [命令行参考](docs/CLI_REFERENCE.md)

## 可以做什么

- **审阅初稿。** 在 HTML 报告中查看结构、参考文献、图表和代码方面的提示。回到原文判断哪些问题需要处理。
- **追溯论据。** 用 `arsenal lit` 记录引文和出处，或用 [paper-rigor](skills/paper-rigor/SKILL.md) 将论文中的数字与 JSON 或 CSV 结果对照。
- **准备发布。** 用 `arsenal submission check-reuse` 检查复用说明，扫描导出文件中的身份信息、路径等泄露风险。

## 快速上手

准备好 Python 3.10 及以上版本和 Git，激活虚拟环境。在含有 `paper/main.tex` 或 `main.tex` 的可信项目目录下运行以下命令，无需智能体或集群。

```sh
python -m pip install git+https://github.com/ChaoanLi/PaperArsenal.git
arsenal --version
arsenal check
```

打开终端输出的 **HTML Diff** 路径。若主稿是 `paper/main.tex`，报告通常位于 `.foundry/reports/workbench.html`。若主稿在项目根目录，报告位于同级的 `.foundry_<project>/reports/` 目录。检查完成后，通过时返回 0，有阻塞项或检查失败时返回 2。请核实推断的投稿目标，无法识别时默认为 ICML。可运行 `arsenal check --venue JASA` 手动指定。

如需跟踪修订，请将 JASA 换成目标期刊或会议，运行 `arsenal register --venue JASA`，再运行 `arsenal progress`。注册会写入基线快照和数据库记录。请另行备份。

## 可选的修订循环如何工作

```text
register -> SQLite 数据库（基线、队列、预算、事件）
               |
autopilot --continuous -> 选择任务 -> 执行者准备候选版本
               ^                         |
               |             +-----------+------------+
               |             |                        |
               |          检查修改                 审核实验
               |             |                   本地或 Slurm
               |       其他角色交换顺序              等待结果
               |       进行 A/B 盲评                  |
               |             |                        |
               +---- 记录结果 <---- 保留、放弃或暂缓处理
```

执行者不能评审自己的修改。保留的版本会更新 `.foundry/` 下的工作副本。将改动合入源文件前，请先审阅差异。另一个独立命令 `arsenal run` 按阶段检查推进项目，从选题一直到发布。

## 局限

- 检查可能漏报，无法证明推导正确、核实每条引文或保证匿名。检查 PDF 和验证 Lean 证明需要额外工具。
- 连续修订需要配置智能体命令行工具，可能向服务商发送材料、运行代码或提交作业。请先核对权限和预算。
- 完成度概括检查进度。修订评分是启发式指标。只有导入 ICLR 模型结果后才会显示 P(Accept) 估计值。[同行对照](docs/DESIGN_PLAYBOOK_AND_REFERENCES.md) 需要另行组织评审，与一组固定的目标刊会论文比较。两者都无法预测论文能否发表或会被引用多少次。

[智能体设置](AGENT_GUIDE.md) · [研究流程](handbook/SUPERVISOR_PLAYBOOK.md) · [Slurm](docs/HPC_DEPLOYMENT.md) · [检查与测试](CAPABILITIES.md) · [引用](CITATION.cff) · [MIT 许可](LICENSE)
