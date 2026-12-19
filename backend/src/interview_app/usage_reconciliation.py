"""Resolve OpenRouter usage asynchronously and purge expired candidate memories."""

import asyncio
import logging
import os
from collections.abc import Mapping
from contextlib import asynccontextmanager, suppress
from urllib.parse import urlsplit

import httpx

from interview_core.llm import usage_count

from .adapters.storage.postgres import PostgresSessionStore
from .retention import run_daily

logger = logging.getLogger(__name__)
MAX_CHECKS = 6


async def check_usage(store: PostgresSessionStore, client: httpx.AsyncClient, job: dict) -> None:
    usage = None
    retry = job['attempts'] < MAX_CHECKS
    try:
        response = await client.get('/api/v1/generation', params={'id': job['generation_id']})
        if response.is_success:
            payload = response.json()
            data = payload.get('data') if isinstance(payload, Mapping) else None
            if isinstance(data, Mapping) and data.get('id') == job['generation_id']:
                input_tokens = usage_count(data.get('tokens_prompt'))
                output_tokens = usage_count(data.get('tokens_completion'))
                if input_tokens is not None and output_tokens is not None:
                    usage = {'input_tokens': input_tokens, 'output_tokens': output_tokens}
        elif response.status_code in (400, 401, 402, 403):
            retry = False
    except (httpx.RequestError, ValueError):
        pass
    await asyncio.to_thread(store.finish_model_usage_check, job, usage, retry)


async def _run_checks(store: PostgresSessionStore, client: httpx.AsyncClient) -> None:
    while True:
        try:
            jobs = await asyncio.to_thread(store.claim_model_usage_checks)
            if jobs:
                async with asyncio.TaskGroup() as batch:
                    for job in jobs:
                        batch.create_task(check_usage(store, client, job))
        except Exception:
            logger.warning('Could not reconcile OpenRouter usage', exc_info=True)
        await asyncio.sleep(5)


async def _run_memory_purge(memory, interval_seconds: float) -> None:
    while True:
        try:
            purged = await memory.purge_expired()
            if purged:
                logger.info('Purged %d expired candidate memory records', purged)
        except Exception:
            logger.warning('Could not purge expired candidate memories', exc_info=True)
        await asyncio.sleep(interval_seconds)


@asynccontextmanager
async def usage_lifespan(store, settings, _app, *, memory=None):
    tasks: list[asyncio.Task[None]] = []
    if memory is not None and hasattr(memory, 'purge_expired'):
        try:
            interval = max(1.0, float(os.getenv('MEMORY_PURGE_INTERVAL_SECONDS', '3600')))
        except ValueError:
            interval = 3600.0
        tasks.append(asyncio.create_task(_run_memory_purge(memory, interval)))

    if isinstance(store, PostgresSessionStore):
        tasks.append(asyncio.create_task(run_daily(store.engine)))

    endpoint = urlsplit(settings.base_url)
    if (isinstance(store, PostgresSessionStore) and settings.api_key
            and endpoint.scheme == 'https' and endpoint.hostname == 'openrouter.ai'):
        async with httpx.AsyncClient(
            base_url='https://openrouter.ai', headers={'Authorization': f'Bearer {settings.api_key}'},
            timeout=5, trust_env=False,
        ) as client:
            tasks.append(asyncio.create_task(_run_checks(store, client)))
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                for task in tasks:
                    with suppress(asyncio.CancelledError):
                        await task
        return

    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
