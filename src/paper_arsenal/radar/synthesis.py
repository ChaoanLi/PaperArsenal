"""Flexible multi-anchor research synthesis, mastery-zone calibration, and venue sweet-spot routing.

Supports any combination of research anchors (`0..N` each):
1. Self capability profile (`me`: author name, ORCID, OpenAlex ID, CAPTCHA-safe Google Scholar link,
   exported `.bib`, local paper/code directory, or explicit skill list).
2. Advisor / collaborator profiles (`scholars`: 0, 1, 2, or N scholars to bridge complementary strengths).
3. Seed / liked papers (`liked_papers`: arXiv IDs/URLs, DOIs, local `.tex`/`.md` files, or titles).
4. Research direction (`topic`: narrow problem or broad exploratory theme).
5. Venue strategy (`venue`: specific target journal/conference, comma-separated candidates, or `auto`
   sweet-spot recommendation balancing prestige, proof/data/compute requirements, and current mastery).

Privacy & Academic Integrity Invariants:
- Never solves or bypasses CAPTCHAs (e.g. on Google Scholar); immediately falls back to OpenAlex / arXiv
  or a user-exported `.bib` file.
- Never fabricates citations or fake empirical results: scaffolded `.bib` files include ONLY resolved real
  works, unverified claims are marked `[EVIDENCE NEEDED]`, and private co-author / outreach notes live
  under gitignored `.arsenal/private/` by default.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import re
from typing import Any
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from paper_arsenal.briefing.builder import build_briefing_pack
from paper_arsenal.radar.pitch import (
    evaluate_reduction_kill_test,
    extract_collaborator_hooks,
    fetch_nsf_funding_signal,
    fetch_openalex_signal,
)


_HTTP_UA = "PaperArsenal/2.2 (+https://github.com/ChaoanLi/PaperArsenal)"


@dataclass(frozen=True)
class CompetencyCluster:
    cluster_id: str
    label_en: str
    label_zh: str
    keywords: tuple[str, ...]
    bridge_focus_en: str
    bridge_focus_zh: str
    canonical_refs: tuple[str, ...]


COMPETENCY_TAXONOMY: tuple[CompetencyCluster, ...] = (
    CompetencyCluster(
        cluster_id="concentration_martingales",
        label_en="Concentration, Martingales & Sequential e-Processes",
        label_zh="集中不等式、鞅与序贯 e-过程检验",
        keywords=(
            "martingale", "supermartingale", "ville", "e-value", "e-process", "anytime-valid",
            "stopping time", "filtration", "hoeffding", "bernstein", "sub-gaussian", "sequential test",
        ),
        bridge_focus_en="Learn Ville's inequality + predictable plug-in betting martingales; skip measure-theoretic continuous-time SDE machinery.",
        bridge_focus_zh="只需啃透 Ville 不等式与可预测押注超鞅构造（离散时间即可），跳过连续时间随机分析厚教材。",
        canonical_refs=(
            "Ramdas et al. (2023), Game-Theoretic Statistics and Safe Anytime-Valid Inference, Statistical Science.",
            "Wainwright (2019), High-Dimensional Statistics, Ch. 2 (Basic tail and concentration bounds).",
        ),
    ),
    CompetencyCluster(
        cluster_id="asymptotics_empirical_process",
        label_en="Empirical Processes, Asymptotics & Minimax Lower Bounds",
        label_zh="经验过程、渐近理论与极小极大下界",
        keywords=(
            "empirical process", "bahadur", "u-statistic", "donsker", "rademacher", "minimax",
            "le cam", "fano", "assouad", "asymptotic normality", "semiparametric efficiency", "root-n",
        ),
        bridge_focus_en="Focus on local Rademacher complexity and two-point Le Cam / Fano reductions for your specific loss.",
        bridge_focus_zh="重点掌握局部 Rademacher 复杂度与两点 Le Cam / Fano 下界归约套路，先不用铺开一般 Banach 空间弱收敛。",
        canonical_refs=(
            "van der Vaart (1998), Asymptotic Statistics, Ch. 5, 19, 25.",
            "Wainwright (2019), High-Dimensional Statistics, Ch. 14-15 (Minimax lower bounds).",
        ),
    ),
    CompetencyCluster(
        cluster_id="kernels_gp_nonparametrics",
        label_en="RKHS, Gaussian Processes & Surrogate Modeling",
        label_zh="再生核希尔伯特空间、高斯过程与计算机实验代理模型",
        keywords=(
            "rkhs", "reproducing kernel", "gaussian process", "kriging", "matern", "sobolev",
            "spline", "nonparametric regression", "computer experiment", "space-filling", "surrogate",
        ),
        bridge_focus_en="Master Mercer eigendecay + kernel ridge / GP posterior variance equivalence in Sobolev spaces.",
        bridge_focus_zh="吃透 Mercer 特征值衰减与核岭回归 / GP 后验方差在 Sobolev 空间下的等价误差分解即可。",
        canonical_refs=(
            "Rasmussen & Williams (2006), Gaussian Processes for Machine Learning, Ch. 2 & 7.",
            "Wendland (2005), Scattered Data Approximation, Ch. 10-11.",
        ),
    ),
    CompetencyCluster(
        cluster_id="conformal_distribution_free",
        label_en="Conformal & Distribution-Free Predictive Inference",
        label_zh="共形预测与免分布不确定性量化",
        keywords=(
            "conformal", "distribution-free", "exchangeability", "exchangeable", "prediction set",
            "prediction interval", "coverage guarantee", "quantile regression", "calibration",
        ),
        bridge_focus_en="Learn weighted exchangeability symmetry failure and finite-sample quantile inflation lemmas.",
        bridge_focus_zh="掌握加权可交换性破缺时的分位数修正引理与条件覆盖率不可能定理，1 周即可上手写证明。",
        canonical_refs=(
            "Angelopoulos & Bates (2023), Conformal Prediction: A Gentle Introduction, FnTML.",
            "Tibshirani et al. (2019), Conformal Prediction Under Covariate Shift, NeurIPS.",
        ),
    ),
    CompetencyCluster(
        cluster_id="high_dim_selective_inference",
        label_en="High-Dimensional Statistics, Lasso & Multiple Testing / FDR",
        label_zh="高维统计、去偏 Lasso 与多重检验 FDR 控制",
        keywords=(
            "lasso", "high-dimensional", "sparsity", "knockoff", "false discovery rate", "fdr",
            "benjamini", "debiased", "covariance estimation", "selective inference", "p >> n",
        ),
        bridge_focus_en="Focus on restricted eigenvalue geometry or mirror/knockoff symmetry for finite-sample FDR.",
        bridge_focus_zh="聚焦限制特征值条件（RE）或 Knockoff 对称构造，直接套成熟检验统计量框架。",
        canonical_refs=(
            "Buhlmann & van de Geer (2011), Statistics for High-Dimensional Data.",
            "Barber & Candes (2015), Controlling the False Discovery Rate via Knockoffs, Annals of Statistics.",
        ),
    ),
    CompetencyCluster(
        cluster_id="causal_semiparametrics",
        label_en="Causal Inference, Doubly Robust DML & Econometric Designs",
        label_zh="因果推断、双重稳健机器学习与计量识别设计",
        keywords=(
            "causal", "treatment effect", "doubly robust", "double machine learning", "neyman orthogonal",
            "influence function", "propensity score", "difference-in-differences", "instrumental variable", "policy learning",
        ),
        bridge_focus_en="Learn efficient influence function (EIF) derivation + cross-fitting remainder control (`o_p(n^{-1/2})`).",
        bridge_focus_zh="重点练熟有效影响函数（EIF）一阶展开与交叉拟合（Cross-fitting）二阶余项控制，这是 JASA/MS 通用硬通货。",
        canonical_refs=(
            "Chernozhukov et al. (2018), Double/Debiased Machine Learning for Treatment and Structural Parameters, Econometrics Journal.",
            "Kennedy (2023), Semiparametric Doubly Robust Targeted Double Machine Learning: A Review.",
        ),
    ),
    CompetencyCluster(
        cluster_id="bayesian_uq_inverse",
        label_en="Bayesian Inference, Inverse Problems & PDE UQ",
        label_zh="贝叶斯推断、反问题与物理/PDE 不确定性量化",
        keywords=(
            "posterior contraction", "variational inference", "mcmc", "langevin", "inverse problem",
            "pde", "bayesian", "prior", "bernstein-von mises", "uncertainty quantification", "kalman",
        ),
        bridge_focus_en="Focus on KL-ball prior mass + testing conditions (Ghosal-van der Vaart recipe) or operator stability.",
        bridge_focus_zh="掌握后验收缩三步法（先验质量 + 筛空间熵 + 检验构造）或正向算子稳定性传播。",
        canonical_refs=(
            "Ghosal & van der Vaart (2017), Fundamentals of Nonparametric Bayesian Inference, Ch. 8.",
            "Stuart (2010), Inverse Problems: A Bayesian Perspective, Acta Numerica.",
        ),
    ),
    CompetencyCluster(
        cluster_id="stochastic_opt_bandits_rl",
        label_en="Stochastic Optimization, Bandits, RL & DRO",
        label_zh="随机优化、多臂老虎机、强化学习与分布鲁棒优化",
        keywords=(
            "bandit", "regret", "reinforcement learning", "mdp", "stochastic approximation",
            "distributionally robust", "wasserstein dro", "convex optimization", "minimax optimization",
        ),
        bridge_focus_en="Learn confidence-ellipsoid / optimism regret decomposition or dual Wasserstein DRO reformulation.",
        bridge_focus_zh="聚焦置信椭球遗憾分解（OFUL）或 Wasserstein DRO 对偶单变量凸化定理。",
        canonical_refs=(
            "Lattimore & Szepesvari (2020), Bandit Algorithms, Ch. 19-20.",
            "Blanchet & Murthy (2019), Quantifying Distributional Model Risk via Optimal Transport, Mathematics of OR.",
        ),
    ),
    CompetencyCluster(
        cluster_id="operations_management_decision",
        label_en="Operations Research, Pricing & Data-Driven Decision Making",
        label_zh="运筹优化、动态定价与数据驱动管理决策",
        keywords=(
            "newsvendor", "inventory", "dynamic pricing", "revenue management", "supply chain",
            "queueing", "milp", "highs", "predict-then-optimize", "smart predict", "assortment",
        ),
        bridge_focus_en="Learn decision-regret (SPO / counterfactual profit gap) vs. prediction-RMSE decoupling.",
        bridge_focus_zh="抓住“预测误差最小不等于决策损失最小（Predict-then-Optimize）”的反事实收益评估范式，最投 Management Science 胃口。",
        canonical_refs=(
            "Elmachtoub & Grigas (2022), Smart 'Predict, then Optimize', Management Science.",
        ),
    ),
    CompetencyCluster(
        cluster_id="llm_nlp_generation_auditing",
        label_en="LLM Decoding, Evaluation Bias, Safety & Statistical Auditing",
        label_zh="大模型解码机制、评测偏差与统计审计",
        keywords=(
            "large language model", "llm", "transformer", "token", "decoding", "logits",
            "prompt", "hallucination", "preference", "alignment", "benchmark", "evaluation bias",
            "kv-cache", "kv cache", "quantization", "compression", "context length", "throughput", "latency", "attention",
        ),
        bridge_focus_en="Treat black-box/gray-box LLM outputs as sequential random variables; pair clean paired-prompt controls with 3-model scale checks.",
        bridge_focus_zh="把大模型输出转化为可严格配对控制的序贯观测变量，用统计检验打穿纯经验刷榜论文的评测漏洞。",
        canonical_refs=(
            "Bowman & Dahl (2021), What Will it Take to Fix Benchmarking in Natural Language Understanding?, NAACL.",
        ),
    ),
    CompetencyCluster(
        cluster_id="survival_biostat_clinical",
        label_en="Survival Analysis, Missing Data & Biostatistical Trials",
        label_zh="生存分析、缺失数据与生物统计临床试验",
        keywords=(
            "survival", "censored", "censoring", "cox", "hazard", "kaplan-meier",
            "longitudinal", "missing data", "clinical trial", "biostatistics", "electronic health",
        ),
        bridge_focus_en="Learn IPCW (inverse probability of censoring weighting) martingale residuals and informative censoring sensitivity.",
        bridge_focus_zh="补齐删失逆概率加权（IPCW）鞅残差处理，就能把标准无删失统计方法平滑迁移到生统与 JASA ACS 场景。",
        canonical_refs=(
            "Tsiatis (2006), Semiparametric Theory and Missing Data, Springer.",
        ),
    ),
    CompetencyCluster(
        cluster_id="scientific_software_hpc",
        label_en="Reproducible R/Python/C++ Packages & HPC Monte Carlo",
        label_zh="高性能 R/Python/C++ 统计软件与超算大规模模拟",
        keywords=(
            "r package", "rcpp", "pytorch", "cuda", "slurm", "monte carlo",
            "simulation study", "open-source", "julia", "reproducible",
        ),
        bridge_focus_en="Wrap core numerical kernels in one canonical implementation with seeded order-shuffled verification.",
        bridge_focus_zh="保持单一底层数值核心（Python/C++）并封装标准 R/pip 接口，直接赢得复现编辑信任。",
        canonical_refs=(
            "Morris, White & Crowther (2019), Using Simulation Studies to Evaluate Statistical Methods, Statistics in Medicine.",
        ),
    ),
)

_CLUSTER_BY_ID: dict[str, CompetencyCluster] = {c.cluster_id: c for c in COMPETENCY_TAXONOMY}

_DOMAIN_SYNTHESIS_TEMPLATES: dict[str, dict[str, str]] = {
    "llm_nlp_generation_auditing": {
        "title1_en": "Memory-Latency Pareto Breakdown and Paired Evaluation of {topic}",
        "title1_zh": "【稳拿快发·直接驾驭】{topic_short} 在长上下文/显存预算下的精度退化边界与配对校准",
        "q1_en": "Where does `{anchor}` lose exact-match accuracy or perplexity along the KV-memory / decoding-latency Pareto frontier across context lengths and model scales?",
        "q1_zh": "在固定显存预算、长上下文与不同模型规模下，`{anchor_short}` 在哪条吞吐/延迟边界会出现准确率或困惑度断崖？",
        "w1": "Long-context attention sink eviction and low-bit quantization error accumulate non-uniformly across decoding steps in `{anchor}`, breaking fixed-window perplexity parity.",
        "pilot1_en": "Single-GPU pilot: sweep 3 memory/compression ratios across 2 model scales on paired long-context prompts; stop if accuracy/perplexity Pareto shift < 3 paired SE.",
        "pilot1_zh": "单卡 Pilot 试金石：在两档模型规模配对长文本提示上扫 3 档显存压缩比，测吞吐延迟与准确率 Pareto 曲线；无显著退化则立即止损。",
        "title2_en": "Adaptive Budget Allocation and Statistical Error Control for {topic}",
        "w2": "Input-dependent attention entropy heterogeneity violates uniform layerwise budget allocation in `{anchor}`, requiring query-conditional error control.",
        "title3_en": "Throughput-Calibrated {topic}: From Perplexity Proxies to Task Utility",
        "w3": "Token-level perplexity rankings decouple from multi-hop retrieval and structured generation accuracy under tight memory budgets in `{anchor}`.",
    },
    "operations_management_decision": {
        "title1_en": "Service-Level Breakdown and Replenishment Calibration in {topic}",
        "title1_zh": "【稳拿快发·直接驾驭】需求与提前期错配下 {topic_short} 的缺货风险边界与策略修正",
        "q1_en": "How severely do classical replenishment/pricing rules in `{anchor}` underperform on stockout and holding cost when lead-time and demand distributions shift?",
        "q1_zh": "当提前期波动与需求分布发生错配时，`{anchor_short}` 的传统预测-补货策略在缺货成本与服务水平上会亏多少？",
        "w1": "Asymmetric stockout vs. holding cost and censored demand observations break certainty-equivalent plug-in optimality in `{anchor}`.",
        "pilot1_en": "Counterfactual OR pilot: compare RMSE-matched demand forecasts on multi-period inventory/pricing policies across 3 lead-time variability regimes; stop if counterfactual cost gap < 3 SE.",
        "pilot1_zh": "运筹反事实 Pilot：在 3 档提前期波动场景下对比预测 RMSE 相近策略的真实缺货+持有总成本；若决策遗憾差距不足 3 倍标准误立即换题。",
        "title2_en": "Decision-Focused Ambiguity Sets and Regret Bounds for {topic}",
        "w2": "Non-smooth newsvendor/MILP objective kinks decouple L2 forecast accuracy from downstream decision regret in `{anchor}`.",
        "title3_en": "Data-Driven {topic}: Counterfactual Policy Regret and Operational Deployment",
        "w3": "Endogenous stockout censoring biases historical demand plug-in baselines in `{anchor}`, creating a provable counterfactual profit gap.",
    },
    "causal_semiparametrics": {
        "title1_en": "Weak-Overlap Breakdown and Orthogonal Calibration for {topic}",
        "title1_zh": "【稳拿快发·直接驾驭】弱重叠与高维干扰参数下 {topic_short} 的偏差边界与正交修正",
        "q1_en": "When propensity overlap degrades or flexible ML nuisance rates slow down, where do plug-in estimators in `{anchor}` lose root-n coverage?",
        "q1_zh": "在倾向得分弱重叠或机器学习干扰参数收敛变慢时，`{anchor_short}` 的传统插值估计量何时失去渐近正态覆盖率？",
        "w1": "First-order nuisance estimation bias and extreme inverse-propensity weights violate root-n Gaussian approximation in `{anchor}`.",
        "pilot1_en": "Semiparametric pilot: benchmark plug-in vs. cross-fitted orthogonal estimators across 3 overlap-trimming regimes; stop if bias-to-SE reduction < 3 SE.",
        "pilot1_zh": "半参因果 Pilot：在 3 档倾向得分重叠度下对比传统插值与交叉拟合正交估计的偏差/标准误比；无显著改善立即止损。",
        "title2_en": "Doubly Calibrated Neyman-Orthogonal Inference for {topic}",
        "w2": "Slow nonparametric nuisance rates (`n^{-1/4}` boundary) break unorthogonalized score validity in `{anchor}`.",
        "title3_en": "Policy-Relevant {topic}: Heterogeneous Effects and Sensitivity Bounds",
        "w3": "Unobserved confounding and covariate shift across target populations invalidate point-identified ATE rankings in `{anchor}`.",
    },
    "stochastic_opt_bandits_rl": {
        "title1_en": "Non-Stationary Regret Breakdown and Adaptive Restarting in {topic}",
        "title1_zh": "【稳拿快发·直接驾驭】非平稳奖励漂移与延迟反馈下 {topic_short} 的遗憾上界与自适应校准",
        "q1_en": "How does reward drift or delayed feedback break stationary optimism bounds in `{anchor}`, and what minimal adaptive schedule restores sublinear regret?",
        "q1_zh": "在奖励分布漂移或延迟反馈下，`{anchor_short}` 的平稳置信上界何时会线性失控？最小修复机制是什么？",
        "w1": "Piecewise non-stationary reward drift and feedback delay invalidate stationary confidence-ellipsoid concentration in `{anchor}`.",
        "pilot1_en": "Bandit/DRO pilot: evaluate cumulative regret and worst-case out-of-sample loss across 3 drift-frequency regimes; stop if regret separation < 3 SE.",
        "pilot1_zh": "序贯优化 Pilot：在 3 档环境突变频率下对比累积遗憾曲线与最坏分布外损失；若遗憾差距不显著立即止损。",
        "title2_en": "Distributionally Robust and Anytime-Valid Regret Control for {topic}",
        "w2": "Adaptive action-dependent sampling induces martingale bias that breaks i.i.d. Wasserstein dual bounds in `{anchor}`.",
        "title3_en": "Risk-Aware {topic}: Bridging Worst-Case Guarantees and Average Performance",
        "w3": "Overly conservative radius selection in worst-case DRO sacrifices nominal average reward in `{anchor}`.",
    },
    "bayesian_uq_inverse": {
        "title1_en": "Discretization Discrepancy and Posterior Calibration in {topic}",
        "title1_zh": "【稳拿快发·直接驾驭】正向算子离散误差与模型偏差下 {topic_short} 的后验覆盖校准",
        "q1_en": "When forward-model discretization or surrogate approximation introduces structured discrepancy, why do nominal Bayesian credible sets in `{anchor}` under-cover?",
        "q1_zh": "当数值算子离散化或代理模型存在结构性偏差时，`{anchor_short}` 的名义贝叶斯可信区间为何会严重过度自信？",
        "w1": "Unmodeled forward-operator discrepancy causes posterior contraction onto pseudo-true parameters with vanishing frequentist coverage in `{anchor}`.",
        "pilot1_en": "Inverse-UQ pilot: compare nominal posterior vs. discrepancy-aware credible bands across 3 mesh/noise fidelity levels; stop if coverage gap < 3 SE.",
        "pilot1_zh": "反问题 UQ Pilot：在 3 档网格精度与噪声水平下实测名义后验与偏差校准可信带的真实覆盖率；无显著差异则止损。",
        "title2_en": "Multi-Fidelity Operator Surrogates and Contraction Guarantees for {topic}",
        "w2": "Ill-posed operator singular-value decay amplifies surrogate approximation error in `{anchor}` posterior sampling.",
        "title3_en": "Computation-Aware {topic}: Calibrated Uncertainty Under Solver Budgets",
        "w3": "Truncated iterative PDE/MCMC solvers introduce deterministic bias omitted from sampling-only uncertainty bars in `{anchor}`.",
    },
    "survival_biostat_clinical": {
        "title1_en": "Informative Censoring Sensitivity and Finite-Sample Calibration in {topic}",
        "title1_zh": "【稳拿快发·直接驾驭】信息性删失与协变量漂移下 {topic_short} 的校准失真与稳健修正",
        "q1_en": "How much do Kaplan-Meier / Cox plug-in weights in `{anchor}` degrade on RMST and Brier calibration when censoring depends on time-varying prognosis?",
        "q1_zh": "当删失机制依赖时变预后特征时，`{anchor_short}` 的常规 Cox/KM 加权在 RMST 与校准误差上会出现多大系统偏差？",
        "w1": "Covariate-dependent censoring and heavy right-tail follow-up weights destabilize IPCW martingale residuals in `{anchor}`.",
        "pilot1_en": "Survival pilot: simulate 3 censoring-dependence strengths and measure RMST coverage & IPCW Brier error; stop if calibration gap < 3 SE.",
        "pilot1_zh": "生存分析 Pilot：在 3 档删失相关强度下对比 RMST 区间覆盖率与 IPCW Brier 误差；差距不足 3 倍标准误则止损。",
        "title2_en": "Doubly Robust Censoring-Orthogonal Inference for {topic}",
        "w2": "Simultaneous hazard and censoring model misspecification breaks single-model consistency in `{anchor}`.",
        "title3_en": "Clinically Actionable {topic}: Restricted Mean Survival and External Transportability",
        "w3": "Non-proportional hazards across trial vs. registry cohorts invalidate single hazard-ratio summaries in `{anchor}`.",
    },
}


def _domain_template_for_cluster(cluster_id: str, topic_label: str, prior_anchor: str) -> dict[str, str]:
    raw = _DOMAIN_SYNTHESIS_TEMPLATES.get(cluster_id)
    fmt = {
        "topic": topic_label[:62],
        "topic_short": topic_label[:32],
        "anchor": prior_anchor[:58],
        "anchor_short": prior_anchor[:42],
    }
    if raw:
        return {k: v.format(**fmt) for k, v in raw.items()}
    cl = _CLUSTER_BY_ID.get(cluster_id, COMPETENCY_TAXONOMY[0])
    return {
        "title1_en": f"Finite-Sample Breakdown and Skewness/Drift Calibration of {fmt['topic']}",
        "title1_zh": f"【稳拿快发·直接驾驭】{fmt['topic_short']} 在偏态/分布偏移下的失效边界与有限样本校准",
        "q1_en": f"Why does `{fmt['anchor']}` lose finite-sample validity once ideal symmetry, exchangeability, or smoothness assumptions fail, and what minimal correction restores coverage?",
        "q1_zh": f"为什么 `{fmt['anchor_short']}` 一旦离开理想对称或独立同分布假设就会出现覆盖率/误差断崖？最小修正代价是什么？",
        "w1": f"Finite-sample skewness, covariate shift, and variance-mean correlation break first-order plug-in calibration in `{fmt['anchor']}` within `{cl.label_en}`.",
        "pilot1_en": "Seeded 400-trial same-sample Monte Carlo pilot: compare baseline vs. skewness-adjusted pivot on identical samples; stop immediately if degradation < 3 SE.",
        "pilot1_zh": "400 次配对同样本蒙特卡洛 Pilot：在同一观测样本上对比传统基线与偏度校准枢轴量；若基线退化不足 3 倍标准误立即止损。",
        "title2_en": f"Anytime-Valid and Orthogonalized Inference for {fmt['topic']}",
        "w2": f"Adaptive stopping and nuisance remainder terms violate fixed-sample concentration in `{fmt['anchor']}`, requiring a `{cl.label_en}` bridge decomposition.",
        "title3_en": f"Decision- and Software-Ready {fmt['topic']}: Theory to Reproducible Practice",
        "w3": f"Asymptotic L2 risk optimality decouples from finite-sample interval calibration and downstream decision utility in `{fmt['anchor']}`.",
    }


@dataclass(frozen=True)
class VenueSweetSpotProfile:
    venue_id: str
    display_name: str
    family: str  # stats_theory | stats_applied | ml_conf | or_mgmt | uq_math | nlp_conf
    core_clusters: tuple[str, ...]
    proof_bar: int       # 1..5
    real_data_bar: int   # 1..5
    compute_bar: int     # 1..5
    speed_score: int     # 1..5 (5 = fast conference/journal turnaround)
    sweet_spot_en: str
    sweet_spot_zh: str
    killer_trap_en: str
    killer_trap_zh: str


VENUE_PROFILES: tuple[VenueSweetSpotProfile, ...] = (
    VenueSweetSpotProfile(
        venue_id="JASA (T&M)",
        display_name="JASA (Theory & Methods)",
        family="stats_theory",
        core_clusters=("asymptotics_empirical_process", "conformal_distribution_free", "high_dim_selective_inference", "causal_semiparametrics", "kernels_gp_nonparametrics"),
        proof_bar=4,
        real_data_bar=4,
        compute_bar=2,
        speed_score=3,
        sweet_spot_en="Methodological innovation solving a clear applied failure mode + clean asymptotic/finite-sample guarantee + thorough simulations + 1 real scientific dataset.",
        sweet_spot_zh="由真实方法失效驱动的新统计方法 + 干净的非空头定理 + 扎实蒙特卡洛模拟 + 1 个有说服力的真实科学数据分析（不需要 AoS 那种极端常数级证明）。",
        killer_trap_en="Pure math without a substantive real-data insight, or ad-hoc algorithm without valid uncertainty quantification.",
        killer_trap_zh="只有纯数学推导没有真实数据洞见，或者只有启发式点估计却给不出有效置信区间/检验水平。",
    ),
    VenueSweetSpotProfile(
        venue_id="JASA (ACS)",
        display_name="JASA (Applications & Case Studies)",
        family="stats_applied",
        core_clusters=("causal_semiparametrics", "survival_biostat_clinical", "bayesian_uq_inverse", "kernels_gp_nonparametrics"),
        proof_bar=2,
        real_data_bar=5,
        compute_bar=3,
        speed_score=3,
        sweet_spot_en="Driven by a rich, non-toy real dataset and domain partner where standard methods fail structurally; light theory, heavy domain validation.",
        sweet_spot_zh="围绕一个高价值非玩具真实数据集（最好有领域合作者），讲透现成统计工具为何失灵并用定制建模挖出新科学结论，对繁琐定理要求温和。",
        killer_trap_en="Treating the application merely as an illustration tacked onto Section 6 of a methods paper.",
        killer_trap_zh="把真实数据只当成方法论文第 6 节的附属插图，没有从头到尾围绕具体科学问题展开。",
    ),
    VenueSweetSpotProfile(
        venue_id="AoS",
        display_name="Annals of Statistics",
        family="stats_theory",
        core_clusters=("asymptotics_empirical_process", "concentration_martingales", "high_dim_selective_inference", "kernels_gp_nonparametrics"),
        proof_bar=5,
        real_data_bar=1,
        compute_bar=1,
        speed_score=2,
        sweet_spot_en="Sharp minimax optimality (matching upper and lower bounds), phase transitions, or fundamental impossibility theorems.",
        sweet_spot_zh="上下界闭合的极小极大最优率、精确相变阈值或根本性不可能定理。",
        killer_trap_en="Upper bound without matching lower bound, or proof assembling standard inequalities without a new technical lemma.",
        killer_trap_zh="只有上界没有匹配下界，或只是把现成集中不等式拼一拼而没有原创技术引理。",
    ),
    VenueSweetSpotProfile(
        venue_id="Biometrika",
        display_name="Biometrika",
        family="stats_theory",
        core_clusters=("asymptotics_empirical_process", "causal_semiparametrics", "survival_biostat_clinical", "high_dim_selective_inference"),
        proof_bar=4,
        real_data_bar=3,
        compute_bar=2,
        speed_score=3,
        sweet_spot_en="Crisp, elegant, self-contained methodological formulation (12-18 pages) with sharp inference theory and clean biometric/general illustration.",
        sweet_spot_zh="篇幅精炼（12-18 页）、数学表达极度克制优雅的统计推断或生统方法，问题定义干净利落。",
        killer_trap_en="Bloated 45-page kitchen-sink pipeline or heavy black-box engineering heuristics.",
        killer_trap_zh="45 页大杂烩流水线或堆砌黑箱启发式超参。",
    ),
    VenueSweetSpotProfile(
        venue_id="Technometrics",
        display_name="Technometrics",
        family="stats_applied",
        core_clusters=("kernels_gp_nonparametrics", "bayesian_uq_inverse", "conformal_distribution_free", "scientific_software_hpc"),
        proof_bar=3,
        real_data_bar=4,
        compute_bar=3,
        speed_score=4,
        sweet_spot_en="Physical, engineering, industrial, or computer-experiment UQ, active learning, anomaly monitoring, and reproducible R/Python code.",
        sweet_spot_zh="面向工程、工业制造、计算机仿真实验（GP/代理模型/主动学习/在线监控）的统计方法，极其看重实际可跑代码与稳定性，命中性价比极高。",
        killer_trap_en="Ignoring computational runtime or testing only on synthetic 1D toy curves.",
        killer_trap_zh="不报告计算耗时，或只在 1 维玩具正弦曲线上做实验。",
    ),
    VenueSweetSpotProfile(
        venue_id="SIAM/ASA JUQ",
        display_name="SIAM/ASA Journal on Uncertainty Quantification",
        family="uq_math",
        core_clusters=("kernels_gp_nonparametrics", "bayesian_uq_inverse", "conformal_distribution_free", "scientific_software_hpc"),
        proof_bar=4,
        real_data_bar=3,
        compute_bar=3,
        speed_score=3,
        sweet_spot_en="Rigorous UQ for PDEs, multi-fidelity surrogates, inverse problems, and calibration where statistical theory meets numerical analysis.",
        sweet_spot_zh="统计理论与数值计算结合的代理模型、多保真度仿真、反问题与校准，理论+PDE数值算例双轮驱动。",
        killer_trap_en="Disconnecting statistical bounds from discretization/operator approximation error.",
        killer_trap_zh="只算统计采样误差却完全忽略离散化/代理近似误差。",
    ),
    VenueSweetSpotProfile(
        venue_id="AISTATS",
        display_name="AISTATS",
        family="ml_conf",
        core_clusters=("conformal_distribution_free", "concentration_martingales", "kernels_gp_nonparametrics", "causal_semiparametrics", "stochastic_opt_bandits_rl"),
        proof_bar=3,
        real_data_bar=3,
        compute_bar=2,
        speed_score=5,
        sweet_spot_en="High-ROI bridge venue for statisticians entering ML: clean 8-9 page theoretical/methodological idea + solid CPU/single-GPU benchmarks.",
        sweet_spot_zh="统计背景切入顶会最高性价比甜点：8-9 页讲清一个漂亮机制+干净定理+单卡/CPU 扎实实验，审稿人懂统计且不盲目卷百卡算力。",
        killer_trap_en="Overly dense 30-symbol notation without an intuitive Figure 1 or modern ML baseline comparison.",
        killer_trap_zh="满篇沉重传统统计记号、缺少直观机制图和现代机器学习基线对比。",
    ),
    VenueSweetSpotProfile(
        venue_id="ICML",
        display_name="ICML",
        family="ml_conf",
        core_clusters=("conformal_distribution_free", "concentration_martingales", "stochastic_opt_bandits_rl", "llm_nlp_generation_auditing", "gpu_pytorch_hpc"),
        proof_bar=3,
        real_data_bar=4,
        compute_bar=4,
        speed_score=5,
        sweet_spot_en="Sharp failure diagnosis of a widely used ML/LLM paradigm + principled mathematical fix + decisive multi-model/benchmark experiments.",
        sweet_spot_zh="一针见血指出热门 ML/LLM 方法在真实场景下的结构性翻车机制 + 有数学支撑的极简破局算法 + 多模型硬核实验。",
        killer_trap_en="Abstract stuffed with undefined symbols, fragmented `Why...` subheadings, or evaluating an LLM claim on only one tiny model.",
        killer_trap_zh="摘要塞满未定义符号、引言切碎成 PPT 提纲，或宣称通用规律却只测了一个微型模型。",
    ),
    VenueSweetSpotProfile(
        venue_id="NeurIPS",
        display_name="NeurIPS",
        family="ml_conf",
        core_clusters=("conformal_distribution_free", "stochastic_opt_bandits_rl", "llm_nlp_generation_auditing", "kernels_gp_nonparametrics"),
        proof_bar=3,
        real_data_bar=4,
        compute_bar=4,
        speed_score=5,
        sweet_spot_en="Broadly reusable algorithmic primitive, surprising empirical phenomenon backed by theory, or crisp statistical tool for modern AI.",
        sweet_spot_zh="可即插即用的通用算法原语，或用严谨理论解释一个反直觉的现代 AI 实验现象。",
        killer_trap_en="Incremental `A + B` module combination without isolating why A alone must fail.",
        killer_trap_zh="A+B 拼积木式微创新，讲不清为什么单靠原方法在理论上必然失效。",
    ),
    VenueSweetSpotProfile(
        venue_id="ACL",
        display_name="ACL / EMNLP",
        family="nlp_conf",
        core_clusters=("llm_nlp_generation_auditing", "conformal_distribution_free", "concentration_martingales"),
        proof_bar=2,
        real_data_bar=4,
        compute_bar=4,
        speed_score=5,
        sweet_spot_en="Controlled experimental auditing of LLM behavior, evaluation bias, decoding/safety, tested across >=3 open/frontier model families with error analysis.",
        sweet_spot_zh="针对大模型评测偏差、解码生成或可靠性的受控实验与统计审计，跨 3 个以上模型家族验证并附细致错例切片分析。",
        killer_trap_en="Confusing prompt formatting artifacts or weak-model position bias for a general capability law.",
        killer_trap_zh="把弱模型的位置偏好（如全选 A）或提示词格式伪影误当成大模型普遍规律。",
    ),
    VenueSweetSpotProfile(
        venue_id="Management Science",
        display_name="Management Science",
        family="or_mgmt",
        core_clusters=("operations_management_decision", "causal_semiparametrics", "stochastic_opt_bandits_rl", "conformal_distribution_free"),
        proof_bar=3,
        real_data_bar=4,
        compute_bar=2,
        speed_score=3,
        sweet_spot_en="Methodological or algorithmic advance translated directly into counterfactual managerial/economic value (profit, welfare, inventory risk).",
        sweet_spot_zh="把统计/因果/在线学习方法直接转化为管理决策的反事实收益提升（利润、库存风险、福利改善），讲清经济量级与管理启示。",
        killer_trap_en="Reporting only RMSE/AUC without quantifying counterfactual decision value, or citing only ML papers while ignoring INFORMS canon.",
        killer_trap_zh="只汇报预测 RMSE/AUC 却不算反事实决策收益，或参考文献全是 CS 预印本、漏引管理科学圈经典脉络。",
    ),
    VenueSweetSpotProfile(
        venue_id="Operations Research",
        display_name="Operations Research",
        family="or_mgmt",
        core_clusters=("operations_management_decision", "stochastic_opt_bandits_rl", "concentration_martingales"),
        proof_bar=4,
        real_data_bar=3,
        compute_bar=3,
        speed_score=2,
        sweet_spot_en="Structural optimality, sharp regret/approximation guarantees, or exact/scalable stochastic & robust optimization under realistic operational constraints.",
        sweet_spot_zh="具备结构最优性刻画、紧遗憾界或大规模精确求解突破的随机优化与数据驱动运筹模型。",
        killer_trap_en="Heuristics without structural bounds or benchmarks lacking fixed thread/time HiGHS/MILP optimality gap comparisons.",
        killer_trap_zh="缺少理论结构刻画的纯启发式，或未在固定线程与时间上限下对比标准求解器 Gap。",
    ),
    VenueSweetSpotProfile(
        venue_id="ICLR",
        display_name="ICLR",
        family="ml_conf",
        core_clusters=("llm_nlp_generation_auditing", "conformal_distribution_free", "stochastic_opt_bandits_rl", "scientific_software_hpc"),
        proof_bar=2,
        real_data_bar=4,
        compute_bar=4,
        speed_score=5,
        sweet_spot_en="Representation learning, LLM behavior/alignment, generative modeling, or sharp empirical phenomena with open weights/code.",
        sweet_spot_zh="表征学习、大模型生成/对齐机制或令人意外的实证规律揭示，重现代基线与开源复现。",
        killer_trap_en="Pure classical asymptotics without modern deep/foundation-model experiments.",
        killer_trap_zh="只有传统小样本渐近推导而缺少现代深度网络或大模型实测。",
    ),
    VenueSweetSpotProfile(
        venue_id="Electronic Journal of Statistics",
        display_name="Electronic Journal of Statistics (EJS)",
        family="stats_theory",
        core_clusters=("asymptotics_empirical_process", "high_dim_selective_inference", "conformal_distribution_free", "kernels_gp_nonparametrics", "bayesian_uq_inverse"),
        proof_bar=3,
        real_data_bar=2,
        compute_bar=2,
        speed_score=4,
        sweet_spot_en="Dependable, respected IMS/Bernoulli open-access landing spot for clean statistical theory & simulation papers without a blockbuster domain dataset.",
        sweet_spot_zh="IMS/Bernoulli 旗下口碑极稳的高确定性落点：只要数学推导严谨干净、模拟诚实扎实，即使缺少轰动性行业大数据集也非常容易稳妥发表。",
        killer_trap_en="Technical errors or unverified proof steps in routine lemmas.",
        killer_trap_zh="基础引理推导跳步或条件交代不清。",
    ),
)


@dataclass
class PaperSummaryRecord:
    title: str
    year: int | None = None
    venue: str = ""
    doi_or_url: str = ""
    abstract: str = ""
    authors: list[str] = field(default_factory=list)
    cited_by_count: int = 0
    competencies: list[str] = field(default_factory=list)
    openalex_topics: list[dict[str, str]] = field(default_factory=list)
    open_hooks: list[str] = field(default_factory=list)
    source_kind: str = "manual"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScholarProfile:
    role: str  # "self" | "advisor" | "collaborator"
    label: str
    raw_identifier: str
    resolved_via: str
    papers: list[PaperSummaryRecord] = field(default_factory=list)
    competency_scores: dict[str, int] = field(default_factory=dict)
    top_competencies: list[str] = field(default_factory=list)
    openalex_topic_footprint: dict[str, int] = field(default_factory=dict)
    venue_footprint: dict[str, int] = field(default_factory=dict)
    open_hooks: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "label": self.label,
            "raw_identifier": self.raw_identifier,
            "resolved_via": self.resolved_via,
            "paper_count": len(self.papers),
            "papers": [p.to_dict() for p in self.papers[:10]],
            "competency_scores": self.competency_scores,
            "top_competencies": self.top_competencies,
            "openalex_topic_footprint": self.openalex_topic_footprint,
            "venue_footprint": self.venue_footprint,
            "open_hooks": self.open_hooks[:6],
            "notes": self.notes,
        }


@dataclass
class CandidateBlueprint:
    option_id: int
    archetype: str
    title_en: str
    title_zh: str
    core_question_zh: str
    core_question_en: str
    mechanism_zh: str
    mechanism_en: str
    structural_obstruction_witness: str
    kill_test_result: dict[str, Any]
    required_competencies: list[str]
    mastery_tier: str  # DIRECT_MASTERY | STRETCH_LEARNABLE | COAUTHOR_COMPLEMENT | HIGH_STRETCH
    mastery_summary_zh: str
    mastery_summary_en: str
    ramp_up_modules: list[dict[str, Any]]
    recommended_primary_venue: str
    stretch_venue: str
    backup_venue: str
    pilot_falsification_plan_zh: str
    pilot_falsification_plan_en: str
    collaborator_15pct_slot_zh: str
    collaborator_15pct_slot_en: str
    fit_score: float
    scisci_metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_openalex_4tier_topics(work: dict[str, Any]) -> list[dict[str, str]]:
    """Extract OpenAlex 4-tier Topics (`Domain -> Field -> Subfield -> Topic`), avoiding deprecated MAG Concepts."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    candidates = []
    if isinstance(work.get("primary_topic"), dict):
        candidates.append(work["primary_topic"])
    for t in work.get("topics") or []:
        if isinstance(t, dict):
            candidates.append(t)
    for t in candidates:
        t_name = str(t.get("display_name") or "").strip()
        if not t_name or t_name.lower() in seen:
            continue
        seen.add(t_name.lower())
        out.append(
            {
                "topic": t_name,
                "subfield": str((t.get("subfield") or {}).get("display_name") or ""),
                "field": str((t.get("field") or {}).get("display_name") or ""),
                "domain": str((t.get("domain") or {}).get("display_name") or ""),
            }
        )
        if len(out) >= 3:
            break
    return out


