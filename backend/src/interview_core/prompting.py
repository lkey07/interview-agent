import json
from importlib.resources import files

from langchain_core.messages import HumanMessage, SystemMessage

from .errors import CoreError


def _system_prompt(phase):
    base = files('interview_core').joinpath('prompts/base.txt').read_text(encoding='utf-8')
    instruction = files('interview_core').joinpath('prompts/' + phase + '.txt').read_text(encoding='utf-8')
    return base + '\n' + instruction


def prompt(phase, data):
    return [SystemMessage(content=_system_prompt(phase)),
            HumanMessage(content=json.dumps({'untrusted_data': data}, ensure_ascii=False))]


def prompt_messages(phase, static_data, dynamic_data):
    """Build cache-friendly messages: static system -> stable session prefix -> dynamic turn suffix."""
    return [
        SystemMessage(content=_system_prompt(phase)),
        HumanMessage(content=json.dumps({'session_context': static_data}, ensure_ascii=False)),
        HumanMessage(content=json.dumps({'untrusted_data': dynamic_data}, ensure_ascii=False)),
    ]


async def ensure_budget(model, messages, schema, settings, budget):
    from .llm import external
    schema_message = HumanMessage(content=json.dumps(schema.model_json_schema()))
    # Counting is a network call. Text has fewer tokens than half its characters, so a prompt
    # that is small even by that measure needs no exact count.
    characters = sum(len(str(message.content)) for message in [*messages, schema_message])
    if characters / 2 + settings.output_reserve <= settings.input_tokens:
        return
    tokens = await external(model.count_tokens(messages + [schema_message]), budget)
    if tokens + settings.output_reserve > settings.input_tokens:
        raise CoreError('CONTEXT_BUDGET_EXCEEDED')


async def structured(model, phase, data, schema, settings, budget, redactor):
    messages = prompt(phase, await redactor.structure(data))
    await ensure_budget(model, messages, schema, settings, budget)
    from .llm import external
    raw = await external(model.structured(messages, schema, budget), budget)
    return schema.model_validate(await redactor.structure(raw.model_dump(mode='json')))
