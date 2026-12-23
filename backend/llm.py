"""Thin wrapper over OCI Generative AI chat (Gemini via the GENERIC API format)."""
from __future__ import annotations

import time
from dataclasses import dataclass

import oci
from oci.generative_ai_inference import GenerativeAiInferenceClient
from oci.generative_ai_inference import models as m

from . import config

_client: GenerativeAiInferenceClient | None = None

# Waits between retries when OCI throttles (429) or has a transient 5xx.
THROTTLE_BACKOFF_SECONDS = [3, 8, 20]


def _get_client() -> GenerativeAiInferenceClient:
    global _client
    if _client is None:
        _client = GenerativeAiInferenceClient(
            config=config.oci_config(),
            service_endpoint=config.OCI_SERVICE_ENDPOINT,
            retry_strategy=oci.retry.NoneRetryStrategy(),  # retries handled in chat()
            timeout=(10, config.REQUEST_TIMEOUT_SECONDS),
        )
    return _client


@dataclass
class Turn:
    role: str  # "user" or "assistant"
    text: str


@dataclass
class Completion:
    text: str
    latency_ms: int
    finish_reason: str | None


class LLMError(RuntimeError):
    pass


def _message(role: str, text: str) -> m.Message:
    content = [m.TextContent(text=text)]
    if role == "system":
        return m.SystemMessage(content=content)
    if role == "assistant":
        return m.AssistantMessage(content=content)
    return m.UserMessage(content=content)


def chat(system_prompt: str, turns: list[Turn], max_tokens: int | None = None) -> Completion:
    messages = [_message("system", system_prompt)] + [_message(t.role, t.text) for t in turns]
    request = m.GenericChatRequest(
        api_format=m.BaseChatRequest.API_FORMAT_GENERIC,
        messages=messages,
        max_tokens=max_tokens or config.CHAT_MAX_TOKENS,
        temperature=config.CHAT_TEMPERATURE,
        top_p=config.CHAT_TOP_P,
        num_generations=1,
    )
    details = m.ChatDetails(
        compartment_id=config.OCI_COMPARTMENT_ID,
        serving_mode=m.OnDemandServingMode(model_id=config.CHAT_MODEL_ID),
        chat_request=request,
    )
    started = time.perf_counter()
    for attempt, wait in enumerate(THROTTLE_BACKOFF_SECONDS + [None], start=1):
        try:
            response = _get_client().chat(details)
            break
        except oci.exceptions.ServiceError as exc:
            # 429 = tenancy request limit; 5xx = transient. Back off and retry those.
            if wait is not None and (exc.status == 429 or exc.status >= 500):
                time.sleep(wait)
                continue
            raise LLMError(f"OCI Generative AI returned {exc.status}: {exc.message}") from exc
        except Exception as exc:  # network, auth, timeout
            raise LLMError(f"Could not reach OCI Generative AI: {exc}") from exc
    latency_ms = int((time.perf_counter() - started) * 1000)

    choices = response.data.chat_response.choices or []
    if not choices:
        raise LLMError("The model returned no choices.")
    choice = choices[0]
    parts = getattr(choice.message, "content", None) or []
    text = "".join(getattr(p, "text", "") or "" for p in parts).strip()
    if not text:
        raise LLMError(f"The model returned an empty reply (finish reason: {choice.finish_reason}).")
    return Completion(text=text, latency_ms=latency_ms, finish_reason=choice.finish_reason)