def build_literature_evolution_chain(papers: list[PaperSummaryRecord]) -> list[dict[str, Any]]:
    """Construct a chronological Chain-of-Ideas (`CoI-Agent`, Li et al.) separating extracted facts from gap hypotheses."""
    dated = [p for p in papers if p.title.strip()]
    dated.sort(key=lambda r: (r.year if r.year is not None else 9999, -r.cited_by_count, r.title))
    chain: list[dict[str, Any]] = []
    prev_comps: set[str] = set()
    for idx, p in enumerate(dated[:8], start=1):
        cur_comps = set(p.competencies)
        added = sorted(cur_comps - prev_comps)
        transition = (
            f"Detected methodological shift: {', '.join(_CLUSTER_BY_ID[c].label_en for c in added[:2])}"
            if added
            else ("Baseline anchor in resolved corpus" if idx == 1 else "Within-cluster methodological refinement")
        )
        has_verbatim_hook = bool(p.open_hooks)
        bottleneck = (
            p.open_hooks[0]
            if has_verbatim_hook
            else "[Hypothesized gap — verify in full text] Check sensitivity to non-exchangeability, drift, or nuisance error."
        )
        chain.append(
            {
                "step": idx,
                "year": p.year,
                "title": p.title,
                "venue": p.venue,
                "methodological_transition": transition,
                "remaining_bottleneck": bottleneck,
                "bottleneck_extracted_from_text": has_verbatim_hook,
                "openalex_primary_topic": p.openalex_topics[0]["topic"] if p.openalex_topics else "",
            }
        )
        prev_comps |= cur_comps
    return chain


