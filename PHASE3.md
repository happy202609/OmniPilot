# OmniPilot · 存储和中文混合检索

## 本机快速演示

在项目根目录运行 start.cmd，打开 http://127.0.0.1:8000/ 。选择 example-zh.txt，勾选中文混合检索，填入「怎么训练神经网络」。查看返回的 references、matches、backend。可用 demo.mp4 和 demo.srt 试「画面变黑」。关键词模式仍是默认值。* 表示按顺序取前十段，跳过向量检索。

模型使用 Xenova/bge-small-zh-v1.5 的 tokenizer.json 与 onnx/model_quantized.onnx，放到 .weights/bge/ 下，两个文件在同一目录。本机已准备，其他电脑需要另行下载。无数据库时使用 NumPy 在当前请求内计算相似度，未启用 Redis 时不缓存结果。模型加载后驻留进程。离线混合检索不需要 API 密钥。

## 启动完整服务

需要运行中的 Docker Compose v2。停止原有 API，在 PowerShell 中运行 .\start-stack.ps1 。脚本首次生成本地 .db-password，保留此文件用于重连。若之前创建过同名数据库卷，请先在该文件内写入原来的密码。仅监听本机。用 docker compose down 停服务并保留数据库卷。

打开 /health/storage 检查 redis、postgres、pgvector 和本地模型文件。配置 DATABASE_URL 后默认使用 PostgreSQL 记录任务状态、会话、轨迹，以及混合检索片段。首次初始化需有 vector 扩展和建表权限。访问 GET /traces/{trace_id} 查看历史事件。上传的原文片段及转录会留在本地库中，仅处理可信的单用户资料。

在同一 PowerShell 中复用数据库配置运行基准（另开窗口时重新设置变量）

    $env:REDIS_URL="redis://127.0.0.1:16379/0"
    $pw=(Get-Content .db-password -Raw).Trim()
    $env:DATABASE_URL="postgresql://postgres:$pw@127.0.0.1:15432/postgres"
    .\.venv\Scripts\python bench_storage.py
    $env:TEST_ASR="1"
    .\.venv\Scripts\python -m pytest -q

## 结果解释

- 语音缓存与检索缓存均使用 Redis，过期时间 3600 秒。用内容摘要、模型版本和查询隔离。更换 BGE 权重后更新 retrieval.VERSION。
- backend=pgvector 使用数据库精确余弦检索。重复请求命中 Redis 时不会访问向量表，index_reused=null。换一个问题后 index_reused=true 表示复用了已经入库的资料向量。
- 关键词包含匹配与向量排名用 RRF 合并。余弦阈值 0.55 为演示值，分数不代表正确概率。检索范围限于本次上传，最多 1500 个片段，命中最多各四条媒体和参考文本。尚无跨资料库全局搜索。
- bench_storage.py 记录单次耗时，首次含模型加载，不等同于稳定吞吐量。CI 无权重时用固定向量测试数据库链路，实际模型用例按环境启用。

