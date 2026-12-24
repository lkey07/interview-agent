import os
from dataclasses import dataclass


@dataclass(frozen=True)
class PromptGuardSettings:
    enabled: bool = True
    model_id: str = 'gravitee-io/Llama-Prompt-Guard-2-86M-onnx'
    onnx_file: str = 'model.onnx'
    threshold: float = 0.88
    cache_dir: str = ''
    hf_token: str = ''

    @classmethod
    def from_env(cls) -> 'PromptGuardSettings':
        raw_enabled = os.getenv('PROMPT_GUARD_ENABLED', 'true').strip().lower()
        enabled = raw_enabled in {'1', 'true', 'yes', 'on'}
        threshold_raw = os.getenv('PROMPT_GUARD_THRESHOLD', '0.88').strip()
        threshold = float(threshold_raw) if threshold_raw else 0.88
        if not 0.0 <= threshold <= 1.0:
            raise ValueError('PROMPT_GUARD_THRESHOLD must be between 0.0 and 1.0')
        return cls(
            enabled=enabled,
            model_id=os.getenv('PROMPT_GUARD_MODEL_ID', 'gravitee-io/Llama-Prompt-Guard-2-86M-onnx').strip()
            or 'gravitee-io/Llama-Prompt-Guard-2-86M-onnx',
            onnx_file=os.getenv('PROMPT_GUARD_ONNX_FILE', 'model.onnx').strip() or 'model.onnx',
            threshold=threshold,
            cache_dir=os.getenv('PROMPT_GUARD_CACHE_DIR', '').strip(),
            hf_token=os.getenv('HF_TOKEN', '').strip(),
        )


@dataclass(frozen=True)
class CoreSettings:
    mode: str = 'integrated'
    model_id: str = ''
    api_key: str = ''
    base_url: str = ''
    input_tokens: int = 32000
    output_reserve: int = 6000
    timeout: float = 60
    # Preparing a session makes several model calls (profile, questions, their check, corrections);
    # 0 means the same deadline as every other operation.
    prepare_timeout: float = 0
    # One model request; grading output is long, so the council raises it.
    request_timeout: float = 30
    # Gemini 3 thinking level ('' = model default); see llm._thinking_level.
    thinking_level: str = ''
    # Optional sampling temperature (None = provider default; graders use 0.0 for reproducibility).
    temperature: float | None = None
    max_requests: int = 10
    max_tools: int = 4
    council_max_requests: int = 24
    max_agent_steps: int = 4

    @classmethod
    def from_chat_env(cls, **kwargs) -> 'CoreSettings':
        chat_env = {
            name: os.getenv(name, '').strip()
            for name in ('LLM_API_KEY', 'LLM_MODEL')
        }
        missing = [name for name, value in chat_env.items() if not value]
        if missing:
            raise ValueError(f"Missing chat configuration: {', '.join(missing)}")
        if 'council_max_requests' not in kwargs and os.getenv('COUNCIL_MAX_REQUESTS', '').strip():
            value = int(os.getenv('COUNCIL_MAX_REQUESTS'))
            if value < 6:
                # Three graders, a correction or justification and the moderator need at least this.
                raise ValueError('COUNCIL_MAX_REQUESTS must be at least 6')
            kwargs['council_max_requests'] = value
        return cls(
            base_url=os.getenv('LLM_BASE_URL', '').strip(),
            api_key=chat_env['LLM_API_KEY'],
            model_id=chat_env['LLM_MODEL'],
            **kwargs,
        )
