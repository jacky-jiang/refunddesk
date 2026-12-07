"""Model adapters select an intent. Only the host can construct a confirmation card."""
import os
import re
from collections.abc import Sequence
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field


class Intent(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    action: Literal['order', 'evaluate', 'create', 'status', 'cancel', 'clarify']
    target: str = Field(default='', max_length=128)
    reason: str = Field(default='', max_length=2000)


class ModelGateway(Protocol):
    async def choose(self, message: str, correction: str) -> Intent: ...


class ScriptedModel:
    """One script per run, for deterministic control-flow tests."""
    def __init__(self, responses: Sequence[str]) -> None:
        self.responses = iter(responses)

    async def choose(self, message: str, correction: str) -> Intent:
        return Intent.model_validate_json(next(self.responses))


class DemoModel:
    async def choose(self, message: str, correction: str) -> Intent:
        target = re.search(r'[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+', message)
        reason = re.search(r'原因(?:是|为|[：:])?\s*(.+)', message)
        value = reason.group(1).strip(' 。') if reason else ''
        if '取消' in message:
            action = 'cancel'
        elif '进度' in message or '申请状态' in message:
            action = 'status'
        elif '退款' in message:
            action = 'create' if value or '申请' in message else 'evaluate'
        else:
            action = 'order'
        return Intent.model_validate({'action': action, 'target': target[0] if target else '',
                                          'reason': value})


class RemoteModel:
    async def choose(self, message: str, correction: str) -> Intent:
        endpoint = os.environ['MODEL_BASE_URL'].rstrip('/')
        if httpx.URL(endpoint).scheme != 'https':
            raise ValueError('MODEL_BASE_URL must use HTTPS')
        instruction = ('Extract one intent. Return JSON only: action is order/evaluate/create/'
                       'status/cancel/clarify, target is the exact order number or request ID, '
                       'reason is the user supplied reason. Use empty strings for missing data. '
                       'A refund eligibility query with a reason may propose create. '
                       'Never invent values or grant permissions. ' + correction)
        async with httpx.AsyncClient(timeout=30, trust_env=False) as http:
            response = await http.post(endpoint + '/chat/completions',
                headers={'Authorization': 'Bearer ' + os.environ['MODEL_API_KEY']},
                json={'model': os.environ['MODEL_NAME'], 'response_format': {'type': 'json_object'},
                      'messages': [{'role': 'system', 'content': instruction},
                                   {'role': 'user', 'content': message}]})
            response.raise_for_status()
            return Intent.model_validate_json(response.json()['choices'][0]['message']['content'])


def configured_model() -> ModelGateway:
    provider = os.getenv('MODEL_PROVIDER', 'demo')
    if provider == 'demo':
        return DemoModel()
    if provider == 'openai-compatible':
        return RemoteModel()
    raise ValueError('Unknown MODEL_PROVIDER')
