# 第七阶段 · 多片段剪辑

运行 start.cmd，若 8000 端口已有旧版进程，请先在原终端按 Ctrl+C 结束旧版。
上传 demo.mp4 和 demo.srt，在任务框输入「剪出三个精彩片段，每段2秒，加字幕，改为竖屏」。
示例视频只有测试音，演示时请带上字幕。普通有讲话的视频可使用本地 Whisper。

沿用 POST /study 和 SSE。harness/study.py 在原图内约束工具顺序。
transcribe → find_highlights → generate_edit_plan → render_clips → validate_artifact → finish。
在 .runs/artifacts/任务ID 下查看 edit.json、每段 MP4、可选 SRT 和 notes.md。

支持 1–5 段、每段 0.5–60 秒，时长用阿拉伯数字，例如每段30～60秒。
用中文直角引号指定原话筛选。离线按字幕字符多样性排序并摘取标题。
在线仅在规划步骤向模型提供候选摘录等上下文，最多 32 段。异常编号触发有限重试。
选段依赖字幕，没有画面语义打分。字幕沿用原语种。竖屏为 360×640，横屏为 640×360，等比填边。
验收读取首帧、视频流时长、目标尺寸和 SRT 边界，失败时仅对该段更换定位方式重渲染一次。
轨迹 validate_artifact 的 checks 和 repaired 记录验收及修复结果。

运行 python -m pytest -q test_creation.py。模型路径使用模拟响应，视频渲染使用真实 FFmpeg。
历史 100 条评测与新增测试分开统计。
