# OmniPilot 评测 v2

本版本的评测口径优先于 PHASE4 和 PHASE5。默认包含 30 条工程回归和 70 条能力挑战。挑战集是围绕固定演示素材设计的诊断测试，包含否定、同义、跨轮指代、证据增删、长文本干扰和非首片段选择。不是独立真实用户样本。多条任务共用同一视频，图像检查抽帧而非 VLM 理解。能力集和工程集均含固定预期，勿用同一批题调参后宣称真实泛化提升。

## 本机运行

在项目根目录用 PowerShell 运行。Docker 配置见 PHASE3.md。输出路径请按版本区分，避免覆盖基线。

```powershell
.\.venv\Scripts\python -m evaluation.runner --suite regression --out reports/core
.\.venv\Scripts\python -m evaluation.runner --suite challenge --out reports/probes
.\.venv\Scripts\python -m evaluation.runner --out reports/next --baseline reports/quality/evaluation.json --require-asr
.\.venv\Scripts\python -m pytest -q
```

默认离线决策。旧报告定义不同，不与 v2 逐条对比。按默认命令执行时，工程失败、异常、benchmarks/gate.json 中已通过的 38 条挑战退化或删除、指定基线新增失败或覆盖丢失会返回非零。已知能力缺口仍标为 fail。用 --strict 让任何失败返回非零。缺本地 Whisper 时跳过两条语音题，--require-asr 要求不跳过。CI 沿用现有运行入口。改进后人工审查并将稳定通过的挑战 ID 加入 gate.json。

## 指标解读

- 任务成功要求所有检查通过。预期拦截单列，不参与工具和轨迹准确率。分组与总通过数包含预期拦截。失败类型可重叠。
- 工具选择按每条任务的决策工具多重集合完全匹配。Precision 和 Recall 把每个任务与金标的交集次数累加，分别除以预测总次数和期望总次数。F1 取调和均值。含 finish。只测已记录的决策，不含解析前被拒绝的模型输出。
- 重复调用率统计每个任务同名决策超出一次的次数占比，执行重试不算新决策。当前任务金标不需要重复工具。参数准确率仅看 search、frame、clip、longest 已发出的参数，不把漏调再算成参数错。
- 轨迹按依赖关系判断，允许 black 与 silence、read_text 与 transcribe、frame 与 clip 互换。必须先拿到依赖结果，决策与执行一一对应。错误重试和恢复有独立预期。
- 证据校验包含检索词、原文和时间戳。空证据正确率只看预期无命中的检索。成对正确率要求同一问题有证据、删掉证据两次都正确。产物与证据达标率不要求轨迹和回放通过。它们不能直接衡量自由文本幻觉。
- --repeat 2 至 5 重复整套用例，Pass@k 是每题 k 次至少一次全部通过的比例，不含预期拦截。固定规则重复测试主要用于稳定性检查。分母为零显示空值。

## 可选在线验证

仅在准备好模型配置并接受外部 API 计费时使用 --online。该选项会把内置纯文本、字幕和文档加字幕任务发给 CHAT_URL，排除视频、语音和 /run，不会把规则测试混作模型表现。在线仍由 Harness 限制动作。--judge 独立发送摘录与证据评分。二者均需 MODEL_KEY、MODEL_NAME 和 CHAT_URL。在线回答默认仅检查非空与导出一致性，语义质量需独立评审。在线、裁判模式任何失败均返回非零。每次重复都会增加调用费用。

