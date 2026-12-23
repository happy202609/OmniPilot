# 后台执行与工作台

## 运行

在项目目录运行 .\start-queue.ps1 启动 Docker Compose 中的 Redis、PostgreSQL，以及本机 Celery Worker 和 FastAPI。默认 http://127.0.0.1:8020 仅供本机单用户使用。按 Ctrl+C 结束前请等待任务完成。可设置 OMNI_CONCURRENCY（默认 2，范围 1 到 8）、OMNI_PORT 或 OMNI_VIDEO_BACKEND=mcp。Redis 0 号库用于缓存，默认 2 号库用于队列。API 与 Worker 需共享同一项目目录。

## 一分钟演示

1. 上传 demo.mp4 与 demo.srt，输入“剪三段视频，每段2秒，竖屏加字幕”。
2. 点击「转到后台」，再从「历史任务」选择该任务。播放成片，下载字幕或剪辑计划。刷新同一标签页可重新接收当前任务的 SSE。
3. 点「继续编辑」，输入“最后一段缩短一秒”。前两段直接复用。只改标题无需重新编码。点击「恢复上一版」读取父版本并创建新版本。
4. 打开「回放执行轨迹」查看实际工具与耗时。创作评测和通用评测各自独立。

## 接口与边界

- POST /study 或 /run 传 background=true 和唯一 request_id。重复请求使用同一标识和内容，返回相同任务 ID，内容不同返回 409。未传 background 时保持原先 SSE 调用。
- GET /jobs/{id} 查询状态。GET /jobs/{id}/events 从头回放事件并跟随新事件。POST /jobs/{id}/cancel 取消。排队任务可直接取消，执行中在图事件边界停止，当前工具可能完成并留下文件。
- Redis 中的状态与事件保存约 24 小时。浏览器保存最近 20 条已完成记录及最多 20 个后台任务索引，清除列表不会删除服务器文件。当前 Redis 未启用磁盘持久化，重启可能丢失任务，Worker 异常退出可能需要重新提交。
- Celery 仅传任务 ID，临时输入位于 .runs/jobs，正常终态后清理。部分未被图捕获的连接或超时异常最多重试两次。FFmpeg 使用有限线程，失败时在产物目录记录本地错误日志。
- 评测使用同一个 6 秒合成素材，不能推算真实长视频质量。首次单轮检查中部分 FFmpeg 子进程退出，旧记录未保存退出原因。调整线程及日志后重跑三轮，剩余 C44、C45 为自然语言选段定位错误。

## 回归

运行 python -m pytest -q。设置 REDIS_URL=redis://127.0.0.1:16379/0 后覆盖 Redis 用例，设置 TEST_ASR=1 需要本地 ASR 权重。
使用独立的离线双线程实例运行 python -m evaluation.queue_profile --port 8020，报告在 reports/queue/profile.json。浏览器测试需安装 Node Playwright 和 Edge，先创建 reports 目录，再运行 node test_queue.cjs 8020。请仅在离线测试实例运行 test_dashboard.cjs，避免质检使用在线模型。