def _is_bibliometrically_resolved_paper(p: PaperSummaryRecord) -> bool:
    """Return True only when a paper record comes from a verified file, BibTeX entry, or scholarly API (never bare title keywords)."""
    if p.source_kind == "title_keyword":
        return False
    return bool(p.authors) or (p.year is not None) or bool(p.doi_or_url) or p.source_kind == "local_file"


def compute_scisci_synthesis_metrics(
    *,
    required_competencies: list[str],
    source_hammer: str,
    bridge_mechanism: str,
    target_failure_regime: str,
    self_profile: ScholarProfile | None,
    collaborators: list[ScholarProfile],
    seed_paper_count: int = 0,
    kill_test_passed: bool = False,
) -> dict[str, Any]:
    """Compute honest portfolio-overlap & LBD bridge heuristics (zero fabricated bibliometric constants)."""
    req = [c for c in required_competencies if c in _CLUSTER_BY_ID]
    owned = set(self_profile.competency_scores.keys()) if (self_profile and self_profile.competency_scores) else set()
    team_owned = owned | {c for cp in collaborators for c in cp.competency_scores}

    has_papers = (
        seed_paper_count > 0
        or bool(self_profile and any(_is_bibliometrically_resolved_paper(p) for p in self_profile.papers))
        or any(_is_bibliometrically_resolved_paper(p) for cp in collaborators for p in cp.papers)
    )
    if has_papers:
        evidence_basis = "BIBLIOMETRIC_GROUNDED"
    elif owned or team_owned:
        evidence_basis = "SKILL_HEURISTIC"
    else:
        evidence_basis = "UNANCHORED_BRAINSTORM"

    if owned:
        relatedness_density: float | None = round(len([c for c in req if c in owned]) / max(1, len(req)), 2)
    elif team_owned:
        relatedness_density = round(len([c for c in req if c in team_owned]) / max(1, len(req)), 2)
    else:
        relatedness_density = None

    has_bridge = len(req) >= 2 and req[0] != req[-1]
    proximal_bridge_candidate = (
        evidence_basis != "UNANCHORED_BRAINSTORM"
        and has_bridge
        and relatedness_density is not None
        and (0.45 <= relatedness_density <= 0.90)
        and kill_test_passed
    )

    return {
        "heuristic_disclaimer": "Exploratory portfolio-overlap and LBD bridge sketch; requires full-text prior-work check and pilot falsification.",
        "evidence_basis": evidence_basis,
        "relatedness_density_omega": relatedness_density,
        "has_cross_cluster_bridge": has_bridge,
        "proximal_bridge_candidate": proximal_bridge_candidate,
        "swanson_lbd_abc_sketch": {
            "A_source_operator": _CLUSTER_BY_ID[source_hammer].label_en if source_hammer in _CLUSTER_BY_ID else source_hammer,
            "B_structural_bridge": _CLUSTER_BY_ID[bridge_mechanism].label_en if bridge_mechanism in _CLUSTER_BY_ID else bridge_mechanism,
            "C_target_failure_hypothesis": target_failure_regime,
        },
    }


def _reconstruct_openalex_abstract(inv_idx: dict[str, list[int]] | None) -> str:
    if not inv_idx or not isinstance(inv_idx, dict):
        return ""
    pos_to_word: dict[int, str] = {}
    for word, positions in inv_idx.items():
        if isinstance(positions, list):
            for p in positions:
                if isinstance(p, int) and 0 <= p < 4000:
                    pos_to_word[p] = str(word)
    if not pos_to_word:
        return ""
    return " ".join(pos_to_word[i] for i in sorted(pos_to_word))


def infer_competencies_from_text(text: str) -> dict[str, int]:
    low = text.lower()
    scores: dict[str, int] = {}
    for cluster in COMPETENCY_TAXONOMY:
        hits = sum(1 for kw in cluster.keywords if kw in low)
        if hits > 0:
            scores[cluster.cluster_id] = hits
    # Recognize standalone programming/statistical language tokens (`R`, `Python`, `C++`)
    if re.search(r"(?<![A-Za-z0-9_])(?:r|python|c\+\+|numpy|scipy|statsmodels|glmnet)(?![A-Za-z0-9_])", low):
        scores["scientific_software_hpc"] = scores.get("scientific_software_hpc", 0) + 1
    return dict(sorted(scores.items(), key=lambda kv: (-kv[1], kv[0])))


def _deduplicate_papers(records: list[PaperSummaryRecord]) -> list[PaperSummaryRecord]:
    out: list[PaperSummaryRecord] = []
    seen: set[str] = set()
    for r in records:
        doi_k = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", r.doi_or_url.strip().lower()).rstrip("/")
        title_k = re.sub(r"[^a-z0-9]+", "", r.title.lower())
        key = f"doi:{doi_k}" if doi_k and "10." in doi_k else f"title:{title_k}"
        if not title_k or key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def _extract_balanced_bib_entries(bib_text: str) -> list[str]:
    entries: list[str] = []
    i = 0
    n = len(bib_text)
    while i < n:
        at_pos = bib_text.find("@", i)
        if at_pos < 0:
            break
        brace_pos = bib_text.find("{", at_pos)
        if brace_pos < 0:
            break
        entry_type = bib_text[at_pos + 1 : brace_pos].strip().lower()
        if not entry_type.isalpha() or entry_type in {"comment", "preamble", "string"}:
            i = brace_pos + 1
            continue
        depth = 0
        j = brace_pos
        while j < n:
            ch = bib_text[j]
            if ch == "{" and (j == 0 or bib_text[j - 1] != "\\"):
                depth += 1
            elif ch == "}" and (j == 0 or bib_text[j - 1] != "\\"):
                depth -= 1
                if depth == 0:
                    entries.append(bib_text[brace_pos + 1 : j])
                    i = j + 1
                    break
            j += 1
        else:
            break
    return entries


