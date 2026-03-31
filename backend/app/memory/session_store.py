from app.memory.session_memory import SessionMemory

_store: dict[str, SessionMemory] = {}


def get_session(session_id: str) -> SessionMemory:
    if session_id not in _store:
        _store[session_id] = SessionMemory(max_turns=5)
    return _store[session_id]


def clear_session(session_id: str):
    if session_id in _store:
        _store[session_id].clear()
