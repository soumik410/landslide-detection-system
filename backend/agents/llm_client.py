"""Optional, bounded Groq calls; never imported by the monitoring loop."""
import json
from functools import lru_cache
from config.settings import settings


@lru_cache(maxsize=1)
def _get_client():
    from groq import Groq
    return Groq(api_key=settings.GROQ_API_KEY, timeout=12.0, max_retries=0)


def call_json(system_prompt, payload):
    response = _get_client().chat.completions.create(
        model=settings.LLM_MODEL,
        max_completion_tokens=max(1200, min(2000, settings.LLM_MAX_TOKENS)),
        messages=[{'role': 'system', 'content': system_prompt},
                  {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False, allow_nan=False)}],
        response_format={'type': 'json_object'},
    )
    return json.loads(response.choices[0].message.content or '{}')


def call_llm(system_prompt, user_prompt):
    """Retain the old helper for compatibility with other modules."""
    response = _get_client().chat.completions.create(
        model=settings.LLM_MODEL, max_completion_tokens=settings.LLM_MAX_TOKENS,
        messages=[{'role': 'system', 'content': system_prompt},
                  {'role': 'user', 'content': user_prompt}],
    )
    return response.choices[0].message.content.strip()
