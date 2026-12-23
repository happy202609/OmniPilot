# 第十阶段 · 视频工具 MCP 接入

在项目目录运行 start-mcp.cmd，打开 http://127.0.0.1:8010 。这个脚本只在其进程内启用 MCP，不会修改 .env，也不负责启动 Docker。
已有虚拟环境如缺少依赖，请先运行 .venv/Scripts/python.exe -m pip install -r requirements.txt。
原启动方式默认使用 local。需要在原有数据库和 Redis 环境中运行时，先停止旧服务，在同一个 PowerShell 中执行以下命令。

~~~powershell
$env:OMNI_VIDEO_BACKEND = "mcp"
.\start-stack.ps1
~~~

切回本地时设置 OMNI_VIDEO_BACKEND 为 local，再重启服务。也可在 .env 中设置，进程变量优先。

## 演示与验证

上传 demo.mp4 和 demo.srt，输入“剪出三个精彩片段，每段2秒，加字幕，改为竖屏”。在执行轨迹中查看 render_clips 的 mcp 数组。首次调用 cold 为 true，之后两次复用会话。编辑时命中复用的片段不会调用编码工具。
另一次输入“截图剪辑「黑屏」”会调用 extract_frames 和 clip_video。单独上传 MP4 运行视频质检时，黑屏与静音检测走 inspect_video，Redis 命中则跳过外部调用。重叠与最长区间计算留在本地。

## 实现

- mcp_tools/server.py 使用 FastMCP，通过 stdio 提供 extract_frames、clip_video、inspect_video、render_clip、add_subtitles。最后两个分别负责普通渲染和带字幕渲染。
- mcp_tools/client.py 启动当前虚拟环境的 Python 子进程，执行 initialize、list_tools 和 call_tool。发现结果与工具白名单取交集，按 JSON Schema 校验参数，拒绝多余字段。初始化与发现限时 40 秒，单次调用限时 135 秒。失败进入原有恢复逻辑，不自动改走本地。
- mcp_tools/adapter.py 在一次图执行内按需打开连接，结束后关闭。工具名称、调用耗时、首次连接标记和成功状态写入 Trace。首次调用耗时包含会话建立。LLM 仍使用原有工具名和规则，不能自行指定子进程命令或文件路径。
- 子进程从父进程传入的 OMNI_INPUT、OMNI_OUTPUT、OMNI_TASK 获取当前视频、产物根目录与任务 ID。只用于可信本机环境，客户端和服务端需要共享文件系统。进程隔离不提供操作系统级沙箱。
- 执行 python -m pytest -q test_mcp.py 验证实际协议调用。执行 python -m evaluation.mcp_profile 生成 reports/mcp/profile.json，按黑屏、静音交替比较六次，单列连接开销。小样本耗时仅供诊断。

## 评测边界

原有离线评测按默认 local 运行。MCP 由专项测试覆盖，CI 额外保存质检对比报告。第九阶段的故障注入通过替换父进程渲染函数实现，进行全套回归时建议显式使用 local。
