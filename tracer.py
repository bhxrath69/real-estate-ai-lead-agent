"""Records every model call and tool call for one conversation. The UI shows these as the trace panel."""
import time
from datetime import datetime


def now_ms():
    return time.perf_counter() * 1000


class Tracer:
    def __init__(self):
        self.events = []

    def record(self, kind, name, inputs, outputs, latency_ms=None, error=None):
        self.events.append({
            "seq": len(self.events) + 1,
            "time": datetime.now().strftime("%H:%M:%S"),
            "kind": kind,            # llm_call | tool_call | guard
            "name": name,
            "inputs": inputs,
            "outputs": outputs,
            "latency_ms": round(latency_ms) if latency_ms is not None else None,
            "error": error,
        })
