import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CompactorSettings:
    context_budget: int = 32000
    token_threshold_ratio: float = 0.8
    max_uncompacted_turns: int = 20
    keep_last_n_turns: int = 4
    max_code_lines: int = 16
    max_tool_output_chars: int = 2000
    tool_bloat_char_threshold: int = 10000
    max_tool_outputs_before_compact: int = 8
    compact_on_milestone: bool = False
    compactor_temperature: float = 0.0
    max_checkpoint_retries: int = 2

    @classmethod
    def from_env(cls) -> 'CompactorSettings':
        def _env_bool(name: str, default: bool) -> bool:
            val = os.getenv(name)
            return val.strip().lower() in {'1', 'true', 'yes', 'on'} if val is not None else default

        return cls(
            context_budget=int(os.getenv('COMPACTOR_CONTEXT_BUDGET', '32000')),
            token_threshold_ratio=float(os.getenv('COMPACTOR_TOKEN_THRESHOLD_RATIO', '0.8')),
            max_uncompacted_turns=int(os.getenv('COMPACTOR_MAX_UNCOMPACTED_TURNS', '20')),
            keep_last_n_turns=int(os.getenv('COMPACTOR_KEEP_LAST_N_TURNS', '4')),
            max_code_lines=int(os.getenv('COMPACTOR_MAX_CODE_LINES', '16')),
            max_tool_output_chars=int(os.getenv('COMPACTOR_MAX_TOOL_OUTPUT_CHARS', '2000')),
            tool_bloat_char_threshold=int(os.getenv('COMPACTOR_TOOL_BLOAT_CHAR_THRESHOLD', '10000')),
            max_tool_outputs_before_compact=int(os.getenv('COMPACTOR_MAX_TOOL_OUTPUTS', '8')),
            compact_on_milestone=_env_bool('COMPACTOR_ON_MILESTONE', False),
            compactor_temperature=float(os.getenv('COMPACTOR_TEMPERATURE', '0.0')),
            max_checkpoint_retries=int(os.getenv('COMPACTOR_MAX_RETRIES', '2')),
        )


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


DEFAULT_TOKEN_BUDGETS = {
    'prepare': 128_000,
    'answer': 128_000,
    'live': 64_000,
    'finish': 256_000,
    'coding_review': 64_000,
}


@dataclass(frozen=True)
class CoreSettings:
    mode: str = 'integrated'
    model_id: str = ''
    api_key: str = ''
    base_url: str = ''
    input_tokens: int = 32000
    output_reserve: int = 6000
    timeout: float = 60
    # Preparing a session makes several model calls (profile, planner, review, corrections);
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
    agent_loop_enabled: bool = True
    max_agent_steps: int = 4
    # Require a CV/JD reference for each generated question. Bank wording has its own source.
    require_grounded_questions: bool = False
    compactor: CompactorSettings = CompactorSettings()
    token_budgets: dict[str, int] = field(default_factory=lambda: DEFAULT_TOKEN_BUDGETS.copy())

    @classmethod
    def from_chat_env(cls, **kwargs) -> 'CoreSettings':
        chat_env = {
            name: os.getenv(name, '').strip()
            for name in ('LLM_API_KEY', 'LLM_MODEL')
        }
        missing = [name for name, value in chat_env.items() if not value]
        if missing:
            raise ValueError(f"Missing chat configuration: {', '.join(missing)}")
        if 'token_budgets' not in kwargs:
            budgets = {
                action: int(os.getenv(f'OBSERVABILITY_{action.upper()}_TOKEN_BUDGET') or default)
                for action, default in DEFAULT_TOKEN_BUDGETS.items()
            }
            if any(budget <= 0 for budget in budgets.values()):
                raise ValueError('Observability token budgets must be positive')
            kwargs['token_budgets'] = budgets
        if 'council_max_requests' not in kwargs and os.getenv('COUNCIL_MAX_REQUESTS', '').strip():
            value = int(os.getenv('COUNCIL_MAX_REQUESTS'))
            if value < 6:
                # Three graders, a correction or justification and the moderator need at least this.
                raise ValueError('COUNCIL_MAX_REQUESTS must be at least 6')
            kwargs['council_max_requests'] = value
        if 'agent_loop_enabled' not in kwargs:
            flag = os.getenv('INTERVIEW_AGENT_LOOP')
            if flag is not None:
                kwargs['agent_loop_enabled'] = flag.strip().lower() in {'1', 'true', 'yes', 'on'}
        return cls(
            base_url=os.getenv('LLM_BASE_URL', '').strip(),
            api_key=chat_env['LLM_API_KEY'],
            model_id=chat_env['LLM_MODEL'],
            **kwargs,
        )
