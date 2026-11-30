# Heterogeneous Trajectory Search for Test-Time Scaling of LLM Agents

同一个 Agent 可以走出多条看似合理的执行路径。哪些差异会改变任务结果，选择器又要等到什么时候才能看出差别？本项目从 BFCL 多轮工具调用的反事实诊断出发，在 AppWorld 上研究完整轨迹搜索。**Hybrid Best-of-2** 将同一模型在两种推理模式下生成的轨迹配对，仅凭执行证据选择其一。在覆盖 55 个任务族的独立评测中，该策略比单条 Non-thinking 轨迹多完成 27 道任务。

## Methodology

早期实验复现了 GEPA 的指令反思优化。在 10 道 BFCL 验证题上，两次候选变异均未被接受。随后对 16 道开发题进行轨迹诊断：在 9 对一成一败的轨迹中，仅看第一轮能选对 5 对，看完整执行能选对 8 对。在所测反事实替换范围内，5 对需要联合改变多个轮次。这些开发集观察促使我们把搜索单位从单个动作扩展到整条执行轨迹。

1. **异质采样。** DeepSeek Flash 针对同一指令分别以 Non-thinking 和 Thinking 模式生成一条轨迹。两条轨迹使用相同的工具、提示词与 16 步决策上限。
2. **隔离执行。** 两个 AppWorld 实例从相同初态独立运行。每个实例中的 Python 解释器跨步保存变量，Agent 可以分页读取、编写循环、执行写操作并回读结果。
3. **盲选。** 同模型选择器按确定性打乱的顺序查看用户目标、候选动作、截断的公开回执和提交标记，返回一个候选索引。私有思考、官方分数和隐藏状态均在选择器输入之外。官方评分用于评价所选轨迹；候选中只要有一条成功即计成功的 Oracle 仅用于离线分析。

![双模式轨迹在独立沙箱中执行，由同一盲选器根据公开回执选出一条轨迹](figures/architecture.svg)

## Experimental Results

AppWorld Test-Normal 共 168 题。按预先固定的任务族顺序，先评测 28 族 84 题，再依照预算规则扩展至 **55 个完整任务族、165 题**。TGC 是成功题数占 165 题的比例；SGC 是三个变体全部成功的任务族占 55 族的比例。表中成本为每种策略在这 165 题上独立运行的折算费用，含相应选择器调用。

| Method | Tasks passed | TGC | Families passed | SGC | API cost (CNY) |
|---|---:|---:|---:|---:|---:|
| Single Non-thinking | 86 | 52.1% | 19 | 34.5% | 2.0871 |
| Extended Single | 111 | 67.3% | 22 | 40.0% | 2.2851 |
| Single Thinking | 100 | 60.6% | 24 | 43.6% | 3.3252 |
| Ordinary Best-of-2 | 103 | 62.4% | 27 | 49.1% | 5.0442 |
| Ordinary Best-of-4 | 107 | 64.8% | 30 | 54.5% | 9.8821 |
| **Hybrid Best-of-2** | **113** | **68.5%** | **30** | **54.5%** | **6.4455** |

相对 Single Non-thinking，Hybrid 有 28 题改善、1 题退化，TGC 提升 **16.4 个百分点**（按族配对 Bootstrap 95% CI 为 +9.7 至 +23.6）。仅给仍在执行的单轨迹最多追加四步，TGC 已达 67.3%，与 Hybrid 相差两题；Hybrid 额外完整完成了 8 个任务族。

**候选覆盖与选择损失。** 普通四轨迹在 126 题上生成过成功候选，实际选中 107 题；混合双轨迹覆盖 118 题，选中 113 题。后者独立运行成本低 34.8%，TGC 差值的 95% CI 为 −3.6 至 +11.5 个百分点。开发集等生成预算对照中，混合与同模式重组分别成功 39/48 和 38/48 次，尚难单独量化模式混合的贡献。整个正式实验共享候选后实际使用 11,069 次模型请求、54,613,487 tokens，按用量计费 ¥15.5678。[分组统计与资源用量](results/summary.json)

![六种策略的任务成功率与单题模型成本](figures/pareto.svg)

## Repository Structure

| Path | Contents |
|---|---|
| `src/agent.py`、`src/selection.py` | 轨迹采样、候选顺序、选择器可见信息与盲选 |
| `src/world.py`、`src/sandbox.py`、`src/extension.py` | 隔离执行、任务评分与单轨迹延长对照 |
| `config/` | 冻结提示词、模型参数、抽样顺序与评测协议 |
| `results/`、`scripts/verify.py` | 匿名任务族计数、对照统计、开发集诊断与统计复核 |

## Installation & Usage

**离线结果复核。** 在仓库根目录使用 Python 3.12。以下命令重算六种策略的 TGC、SGC 与按族配对置信区间，无需模型凭据或任务数据。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/verify.py
```

**AppWorld 执行。** 在单独的 Python 3.12 环境中安装运行依赖。将 `APPWORLD_ROOT` 指向专用、可写的数据目录，按上游流程准备 AppWorld 0.1.3.post1 与数据版本 0.1.0。[官方安装说明](https://github.com/StonyBrookNLP/appworld)

```sh
python -m pip install -r requirements-runtime.txt
appworld install
appworld download data
python src/run_family.py --help
```

如需付费重采样，在仓库根目录的私有 `.env` 中设置 `OPENAI_API_KEY`、`OPENAI_BASE_URL=https://api.deepseek.com` 和 `TASK_MODEL=deepseek-flash`。导出 `APPWORLD_ROOT` 与正数人民币费用上限 `HYBRID_CAP_CNY` 后，使用 `python src/run_family.py --families 1 --execute` 运行冻结顺序中的第一个完整任务族及六个对照策略。逐题评分、选择与账本写入 `$APPWORLD_ROOT/runs/hybrid_public/`。独立候选需要可隔离的环境，托管模型重新采样可能产生不同轨迹。

## Acknowledgements

[GEPA](https://github.com/gepa-ai/gepa/tree/ce5b0d6e3d6af6c6dbec6de2c54536bbb961d309) 用于早期指令优化复现；[BFCL](https://github.com/ShishirPatil/gorilla/tree/6ea57973c7a6097fd7c5915698c54c17c5b1b6c8/berkeley-function-call-leaderboard) 用于多轮诊断；[AppWorld](https://aclanthology.org/2024.acl-long.850/) 提供正式任务环境与评分器。最终策略在推理时采样和选择，沿用冻结的模型与指令。[CodeAct](https://proceedings.mlr.press/v235/wang24h.html) 与 [Scaling Test-time Compute for LLM Agents](https://arxiv.org/abs/2506.12928) 提供了程序化动作与轨迹级计算的研究背景。
