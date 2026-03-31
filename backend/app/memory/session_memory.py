from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

@dataclass
class MemoryTurn:
    question: str
    summary: str        # the report summary from that turn
    claims: list[str]   # surviving claims from EvalAgent
    gaps: list[str]     # gaps identified
    timestamp: str = field(
        default_factory=lambda: datetime.utcnow().isoformat()
    )

class SessionMemory:
    def __init__(self, max_turns: int = 5):
        self._turns: deque[MemoryTurn] = deque(maxlen=max_turns)

    def add(self, turn: MemoryTurn):
        self._turns.append(turn)

    def get_context_block(self) -> str:
        if not self._turns:
            return ""
        lines = ["PREVIOUS RESEARCH CONTEXT:"]
        for i, t in enumerate(self._turns, 1):
            lines.append(f"\n[Turn {i}] Question: {t.question}")
            lines.append(f"Summary: {t.summary}")
            if t.claims:
                lines.append(
                    "Key claims: " + "; ".join(t.claims[:3])
                )
            if t.gaps:
                lines.append(
                    "Open gaps: " + "; ".join(t.gaps[:2])
                )
        return "\n".join(lines)

    def is_empty(self) -> bool:
        return len(self._turns) == 0

    def clear(self):
        self._turns.clear()
