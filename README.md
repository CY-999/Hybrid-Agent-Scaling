# Heterogeneous Trajectory Search for Test-Time Scaling of LLM Agents

本项目研究 LLM Agents 在多步工具调用与交互式任务中的测试时扩展（Test-Time Scaling）。Hybrid Best-of-2 在同一模型的两种推理模式下采样完整轨迹，并依据执行回执选择候选。AppWorld 独立测试用于评估任务成功率、任务族完成率和模型调用成本之间的权衡。

## Methodology

1. **Heterogeneous Trajectory Sampling.** DeepSeek Flash 针对同一任务分别以 Thinking 和 Non-thinking 模式生成一条轨迹。两条轨迹共享工具定义、提示词和 16 步决策上限。
2. **Isolated Programmatic Execution.** 各候选在独立的 AppWorld 环境中从相同初始状态执行。持久化 Python 解释器跨步保留变量，支持分页读取、编程式操作和状态回读。
3. **Execution-Grounded Trajectory Selection.** 同一模型以温度 0 进行盲选，输入为用户指令和经确定性打乱的匿名候选序列，每条轨迹保留工具动作、经截断的公开执行回执和提交标记。输出无法解析或索引无效时，依次按最终提交状态、末四步错误数和全程错误数排序，同分时沿用候选的原始顺序。官方评分独立用于评估所选轨迹和计算候选成功覆盖率。

![双模式轨迹在独立沙箱中执行，由同一盲选器根据公开回执选出一条轨迹](figures/architecture.svg)

## Experimental Results

预设主评测包含 AppWorld Test-Normal 的 28 个完整任务族（84 个任务），并按冻结的任务族顺序与预算规则扩展至 **55 个完整任务族、165/168 个任务**。TGC（Task Goal Completion）为成功任务占比。SGC（Scenario Goal Completion）为三个变体全部成功的任务族占比。表中费用为各策略在 165 个任务上独立运行的折算 API 成本，包含相应的选择器调用。

| Method | Tasks passed | TGC | Families passed | SGC | API cost (CNY) |
|---|---:|---:|---:|---:|---:|
| Single Non-thinking | 86 | 52.1% | 19 | 34.5% | 2.0871 |
| Extended Single | 111 | 67.3% | 22 | 40.0% | 2.2851 |
| Single Thinking | 100 | 60.6% | 24 | 43.6% | 3.3252 |
| Ordinary Best-of-2 | 103 | 62.4% | 27 | 49.1% | 5.0442 |
| Ordinary Best-of-4 | 107 | 64.8% | 30 | 54.5% | 9.8821 |
| **Hybrid Best-of-2** | **113** | **68.5%** | **30** | **54.5%** | **6.4455** |

- **Task Performance.** 相对 Single Non-thinking，Hybrid Best-of-2 的 TGC 与 SGC 分别提升 **16.4** 和 **20.0** 个百分点，按族配对 Bootstrap 的 95% CI 分别为 [9.7, 23.6] 和 [9.1, 32.7]。在预设的 84 个任务上，成功数由 42 增至 58。Extended Single 为达到步数上限且尚未提交或弃答的单轨迹追加至多四步，扩展评测的 TGC 达 67.3%。Hybrid 相对该基线多完成 2 个任务（TGC 差值 95% CI [−6.1, 9.1] 个百分点）和 8 个完整任务族。
- **Selection Effectiveness.** Hybrid 的候选池在 118 个任务上包含至少一条成功轨迹，实际选中 113 个。在成功与失败候选并存的 **50 个任务**中，盲选选中成功轨迹 **45 次（90.0%）**。候选覆盖率以官方分数事后计算，仅用于估计给定候选池的 Oracle 上界。
- **Computational Efficiency.** 相对 Ordinary Best-of-4，Hybrid 在实测 SGC 同为 54.5% 时，独立运行折算 API 成本降低 **34.8%**。两者的 TGC 差值 95% CI 为 [−3.6, 11.5] 个百分点。共享候选后的正式实验实际调用模型 11,069 次，消耗 54,613,487 tokens，计费 ¥15.5678。

主评测、扩展评测与额外对照见[结果与资源统计](results/summary.json)。BFCL 轨迹诊断和等生成预算的候选重组对照见[开发集结果](results/development.json)。

![六种策略的任务成功率与单题模型成本](figures/pareto.svg)

## Repository Structure

| Path | Contents |
|---|---|
| `src/agent.py`、`src/selection.py` | 轨迹采样、候选顺序、选择器可见信息与盲选 |
| `src/world.py`、`src/sandbox.py`、`src/extension.py` | 隔离执行、任务评分与单轨迹延长对照 |
| `config/` | 冻结提示词、模型参数、抽样顺序与评测协议 |
| `results/`、`scripts/verify.py` | 匿名任务族计数、对照统计、开发集诊断与统计复核 |

## Installation & Usage

**Offline Result Verification.** 在仓库根目录使用 Python 3.12。脚本从已发布的任务族计数重算六种策略的 TGC、SGC 与按族配对置信区间。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/verify.py
```

**AppWorld Evaluation.** 在独立的 Python 3.12 环境中安装 AppWorld 0.1.3.post1。将 `APPWORLD_ROOT` 指向专用、可写的 AppWorld 根目录，并按上游说明准备数据版本 0.1.0。[官方安装说明](https://github.com/StonyBrookNLP/appworld)

```sh
python -m pip install -r requirements-runtime.txt
appworld install
appworld download data
python src/run_family.py --help
```

重新执行候选轨迹需在仓库根目录的私有 `.env` 中配置 `OPENAI_API_KEY`、`OPENAI_BASE_URL=https://api.deepseek.com` 和 `TASK_MODEL=deepseek-flash`，并导出 `APPWORLD_ROOT` 与正数人民币费用上限 `HYBRID_CAP_CNY`。执行 `python src/run_family.py --families 1 --execute` 会对冻结顺序中的首个任务族运行六种策略。脚本运行指定数量的连续任务族（1–56），原实验的成本窗口与扩容调度记录在[评测协议](config/protocol.json)中。评分、选择结果和费用账本写入 `$APPWORLD_ROOT/runs/hybrid_public/`。

## Acknowledgements

前期指令优化与多轮工具调用诊断分别使用 [GEPA](https://github.com/gepa-ai/gepa/tree/ce5b0d6e3d6af6c6dbec6de2c54536bbb961d309) 和 [BFCL](https://github.com/ShishirPatil/gorilla/tree/6ea57973c7a6097fd7c5915698c54c17c5b1b6c8/berkeley-function-call-leaderboard)。[AppWorld](https://aclanthology.org/2024.acl-long.850/) 提供正式评测环境和评分器。[CodeAct](https://proceedings.mlr.press/v235/wang24h.html) 与 [Scaling Test-time Compute for LLM Agents](https://arxiv.org/abs/2506.12928) 分别提供程序化动作和轨迹级推理计算的研究背景。
