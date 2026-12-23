# OmniPilot｜面向多轮视频创作的多模态 Agent Harness

用一句话从课程视频中剪出带字幕的片段，再通过对话修改其中一段。OmniPilot 将每次剪辑保存为可回滚的版本，并记录 Agent 的工具调用，让开发者能追查一次剪错发生在选段、参数还是渲染环节。

**Python · LangGraph · FastAPI · FFmpeg · Redis · Celery · PostgreSQL / pgvector · MCP**

[快速演示](#快速演示) · [工作台截图](docs/images/queue-home.png) · [创作评测](docs/creation.md) · [通用评测摘录](docs/general.md) · [CI 配置模板](docs/ci.yml)

## 一次多轮剪辑

> **第一轮**　剪三段视频，每段 2 秒。
>
> **第二轮**　最后一段缩短一秒。

| 01 · 清晨山林 | 02 · 日落归帆 | 03 · 港湾夜色 |
| :--- | :--- | :--- |
| ![山林](docs/images/scene1.png) | ![归帆](docs/images/scene2.png) | ![夜色](docs/images/scene3.png) |
| 0–2 秒 · 复用原片段 | 2–4 秒 · 复用原片段 | **4–6 秒 → 4–5 秒** · 重新编码 |

以上为第二轮输出的实际首帧。第三轮输入「恢复上一版」，三个片段均复用，文件内容与第一版逐字节一致。

[演示视频](docs/coast.mp4) · [配套字幕](docs/coast.srt) · [版本管理测试](test_project.py)

## Agent Harness 如何执行任务

![LangGraph 执行图，决策选择工具，执行节点校验结果并回传，finish 后发布项目版本](docs/images/harness.svg)

[决策与执行](harness/study.py) · [上下文与纠错](harness/reflection.py) · [异常恢复](harness/recovery.py) · [轨迹采集](study_api.py)

上例第一轮依次调用 `transcribe` → `find_highlights` → `generate_edit_plan` → `render_clips` → `validate_artifact` → `finish`。这些是两个图节点循环调度的工具。创作任务遵循固定依赖顺序，在线模式可由模型在候选片段中选择并拟定标题。

## 从一句话到一次可验证的编辑

| 用户操作 | 后端行为 | 代码入口 |
| --- | --- | --- |
| 剪三段视频，每段 2 秒，竖屏加字幕 | LangGraph 管理决策与工具执行，生成记录片段起止时间的剪辑清单，再交给 FFmpeg 渲染 | [执行图](harness/study.py) · [创作工具](creation.py) |
| 最后一段缩短一秒 | 读取上一版清单，只重新编码发生变化的片段，复用其他成片 | [版本管理](memory/project.py) |
| 恢复上一版 | 从历史快照恢复，保留之前的编辑记录 | [多轮测试](test_project.py) |
| 离开页面后再查看进度 | 队列模式通过 Redis 和 Celery 执行后台任务，支持取消、重复提交去重及 SSE 事件回放 | [任务队列](workers/jobs.py) |

## 评测结果与局限

以下为本地离线快照。创作评测使用同一段 6 秒合成视频和固定字幕，决策由规则驱动。结果衡量执行稳定性和成片约束，不能外推到真实长视频或在线模型的理解能力。

| 评测对象 | 结果 | 判定方式 |
| --- | --- | --- |
| [创作任务](benchmarks/creation.jsonl) | 144/150 次通过，48/50 题连续三次通过 | 每题重复 3 次，检查时间定位、成片与执行轨迹 |
| [多轮编辑与故障恢复](evaluation/creation.py) | 多轮 48/48，故障修复 15/15 | 两项均为创作评测子集，按执行次数统计 |
| 增量渲染 | 实际编码 45 次，全量重编码估算 198 次 | 编码次数减少 77.3%，未测等比例耗时收益 |
| [通用 Agent 任务](EVALUATION.md) | 正常任务 80/96，预期拒绝 4/4，工具选择 F1 为 0.9369 | 对照工具集合、参数、轨迹依赖和证据，拒绝单列 |

**失败案例**　C44 要求截取提示音停止的瞬间，C45 要求截取最初的蓝色画面。两题各失败三次。字幕能帮助选段，但无法精确指示声音停止或画面首次出现的时刻。下一步可引入音频事件和画面变化时间戳，再用相同用例验证定位效果。

## 快速演示

Windows 安装 Python 3.13 后，在项目根目录运行 `.\start.cmd`，打开 http://127.0.0.1:8000/ 。首次启动会创建虚拟环境并安装依赖。配套字幕演示无需 API Key 或 Docker。

如需演示后台队列，先启动 Docker Desktop，再运行以下命令。

~~~powershell
.\start-queue.ps1
~~~

队列模式打开 http://127.0.0.1:8020/ 。上传 `docs/coast.mp4` 和 `docs/coast.srt`，输入“剪三段视频，每段2秒”。点击继续编辑，输入“最后一段缩短一秒”，再恢复上一版。根目录的 `demo.mp4` 和 `demo.srt` 专供回归评测，含黑屏和提示音。原片与转录保存在本机，不要公开 .runs、.env 或 .db-password。

点击「转到后台」可以继续提交其他任务，从历史任务重新打开。普通模式用 start.cmd 打开 8000 端口，不启动队列。若已有旧虚拟环境，先用 .\.venv\Scripts\python.exe -m pip install -r requirements.txt 安装新依赖。

[队列与工作台](PHASE11-12.md) · [创作工具](PHASE7.md) · [版本记忆](PHASE8.md) · [创作评测](PHASE9.md) · [MCP](PHASE10.md)

工作台 /dashboard 查看通用评测，/dashboard/creation 查看创作评测。新环境先生成报告。两套分数分别统计。

~~~powershell
.\.venv\Scripts\python.exe -m evaluation.runner --enhanced --out reports/enhanced
.\.venv\Scripts\python.exe -m evaluation.creation --repeat 3
~~~

离线演示使用字幕，无需密钥。音频转录需要 Whisper 权重，首次运行可能联网下载。中文混合检索需要本地 BGE 文件，详见 [存储说明](PHASE3.md)。在线模型参数参考 .env.example，写入 .env 后重启。配置密钥后 /run 可发起模型请求，/study 需从更多设置选择在线模式。使用可信资料，模型调用可能产生费用。

## 上下文与纠错边界

/run 维护质检历史与断点。/study 以单次任务的工具结果为上下文，支持完整结果、最近两项、摘要加证据、原始截断。完整结果超 32000 UTF-8 字节时回退到截断。复核只处理明确引号中的检索词与中文序号。每次修正重做一个工具，计入八步预算，单个动作最多修正一次，每个任务最多三次。工具调用成功但不满足明确目标时，错误结果不会进入后续决策。首次参数与纠正后的参数分别计分。失败归因根据可观测事件分类，不能据此推断模型幻觉或上下文丢失。

## 复现实验

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m evaluation.runner --out reports/quality
.\.venv\Scripts\python -m evaluation.runner --enhanced --baseline reports/quality/evaluation.json --out reports/enhanced
.\.venv\Scripts\python -m evaluation.experiment
.\.venv\Scripts\python -m evaluation.profile
.\.venv\Scripts\python -m pstats reports/profile/request.stats
```

使用新目录保留已有报告。另开的终端如需 Docker 连接，先按 PHASE3.md 设置变量。将 docs/ci.yml 放到 .github/workflows/ci.yml 并启用 Actions 后，CI 在 push 和 pull request 时测试、运行基线与增强版、生成留出实验和性能文件，上传 reports。CI 无本地权重时跳过语音和真实 BGE 测试。浏览器检查需另装 Playwright 和 Edge，运行 node test_dashboard.cjs 8000。

### 本地结果

固定 100 题中，工程回归 30/30 保持通过，挑战集从 38/70 到 54/70。去除预期拒绝后，严格成功从 64/96 到 80/96。首次参数正确 64/85，复核后 85/85，工具集合完全匹配仍为 80/96。剩余问题集中在质检意图与历史指代。详见 [指标口径](EVALUATION.md)。

留出 8 条新文档问题与 4 条重用演示视频的新问题。离线完整、窗口、摘要均通过 2/12，摘要加复核通过 10/12，工具执行从 40 增至 48。摘要载荷从 120228 降至 9259 字节。离线决策直接读取状态，不能把这些数字当作线上 Token 或模型质量提升。单次运行延迟受缓存与负载影响。profile 对同一个 /run 请求预热后串行测 20 次，另取一次 cProfile。进程内请求不包含浏览器网络耗时，主线程剖析不覆盖工作线程和 FFmpeg 内部。

可选命令 python -m evaluation.experiment --online 仅发送留出的 8 条文档任务，依次运行规则基线、在线完整、在线摘要、在线摘要加复核。需可调用工具的模型与有效配置，会产生外部请求。裁判独立使用 evaluation.runner --judge。人工检查模型输出后再作质量结论。



## 视频工具 MCP 模式

运行 start-mcp.cmd，在 http://127.0.0.1:8010 使用本机 stdio 视频工具。详见 [第十阶段说明](PHASE10.md)。