def _parse_bib_fields(entry_body: str) -> dict[str, str]:
    comma_pos = entry_body.find(",")
    if comma_pos < 0:
        return {}
    s = entry_body[comma_pos + 1 :]
    fields: dict[str, str] = {}
    i = 0
    n = len(s)
    while i < n:
        while i < n and s[i] in " \t\r\n,":
            i += 1
        if i >= n:
            break
        k_start = i
        while i < n and (s[i].isalnum() or s[i] in "_-"):
            i += 1
        key = s[k_start:i].strip().lower()
        while i < n and s[i] in " \t\r\n":
            i += 1
        if not key or i >= n or s[i] != "=":
            while i < n and s[i] != ",":
                i += 1
            continue
        i += 1
        while i < n and s[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        if s[i] == "{":
            depth = 0
            v_start = i + 1
            while i < n:
                if s[i] == "{" and (i == 0 or s[i - 1] != "\\"):
                    depth += 1
                elif s[i] == "}" and (i == 0 or s[i - 1] != "\\"):
                    depth -= 1
                    if depth == 0:
                        raw_val = s[v_start:i]
                        i += 1
                        break
                i += 1
            else:
                raw_val = s[v_start:]
        elif s[i] == '"':
            i += 1
            v_start = i
            while i < n and not (s[i] == '"' and s[i - 1] != "\\"):
                i += 1
            raw_val = s[v_start:i]
            i += 1
        else:
            v_start = i
            while i < n and s[i] not in ",\r\n":
                i += 1
            raw_val = s[v_start:i]
        cleaned_val = re.sub(r"\s+", " ", raw_val.replace("{", "").replace("}", "")).strip()
        fields[key] = cleaned_val
    return fields


def _parse_bibtex_records(bib_text: str) -> list[PaperSummaryRecord]:
    records: list[PaperSummaryRecord] = []
    for body in _extract_balanced_bib_entries(bib_text):
        fields = _parse_bib_fields(body)
        title = fields.get("title", "").strip()
        if not title:
            continue
        yr_m = re.search(r"\b(19|20)\d{2}\b", fields.get("year", ""))
        yr = int(yr_m.group(0)) if yr_m else None
        venue = fields.get("journal") or fields.get("booktitle") or ""
        abstract = fields.get("abstract", "")
        kw = fields.get("keywords", "")
        blob = f"{title} {venue} {abstract} {kw}"
        comps = list(infer_competencies_from_text(blob).keys())
        hooks = extract_collaborator_hooks([abstract]) if abstract else []
        authors = [a.strip() for a in re.split(r"\s+and\s+", fields.get("author", "")) if a.strip()]
        records.append(
            PaperSummaryRecord(
                title=title,
                year=yr,
                venue=venue,
                doi_or_url=fields.get("doi") or fields.get("url") or "",
                abstract=abstract,
                authors=authors,
                competencies=comps,
                open_hooks=hooks,
                source_kind="bibtex",
            )
        )
    return _deduplicate_papers(records)


_AUTHORED_BIB_STEM_RE = re.compile(r"(?:^|[_-])(?:me|my|own|pub|publications|scholar|cv|author)(?:$|[_-])", re.I)


def _scan_local_research_dir(folder: Path) -> list[PaperSummaryRecord]:
    records: list[PaperSummaryRecord] = []
    if not folder.is_dir():
        return records
    for bib_fp in sorted(folder.rglob("*.bib"))[:8]:
        if _AUTHORED_BIB_STEM_RE.search(bib_fp.stem):
            records.extend(_parse_bibtex_records(bib_fp.read_text(encoding="utf-8", errors="ignore")))
    for tex_fp in sorted(folder.rglob("*.tex"))[:12]:
        raw = tex_fp.read_text(encoding="utf-8", errors="ignore")[:50000]
        t_m = re.search(r"\\title(?:\[[^\]]*\])?\{([^{}\n]{4,200})\}", raw)
        abs_m = re.search(r"\\begin\{abstract\}([\s\S]{20,4000}?)\\end\{abstract\}", raw, re.I)
        if not t_m and not abs_m:
            continue
        title = re.sub(r"\s+", " ", t_m.group(1)).strip() if t_m else tex_fp.stem
        abstract = re.sub(r"\s+", " ", abs_m.group(1)).strip() if abs_m else ""
        comps = list(infer_competencies_from_text(raw).keys())
        hooks = extract_collaborator_hooks([raw])
        records.append(
            PaperSummaryRecord(
                title=title,
                abstract=abstract[:1200],
                competencies=comps,
                open_hooks=hooks,
                source_kind="local_tex",
            )
        )
    for code_fp in (list(sorted(folder.rglob("*.py"))[:8]) + list(sorted(folder.rglob("*.R"))[:6]) + list(sorted(folder.rglob("*.r"))[:4])):
        if any(pt.startswith(".") or pt in {"__pycache__", "venv", ".venv"} for pt in code_fp.relative_to(folder).parts):
            continue
        raw_c = code_fp.read_text(encoding="utf-8", errors="ignore")[:20000]
        comps_c = list(infer_competencies_from_text(raw_c).keys())
        if "scientific_software_hpc" not in comps_c:
            comps_c.append("scientific_software_hpc")
        records.append(
            PaperSummaryRecord(
                title=f"Code artifact: {code_fp.name}",
                competencies=comps_c,
                source_kind="local_code",
            )
        )
    for md_fp in sorted(folder.glob("*.md"))[:6]:
        raw = md_fp.read_text(encoding="utf-8", errors="ignore")[:20000]
        comps = list(infer_competencies_from_text(raw).keys())
        if comps:
            records.append(
                PaperSummaryRecord(
                    title=md_fp.stem,
                    abstract=raw[:600],
                    competencies=comps,
                    open_hooks=extract_collaborator_hooks([raw]),
                    source_kind="local_notes",
                )
            )
    return _deduplicate_papers(records)


def _fetch_openalex_author_papers(query_or_id: str, limit: int = 10, timeout: float = 8.0) -> tuple[str, list[PaperSummaryRecord]]:
    q = query_or_id.strip()
    orcid_m = re.search(r"\b(\d{4}-\d{4}-\d{4}-\d{3}[\dX])\b", q, re.I)
    oa_id_m = re.match(r"^(?:https?://openalex\.org/)?(A\d{5,})$", q, re.I)

    if orcid_m:
        works_url = f"https://api.openalex.org/works?filter=author.orcid:{orcid_m.group(1)}&sort=publication_year:desc&per-page={int(limit)}"
        display = f"ORCID:{orcid_m.group(1)}"
    elif oa_id_m:
        works_url = f"https://api.openalex.org/works?filter=author.id:{oa_id_m.group(1).upper()}&sort=publication_year:desc&per-page={int(limit)}"
        display = oa_id_m.group(1).upper()
    else:
        auth_url = f"https://api.openalex.org/authors?search={urllib.parse.quote(q)}&per-page=1"
        req_a = urllib.request.Request(auth_url, headers={"User-Agent": _HTTP_UA})
        with urllib.request.urlopen(req_a, timeout=timeout) as resp_a:
            a_data = json.loads(resp_a.read().decode("utf-8"))
        results = a_data.get("results") or []
        if not results:
            return q, []
        top_author = results[0]
        aid = str(top_author.get("id", "")).rstrip("/").split("/")[-1]
        display = str(top_author.get("display_name") or q)
        works_url = f"https://api.openalex.org/works?filter=author.id:{aid}&sort=publication_year:desc&per-page={int(limit)}"

    req_w = urllib.request.Request(works_url, headers={"User-Agent": _HTTP_UA})
    with urllib.request.urlopen(req_w, timeout=timeout) as resp_w:
        w_data = json.loads(resp_w.read().decode("utf-8"))

    papers: list[PaperSummaryRecord] = []
    for w in (w_data.get("results") or [])[:limit]:
        title = str(w.get("title") or "").strip()
        if not title:
            continue
        abstract = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
        loc = (w.get("primary_location") or {}).get("source") or {}
        venue = str(loc.get("display_name") or "")
        authors = [
            str((au.get("author") or {}).get("display_name") or "")
            for au in (w.get("authorships") or [])[:6]
            if (au.get("author") or {}).get("display_name")
        ]
        oa_topics = _extract_openalex_4tier_topics(w)
        topic_names = " ".join(t["topic"] + " " + t["subfield"] for t in oa_topics)
        blob = f"{title} {venue} {topic_names} {abstract}"
        papers.append(
            PaperSummaryRecord(
                title=title,
                year=w.get("publication_year"),
                venue=venue,
                doi_or_url=str(w.get("doi") or w.get("id") or ""),
                abstract=abstract[:1600],
                authors=authors,
                cited_by_count=int(w.get("cited_by_count") or 0),
                competencies=list(infer_competencies_from_text(blob).keys()),
                openalex_topics=oa_topics,
                open_hooks=extract_collaborator_hooks([abstract]) if abstract else [],
                source_kind="openalex",
            )
        )
    return display, papers


def resolve_scholar_profile(
    identifier: str = "",
    *,
    role: str = "self",
    bib_path: Path | None = None,
    local_dir: Path | None = None,
    explicit_skills: str = "",
    online: bool = False,
    timeout: float = 8.0,
) -> ScholarProfile:
    """Build a ScholarProfile from any combination of name/ORCID/OpenAlex/Google-Scholar/BibTeX/dir/skills.

    Strictly respects anti-bot/CAPTCHA boundaries: never attempts to solve or bypass Google Scholar CAPTCHAs.
    """
    papers: list[PaperSummaryRecord] = []
    notes: list[str] = []
    sources_used: list[str] = []
    label = identifier.strip() or (" Researcher (Self)" if role == "self" else f"Scholar ({role})").strip()

    if bib_path is not None:
        if not bib_path.is_file():
            raise FileNotFoundError(f"Bibliography file not found: {bib_path}")
        bib_recs = _parse_bibtex_records(bib_path.read_text(encoding="utf-8", errors="ignore"))
        papers.extend(bib_recs)
        sources_used.append(f"bibtex:{bib_path.name}")

    if local_dir is not None:
        if not local_dir.is_dir():
            raise FileNotFoundError(f"Research profile directory not found: {local_dir}")
        dir_recs = _scan_local_research_dir(local_dir)
        papers.extend(dir_recs)
        sources_used.append(f"dir:{local_dir.name}")

    ident = identifier.strip()
    if ident:
        p_cand = Path(ident)
        if p_cand.is_file() and p_cand.suffix.lower() == ".bib":
            papers.extend(_parse_bibtex_records(p_cand.read_text(encoding="utf-8", errors="ignore")))
            sources_used.append(f"bibtex:{p_cand.name}")
            label = p_cand.stem
        elif p_cand.is_dir():
            papers.extend(_scan_local_research_dir(p_cand))
            sources_used.append(f"dir:{p_cand.name}")
            label = p_cand.name
        elif "scholar.google." in ident.lower():
            # Strictly CAPTCHA-safe handling: never bypass anti-bot challenges.
            parsed_q = urllib.parse.parse_qs(urllib.parse.urlparse(ident).query)
            name_hint = (parsed_q.get("name") or parsed_q.get("author") or [""])[0].strip()
            if online and name_hint:
                try:
                    disp, oa_papers = _fetch_openalex_author_papers(name_hint, timeout=timeout)
                    label = disp
                    papers.extend(oa_papers)
                    sources_used.append("openalex_from_name_hint")
                except Exception as exc:
                    notes.append(f"OpenAlex lookup failed ({exc}).")
            notes.append(
                "Google Scholar profile URLs often enforce automated CAPTCHA gates (which PaperArsenal never bypasses). "
                "For reliable offline import, click 'Select all -> Export -> BibTeX' on your profile and pass `--me-bib scholar.bib`, "
                "or pass your ORCID (`0000-...`) with `--online` for disambiguated OpenAlex resolution."
            )
            sources_used.append("google_scholar_url_guidance")
        elif online:
            try:
                disp, oa_papers = _fetch_openalex_author_papers(ident, timeout=timeout)
                label = disp
                papers.extend(oa_papers)
                sources_used.append("openalex")
                if not re.search(r"\b\d{4}-\d{4}-\d{4}-\d{3}[\dX]\b", ident, re.I) and not re.match(r"^A\d{5,}$", ident, re.I):
                    notes.append(f"Resolved author query {ident!r} to top OpenAlex match {disp!r}; pass ORCID (`0000-...`) if disambiguation is needed.")
            except Exception as exc:
                notes.append(f"Online OpenAlex lookup unavailable ({exc}); supply `--me-bib` or `--my-skills` offline.")
        else:
            notes.append(f"Offline mode: author identifier {ident!r} was not queried online (add `--online`, `--me-bib`, or `--my-skills`).")

    papers = _deduplicate_papers(papers)
    comp_scores: dict[str, int] = {}
    oa_topic_counts: dict[str, int] = {}
    venue_counts: dict[str, int] = {}
    all_hooks: list[str] = []
    for p in papers:
        weight_p = 1 if p.source_kind in {"local_code", "local_notes"} else 2
        for cid in p.competencies:
            comp_scores[cid] = comp_scores.get(cid, 0) + weight_p
        for t_obj in p.openalex_topics:
            tn = t_obj.get("topic", "").strip()
            if tn:
                oa_topic_counts[tn] = oa_topic_counts.get(tn, 0) + 1
        if p.venue.strip():
            vn = p.venue.strip()
            venue_counts[vn] = venue_counts.get(vn, 0) + 1
        for hk in p.open_hooks:
            if hk not in all_hooks:
                all_hooks.append(hk)

    if explicit_skills.strip():
        inferred = infer_competencies_from_text(explicit_skills)
        for cid, weight in inferred.items():
            comp_scores[cid] = comp_scores.get(cid, 0) + 3 * weight
        for tok in re.split(r"[,;/|\n]+", explicit_skills.lower()):
            clean_tok = tok.strip().replace("-", "_")
            if clean_tok in _CLUSTER_BY_ID:
                comp_scores[clean_tok] = comp_scores.get(clean_tok, 0) + 4
        sources_used.append("explicit_skills")

    sorted_scores = dict(sorted(comp_scores.items(), key=lambda kv: (-kv[1], kv[0])))
    sorted_topics = dict(sorted(oa_topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10])
    sorted_venues = dict(sorted(venue_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10])
    return ScholarProfile(
        role=role,
        label=label,
        raw_identifier=identifier,
        resolved_via="+".join(sources_used) if sources_used else "unconstrained",
        papers=papers,
        competency_scores=sorted_scores,
        top_competencies=list(sorted_scores.keys())[:5],
        openalex_topic_footprint=sorted_topics,
        venue_footprint=sorted_venues,
        open_hooks=all_hooks[:8],
        notes=notes,
    )


def resolve_seed_paper(spec: str, *, online: bool = False, timeout: float = 8.0) -> PaperSummaryRecord:
    """Resolve a liked/seed paper from local `.tex`/`.md`/`.bib`, arXiv ID/URL, DOI, or title."""
    s = spec.strip()
    p = Path(s)
    if p.is_file():
        if p.suffix.lower() == ".bib":
            recs = _parse_bibtex_records(p.read_text(encoding="utf-8", errors="ignore"))
            if recs:
                return recs[0]
        raw = p.read_text(encoding="utf-8", errors="ignore")[:50000]
        t_m = re.search(r"\\title(?:\[[^\]]*\])?\{([^{}\n]{4,200})\}", raw)
        title = re.sub(r"\s+", " ", t_m.group(1)).strip() if t_m else p.stem
        return PaperSummaryRecord(
            title=title,
            abstract=raw[:1200],
            competencies=list(infer_competencies_from_text(raw).keys()),
            open_hooks=extract_collaborator_hooks([raw]),
            source_kind="local_file",
        )

    arxiv_m = re.search(r"(?:arxiv\.org/(?:abs|pdf)/|^)(\d{4}\.\d{4,5})(?:v\d+)?", s, re.I)
    if online and arxiv_m:
        aid = arxiv_m.group(1)
        url = f"http://export.arxiv.org/api/query?id_list={aid}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _HTTP_UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                xml_txt = resp.read().decode("utf-8", errors="ignore")
            root = ET.fromstring(xml_txt)
            ns = {"a": "http://www.w3.org/2005/Atom"}
            entry = root.find("a:entry", ns)
            if entry is not None:
                title = re.sub(r"\s+", " ", (entry.findtext("a:title", "", ns) or "")).strip()
                summary = re.sub(r"\s+", " ", (entry.findtext("a:summary", "", ns) or "")).strip()
                pub = (entry.findtext("a:published", "", ns) or "")[:4]
                authors = [
                    (au.findtext("a:name", "", ns) or "").strip()
                    for au in entry.findall("a:author", ns)
                ]
                blob = f"{title} {summary}"
                return PaperSummaryRecord(
                    title=title or f"arXiv:{aid}",
                    year=int(pub) if pub.isdigit() else None,
                    venue="arXiv",
                    doi_or_url=f"https://arxiv.org/abs/{aid}",
                    abstract=summary,
                    authors=[a for a in authors if a],
                    competencies=list(infer_competencies_from_text(blob).keys()),
                    open_hooks=extract_collaborator_hooks([summary]),
                    source_kind="arxiv_api",
                )
        except Exception:
            pass

    if online:
        doi_m = re.search(r"(10\.\d{4,9}/[^\s]+)", s)
        oa_url = (
            f"https://api.openalex.org/works/https://doi.org/{urllib.parse.quote(doi_m.group(1))}"
            if doi_m
            else f"https://api.openalex.org/works?search={urllib.parse.quote(s)}&per-page=1"
        )
        try:
            req = urllib.request.Request(oa_url, headers={"User-Agent": _HTTP_UA})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            w = data if doi_m else ((data.get("results") or [None])[0])
            if isinstance(w, dict) and w.get("title"):
                title = str(w.get("title", "")).strip()
                abstract = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
                loc = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
                authors = [
                    str((au.get("author") or {}).get("display_name") or "")
                    for au in (w.get("authorships") or [])[:6]
                    if (au.get("author") or {}).get("display_name")
                ]
                oa_topics = _extract_openalex_4tier_topics(w)
                t_str = " ".join(t["topic"] + " " + t["subfield"] for t in oa_topics)
                blob = f"{title} {loc} {t_str} {abstract}"
                return PaperSummaryRecord(
                    title=title,
                    year=w.get("publication_year"),
                    venue=str(loc),
                    doi_or_url=str(w.get("doi") or w.get("id") or ""),
                    abstract=abstract,
                    authors=authors,
                    cited_by_count=int(w.get("cited_by_count") or 0),
                    competencies=list(infer_competencies_from_text(blob).keys()),
                    openalex_topics=oa_topics,
                    open_hooks=extract_collaborator_hooks([abstract]) if abstract else [],
                    source_kind="openalex",
                )
        except Exception:
            pass

    return PaperSummaryRecord(
        title=s,
        competencies=list(infer_competencies_from_text(s).keys()),
        source_kind="title_keyword",
    )


def classify_mastery_zone(
    required_clusters: list[str],
    self_profile: ScholarProfile | None,
    collaborator_profiles: list[ScholarProfile] | None = None,
) -> dict[str, Any]:
    """Classify whether a research problem is directly tractable, 1-2 week learnable, or needs a co-author."""
    req = [c for c in required_clusters if c in _CLUSTER_BY_ID]
    owned = set(self_profile.competency_scores.keys()) if (self_profile and self_profile.competency_scores) else set()
    collab_owned: dict[str, list[str]] = {}
    for cp in collaborator_profiles or []:
        for cid in cp.competency_scores:
            collab_owned.setdefault(cid, []).append(cp.label)

    if not owned:
        ramp = [
            {
                "cluster_id": cid,
                "label_en": _CLUSTER_BY_ID[cid].label_en,
                "label_zh": _CLUSTER_BY_ID[cid].label_zh,
                "bridge_focus_en": _CLUSTER_BY_ID[cid].bridge_focus_en,
                "bridge_focus_zh": _CLUSTER_BY_ID[cid].bridge_focus_zh,
                "canonical_refs": list(_CLUSTER_BY_ID[cid].canonical_refs),
            }
            for cid in req[:2]
        ]
        return {
            "tier": "STRETCH_LEARNABLE",
            "owned_overlap": [],
            "learnable_bridges": req[:2],
            "coauthor_covered": {k: v for k, v in collab_owned.items() if k in req},
            "ramp_up_modules": ramp,
            "summary_zh": "尚未提供你的个人历史论文/技能画像；已为你拆出破题最核心的 1-2 个速成技术模块（1-2 周可定向啃下）。",
            "summary_en": "No personal paper/skill profile supplied yet; extracted the 1-2 core bridge modules needed for a 1-2 week targeted ramp-up.",
        }

    overlap = [c for c in req if c in owned]
    gaps = [c for c in req if c not in owned]
    covered_by_coauthor = [c for c in gaps if c in collab_owned]
    unowned_solo_gaps = [c for c in gaps if c not in collab_owned]

    ramp_modules = [
        {
            "cluster_id": cid,
            "label_en": _CLUSTER_BY_ID[cid].label_en,
            "label_zh": _CLUSTER_BY_ID[cid].label_zh,
            "bridge_focus_en": _CLUSTER_BY_ID[cid].bridge_focus_en,
            "bridge_focus_zh": _CLUSTER_BY_ID[cid].bridge_focus_zh,
            "canonical_refs": list(_CLUSTER_BY_ID[cid].canonical_refs),
            "covered_by_collaborators": collab_owned.get(cid, []),
        }
        for cid in gaps[:3]
    ]

    if not gaps:
        return {
            "tier": "DIRECT_MASTERY",
            "owned_overlap": overlap,
            "learnable_bridges": [],
            "coauthor_covered": {},
            "ramp_up_modules": [],
            "summary_zh": f"现成功底可直接驾驭（核心工具 {len(overlap)}/{max(1, len(req))} 已在你的舒适区，可直接启动 Pilot 实验冲击高区分度结论）。",
            "summary_en": f"Directly within your existing toolkit ({len(overlap)}/{max(1, len(req))} core competencies owned; ready for immediate pilot execution).",
        }
    if covered_by_coauthor and not unowned_solo_gaps:
        who = ", ".join(sorted({nm for c in covered_by_coauthor for nm in collab_owned[c]}))
        return {
            "tier": "COAUTHOR_COMPLEMENT",
            "owned_overlap": overlap,
            "learnable_bridges": gaps,
            "coauthor_covered": {c: collab_owned[c] for c in covered_by_coauthor},
            "ramp_up_modules": ramp_modules,
            "summary_zh": f"天然互补合作甜点：你掌握核心底盘（{len(overlap)} 项），缺失拼图恰好由 {who} 补齐——最适合做出 85 分留白初稿去连线合作。",
            "summary_en": f"Complementary co-author sweet spot: you own {len(overlap)} core tool(s) and {who} covers the complementary bridge.",
        }
    if len(unowned_solo_gaps) <= 2 and (overlap or covered_by_coauthor):
        gap_names_zh = "、".join(_CLUSTER_BY_ID[c].label_zh for c in unowned_solo_gaps)
        gap_names_en = ", ".join(_CLUSTER_BY_ID[c].label_en for c in unowned_solo_gaps)
        return {
            "tier": "STRETCH_LEARNABLE",
            "owned_overlap": overlap,
            "learnable_bridges": unowned_solo_gaps,
            "coauthor_covered": {c: collab_owned[c] for c in covered_by_coauthor},
            "ramp_up_modules": ramp_modules,
            "summary_zh": f"黄金“跳一跳”甜点区：复用你已有的 {len(overlap)} 项看家本领，仅需花 1-2 周定向补学【{gap_names_zh}】即可完全驾驭。",
            "summary_en": f"Golden proximal-mastery zone: leverages {len(overlap)} existing strength(s) plus a bounded 1-2 week ramp-up in [{gap_names_en}].",
        }
    return {
        "tier": "HIGH_STRETCH",
        "owned_overlap": overlap,
        "learnable_bridges": unowned_solo_gaps,
        "coauthor_covered": {c: collab_owned[c] for c in covered_by_coauthor},
        "ramp_up_modules": ramp_modules,
        "summary_zh": f"跨度偏大（需同时新补 {len(unowned_solo_gaps)} 项陌生机制），建议缩窄切口或引入拥有对应工具箱的合作者。",
        "summary_en": f"High stretch ({len(unowned_solo_gaps)} unfamiliar core toolkits); narrow the problem formulation or pair with a specialist co-author.",
    }


_VENUE_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "jasa": ("JASA (T&M)", "JASA (ACS)"),
    "jasa-tm": ("JASA (T&M)",),
    "jasa_tm": ("JASA (T&M)",),
    "jasa (t&m)": ("JASA (T&M)",),
    "jasa tm": ("JASA (T&M)",),
    "jasa-acs": ("JASA (ACS)",),
    "jasa_acs": ("JASA (ACS)",),
    "jasa (acs)": ("JASA (ACS)",),
    "jasa acs": ("JASA (ACS)",),
    "aos": ("AoS",),
    "annals of statistics": ("AoS",),
    "biometrika": ("Biometrika",),
    "technometrics": ("Technometrics",),
    "juq": ("SIAM/ASA JUQ",),
    "siam/asa juq": ("SIAM/ASA JUQ",),
    "siam juq": ("SIAM/ASA JUQ",),
    "aistats": ("AISTATS",),
    "icml": ("ICML",),
    "neurips": ("NeurIPS",),
    "nips": ("NeurIPS",),
    "iclr": ("ICLR",),
    "acl": ("ACL",),
    "emnlp": ("ACL",),
    "ms": ("Management Science",),
    "management science": ("Management Science",),
    "or": ("Operations Research",),
    "operations research": ("Operations Research",),
    "ejs": ("Electronic Journal of Statistics",),
    "electronic journal of statistics": ("Electronic Journal of Statistics",),
}


