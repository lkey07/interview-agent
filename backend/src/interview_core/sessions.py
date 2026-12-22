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
