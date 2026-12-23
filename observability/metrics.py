def summarize(events):
    tools = [e for e in events if e["type"]=="tool"]
    return dict(tool_calls=len(tools),cache_hits=sum(e["cache"]=="hit" for e in tools),
                retries=sum(e["type"]=="retry" for e in events),
                tokens=sum(e.get("usage",{}).get("total_tokens",0) for e in events),
                tool_ms=round(sum(e["ms"] for e in tools),2))
