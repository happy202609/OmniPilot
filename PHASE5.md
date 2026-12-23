# Agent 测试看板

启动新版 main:app 后访问 /dashboard。默认启动脚本端口为 8000。旧进程不会自动加载新路由，本次并行预览使用 8001，工作台和看板请使用同一新版服务。

## 复现一次测试

1. 选择 phase5，基线选 default。比较任务、工具、延迟、Token 和新增失败。不同基准指纹无法直接对比。default 指 reports/evaluation.json，其他版本读取 reports/版本/evaluation.json。
2. 筛选「有重试」，查看 trajectory-1 的注入超时和随后成功的工具调用，再与 trajectory-4 的持续超时比较。预期错误被正确拦截算测试通过。回放只展示已采集的事件，不再次执行工具。
3. 选择 video-3，依次检查字幕检索、抽帧、剪辑和导出。在工作台提交自己的资料，任务结束后点击回放，或在看板输入 Trace ID。顶部统计始终来自所选基准报告，单次在线轨迹只在回放区展示。
4. 修改实现后运行以下命令，在看板刷新并选择新版本。运行前按 PHASE3.md 设置数据库变量以复用 Docker 服务。

```powershell
.\.venv\Scripts\python -m evaluation.runner --out reports/v3 --baseline reports/phase5/evaluation.json --require-asr
.\.venv\Scripts\python -m pytest -q
```

工具平均毫秒数含缓存，乘号后是调用次数。缓存分母只计算 hit 与 miss。上下文占用按单次最大 prompt_tokens 除以手填窗口。费用按输入和输出 Token 各自乘以每百万单价估算。不同模型费率、缓存折扣、遗漏 usage 等会使估算不适用。该占用不衡量信息对答案的贡献。离线评测不检验模型推理能力。

报告含输入与轨迹，仅限本机受信任用户。可选浏览器测试需要 Node.js、Playwright（npm install --no-save playwright）、Edge 和现有基准报告，运行 node test_dashboard.cjs 8001，按需换成实际端口。测试会提交一条示例文本任务。
