# Heterogeneous Trajectory Search for Test-Time Scaling in Tool-Use Tasks

本项目研究如何在多步工具调用任务中分配测试时计算。**Hybrid Best-of-2** 让同一模型以两种推理模式独立完成任务，再根据用户指令、工具动作与执行回执选出一条轨迹。在 AppWorld Test-Normal 的 165 个任务上，该策略完成 113 题，比单条 Non-thinking 轨迹多完成 27 题。与四条同质轨迹相比，它以低 34.8% 的模型调用成本完整完成了同样多的任务族（30/55）。

## Research Background

在有状态的工具环境中，一次成功的 API 调用只能说明该次请求得到了处理。例如，更新播放列表的请求可以成功返回，但如果前面的查询漏掉了目标列表，整题仍可能失败。延长一条轨迹给模型留下继续查询、执行或核对的机会。并行采样则允许另一条轨迹从初始状态采用不同的对象筛选或操作顺序。后者的实际收益同时取决于能否生成成功候选，以及执行结束时能否将它选出来。

在 16 道 BFCL 多轮开发题上，经验 Pass@1 为 42.2%，两次和四次采样的 Oracle 覆盖率分别为 56.3% 和 68.8%。对 9 对一成一败的轨迹，只看第一轮回执能选对 5 对，查看完整执行可选对 8 对。在所测反事实替换中，5 对需要联合改变多个轮次。这些观察促使我们以完整执行为搜索单位，在 AppWorld 中比较同质采样、异质采样和单轨迹延长，并分别测量候选覆盖与选择损失。[开发集诊断](results/development.json)

## Methodology

**Heterogeneous Trajectory Sampling.** DeepSeek Flash 从相同任务初态出发，使用相同指令、工具及 16 步决策上限生成两个候选。普通 Best-of-2 使用两次独立的 Non-thinking 采样。Hybrid 保留第一条 Non-thinking 轨迹，将第二条替换为 Thinking 轨迹，使模型有机会生成不同的查询或执行程序。Non-thinking 的温度为 0.8，每次请求最多输出 2,048 tokens；Thinking 使用服务端默认温度，上限为 3,072 tokens。

**Isolated Programmatic Execution.** 每个候选在独立的 AppWorld 进程中运行。每步可以提交一个 Python 单元，解释器跨步保存变量，支持完整分页、集合运算和写后回读。工具回执进入下一步模型上下文。动作型任务提交完成状态，答案型任务提交具体值；也可以显式弃答。提交、弃答或用尽决策步数后结束采样，由官方评分器评估候选的最终状态。[采样与工具接口](src/agent.py) · [执行环境与评分](src/sandbox.py)

**Trajectory Evidence Projection.** 每一步转换为四个字段：步骤编号、工具动作、公开回执和提交标记。动作来自实际执行的 Python 代码，其他调用保留工具名和参数。投影对可识别的凭据进行遮蔽；过长的动作或回执分别保留首尾共 600 或 850 个字符，并插入截断标记。执行异常以回执文本呈现。模型模式、私有推理文本、隐藏状态和官方得分均在选择器输入之外。[证据提取](src/selection.py)

**Execution-Grounded Trajectory Selection.** 程序按任务和候选组合确定性打乱展示顺序。同一模型在温度 0 下根据原始指令与两条轨迹的公开证据返回候选索引。若输出无法解析或索引无效，依次优先选择已提交、末四步出错步数更少、全程出错步数更少的轨迹；仍相同则沿用原候选顺序。最终得分取自被选中的已执行候选。Oracle 事后使用官方得分选取池内最优结果，衡量这批候选能够达到的上界。

![两个推理模式从相同初态独立执行，盲选器根据公开动作与回执选出一条轨迹](figures/architecture.svg)

**Engineering Implementation.** 线程池并发调度候选，执行状态按任务与候选分别保存。SQLite 账本在发送请求前以事务预留费用，收到供应商用量后按缓存命中、未命中及输出 tokens 结算，同时记录请求与推理 token 用量。每步轨迹、候选评分和选择结果分别落盘，已有评分或选择记录的任务可跳过。已归档的请求前缀仅在请求体逐项一致时复用。[费用账本](src/billing.py) · [冻结协议](config/protocol.json)

## Experimental Results

### Evaluation Protocol