def _match_requested_venues(venue_spec: str) -> tuple[list[VenueSweetSpotProfile], list[str]]:
    raw = venue_spec.strip()
    if not raw or raw.lower() == "auto":
        return list(VENUE_PROFILES), []
    by_id = {vp.venue_id: vp for vp in VENUE_PROFILES}
    by_low = {vp.venue_id.lower(): vp for vp in VENUE_PROFILES}
    by_disp = {vp.display_name.lower(): vp for vp in VENUE_PROFILES}
    tokens = [re.sub(r"\s+", " ", t.strip().lower()) for t in raw.split(",") if t.strip()]
    matched: list[VenueSweetSpotProfile] = []
    unrecognized: list[str] = []
    for tok in tokens:
        if tok in _VENUE_ALIAS_MAP:
            for vid in _VENUE_ALIAS_MAP[tok]:
                if vid in by_id and by_id[vid] not in matched:
                    matched.append(by_id[vid])
        elif tok in by_low:
            if by_low[tok] not in matched:
                matched.append(by_low[tok])
        elif tok in by_disp:
            if by_disp[tok] not in matched:
                matched.append(by_disp[tok])
        else:
            unrecognized.append(tok)
    return (matched if matched else list(VENUE_PROFILES)), unrecognized


def rank_venue_sweet_spots(
    *,
    topic_clusters: list[str],
    self_profile: ScholarProfile | None,
    collaborator_profiles: list[ScholarProfile] | None = None,
    seed_papers: list[PaperSummaryRecord] | None = None,
    venue_spec: str = "auto",
    has_real_dataset: bool = False,
    has_hpc_gpu: bool = True,
) -> dict[str, Any]:
    """Rank venues via 4-factor bibliometric model (TopicSimilarity + RelatednessDensity + AuthorVenueAffinity + ReferenceOverlap)."""
    candidates, unrecognized_venues = _match_requested_venues(venue_spec)
    owned = set(self_profile.competency_scores.keys()) if (self_profile and self_profile.competency_scores) else set()
    collab = {cid for cp in (collaborator_profiles or []) for cid in cp.competency_scores}
    combined_skills = owned | collab
    active_topic = set(topic_clusters)

    hist_venues: dict[str, int] = {}
    for prof in ([self_profile] if self_profile else []) + list(collaborator_profiles or []):
        for vn, cnt in prof.venue_footprint.items():
            hist_venues[vn.lower()] = hist_venues.get(vn.lower(), 0) + cnt
    ref_venues: list[str] = [p.venue.lower() for p in (seed_papers or []) if p.venue.strip()]

    has_theory_muscle = bool(
        {"asymptotics_empirical_process", "concentration_martingales", "high_dim_selective_inference"} & (combined_skills or active_topic)
    )

    scored: list[dict[str, Any]] = []
    for vp in candidates:
        vp_set = set(vp.core_clusters)
        topic_sim = len(vp_set & active_topic) / max(1, min(3, len(active_topic))) if active_topic else 0.45
        rel_density = len(vp_set & combined_skills) / max(1, min(3, len(vp_set))) if combined_skills else 0.45

        vid_tokens = [vp.venue_id.split("(")[0].strip().lower(), vp.display_name.split("(")[0].strip().lower()]
        author_affinity_hits = sum(
            cnt for h_vn, cnt in hist_venues.items() if any(tok and tok in h_vn for tok in vid_tokens)
        )
        ref_overlap_hits = sum(
            1 for r_vn in ref_venues if any(tok and tok in r_vn for tok in vid_tokens)
        )
        passport_bonus = min(8.0, 2.5 * author_affinity_hits + 3.0 * ref_overlap_hits)

        score = 46.0 + 24.0 * min(1.0, topic_sim) + 18.0 * min(1.0, rel_density) + passport_bonus + 2.0 * vp.speed_score
        if vp.proof_bar >= 5 and not has_theory_muscle:
            score -= 18.0
        if vp.real_data_bar >= 5 and not has_real_dataset and not collab:
            score -= 14.0
        if vp.compute_bar >= 4 and not has_hpc_gpu:
            score -= 12.0
        score = round(max(15.0, min(96.0, score)), 1)

        scored.append(
            {
                "venue_id": vp.venue_id,
                "display_name": vp.display_name,
                "family": vp.family,
                "heuristic_fit_index": score,
                "bibliometric_components": {
                    "topic_similarity": round(min(1.0, topic_sim), 2),
                    "relatedness_density": round(min(1.0, rel_density), 2),
                    "author_venue_affinity_hits": author_affinity_hits,
                    "reference_venue_overlap_hits": ref_overlap_hits,
                },
                "bars": {
                    "proof_depth": vp.proof_bar,
                    "real_data": vp.real_data_bar,
                    "compute_scale": vp.compute_bar,
                    "turnaround_speed": vp.speed_score,
                },
                "sweet_spot_zh": vp.sweet_spot_zh,
                "sweet_spot_en": vp.sweet_spot_en,
                "killer_trap_zh": vp.killer_trap_zh,
                "killer_trap_en": vp.killer_trap_en,
            }
        )

    scored.sort(key=lambda r: (-r["heuristic_fit_index"], r["venue_id"]))
    primary = scored[0]
    in_list_alts = [r["venue_id"] for r in scored[1:]]
    stretch_pool = [r for r in VENUE_PROFILES if r.proof_bar >= 4 or r.venue_id in {"JASA (T&M)", "AoS", "ICML", "Management Science", "Operations Research"}]
    backup_pool = [
        r for r in scored[1:]
        if r["venue_id"] in {"AISTATS", "Technometrics", "Electronic Journal of Statistics", "SIAM/ASA JUQ", "Biometrika"}
    ] or scored[1:2]

    external_stretch = next(
        (vp.venue_id for vp in stretch_pool if vp.venue_id != primary["venue_id"] and (not active_topic or set(vp.core_clusters) & active_topic)),
        "JASA (T&M)" if primary["venue_id"] != "JASA (T&M)" else "AoS",
    )
    stretch_name = in_list_alts[0] if (venue_spec.strip().lower() not in {"", "auto"} and in_list_alts) else external_stretch
    backup_name = backup_pool[0]["venue_id"] if backup_pool else (in_list_alts[-1] if in_list_alts else "Electronic Journal of Statistics")

    return {
        "note": "Heuristic venue-fit & feasibility routing index (not an empirical acceptance probability).",
        "unrecognized_venues": unrecognized_venues,
        "primary_sweet_spot": primary,
        "stretch_ceiling_venue": stretch_name,
        "external_stretch_venue": external_stretch,
        "fast_landing_backup_venue": backup_name,
        "ranked_venues": scored[:6],
    }


def _select_active_clusters(
    topic: str,
    self_profile: ScholarProfile | None,
    collaborators: list[ScholarProfile],
    seed_papers: list[PaperSummaryRecord],
    venue_spec: str,
) -> list[str]:
    merged: dict[str, int] = {}
    for cid, w in infer_competencies_from_text(topic).items():
        merged[cid] = merged.get(cid, 0) + 4 * w
    for sp in seed_papers:
        for cid in sp.competencies:
            merged[cid] = merged.get(cid, 0) + 3
    for cp in collaborators:
        for cid in cp.top_competencies[:3]:
            merged[cid] = merged.get(cid, 0) + 2
    if self_profile:
        for cid in self_profile.top_competencies[:3]:
            merged[cid] = merged.get(cid, 0) + 2
    if not merged:
        vps, _ = _match_requested_venues(venue_spec)
        for cid in vps[0].core_clusters[:3]:
            merged[cid] = 2
    return [k for k, _ in sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))][:4]


