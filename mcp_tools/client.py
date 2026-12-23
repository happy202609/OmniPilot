"""One lazy stdio session per graph invocation, shared across graph nodes."""
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from time import perf_counter
import os
import re
import sys

TOOLS = {"extract_frames","clip_video","inspect_video","render_clip","add_subtitles"}


class VideoToolError(RuntimeError):
    pass


@asynccontextmanager
async def session(params):
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        with anyio.fail_after(40):
            await client.initialize()
            catalog = await client.list_tools()
        yield client, {t.name:t.inputSchema for t in catalog.tools if t.name in TOOLS}


class VideoClient:
    def __init__(self, state, output):
        from mcp import StdioServerParameters
        task = state["task_id"]
        if not re.fullmatch("[a-f0-9]{32}",task):
            raise ValueError("invalid task")
        self.params = StdioServerParameters(command=sys.executable,
            args=["-m","mcp_tools.server"],cwd=str(Path(__file__).resolve().parents[1]),
            env={"OMNI_TASK":task, "OMNI_INPUT":str(Path(state["path"]).resolve()),
                 "OMNI_OUTPUT":str(Path(output).resolve()),"PYTHONUTF8":"1"})
        self.stack = ExitStack()
        self.schemas = None
        self.calls = []

    def discover(self):
        if self.schemas is None:
            from anyio.from_thread import start_blocking_portal
            self.portal = self.stack.enter_context(start_blocking_portal())
            self.client,self.schemas = self.stack.enter_context(
                self.portal.wrap_async_context_manager(session(self.params)))
        return self.schemas

    async def _call(self,name,args):
        import anyio
        with anyio.fail_after(135):
            return await self.client.call_tool(name,args)

    def call(self,name,**args):
        import jsonschema
        start = perf_counter()
        event = dict(name=name, cold=self.schemas is None, ok=False)
        try:
            if name not in TOOLS or name not in self.discover():
                raise VideoToolError("tool unavailable")
            jsonschema.validate(args,dict(self.schemas[name],additionalProperties=False))
            result = self.portal.call(self._call,name,args)
            if result.isError or not isinstance(result.structuredContent,dict):
                raise VideoToolError(name)
            event["ok"] = True
            return result.structuredContent
        finally:
            event["ms"] = round((perf_counter()-start)*1000,2)
            self.calls.append(event)

    def close(self):
        self.stack.close()