AppWorld Test-Normal 的预设主评测包含 28 个完整任务族、84 题。后续按冻结顺序和成本规则纳入 27 族、81 题，得到**包含主评测在内的 55 族、165/168 题**。各策略在相同任务上比较，并共享定义重叠的候选。TGC 是通过全部官方子检查的任务比例，SGC 是三个变体全部成功的任务族比例。差值区间对完整任务族配对重采样 10,000 次，反映给定这批已采样轨迹的任务族间变异。

预设 84 题中，Single Non-thinking 成功 42 题（50.0%），普通双轨迹成功 48 题（57.1%），普通四轨迹成功 50 题（59.5%），Hybrid 成功 58 题（69.0%）。在追加的 81 题上，两种双轨迹策略均成功 55 题，普通四轨迹成功 57 题。

### Main Results

下表为 165 题的扩展评测。API 成本按各策略独立运行折算，包含相应的轨迹生成与选择调用。

| Method | Tasks passed | TGC | Families passed | SGC | API cost (CNY) |
|---|---:|---:|---:|---:|---:|
| Single Non-thinking | 86 | 52.1% | 19 | 34.5% | 2.0871 |
| Extended Single | 111 | 67.3% | 22 | 40.0% | 2.2851 |
| Single Thinking | 100 | 60.6% | 24 | 43.6% | 3.3252 |
| Ordinary Best-of-2 | 103 | 62.4% | 27 | 49.1% | 5.0442 |
| Ordinary Best-of-4 | 107 | 64.8% | 30 | 54.5% | 9.8821 |
| **Hybrid Best-of-2** | **113** | **68.5%** | **30** | **54.5%** | **6.4455** |

- **Task performance.** 相对 Single Non-thinking，Hybrid 的 TGC 提升 **16.4 个百分点**（95% CI [9.7, 23.6]），SGC 提升 **20.0 个百分点**（[9.1, 32.7]）。逐题配对中有 28 题从失败转为成功，1 题从成功转为失败。
- **Heterogeneous vs. homogeneous sampling.** 在同为两个候选时，普通双轨迹覆盖 109 道至少有一条成功轨迹的题，实际选中 103 道；Hybrid 覆盖 118 道，选中 113 道，TGC 差值为 **+6.1 个百分点**（95% CI [0.6, 12.1]）。两组分别消耗 1,948 万和 2,184 万 tokens，折算成本分别为 ¥5.0442 和 ¥6.4455。在开发集上，将同一批轨迹重新编为异质或同质对，二者 Oracle 均为 40/48，实际分别成功 39/48 和 38/48。正式对照估计的是推理模式、输出预算与选择共同作用的策略差异。
- **Coverage and selection.** Hybrid 在 47 题上没有成功候选，在另 5 题上错失了已有的成功候选。在一成一败的 **50 个任务**中，实际选择流程选对 **45 次（90.0%）**。普通四轨迹虽然覆盖了 126 题，却错失 19 次可选的成功。最终两者 SGC 同为 54.5%，Hybrid 的 TGC 高 3.6 个百分点（95% CI [−3.6, 11.5]），独立运行折算成本低 **34.8%**。
- **Search allocation.** Extended Single 对达到步数上限且仍在执行的 Non-thinking 轨迹最多追加四步。它以 ¥2.2851 完成 111 题，与 Hybrid 相差两题（TGC 差值 95% CI [−6.1, 9.1]）。两者完整完成的任务族分别为 22 和 30，反映出失败在同族变体间的分布差异。

整个正式实验共享候选后，实际使用 11,069 次模型请求、54,613,487 tokens，按用量计费 ¥15.5678。[分组统计与成本明细](results/summary.json) · [匿名任务族计数](results/family_counts.json)

![六种策略在扩展评测上的任务成功率与独立运行折算单题成本](figures/pareto.svg)

## Repository Structure

| Path | Contents |
|---|---|
| `src/agent.py`、`src/selection.py` | 候选采样、证据投影、盲选及回退 |
| `src/world.py`、`src/sandbox.py`、`src/extension.py` | 环境适配、官方评分、单轨迹延长对照 |
| `src/billing.py`、`src/run_family.py` | 并发请求费用控制与按族评测入口 |
| `config/`、`results/` | 冻结配置、分组结果和逐族计数 |
| `scripts/verify.py`、`figures/` | 离线统计复核、架构与性能成本图 |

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