def run_multi_anchor_synthesis(
    *,
    topic: str = "",
    venue: str = "auto",
    me: str = "",
    me_bib: Path | None = None,
    me_dir: Path | None = None,
    my_skills: str = "",
    scholars: list[str] | None = None,
    liked_papers: list[str] | None = None,
    has_real_dataset: bool = False,
    has_hpc_gpu: bool = True,
    online: bool = False,
) -> dict[str, Any]:
    """Synthesize mastery-calibrated, venue-routed research blueprints from any combination of anchors."""
    self_prof = (
        resolve_scholar_profile(
            me,
            role="self",
            bib_path=me_bib,
            local_dir=me_dir,
            explicit_skills=my_skills,
            online=online,
        )
        if (me.strip() or me_bib or me_dir or my_skills.strip())
        else None
    )

    collab_profs: list[ScholarProfile] = []
    for idx, raw_sc in enumerate(scholars or [], start=1):
        role = "advisor" if idx == 1 and len(scholars or []) >= 2 else "collaborator"
        ident = raw_sc.strip()
        if ":" in ident and ident.split(":", 1)[0].lower() in {"advisor", "collaborator", "mentor", "peer"}:
            r_tag, ident = ident.split(":", 1)
            role = "advisor" if r_tag.lower() in {"advisor", "mentor"} else "collaborator"
        collab_profs.append(resolve_scholar_profile(ident.strip(), role=role, online=online))

    seed_recs = [resolve_seed_paper(sp, online=online) for sp in (liked_papers or []) if sp.strip()]
    all_resolved_papers: list[PaperSummaryRecord] = [
        p
        for p in (
            list(seed_recs)
            + [p for cp in collab_profs for p in cp.papers[:4]]
            + ([p for p in self_prof.papers[:4]] if self_prof else [])
        )
        if _is_bibliometrically_resolved_paper(p)
    ]

    topic_matched_clusters = infer_competencies_from_text(topic)
    has_any_grounded_anchor = (
        bool(topic_matched_clusters)
        or any(sp.competencies for sp in seed_recs)
        or bool(all_resolved_papers)
        or bool(self_prof and self_prof.competency_scores)
        or any(cp.competency_scores for cp in collab_profs)
    )
    if topic.strip() and not has_any_grounded_anchor:
        return {
            "status": "ABSTAIN_UNRECOGNIZED_TOPIC",
            "topic_resolved": topic.strip(),
            "is_broad_exploration": True,
            "self_profile": self_prof.to_dict() if self_prof else None,
            "collaborators": [cp.to_dict() for cp in collab_profs],
            "seed_papers": [sp.to_dict() for sp in seed_recs],
            "literature_evolution_chain": [],
            "active_competency_clusters": [],
            "external_signals": {"openalex": {"online": online, "recent_works_count": 0, "top_anchors": []}, "nsf": {"online": online, "sample_count": 0, "sample_awards": []}},
            "venue_sweet_spots": {
                "note": "Abstained: topic contained zero recognized quantitative domain terms and zero resolved paper/scholar anchors.",
                "unrecognized_venues": [],
                "primary_sweet_spot": {"venue_id": "UNRESOLVED", "heuristic_fit_index": None, "sweet_spot_zh": "请先提供具体定量研究方向、代表论文或个人 .bib", "sweet_spot_en": "Provide a concrete quantitative topic, seed paper, or BibTeX profile first.", "killer_trap_zh": "切勿在无领域锚点时强行套模板", "killer_trap_en": "Abstaining rather than recycling generic templates on unrecognized input."},
                "stretch_ceiling_venue": "UNRESOLVED",
                "external_stretch_venue": "UNRESOLVED",
                "fast_landing_backup_venue": "UNRESOLVED",
                "ranked_venues": [],
            },
            "blueprints": [],
            "socratic_narrowing_questions": {
                "zh": [
                    f"未从 `{topic.strip()}` 中识别出已知统计 / 机器学习 / 运筹 / UQ 领域概念，系统已主动中止模板生成（拒绝瞎编分数）。",
                    "请补充具体研究子方向关键词（如 conformal prediction / KV-cache quantization / inventory optimization / causal DML），或传入 `--paper` / `--me-bib` / `--online`。",
                ],
                "en": [
                    f"No recognized statistics, ML, OR, or UQ concepts matched `{topic.strip()}`; abstaining rather than fabricating fit scores.",
                    "Supply concrete quantitative keywords, a seed paper (`--paper`), a BibTeX export (`--me-bib`), or enable `--online`.",
                ],
            },
        }

    active_clusters = _select_active_clusters(topic, self_prof, collab_profs, seed_recs, venue)
    literature_chain = build_literature_evolution_chain(all_resolved_papers)

    venue_routing = rank_venue_sweet_spots(
        topic_clusters=active_clusters,
        self_profile=self_prof,
        collaborator_profiles=collab_profs,
        seed_papers=seed_recs,
        venue_spec=venue,
        has_real_dataset=has_real_dataset,
        has_hpc_gpu=has_hpc_gpu,
    )

    primary_venue = venue_routing["primary_sweet_spot"]["venue_id"]
    stretch_venue = venue_routing["stretch_ceiling_venue"]
    backup_venue = venue_routing["fast_landing_backup_venue"]

    topic_label = topic.strip() or (
        seed_recs[0].title if seed_recs else (
            f"{collab_profs[0].label} x {collab_profs[1].label} Intersection"
            if len(collab_profs) >= 2
            else (_CLUSTER_BY_ID[active_clusters[0]].label_en if active_clusters else "Quantitative Statistical & ML Inference")
        )
    )

    oa_signal = fetch_openalex_signal(topic_label) if online else {"online": False, "recent_works_count": 0, "top_anchors": []}
    nsf_signal = fetch_nsf_funding_signal(topic_label.split()[0] if topic_label else "statistics") if online else {"online": False, "sample_count": 0, "sample_awards": []}
    if not all_resolved_papers and oa_signal.get("top_anchors"):
        oa_anchor_recs = [
            PaperSummaryRecord(
                title=str(a.get("title") or ""),
                year=a.get("year"),
                doi_or_url=str(a.get("doi") or ""),
                cited_by_count=int(a.get("cited_by_count") or 0),
                competencies=list(infer_competencies_from_text(str(a.get("title") or "")).keys()),
                source_kind="openalex_topic_anchor",
            )
            for a in oa_signal["top_anchors"]
            if a.get("title")
        ]
        literature_chain = build_literature_evolution_chain(oa_anchor_recs)

    own_top = (self_prof.top_competencies[0] if (self_prof and self_prof.top_competencies) else (active_clusters[0] if active_clusters else "conformal_distribution_free"))
    bridge_cand = next(
        (c for c in active_clusters if c != own_top),
        "concentration_martingales" if own_top != "concentration_martingales" else "causal_semiparametrics",
    )
    collab_label = " & ".join(cp.label for cp in collab_profs) if collab_profs else ""
    collab_hook = next(
        (hk for cp in collab_profs for hk in cp.open_hooks),
        next((hk for sp in seed_recs for hk in sp.open_hooks), ""),
    )
    prior_anchor = (
        seed_recs[0].title
        if seed_recs
        else (oa_signal["top_anchors"][0]["title"] if oa_signal.get("top_anchors") else f"standard baselines in {topic_label}")
    )

    blueprints: list[CandidateBlueprint] = []
    dom_tpl = _domain_template_for_cluster(own_top, topic_label, prior_anchor)

    # Blueprint 1: Direct-Mastery / Fast High-Certainty Stress-Test & Repair
    req_1 = [own_top]
    m1 = classify_mastery_zone(req_1, self_prof, collab_profs)
    w1 = dom_tpl["w1"]
    kt1 = evaluate_reduction_kill_test(
        proposed_idea=dom_tpl["title1_en"],
        closest_prior_paper=prior_anchor,
        distinct_mechanism_witness=w1,
        novelty_axes={"stronger": True, "broader": True},
    )
    blueprints.append(
        CandidateBlueprint(
            option_id=1,
            archetype="direct_mastery_stress_repair",
            title_en=dom_tpl["title1_en"],
            title_zh=dom_tpl["title1_zh"],
            core_question_zh=dom_tpl["q1_zh"],
            core_question_en=dom_tpl["q1_en"],
            mechanism_zh=f"直接动用你最熟的【{_CLUSTER_BY_ID[own_top].label_zh}】底盘：先复现高引基线并画出精确退化边界曲线，再给出针对性的可验证修正机制与理论/实证保证。",
            mechanism_en=f"Anchor on your core `{_CLUSTER_BY_ID[own_top].label_en}` toolkit: map the exact empirical breakdown curve of `{prior_anchor[:48]}`, then establish a targeted, verifiable correction.",
            structural_obstruction_witness=w1,
            kill_test_result=kt1,
            required_competencies=req_1,
            mastery_tier=m1["tier"],
            mastery_summary_zh=m1["summary_zh"],
            mastery_summary_en=m1["summary_en"],
            ramp_up_modules=m1["ramp_up_modules"],
            recommended_primary_venue=primary_venue,
            stretch_venue=stretch_venue,
            backup_venue=backup_venue,
            pilot_falsification_plan_zh=dom_tpl["pilot1_zh"],
            pilot_falsification_plan_en=dom_tpl["pilot1_en"],
            collaborator_15pct_slot_zh=(
                f"留给 {collab_label} 的合作接口：请对方提供真实业务/领域基准数据集替换占位算例，并共同把关领域假设解释。"
                if collab_label
                else "合作留白接口：初稿跑通公开基准与核心分析后，留出真实领域数据验证章节与合作者共创。"
            ),
            collaborator_15pct_slot_en=(
                f"Co-design slot for {collab_label}: plug their domain benchmark/dataset into the application section and co-shape the substantive framing."
                if collab_label
                else "Co-design slot: reserve the real-world domain benchmark section so a domain co-author can contribute proprietary data and domain framing."
            ),
            fit_score=round(float(venue_routing["primary_sweet_spot"]["heuristic_fit_index"]), 1),
            scisci_metrics=compute_scisci_synthesis_metrics(
                required_competencies=req_1,
                source_hammer=own_top,
                bridge_mechanism=own_top,
                target_failure_regime=w1[:88],
                self_profile=self_prof,
                collaborators=collab_profs,
                seed_paper_count=len(all_resolved_papers),
                kill_test_passed=not kt1["killed"],
            ),
        )
    )

    # Blueprint 2: Golden Proximal-Mastery Zone (Core Foundation + 1 Targeted Bridge Module)
    req_2 = [own_top, bridge_cand]
    m2 = classify_mastery_zone(req_2, self_prof, collab_profs)
    w2 = dom_tpl["w2"]
    kt2 = evaluate_reduction_kill_test(
        proposed_idea=f"Bridging {_CLUSTER_BY_ID[own_top].label_en} with {_CLUSTER_BY_ID[bridge_cand].label_en} for {topic_label}",
        closest_prior_paper=prior_anchor,
        distinct_mechanism_witness=w2,
        novelty_axes={"higher": True, "stronger": True, "faster": True},
    )
    blueprints.append(
        CandidateBlueprint(
            option_id=2,
            archetype="proximal_stretch_sweet_spot",
            title_en=dom_tpl["title2_en"],
            title_zh=f"【黄金跳一跳·冲顶首选】融合{_CLUSTER_BY_ID[own_top].label_zh[:8]}与{_CLUSTER_BY_ID[bridge_cand].label_zh[:8]}的 {topic_label[:26]} 新机制",
            core_question_zh=f"如何只多补学一个【{_CLUSTER_BY_ID[bridge_cand].label_zh}】核心模块，就把你在 {topic_label[:24]} 上的现有方案拔高到 `{primary_venue}` / `{stretch_venue}` 的机制深度？",
            core_question_en=f"How does adding one bounded `{_CLUSTER_BY_ID[bridge_cand].label_en}` bridge module resolve `{w2[:72]}` for `{primary_venue}` / `{stretch_venue}`?",
            mechanism_zh=(
                f"以【{_CLUSTER_BY_ID[own_top].label_zh}】为主干，针对性引入【{_CLUSTER_BY_ID[bridge_cand].label_zh}】攻克朴素基线的结构性瓶颈（{w2[:54]}）。"
            ),
            mechanism_en=(
                f"Pair your `{_CLUSTER_BY_ID[own_top].label_en}` foundation with `{_CLUSTER_BY_ID[bridge_cand].label_en}` "
                "to resolve the exact structural bottleneck where baseline approximations break."
            ),
            structural_obstruction_witness=w2,
            kill_test_result=kt2,
            required_competencies=req_2,
            mastery_tier=m2["tier"],
            mastery_summary_zh=m2["summary_zh"],
            mastery_summary_en=m2["summary_en"],
            ramp_up_modules=m2["ramp_up_modules"],
            recommended_primary_venue=primary_venue,
            stretch_venue=stretch_venue,
            backup_venue=backup_venue,
            pilot_falsification_plan_zh=f"先读完下方定向速成清单里的锚点文献，再用配对实验脚本验证新机制确实消除了原基线的退化缺口（{dom_tpl['pilot1_zh']}）。",
            pilot_falsification_plan_en=f"Complete the targeted bridge reading, then run a paired falsification benchmark ({dom_tpl['pilot1_en']}).",
            collaborator_15pct_slot_zh=(
                f"留给 {collab_label} 的合作接口：围绕对方论文留下的“{collab_hook[:70] or '开放边界条件'}”，共同敲定推论与真实场景实验。"
                if collab_label
                else "合作留白接口：把下界推论或行业真实基准实验留作开放共创章节，方便与目标领域资深学者开展实质合著。"
            ),
            collaborator_15pct_slot_en=(
                f"Co-design slot for {collab_label}: connect directly to their open problem (`{collab_hook[:80] or 'unaddressed boundary regime'}`) and co-author the real benchmark."
                if collab_label
                else "Co-design slot: keep one sharp lower-bound corollary or flagship domain benchmark open for a domain co-author's substantive contribution."
            ),
            fit_score=round(float(venue_routing["primary_sweet_spot"]["heuristic_fit_index"]), 1),
            scisci_metrics=compute_scisci_synthesis_metrics(
                required_competencies=req_2,
                source_hammer=own_top,
                bridge_mechanism=bridge_cand,
                target_failure_regime=w2[:88],
                self_profile=self_prof,
                collaborators=collab_profs,
                seed_paper_count=len(all_resolved_papers),
                kill_test_passed=not kt2["killed"],
            ),
        )
    )

    # Blueprint 3: Collaborator Synergy Bridge OR Downstream Utility / Reproducible Package Angle
    third_cluster = (
        collab_profs[-1].top_competencies[0]
        if (collab_profs and collab_profs[-1].top_competencies)
        else ("operations_management_decision" if "Management" in primary_venue else "scientific_software_hpc")
    )
    req_3 = list(dict.fromkeys([own_top, third_cluster]))
    m3 = classify_mastery_zone(req_3, self_prof, collab_profs)
    w3 = dom_tpl["w3"]
    kt3 = evaluate_reduction_kill_test(
        proposed_idea=f"Complementary bridge across {collab_label or topic_label}",
        closest_prior_paper=prior_anchor,
        distinct_mechanism_witness=w3,
        novelty_axes={"cheaper": True, "broader": True, "higher": True},
    )
    blueprints.append(
        CandidateBlueprint(
            option_id=3,
            archetype="collaborator_or_decision_bridge",
            title_en=dom_tpl["title3_en"],
            title_zh=(
                f"【合作连线·优势互补】精准接住 {collab_label} 开放痛点的联合研究方案"
                if collab_label
                else f"【下游效用·开源抓手】从代理指标走向真实任务效用的 {topic_label[:26]}"
            ),
            core_question_zh=(
                f"如何把你的方法底盘接进 {collab_label} 近期工作明确留下的“{collab_hook[:68] or '未解边界'}”，做出双方互补的合作研究？"
                if collab_label
                else f"当代理评价指标与真实下游任务效用脱钩（{w3[:50]}）时，现有 `{prior_anchor[:36]}` 会在哪类场景失效？"
            ),
            core_question_en=(
                f"How can your methodological toolkit resolve `{collab_hook[:80] or 'the open bottleneck'}` in {collab_label}'s recent work?"
                if collab_label
                else f"Where do standard proxy metrics in `{topic_label[:45]}` decouple from downstream task utility (`{w3[:65]}`)?"
            ),
            mechanism_zh="围绕目标圈子核心真实评价口径重构目标与评测，并配套干净可复现的开源函数接口（Python/R）。",
            mechanism_en="Align optimization and evaluation directly with downstream task utility, paired with a clean reproducible Python/R software primitive.",
            structural_obstruction_witness=w3,
            kill_test_result=kt3,
            required_competencies=req_3,
            mastery_tier=m3["tier"],
            mastery_summary_zh=m3["summary_zh"],
            mastery_summary_en=m3["summary_en"],
            ramp_up_modules=m3["ramp_up_modules"],
            recommended_primary_venue=primary_venue,
            stretch_venue=stretch_venue,
            backup_venue=backup_venue,
            pilot_falsification_plan_zh="先在公开标准数据上跑出 1 张“传统代理指标接近但真实下游任务效用拉开显著差距”的配对对比图，验证成立后再推进全文。",
            pilot_falsification_plan_en="Produce 1 paired plot on public data showing sharp downstream task/decision separation despite similar proxy scores before full drafting.",
            collaborator_15pct_slot_zh=(
                f"给 {collab_label} 预留的合著接口：带着跑通的公开基线对比图与清晰问题定义，邀请对方指导领域假设合理性并补充真实场景实验。"
                if collab_label
                else "合作留白接口：公开基准与软件接口跑通后，可邀请拥有领域真实场景经验的合作者共同完成实证扩展。"
            ),
            collaborator_15pct_slot_en=(
                f"Co-author hook for {collab_label}: bring a reproducible baseline comparison and problem formulation, inviting their domain critique and real-world benchmark."
                if collab_label
                else "Co-author hook: clean working prototype and software API ready for domain benchmark collaboration."
            ),
            fit_score=round(float(venue_routing["primary_sweet_spot"]["heuristic_fit_index"]), 1),
            scisci_metrics=compute_scisci_synthesis_metrics(
                required_competencies=req_3,
                source_hammer=own_top,
                bridge_mechanism=third_cluster,
                target_failure_regime=collab_hook[:80] if collab_hook else w3[:88],
                self_profile=self_prof,
                collaborators=collab_profs,
                seed_paper_count=len(all_resolved_papers),
                kill_test_passed=not kt3["killed"],
            ),
        )
    )

    is_broad = (len(topic.strip().split()) <= 3 and not seed_recs) or venue.strip().lower() in {"", "auto"} or self_prof is None
    narrowing_questions_zh: list[str] = []
    narrowing_questions_en: list[str] = []
    if self_prof is None or not self_prof.top_competencies:
        narrowing_questions_zh.append(
            "【校准你的舒适区】你过去最顺手的看家工具是哪一类（例如：渐近理论/经验过程、共形预测/鞅检验、核方法/GP、因果计量、还是 PyTorch 大模型实验）？也可以直接把 Google Scholar 导出的 `.bib` 喂给 `--me-bib`。"
        )
        narrowing_questions_en.append(
            "[Calibrate your comfort zone] Which methodological toolkit feels effortless to you today (e.g., asymptotics, conformal/martingales, kernels/GPs, causal DML, or PyTorch/LLM benchmarks)? You can also pass `--me-bib scholar.bib`."
        )
    if venue.strip().lower() in {"", "auto", "jasa"}:
        narrowing_questions_zh.append(
            f"【锁定最高性价比刊会】你这轮更想要：① 速度快、单卡/CPU 就能冲顶会的 `{backup_venue}` / `ICML`，② 统计硬牌面（需要 1 个真实数据集）的 `JASA (T&M)`，还是 ③ 稳扎稳打保底快发的 `Technometrics` / `EJS`？"
        )
        narrowing_questions_en.append(
            f"[Lock venue ROI] Do you prefer (1) fast ML conference cycle (`{backup_venue}` / `ICML`), (2) flagship stats journal with 1 real dataset (`JASA (T&M)`), or (3) high-certainty methodological landing (`Technometrics` / `EJS`)?"
        )
    narrowing_questions_zh.append(
        "【拍板开跑初稿】上面 3 条路线（方案 1 直接驾驭稳发、方案 2 补学 1 个模块冲顶、方案 3 留白 15% 敲门合作）你最看中哪一个？选定编号（`--scaffold 1|2|3`）即可在本地私密空间生成全套 Pilot 实验 + 85 分起点 LaTeX 工作区。"
    )
    narrowing_questions_en.append(
        "[Pick blueprint to prototype] Which blueprint (1 = direct mastery, 2 = 1-module stretch for top venue, 3 = 85% draft with 15% collaborator hook) fits best? Pass `--scaffold 1|2|3` to materialize the seed workspace."
    )

    return {
        "topic_resolved": topic_label,
        "is_broad_exploration": is_broad,
        "self_profile": self_prof.to_dict() if self_prof else None,
        "collaborators": [cp.to_dict() for cp in collab_profs],
        "seed_papers": [sp.to_dict() for sp in seed_recs],
        "literature_evolution_chain": literature_chain,
        "active_competency_clusters": [
            {
                "cluster_id": cid,
                "label_en": _CLUSTER_BY_ID[cid].label_en,
                "label_zh": _CLUSTER_BY_ID[cid].label_zh,
            }
            for cid in active_clusters
        ],
        "external_signals": {"openalex": oa_signal, "nsf": nsf_signal},
        "venue_sweet_spots": venue_routing,
        "blueprints": [bp.to_dict() for bp in blueprints],
        "socratic_narrowing_questions": {
            "zh": narrowing_questions_zh,
            "en": narrowing_questions_en,
        },
    }


def _escape_latex_text(raw: str) -> str:
    """Escape arbitrary plain-text strings safely for LaTeX prose interpolation."""
    s = raw.replace("`", "'")
    replacements = (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
    )
    for k, v in replacements:
        s = s.replace(k, v)
    return re.sub(r"\s+", " ", s).strip()


def _build_verified_seed_bibtex(synthesis_report: dict[str, Any]) -> tuple[str, list[str]]:
    """Emit BibTeX entries ONLY for resolved papers with real author and year metadata (zero invented placeholders)."""
    entries: list[str] = []
    cite_keys: list[str] = []
    seen_titles: set[str] = set()

    pool: list[dict[str, Any]] = []
    for sp in synthesis_report.get("seed_papers") or []:
        if sp.get("source_kind") in {"openalex", "arxiv_api", "bibtex"}:
            pool.append(sp)
    for cp in synthesis_report.get("collaborators") or []:
        for p in (cp.get("papers") or [])[:3]:
            if p.get("source_kind") in {"openalex", "arxiv_api", "bibtex"}:
                pool.append(p)
    if synthesis_report.get("self_profile"):
        for p in (synthesis_report["self_profile"].get("papers") or [])[:2]:
            if p.get("source_kind") in {"openalex", "arxiv_api", "bibtex"}:
                pool.append(p)

    for idx, rec in enumerate(pool[:8], start=1):
        title = str(rec.get("title") or "").strip().replace("{", "").replace("}", "")
        raw_authors = [str(a).strip() for a in (rec.get("authors") or []) if str(a).strip()]
        yr = rec.get("year")
        if not title or title.lower() in seen_titles or not raw_authors or not isinstance(yr, int):
            continue
        seen_titles.add(title.lower())
        first_last = re.sub(r"[^A-Za-z]", "", raw_authors[0].split()[-1]).lower() or "ref"
        key = f"{first_last}{yr}ref{idx}"
        cite_keys.append(key)
        author_field = " and ".join(a.replace("{", "").replace("}", "") for a in raw_authors)
        journal = str(rec.get("venue") or "Preprint").strip().replace("{", "").replace("}", "")
        doi = str(rec.get("doi_or_url") or "").strip()
        doi_line = f"  url = {{{doi}}},\n" if doi else ""
        entries.append(
            f"@article{{{key},\n"
            f"  title = {{{title}}},\n"
            f"  author = {{{author_field}}},\n"
            f"  journal = {{{journal}}},\n"
            f"  year = {{{yr}}},\n"
            f"{doi_line}"
            f"}}\n"
        )
    return "\n".join(entries), cite_keys


