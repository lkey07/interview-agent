import hashlib
import json


def fingerprint(body):
    payload = body.model_dump(mode='json') if hasattr(body, 'model_dump') else body
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def elapsed(state, now):
    return state.elapsed_seconds + (max(0, now - state.active_since) if state.active_since is not None else 0)


def stop_clock(state, now):
    state.elapsed_seconds = elapsed(state, now)
    state.active_since = None

def coding_remaining(state, now):
    if state.coding_deadline is None:
        return None
    reference = state.coding_paused_at if state.coding_paused_at is not None else now
    return max(0, state.coding_deadline - reference)
