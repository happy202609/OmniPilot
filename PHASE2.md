# OmniPilot · 第二阶段运行说明

在 D 盘项目根目录执行 .\start.cmd，访问 http://127.0.0.1:8000/ 。如已有旧服务，请先在旧窗口按 Ctrl+C。启动失败时执行 .\.venv\Scripts\python -m pip install -r requirements.txt 。旧版 /run 仍用于黑屏和静音质检。

## 三个演示任务

1. 选择 demo.mp4 和配套 demo.srt，检索词填写「黑屏」，任务填「定位黑屏，截图并剪辑」。这是人工标注的六秒合成视频，预期 2–4 秒、3 秒画面。查看执行记录和三个下载链接。把 notes.md、frame.jpg 和 clip.mp4 放在同一目录可用相对链接。
2. 只上传 speech.wav，检索 machine learning。音频是 Windows 语音合成的英文样例。本机 CPU 转录使用 .weights/tiny，未安装权重时首次尝试下载。自备权重可通过 WHISPER_MODEL 指向 CTranslate2 模型目录。Redis 仅在设置 REDIS_URL 时启用，转录缓存一小时。
3. 打开 .env 填写 MODEL_KEY，确认 CHAT_URL 与 MODEL_NAME 匹配服务商，重启后勾选在线。默认使用同一服务的 qwen-vl-plus 处理图片，可另设 VISION_MODEL。跨端点必须同时配置 VISION_URL 和 VISION_KEY。上传一段讲解视频和参考图片，要求「定位 KV Cache，截图并对照图片解释」。在线会发送问题、工具返回摘录、上传图片及所选帧。仅使用获授权材料。

## 实现与边界

POST /study 表单参数为 question、keyword、media、captions、document、image、online。MP4/WAV/M4A/MP3 最多 64 MiB，本地转录最多 30 分钟。SRT 与参考文本使用 UTF-8。字幕优先于转录。离线为关键词匹配和摘录，建议明确填入关键词，* 返回前十个片段。在线模型在工具白名单内选择动作和证据序号，最后调用 finish 输出回答。一次导出一帧和一个最长 60 秒的片段。切换问法时重新提交资料。

harness/study.py 控制工作流，study_tools.py 实现工具，models/gateway.py 调用模型，study_api.py 提供 SSE、下载和首页。资料分析复用 Trace 与重试策略，当前仅旧 /run 支持多轮会话和断点恢复。单用户本机演示，仅处理可信文件。临时上传会清理，轨迹摘录与生成文件会保留在 .runs 或配置的 PostgreSQL 中。不要公开部署或上传密钥。

## 本地回归

    $env:TEST_ASR='1'
    .\.venv\Scripts\python -m pytest -q
    .\.venv\Scripts\python evaluate.py

真实 Whisper 用例仅在设置 TEST_ASR 后执行。模型调用使用模拟响应，无需密钥。evaluate.py 仍是质检用的三条回归，资料分析的端到端断言见 test_study.py。