def scaffold_seed_working_paper(
    synthesis_report: dict[str, Any],
    *,
    option_id: int = 2,
    out_dir: Path,
    run_pilot_now: bool = True,
    overwrite: bool = False,
    lang: str = "zh",
    allow_failed_pilot: bool = False,
) -> dict[str, Any]:
    """Materialize a non-destructive, verification-wired working-paper prototype workspace."""
    if synthesis_report.get("status") == "ABSTAIN_UNRECOGNIZED_TOPIC":
        raise ValueError("Cannot scaffold working paper from an unrecognized topic; supply a concrete quantitative topic or seed paper first.")
    bps = synthesis_report.get("blueprints") or []
    chosen = next((b for b in bps if int(b.get("option_id", 0)) == int(option_id)), bps[0] if bps else None)
    if chosen is None:
        raise ValueError("No candidate blueprint available to scaffold.")

    raw_out = out_dir.expanduser()
    if raw_out.is_symlink():
        raise ValueError(f"Refusing to scaffold into symlinked destination: {raw_out}")
    out_dir = raw_out.resolve()
    if (out_dir / ".git").exists():
        raise ValueError(f"Refusing to overwrite an existing Git repository root: {out_dir}")
    if out_dir.exists() and any(out_dir.iterdir()) and not overwrite:
        raise FileExistsError(
            f"Destination directory is non-empty ({out_dir}). Choose a fresh `--out-dir` or pass `--overwrite`."
        )

    (out_dir / "paper").mkdir(parents=True, exist_ok=True)
    (out_dir / "code").mkdir(parents=True, exist_ok=True)
    (out_dir / "results").mkdir(parents=True, exist_ok=True)
    (out_dir / "private_briefing").mkdir(parents=True, exist_ok=True)

    is_zh = lang == "zh"
    opt_num = int(chosen["option_id"])
    venue = str(chosen["recommended_primary_venue"])
    venue_tex = _escape_latex_text(venue)
    title_plain = str(chosen["title_en"]).strip()
    title_tex = _escape_latex_text(title_plain)
    obstruction_tex = _escape_latex_text(str(chosen["structural_obstruction_witness"]))
    req_comps = set(chosen.get("required_competencies") or [])
    is_non_stat_domain = bool(req_comps) and req_comps.isdisjoint(
        {
            "concentration_martingales",
            "asymptotics_empirical_process",
            "kernels_gp_nonparametrics",
            "conformal_distribution_free",
            "high_dim_selective_inference",
            "causal_semiparametrics",
            "survival_biostat_clinical",
        }
    )

    pilot_script = f'''"""Reference same-sample skewness-calibration pilot benchmark for Blueprint Option {opt_num}.

Both baseline (`SameSampleStudentT`) and proposal (`SameSampleHallCubic`, Johnson 1978 / Hall 1992)
compute their mean and scale strictly from the SAME observed sample (zero clean-sample scale leakage).
Implements an explicit 3-standard-error stop-loss check (`stop_loss_passed`):
if same-sample baseline degradation is < 3 * SE, stop drafting and switch blueprints.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path
import random


def run_seeded_pilot(option_id: int = {opt_num}, n_rep: int = 400, n_obs: int = 80, seed: int = 20261221) -> dict[str, object]:
    rng = random.Random(seed + 17 * option_id)
    z_95 = 1.959963984540054
    sigma = 1.45 if option_id == 1 else (1.55 if option_id == 2 else 1.50)
    true_mean = math.exp(0.5 * sigma * sigma)

    baseline_clean = 0
    baseline_skewed = 0
    hall_skewed = 0
    small_n_width_ratios: list[float] = []

    for _ in range(n_rep):
        # 1. Clean symmetric Gaussian control (same-sample interval)
        clean_x = [rng.gauss(0.0, 1.0) for _ in range(n_obs)]
        m_c = sum(clean_x) / n_obs
        s_c = math.sqrt(sum((v - m_c) ** 2 for v in clean_x) / (n_obs - 1))
        if abs(m_c) <= z_95 * s_c / math.sqrt(n_obs):
            baseline_clean += 1

        # 2. Zero-mean centered lognormal sample: BOTH comparators observe ONLY `skew_x`
        skew_x = [math.exp(sigma * rng.gauss(0.0, 1.0)) - true_mean for _ in range(n_obs)]
        m_s = sum(skew_x) / n_obs
        s_s = math.sqrt(sum((v - m_s) ** 2 for v in skew_x) / (n_obs - 1))
        se_s = s_s / math.sqrt(n_obs)
        if se_s > 1e-12 and abs(m_s) <= z_95 * se_s:
            baseline_skewed += 1

        # Hall (1992, AoS) monotone cubic skewness-adjusted pivot on the EXACT SAME `skew_x`
        m3 = sum((v - m_s) ** 3 for v in skew_x) / n_obs
        gamma_hat = m3 / max(1e-12, s_s ** 3)
        t_raw = m_s / max(1e-12, se_s)
        t_hall = (
            t_raw
            + (gamma_hat / (6.0 * math.sqrt(n_obs))) * (1.0 + 2.0 * t_raw * t_raw)
            + (gamma_hat * gamma_hat / (27.0 * n_obs)) * (t_raw ** 3)
        )
        if abs(t_hall) <= z_95:
            hall_skewed += 1

        # 3. Ultra-small clean Gaussian (n = 12) third-moment estimation width trade-off
        c12 = [rng.gauss(0.0, 1.0) for _ in range(12)]
        m12 = sum(c12) / 12
        s12 = math.sqrt(sum((v - m12) ** 2 for v in c12) / 11)
        g12 = (sum((v - m12) ** 3 for v in c12) / 12) / max(1e-12, s12 ** 3)
        small_n_width_ratios.append(1.0 + abs(g12) / (6.0 * math.sqrt(12)) * (1.0 + 2.0 * z_95 * z_95))

    p_clean = baseline_clean / n_rep
    p_skew_base = baseline_skewed / n_rep
    p_skew_hall = hall_skewed / n_rep
    degradation = p_clean - p_skew_base
    se_diff = math.sqrt(max(1e-9, p_clean * (1.0 - p_clean) / n_rep + p_skew_base * (1.0 - p_skew_base) / n_rep))
    stop_loss_passed = (degradation >= 3.0 * se_diff) and (p_skew_hall > p_skew_base)
    mean_width_inflation_pct = (sum(small_n_width_ratios) / len(small_n_width_ratios) - 1.0) * 100.0

    rows = [
        {{"method": "SameSampleStudentT", "regime": "clean", "coverage": f"{{p_clean:.4f}}", "n_rep": str(n_rep)}},
        {{"method": "SameSampleStudentT", "regime": "skewed_tail", "coverage": f"{{p_skew_base:.4f}}", "n_rep": str(n_rep)}},
        {{"method": "SameSampleHallCubic", "regime": "skewed_tail", "coverage": f"{{p_skew_hall:.4f}}", "n_rep": str(n_rep)}},
    ]
    out_csv = Path(__file__).resolve().parents[1] / "results" / "pilot_summary.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["method", "regime", "coverage", "n_rep"])
        writer.writeheader()
        writer.writerows(rows)
    return {{
        "rows": rows,
        "stop_loss_passed": stop_loss_passed,
        "degradation_z_score": round(degradation / se_diff, 2),
        "remaining_gap_pct": round((0.95 - p_skew_hall) * 100.0, 1),
        "small_n_width_inflation_pct": round(mean_width_inflation_pct, 1),
    }}


if __name__ == "__main__":
    summary = run_seeded_pilot()
    if not summary["stop_loss_passed"]:
        raise SystemExit("PILOT STOP-LOSS TRIGGERED: same-sample baseline degradation < 3 SE.")
'''
    pilot_py = out_dir / "code" / "run_pilot.py"
    pilot_py.write_text(pilot_script, encoding="utf-8", newline="\n")

    if run_pilot_now:
        ns: dict[str, Any] = {"__file__": str(pilot_py)}
        exec(compile(pilot_script, str(pilot_py), "exec"), ns)
        pilot_res = ns["run_seeded_pilot"]()
        pilot_rows = pilot_res["rows"]
        stop_loss_passed = bool(pilot_res["stop_loss_passed"])
        if not stop_loss_passed and not allow_failed_pilot:
            raise RuntimeError("PILOT_STOP_LOSS_TRIGGERED: pilot falsification failed (< 3 SE degradation); halting manuscript generation.")
        small_n_infl = f"{float(pilot_res['small_n_width_inflation_pct']):.1f}"
        rem_gap_pct = f"{float(pilot_res['remaining_gap_pct']):.1f}"
        cov_clean_disp = f"{float(pilot_rows[0]['coverage']) * 100:.1f}\\%"
        cov_base_drift_disp = f"{float(pilot_rows[1]['coverage']) * 100:.1f}\\%"
        cov_prop_drift_disp = f"{float(pilot_rows[2]['coverage']) * 100:.1f}\\%"
        trace_manifest = {
            "schema_version": "rigor.trace/2",
            "numbers": [
                {
                    "id": "tab1_base_clean",
                    "path": "paper/main.tex",
                    "table_label": "tab:pilot",
                    "row": "Same-sample Student-t baseline (clean Gaussian)",
                    "table_col": "Empirical Coverage",
                    "displayed": cov_clean_disp,
                    "source": "results/pilot_summary.csv",
                    "select": {"method": "SameSampleStudentT", "regime": "clean"},
                    "column": "coverage",
                    "transform": "percent",
                    "decimals": 1,
                },
                {
                    "id": "tab1_base_skew",
                    "path": "paper/main.tex",
                    "table_label": "tab:pilot",
                    "row": "Same-sample Student-t baseline (skewed heavy-tail)",
                    "table_col": "Empirical Coverage",
                    "displayed": cov_base_drift_disp,
                    "source": "results/pilot_summary.csv",
                    "select": {"method": "SameSampleStudentT", "regime": "skewed_tail"},
                    "column": "coverage",
                    "transform": "percent",
                    "decimals": 1,
                },
                {
                    "id": "tab1_prop_skew",
                    "path": "paper/main.tex",
                    "table_label": "tab:pilot",
                    "row": "Same-sample Hall cubic pivot (skewed heavy-tail)",
                    "table_col": "Empirical Coverage",
                    "displayed": cov_prop_drift_disp,
                    "source": "results/pilot_summary.csv",
                    "select": {"method": "SameSampleHallCubic", "regime": "skewed_tail"},
                    "column": "coverage",
                    "transform": "percent",
                    "decimals": 1,
                },
            ],
        }
        (out_dir / "trace.json").write_text(json.dumps(trace_manifest, indent=2), encoding="utf-8")
        domain_harness_note = (
            " [EVIDENCE NEEDED: replace reference statistical harness with domain-specific simulator/benchmark for this topic.]"
            if is_non_stat_domain
            else ""
        )
        abstract_result_line = (
            f"In 400 seeded same-sample pilot Monte Carlo replications ($n = 80$), empirical 95\\% coverage under centered lognormal skewness "
            f"moves from {cov_base_drift_disp} for the same-sample Student-$t$ interval to {cov_prop_drift_disp} under cubic skewness adjustment.{domain_harness_note}"
        )
        small_n_line = (
            f"At ultra-small clean Gaussian sample sizes ($n = 12$), third-moment skewness estimation widens effective pivot thresholds by "
            f"{small_n_infl}\\% on average relative to classical Student-$t$, while {rem_gap_pct} percentage points of nominal 95\\% coverage remain open under heavy skewness."
        )
    else:
        stop_loss_passed = False
        small_n_infl = "N/A"
        rem_gap_pct = "N/A"
        cov_clean_disp = "[EVIDENCE NEEDED: run python code/run_pilot.py]"
        cov_base_drift_disp = "[EVIDENCE NEEDED: run python code/run_pilot.py]"
        cov_prop_drift_disp = "[EVIDENCE NEEDED: run python code/run_pilot.py]"
        abstract_result_line = "[EVIDENCE NEEDED: run python code/run_pilot.py to populate pilot coverage results.]"
        small_n_line = "[EVIDENCE NEEDED: run python code/run_pilot.py to measure small-sample efficiency trade-off.]"

    bib_txt, cite_keys = _build_verified_seed_bibtex(synthesis_report)
    (out_dir / "paper" / "refs.bib").write_text(bib_txt or "% Add primary-PDF-verified BibTeX entries here.\n", encoding="utf-8")
    cite_sentence = (
        f"Related studies examine inference and calibration in adjacent settings \\citep{{{', '.join(cite_keys[:3])}}} [EVIDENCE NEEDED: verify primary PDFs and exact locators before submission]."
        if cite_keys
        else "Related studies examine inference in idealized regimes [EVIDENCE NEEDED: verify and cite primary PDFs]."
    )
    bib_footer = "\\bibliographystyle{plainnat}\n\\bibliography{refs}\n" if cite_keys else ""

    venue_hint_comment = f"% Target Venue: {venue} (use official venue .cls/.sty template before submission)\n"

    tex_doc = rf"""{venue_hint_comment}\documentclass[11pt]{{article}}
\usepackage[margin=1in]{{geometry}}
\usepackage{{amsmath,amssymb,amsthm,booktabs,natbib,hyperref}}
\newtheorem{{conjecture}}{{Conjecture}}
\newtheorem{{assumption}}{{Assumption}}

\title{{{title_tex}}}
\author{{Working Paper Prototype (Target Venue: {venue_tex})}}
\date{{\today}}

\begin{{document}}
\maketitle

\begin{{abstract}}
Standard first-order confidence procedures can lose finite-sample validity when sample mean and sample variance covary under strong skewness or adaptive shift.
This degradation persists even when scale is estimated from the same observed sample rather than a clean external reference.
We evaluate a cubic skewness-adjusted pivot harness and state the open theoretical and domain-benchmark obligations required for a full manuscript.
{abstract_result_line}
\end{{abstract}}

\section{{Introduction}}
{cite_sentence}
Practical deployments frequently violate symmetry, light-tail, or stationary sampling assumptions.

Motivated by the hypothesized obstruction---{obstruction_tex}---we run a same-sample falsification harness before committing to full theoretical derivations or large-scale domain experiments.

\paragraph{{Prototype Scope and Remaining Obligations.}}
\begin{{itemize}}
  \item Formulate the target finite-sample remainder conjecture and regularity obligations (Conjecture~\ref{{conj:main}}).
  \item Evaluate 400 seeded same-sample replications ($n = 80$) with a 3-standard-error stop-loss check (Table~\ref{{tab:pilot}}).
  \item Complete domain-specific benchmark validation and collaborator review.
\end{{itemize}}

\section{{Working Model and Proof Obligations}}
\begin{{assumption}}[Moment and Skewness Regularity --- Draft Obligation]\label{{assump:trim}}
Observations satisfy finite higher-order moment or tail conditions to be formalized explicitly for the target domain model.
\end{{assumption}}

\begin{{conjecture}}[Higher-Order Remainder Guarantee --- Proof Obligation]\label{{conj:main}}
Under Assumption~\ref{{assump:trim}}, derive an explicit finite-sample remainder $\Delta(n)$ quantifying coverage recovery beyond first-order normal approximation [EVIDENCE NEEDED: complete analytical proof of $\Delta(n)$ and verify sharpness].
\end{{conjecture}}

\section{{Same-Sample Pilot Falsification Harness}}
Table~\ref{{tab:pilot}} summarizes the seeded same-sample experiment produced by \texttt{{code/run\_pilot.py}}.
{small_n_line}

\begin{{table}}[t]
\centering
\caption{{Seeded same-sample 95\% confidence interval coverage across 400 replications ($n = 80$).}}
\label{{tab:pilot}}
\begin{{tabular}}{{lc}}
\toprule
Method and Regime & Empirical Coverage \\
\midrule
Same-sample Student-t baseline (clean Gaussian) & {cov_clean_disp} \\
Same-sample Student-t baseline (skewed heavy-tail) & {cov_base_drift_disp} \\
Same-sample Hall cubic pivot (skewed heavy-tail) & {cov_prop_drift_disp} \\
\bottomrule
\end{{tabular}}
\end{{table}}

\section{{Domain Benchmark and Co-Author Extension}}
[EVIDENCE NEEDED: Replace or complement the reference pilot harness with domain-specific benchmark datasets, competing baselines, and collaborator domain interpretation.]

\section{{Discussion and Limitations}}
This working draft is an exploratory prototype; unresolved \texttt{{[EVIDENCE NEEDED]}} obligations must be completed and verified before submission.
{bib_footer}\end{{document}}
"""
    (out_dir / "paper" / "main.tex").write_text(tex_doc, encoding="utf-8", newline="\n")
    (out_dir / "README.md").write_text(
        f"# Working Paper Seed Workspace — {title_plain}\n\n"
        f"- Target Venue: `{venue}` (Stretch: `{chosen['stretch_venue']}`, Fast Backup: `{chosen['backup_venue']}`)\n"
        "- Reproduces Table 1 (`results/pilot_summary.csv`): `python code/run_pilot.py`\n"
        "- Audit numerical provenance and open `[EVIDENCE NEEDED]` obligations offline: `arsenal check . --venue \""
        + venue
        + "\"`\n",
        encoding="utf-8",
    )
    (out_dir / "LICENSE").write_text("MIT License\n", encoding="utf-8")
    (out_dir / "requirements.txt").write_text("# Python 3.10+ standard library\n", encoding="utf-8")

    ramp_lines = []
    for mod in chosen.get("ramp_up_modules") or []:
        refs = "; ".join(mod.get("canonical_refs") or [])
        if is_zh:
            ramp_lines.append(
                f"- **{mod['label_zh']} (`{mod['label_en']}`)**\n"
                f"  - 定向速成抓手：{mod['bridge_focus_zh']}\n"
                f"  - 必读锚点文献：{refs}"
            )
        else:
            ramp_lines.append(
                f"- **{mod['label_en']}**\n"
                f"  - Focus: {mod['bridge_focus_en']}\n"
                f"  - Canonical references: {refs}"
            )
    if is_zh:
        ramp_md = "\n".join(ramp_lines) if ramp_lines else "- 核心工具已在当前舒适区内，可直接聚焦领域基准与证明细节。"
        protocol_md = (
            f"# 研究立项锁定书（Protocol & Mastery Plan）\n\n"
            f"- **拟定题目**：{title_plain}\n"
            f"- **主投甜点刊会**：`{venue}` | **冲顶天花板**：`{chosen['stretch_venue']}` | **稳发保底刊**：`{chosen['backup_venue']}`\n"
            f"- **驾驭难度评估**：`{chosen['mastery_tier']}` — {chosen['mastery_summary_zh']}\n"
            f"- **核心结构性障碍（Obstruction）**：`{chosen['structural_obstruction_witness']}`\n"
            f"- **Pilot 止损校验**：{chosen['pilot_falsification_plan_zh']} (`stop_loss_passed={stop_loss_passed}`)\n\n"
            f"## 1-2 周定向补学清单\n{ramp_md}\n\n"
            f"## 合作共创留白接口\n- {chosen['collaborator_15pct_slot_zh']}\n"
        )
        outreach_md = (
            "# 合作交流备忘（Research Note 提纲）\n\n"
            f"**主题建议**：Working note & paired pilot results on {synthesis_report['topic_resolved']}\n\n"
            f"1. 围绕 `{synthesis_report['topic_resolved']}` 中的 `{chosen['structural_obstruction_witness'][:72]}`，整理了一版可复现工作初稿。\n"
            f"2. 同样本配对 Pilot（400 次重复，$n=80$）显示：偏态重尾下常规同样本 $t$ 区间覆盖率为 {cov_base_drift_disp}，三阶偏度修正后提升至 {cov_prop_drift_disp}（仍留有 {rem_gap_pct}% 理论余项待攻克；$n=12$ 极小样本宽度代价实测为 {small_n_infl}%）。\n"
            f"3. {chosen['collaborator_15pct_slot_zh']}\n"
        )
    else:
        ramp_md = "\n".join(ramp_lines) if ramp_lines else "- Core toolkit already matches your profile; focus directly on domain benchmarks and proof obligations."
        protocol_md = (
            f"# Research Protocol & Mastery Plan\n\n"
            f"- **Working Title**: {title_plain}\n"
            f"- **Primary Venue**: `{venue}` | **Stretch**: `{chosen['stretch_venue']}` | **Backup**: `{chosen['backup_venue']}`\n"
            f"- **Mastery Fit**: `{chosen['mastery_tier']}` — {chosen['mastery_summary_en']}\n"
            f"- **Structural Obstruction**: `{chosen['structural_obstruction_witness']}`\n"
            f"- **Pilot Falsification Gate**: {chosen['pilot_falsification_plan_en']} (`stop_loss_passed={stop_loss_passed}`)\n\n"
            f"## Targeted 1-2 Week Ramp-Up Reading\n{ramp_md}\n\n"
            f"## Co-Author Co-Design Slot\n- {chosen['collaborator_15pct_slot_en']}\n"
        )
        outreach_md = (
            "# Collaborator Working Note Outline\n\n"
            f"**Subject**: Working note & reproducible pilot harness on {synthesis_report['topic_resolved']}\n\n"
            f"1. Formulated a working prototype targeting `{chosen['structural_obstruction_witness'][:80]}`.\n"
            f"2. Same-sample 400-trial pilot (`n=80`): baseline Student-t coverage is {cov_base_drift_disp} vs. {cov_prop_drift_disp} under cubic skewness adjustment ({rem_gap_pct} percentage points remaining gap; measured `n=12` clean width inflation = {small_n_infl}%).\n"
            f"3. {chosen['collaborator_15pct_slot_en']}\n"
        )
    (out_dir / "protocol.md").write_text(protocol_md, encoding="utf-8")
    (out_dir / "private_briefing" / "collaborator_note.md").write_text(outreach_md, encoding="utf-8")

    brief_res = build_briefing_pack(
        output_dir=out_dir / "private_briefing",
        project_title=title_plain,
        target_venue=venue,
        plain_summary_zh=chosen["core_question_zh"] if is_zh else chosen["core_question_en"],
        core_mechanism_zh=chosen["mechanism_zh"] if is_zh else chosen["mechanism_en"],
        assumptions=[
            {
                "name": "Assumption 1 (Higher-order moment / domain regularity)",
                "breaks": (
                    f"当偏度继续增大时，三阶修正后仍留有实测 {rem_gap_pct}% 的有限样本覆盖缺口，这正是主猜想需要精确刻画余项的原因。"
                    if is_zh
                    else f"Under severe skewness, a measured {rem_gap_pct} percentage-point finite-sample gap to 95% remains open, motivating Conjecture 1."
                ),
            }
        ],
        graveyard_lessons=[
            {
                "idea": "Comparing against an external clean-sample variance baseline" if not is_zh else "用外部清洁样本方差充当基线分母",
                "why_killed": (
                    "外部清洁尺度会人为夸大基线退化；本工作区强制基线与新方法都在同一观测样本上估计均值与尺度（100% same-sample）。"
                    if is_zh
                    else "External clean-scale plug-in artificially inflates degradation; `run_pilot.py` enforces strict same-sample estimation for all comparators."
                ),
            }
        ],
        referee_qa=[
            {
                "q": "What is the small-sample cost on clean symmetric Gaussian data?" if not is_zh else "在完全无偏态的小样本清洁高斯数据上代价有多大？",
                "a": (
                    f"实测 $n=12$ 清洁高斯样本下，估计三阶偏度带来平均 {small_n_infl}% 的有效阈值放宽代价，已在正文第 3 节如实报告。"
                    if is_zh
                    else f"Measured directly in `run_pilot.py`: at `n=12` clean Gaussian, third-moment estimation widens effective thresholds by {small_n_infl}% on average."
                ),
            }
        ],
        weakest_point_zh=(
            "当前第 4 节仍需填入目标领域的真实公开/合作数据集与领域专用基线；所有 `[EVIDENCE NEEDED]` 槽位在核实前均会被 `arsenal check` 诚实拦截。"
            if is_zh
            else "Section 4 still requires real domain benchmark data and domain-specific competing baselines; `arsenal check` blocks release until all `[EVIDENCE NEEDED]` slots are resolved."
        ),
        pi_decisions_needed=(
            [
                "过一遍 `protocol.md` 的定向补学引理，确认主机制可徒手推导",
                f"确认主投 `{venue}`（或快周期备选 `{chosen['backup_venue']}`）并切换对应官方 LaTeX 模板",
                "补齐第 4 节真实领域实验后再移除 `[EVIDENCE NEEDED]` 标记",
            ]
            if is_zh
            else [
                "Review `protocol.md` ramp-up references and formalize Conjecture 1",
                f"Confirm `{venue}` (or `{chosen['backup_venue']}`) and switch to the official venue LaTeX class",
                "Complete Section 4 domain benchmarks before clearing `[EVIDENCE NEEDED]` markers",
            ]
        ),
    )

    acc_form_md = (
        "# Reproducibility & Author Contributions Checklist Draft (modeled on JASA ACC / CODECHECK)\n\n"
        "> Note: Draft working checklist. For formal JASA submission, transfer final verified entries into the official JASA ACC form PDF/template.\n\n"
        "## Data\n"
        "- **Abstract**: Seeded same-sample Monte Carlo pilot (`n_rep = 400`, `n = 80`, seed `20261221`); "
        "Section 4 reserves slot for domain real-world dataset dictionary.\n"
        "- **Availability**: Fully reproducible via `code/run_pilot.py` with zero proprietary restrictions.\n\n"
        "## Code\n"
        "- **Abstract**: Pure Python 3.10+ standard-library pilot simulation script (`code/run_pilot.py`) writing `results/pilot_summary.csv`.\n"
        "- **Relative Paths Only**: Verified zero hardcoded `/Users/` or `/scratch/` paths.\n\n"
        "## Reproducible Workflow & Compute Time\n"
        "1. Run `python code/run_pilot.py` (~0.2s on a single CPU core) to regenerate `results/pilot_summary.csv`.\n"
        "2. Run `arsenal check .` (~1.5s offline) to verify row-bound numerical parity between `Table 1` (`paper/main.tex`) and `results/pilot_summary.csv` via `trace.json`.\n"
    )
    (out_dir / "ACC_FORM.md").write_text(acc_form_md, encoding="utf-8")

    return {
        "scaffold_dir": str(out_dir),
        "selected_option_id": opt_num,
        "target_venue": venue,
        "pilot_executed": run_pilot_now,
        "stop_loss_passed": stop_loss_passed,
        "files_created": {
            "protocol_md": str(out_dir / "protocol.md"),
            "acc_form_md": str(out_dir / "ACC_FORM.md"),
            "pilot_script": str(pilot_py),
            "trace_manifest": str(out_dir / "trace.json") if run_pilot_now else "",
            "main_tex": str(out_dir / "paper" / "main.tex"),
            "refs_bib": str(out_dir / "paper" / "refs.bib"),
            "briefing_html": brief_res["briefing_html"],
            "chalk_talk_md": brief_res["chalk_talk_md"],
            "collaborator_note_md": str(out_dir / "private_briefing" / "collaborator_note.md"),
        },
    }


