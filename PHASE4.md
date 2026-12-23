# 第四阶段 · Agent 自动化评测

在项目目录打开 PowerShell。无需启动网页服务，评测进程通过 FastAPI TestClient 请求现有 /run 和 /study，解析 SSE，再访问轨迹及导出接口。不测浏览器、外部网络或并发吞吐。故障注入只在独立评测进程内生效。

```powershell
.\.venv\Scripts\python -m evaluation.runner --out reports/v1 --require-asr
# 修改代码后重新执行
.\.venv\Scripts\python -m evaluation.runner --baseline reports/v1/evaluation.json --out reports/v2 --require-asr
.\.venv\Scripts\python -m pytest -q
```

默认输出 reports/evaluation.md 和 evaluation.json。相同输出路径会覆盖旧报告。JSON 保存逐条判定、完整事件、Trace ID、工具结果和耗时。通过 ID 在 benchmarks 对应文件找到输入和预期，检查失败项后修改代码，再从同一基线回归。修改基准或媒体后须新建基线。预期检查失败、覆盖丢失或要求 ASR 却跳过时返回非零。CI 默认允许缺权重跳过两条语音用例，上传报告和原有性能文件。

- 默认强制规则决策，Agent Token 为零。可用 --judge 单独启用裁判，读取 .env 的 MODEL_KEY、MODEL_NAME、CHAT_URL。此时会把内置 /study 的问题、摘录说明和文本证据发给该接口，可能计费。裁判只核对摘要声明与证据是否一致，不评估视觉理解。裁判调用失败计为失败，消耗单列在每条 judge.tokens。
- 图像检查 demo.mp4 抽帧时刻和实际 JPEG 平均颜色。视频检查检测区间（容差 80 ms）、裁剪参数和 MP4 文件头。音频检查静音与 speech.wav 关键词命中，不是完整 WER。跨模态核对音画交集或字幕与文档。文本核对原文引用、未命中和笔记。只有少量固定素材，结果用于回归，不能作为真实用户准确率。
- 轨迹按离线策略严格匹配工具、顺序、参数和重试。四个预期错误检查预算、工具禁用、持续超时、跨会话恢复拒绝。恢复成功率仅统计瞬时超时和断点续跑。记忆预置和断点准备不计入主请求延迟。P50/P95 按所有已运行用例的请求时间取最近秩，含预期拒绝，受缓存与环境影响。
- 与应用相同，未配置 DATABASE_URL 时使用 .runs，未配置 REDIS_URL 时关闭缓存。另开终端要接入 Docker，先按 PHASE3.md 设置两个变量。已有数据库会保留测试轨迹，每次使用新会话。缺本地 Whisper 文件会跳过语音，不下载权重。默认路径 .weights/tiny，也可设置 WHISPER_MODEL 为权重目录。