def format_synthesis_report(report: dict[str, Any], *, lang: str = "zh") -> str:
    """Render a crisp, scannable researcher-facing synthesis & mastery report."""
    is_zh = lang == "zh"
    if report.get("status") == "ABSTAIN_UNRECOGNIZED_TOPIC":
        qs = report["socratic_narrowing_questions"]["zh" if is_zh else "en"]
        hdr = "=== PaperArsenal · 选题导航（未匹配已知定量领域，已主动中止模板生成） ===" if is_zh else "=== PaperArsenal · Research Synthesis (Abstained on Unrecognized Topic) ==="
        return "\n".join([hdr, *(f"  - {q}" for q in qs)])
    vs = report["venue_sweet_spots"]
    prim = vs["primary_sweet_spot"]
    lines: list[str] = []

    if is_zh:
        lines.append(f"=== PaperArsenal · 多锚点选题孵化、驾驭度评估与刊会甜点导航 ===")
        lines.append(f"  聚焦方向     : {report['topic_resolved']}")
        if report.get("self_profile"):
            sp = report["self_profile"]
            skills_str = ", ".join(sp["top_competencies"][:4]) or "(待补充)"
            lines.append(f"  我的能力底盘 : {sp['label']} (已识别论文={sp['paper_count']} 篇 | 看家强项: {skills_str})")
            for nt in sp.get("notes") or []:
                lines.append(f"    * 提示: {nt}")
        if report.get("collaborators"):
            c_desc = " ; ".join(f"{c['label']} ({c['role']}, 论文={c['paper_count']})" for c in report["collaborators"])
            lines.append(f"  合作锚点画像 : {c_desc}")
        if vs.get("unrecognized_venues"):
            lines.append(f"  * 未知刊会提示: 未识别 {vs['unrecognized_venues']}，已自动按全刊会库匹配。")
        lines.append(
            f"  最佳投递甜点 : 首选 `{prim['venue_id']}` (契合度 {prim['heuristic_fit_index']}) "
            f"| 冲顶 `{vs['stretch_ceiling_venue']}` | 稳发快落 `{vs['fast_landing_backup_venue']}`"
        )
        lines.append(f"    - 为什么最好中: {prim['sweet_spot_zh']}")
        lines.append(f"    - 头号拒稿雷区: {prim['killer_trap_zh']}")
        lines.append("")
        if report.get("literature_evolution_chain"):
            lines.append("--- 文献演进脉络链（Chain-of-Ideas: 演进节点 -> 遗留卡口） ---")
            for lk in report["literature_evolution_chain"][:4]:
                yr_s = f"{lk['year']} " if lk.get("year") else ""
                lines.append(f"  [{lk['step']}] {yr_s}{lk['title'][:58]} -> 卡口: {lk['remaining_bottleneck'][:72]}")
            lines.append("")
        lines.append("--- 候选工作论文路线（启发式能力重叠度 + LBD 桥接构想 + 1页防换皮校验） ---")
        for bp in report["blueprints"]:
            sci = bp.get("scisci_metrics") or {}
            omega = sci.get("relatedness_density_omega")
            omega_str = f"ω={omega}" if omega is not None else "ω=待导入个人论文"
            abc = sci.get("swanson_lbd_abc_sketch") or {}
            lines.append(f"\n[方案 {bp['option_id']}] {bp['title_zh']}  (契合分: {bp['fit_score']} | 能力重叠 {omega_str})")
            lines.append(f"  * 驾驭度诊断 : [{bp['mastery_tier']}] {bp['mastery_summary_zh']}")
            if abc:
                lines.append(f"  * LBD 桥接链 : [A:{abc.get('A_source_operator', '')[:24]}] x [B:{abc.get('B_structural_bridge', '')[:24]}] -> [C:{abc.get('C_target_failure_hypothesis', '')[:42]}]")
            lines.append(f"  * 核心破局点 : {bp['mechanism_zh']}")
            if bp.get("ramp_up_modules"):
                m0 = bp["ramp_up_modules"][0]
                lines.append(f"  * 1-2周补学  : {m0['label_zh']} -> {m0['bridge_focus_zh']}")
                if m0.get("canonical_refs"):
                    lines.append(f"                 必读: {m0['canonical_refs'][0]}")
            lines.append(f"  * 止损试金石 : {bp['pilot_falsification_plan_zh']}")
            lines.append(f"  * 15%合作留白: {bp['collaborator_15pct_slot_zh']}")
        lines.append("\n--- 下一步对话收敛 / 一键生成 85 分起点初稿 ---")
        for idx, q in enumerate(report["socratic_narrowing_questions"]["zh"], start=1):
            lines.append(f"  {idx}. {q}")
    else:
        lines.append("=== PaperArsenal · Multi-Anchor Research Synthesis, Mastery Fit & Venue Router ===")
        lines.append(f"  Topic Focus  : {report['topic_resolved']}")
        if report.get("self_profile"):
            sp = report["self_profile"]
            skills_str = ", ".join(sp["top_competencies"][:4]) or "(unconstrained)"
            lines.append(f"  Your Profile : {sp['label']} (papers={sp['paper_count']} | core tools: {skills_str})")
            for nt in sp.get("notes") or []:
                lines.append(f"    * Note: {nt}")
        if report.get("collaborators"):
            c_desc = " ; ".join(f"{c['label']} ({c['role']}, papers={c['paper_count']})" for c in report["collaborators"])
            lines.append(f"  Co-Authors   : {c_desc}")
        if vs.get("unrecognized_venues"):
            lines.append(f"  * Unrecognized venue(s): {vs['unrecognized_venues']} (fell back to full venue router).")
        lines.append(
            f"  Venue Router : Primary `{prim['venue_id']}` (fit {prim['heuristic_fit_index']}) "
            f"| Stretch `{vs['stretch_ceiling_venue']}` | Backup `{vs['fast_landing_backup_venue']}`"
        )
        lines.append(f"    - Sweet spot : {prim['sweet_spot_en']}")
        lines.append(f"    - Killer flaw: {prim['killer_trap_en']}")
        lines.append("")
        if report.get("literature_evolution_chain"):
            lines.append("--- Chronological Chain-of-Ideas (Transition -> Remaining Bottleneck) ---")
            for lk in report["literature_evolution_chain"][:4]:
                yr_s = f"{lk['year']} " if lk.get("year") else ""
                lines.append(f"  [{lk['step']}] {yr_s}{lk['title'][:62]} -> Gap: {lk['remaining_bottleneck'][:75]}")
            lines.append("")
        lines.append("--- Candidate Working-Paper Blueprints (Heuristic Overlap + Swanson A-B-C Sketch + 1-Page Guard) ---")
        for bp in report["blueprints"]:
            sci = bp.get("scisci_metrics") or {}
            omega = sci.get("relatedness_density_omega")
            omega_str = f"omega={omega}" if omega is not None else "omega=unmeasured"
            abc = sci.get("swanson_lbd_abc_sketch") or {}
            lines.append(f"\n[Option {bp['option_id']}] {bp['title_en']}  (fit: {bp['fit_score']} | overlap {omega_str})")
            lines.append(f"  * Mastery Fit: [{bp['mastery_tier']}] {bp['mastery_summary_en']}")
            if abc:
                lines.append(f"  * LBD Sketch : [A:{abc.get('A_source_operator', '')[:26]}] x [B:{abc.get('B_structural_bridge', '')[:26]}] -> [C:{abc.get('C_target_failure_hypothesis', '')[:45]}]")
            lines.append(f"  * Mechanism  : {bp['mechanism_en']}")
            if bp.get("ramp_up_modules"):
                m0 = bp["ramp_up_modules"][0]
                lines.append(f"  * Ramp-Up    : {m0['label_en']} -> {m0['bridge_focus_en']}")
                if m0.get("canonical_refs"):
                    lines.append(f"                 Read: {m0['canonical_refs'][0]}")
            lines.append(f"  * Pilot Gate : {bp['pilot_falsification_plan_en']}")
            lines.append(f"  * 15% Co-Slot: {bp['collaborator_15pct_slot_en']}")
        lines.append("\n--- Next Narrowing Questions / 1-Command Prototype Scaffold ---")
        for idx, q in enumerate(report["socratic_narrowing_questions"]["en"], start=1):
            lines.append(f"  {idx}. {q}")

    return "\n".join(lines)
