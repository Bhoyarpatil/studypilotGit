"""
EduTechAI — Provider-Agnostic LLM Client

Unified client that works with Groq, Ollama, or any OpenAI-compatible API.
To switch providers, just change .env:

    # Groq (default)
    LLM_PROVIDER=groq
    GROQ_API_KEY=gsk_...
    ORCHESTRATOR_MODEL=llama-3.1-8b-instant

    # Ollama (local)
    LLM_PROVIDER=ollama
    LLM_BASE_URL=http://localhost:11434/v1
    ORCHESTRATOR_MODEL=llama3.1:8b
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, AsyncGenerator

from groq import AsyncGroq, RateLimitError
import httpx

from config import LLMProvider, Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class StreamResult:
    """Normalized diagnostic result of a streaming LLM completion."""
    text: str = ""
    finish_reason: str | None = None
    completed_normally: bool = False
    provider: str = ""
    model: str = ""
    chunk_count: int = 0
    visible_len: int = 0
    exception: str | None = None


def _normalize_finish_reason(raw_reason: str | None) -> str:
    """Normalize vendor-specific finish reasons into standard internal representations."""
    if not raw_reason:
        return "unknown"
    normalized = str(raw_reason).lower().strip()
    if normalized in ("stop", "end_turn", "completed"):
        return "stop"
    if normalized in ("length", "max_tokens"):
        return "length"
    if normalized in ("content_filter", "safety", "recitation"):
        return "content_filter"
    if normalized in ("tool_calls", "tool_call"):
        return "tool_calls"
    return normalized


class QuotaExhaustedError(Exception):
    """
    Raised when the LLM provider returns a non-transient daily/monthly quota exhaustion error.
    Retrying immediately will not succeed.
    """

    def __init__(
        self,
        message: str,
        provider: str = "",
        model: str = "",
        quota_metric: str | None = None,
        quota_id: str | None = None,
        retry_delay: float | None = None,
        raw_error: Any = None,
    ):
        super().__init__(message)
        self.provider = provider
        self.model = model
        self.quota_metric = quota_metric
        self.quota_id = quota_id
        self.retry_delay = retry_delay
        self.raw_error = raw_error


class LLMClient:
    """
    Unified async LLM client.

    Supports:
    - Groq Cloud via Groq SDK
    - Google Gemini via OpenAI-compatible HTTP API
    - Ollama (local) via OpenAI-compatible HTTP API
    - Any OpenAI-compatible endpoint via HTTP API
    """

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        logger.disabled = False
        self._groq_client: AsyncGroq | None = None
        self._fallback_groq_client: AsyncGroq | None = None
        self._http_client: httpx.AsyncClient | None = None
        self._base_url: str = ""
        self.last_finish_reason: str | None = None
        self.last_provider: str = ""
        self.last_model: str = ""
        self.last_stream_result: StreamResult = StreamResult()

        if self.settings.llm_provider == LLMProvider.GROQ:
            base_url = self.settings.llm_base_url
            if not base_url or "api.groq.com" in base_url:
                base_url = None

            self._groq_client = AsyncGroq(
                api_key=self.settings.groq_api_key or "",
                base_url=base_url,
                timeout=self.settings.llm_timeout,
            )
            logger.info(
                f"LLM client initialized: provider=groq, "
                f"base_url={base_url or 'default (Groq Cloud)'}, "
                f"timeout={self.settings.llm_timeout}s"
            )
        elif self.settings.llm_provider == LLMProvider.GEMINI:
            if not (self.settings.gemini_api_key and self.settings.gemini_api_key.strip()):
                raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER is 'gemini'.")

            raw_base_url = (self.settings.llm_base_url or "").rstrip("/")
            if not raw_base_url:
                raw_base_url = "https://generativelanguage.googleapis.com/v1beta/openai"

            self._base_url = raw_base_url
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.settings.gemini_api_key}",
            }
            self._http_client = httpx.AsyncClient(
                headers=headers,
                timeout=httpx.Timeout(self.settings.llm_timeout, connect=15.0),
            )
            logger.info(
                f"LLM client initialized: provider=gemini, "
                f"base_url={self._base_url}, "
                f"timeout={self.settings.llm_timeout}s"
            )

            # Initialize separate Groq client only when LLM_PROVIDER=gemini and GROQ_API_KEY is configured
            if self.settings.groq_api_key and self.settings.groq_api_key.strip():
                self._fallback_groq_client = AsyncGroq(
                    api_key=self.settings.groq_api_key.strip(),
                    timeout=self.settings.llm_timeout,
                )
                logger.info(
                    f"LLM fallback client initialized: provider=groq, "
                    f"timeout={self.settings.llm_timeout}s"
                )
        else:
            raw_base_url = (self.settings.llm_base_url or "").rstrip("/")
            if not raw_base_url:
                raw_base_url = "http://localhost:11434/v1"
            elif self.settings.llm_provider == LLMProvider.OLLAMA and not raw_base_url.endswith("/v1"):
                raw_base_url = f"{raw_base_url}/v1"

            self._base_url = raw_base_url
            headers = {"Content-Type": "application/json"}
            if self.settings.groq_api_key:
                headers["Authorization"] = f"Bearer {self.settings.groq_api_key}"
            else:
                headers["Authorization"] = "Bearer ollama"

            self._http_client = httpx.AsyncClient(
                headers=headers,
                timeout=httpx.Timeout(self.settings.llm_timeout, connect=15.0),
            )
            logger.info(
                f"LLM client initialized: provider={self.settings.llm_provider.value}, "
                f"base_url={self._base_url}, "
                f"timeout={self.settings.llm_timeout}s"
            )

    def _get_groq_client(self) -> AsyncGroq | None:
        """Return the Groq client instance (fallback or primary)."""
        return self._fallback_groq_client or self._groq_client

    def _resolve_groq_model(self, requested_model: str) -> str:
        """
        Map model name to a valid Groq model name for fallback.
        Ensures fallback requests use the configured Groq fallback model.
        """
        fallback_model = getattr(self.settings, "groq_fallback_model", "openai/gpt-oss-20b")
        if not fallback_model:
            fallback_model = "openai/gpt-oss-20b"
        return fallback_model

    @staticmethod
    def _is_eligible_for_fallback(exc: Exception) -> bool:
        """
        Determine if an exception qualifies for automatic Gemini-to-Groq fallback.

        Eligible:
        - QuotaExhaustedError (daily/monthly quota exhaustion)
        - Groq/OpenAI RateLimitError or HTTP 429 after retries exhausted
        - Retryable HTTP 5xx errors (500, 502, 503, 504)
        - Transient network/transport errors (timeouts, connection errors)

        Ineligible:
        - Authentication/authorization failures (HTTP 401, 403)
        - Invalid client requests (HTTP 400, 404, 422)
        - Unrelated programming errors (ValueError, TypeError, KeyError, etc.)
        """
        if isinstance(exc, QuotaExhaustedError):
            return True

        if isinstance(exc, RateLimitError):
            return True

        if isinstance(exc, httpx.HTTPStatusError):
            status = exc.response.status_code
            if status in (401, 403, 400, 404, 422):
                return False
            if status == 429 or 500 <= status < 600:
                return True
            return False

        if isinstance(exc, (httpx.TimeoutException, httpx.NetworkError, httpx.TransportError)):
            return True

        return False

    @staticmethod
    def _sanitize_error_for_log(exc: Exception) -> str:
        """Sanitize error messages to ensure API keys, tokens, and secrets are not logged."""
        msg = str(exc)
        msg = re.sub(r"Bearer\s+[A-Za-z0-9_\-\.]+", "Bearer [REDACTED]", msg, flags=re.IGNORECASE)
        msg = re.sub(r"gsk_[A-Za-z0-9]+", "gsk_[REDACTED]", msg)
        msg = re.sub(r"(?:key|api_key|apikey)=([A-Za-z0-9_\-]+)", r"key=[REDACTED]", msg, flags=re.IGNORECASE)
        return msg[:200]

    @staticmethod
    def _classify_429_error(exc: Exception) -> tuple[bool, dict[str, Any]]:
        """
        Analyze a 429 error to determine if it represents non-transient daily quota exhaustion
        vs a transient short-lived rate limit (RPM/TPM).

        Returns:
            (is_daily_quota, info_dict)
        """
        if not isinstance(exc, (httpx.HTTPStatusError, RateLimitError)):
            return False, {}

        if isinstance(exc, httpx.HTTPStatusError):
            response = exc.response
            if response.status_code != 429:
                return False, {}

            headers = getattr(response, "headers", {})
            retry_after_header = headers.get("retry-after") or headers.get("Retry-After")

            body_text = ""
            data: dict[str, Any] = {}
            try:
                if hasattr(response, "content") and response.content:
                    body_text = response.text
                    data = response.json()
            except (json.JSONDecodeError, httpx.HTTPError, UnicodeDecodeError):
                pass

            error_obj = data.get("error", {}) if isinstance(data, dict) else {}
            error_message = error_obj.get("message", "") if isinstance(error_obj, dict) else ""
            details = (
                error_obj.get("details", [])
                if isinstance(error_obj, dict) and isinstance(error_obj.get("details"), list)
                else []
            )

            quota_metric = None
            quota_id = None
            retry_delay: float | None = None

            # 1. Parse retry delay from header
            if retry_after_header:
                try:
                    retry_delay = float(retry_after_header.strip())
                except ValueError:
                    pass

            # 2. Parse Google RPC error details
            for item in details:
                if not isinstance(item, dict):
                    continue
                metadata = item.get("metadata", {})
                if isinstance(metadata, dict):
                    if "quota_metric" in metadata:
                        quota_metric = str(metadata["quota_metric"])
                    if "quota_id" in metadata:
                        quota_id = str(metadata["quota_id"])
                if "retryDelay" in item:
                    delay_str = str(item["retryDelay"]).strip().removesuffix("s")
                    try:
                        retry_delay = float(delay_str)
                    except ValueError:
                        pass

            is_daily_quota = False

            # Indicator A: Quota ID or Metric tokens
            if quota_id and any(token in quota_id.lower() for token in ("perday", "daily", "freetier")):
                is_daily_quota = True

            if quota_metric and any(
                token in quota_metric.lower() for token in ("free_tier_requests", "per_day", "daily")
            ):
                is_daily_quota = True

            # Indicator B: Explicit daily quota strings in body
            lower_body = (body_text + " " + error_message).lower()
            if (
                "generaterequestsperdayperprojectpermodel" in lower_body
                or ("perday" in lower_body and "resource_exhausted" in lower_body)
            ):
                is_daily_quota = True

            # Indicator C: retryDelay indicating non-transient window (> 300 seconds / 5 minutes)
            if retry_delay is not None and retry_delay > 300:
                is_daily_quota = True

            return is_daily_quota, {
                "quota_metric": quota_metric,
                "quota_id": quota_id,
                "retry_delay": retry_delay,
                "message": error_message or body_text[:200],
            }

        # For Groq RateLimitError
        exc_str = str(exc).lower()
        is_daily_quota = any(token in exc_str for token in ("daily", "per_day", "per day"))
        return is_daily_quota, {"message": str(exc)[:200]}

    async def _send_groq_chat(
        self,
        client: AsyncGroq,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        response_format: dict | None = None,
        **kwargs: Any,
    ) -> str:
        completion_kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            **kwargs,
        }
        if response_format is not None:
            completion_kwargs["response_format"] = response_format

        response = await self._call_with_retry(
            client.chat.completions.create,
            _model_name=model,
            _operation="chat",
            _provider="groq",
            **completion_kwargs,
        )
        choice = response.choices[0]
        content = choice.message.content or ""
        self.last_finish_reason = _normalize_finish_reason(getattr(choice, "finish_reason", None))
        self.last_provider = "groq"
        self.last_model = model
        self.last_stream_result = StreamResult(
            text=content,
            finish_reason=self.last_finish_reason,
            completed_normally=(self.last_finish_reason == "stop"),
            provider="groq",
            model=model,
            chunk_count=1,
            visible_len=len(content),
        )
        if self.last_finish_reason == "length":
            logger.warning(
                f"LLM chat response truncated due to token limit: provider=groq, "
                f"model={model}, finish_reason='length', length={len(content)}"
            )
        logger.debug(f"LLM response ({model}): {content[:100]}...")
        return content

    async def _send_http_chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        response_format: dict | None = None,
        provider_name: str = "",
        **kwargs: Any,
    ) -> str:
        url = f"{self._base_url}/chat/completions"
        effective_provider = provider_name or self.settings.llm_provider.value
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            **kwargs,
        }
        if effective_provider == "gemini" and "reasoning_effort" not in payload:
            payload["reasoning_effort"] = "low"
        if response_format is not None:
            payload["response_format"] = response_format

        async def _send():
            assert self._http_client is not None
            response = await self._http_client.post(url, json=payload)
            response.raise_for_status()
            return response.json()

        data = await self._call_with_retry(
            _send,
            _model_name=model,
            _operation="chat",
            _provider=effective_provider,
        )
        choice = data["choices"][0]
        content = choice["message"]["content"] or ""
        self.last_finish_reason = _normalize_finish_reason(choice.get("finish_reason"))
        self.last_provider = effective_provider
        self.last_model = model
        self.last_stream_result = StreamResult(
            text=content,
            finish_reason=self.last_finish_reason,
            completed_normally=(self.last_finish_reason == "stop"),
            provider=effective_provider,
            model=model,
            chunk_count=1,
            visible_len=len(content),
        )
        if self.last_finish_reason == "length":
            logger.warning(
                f"LLM chat response truncated due to token limit: provider={effective_provider}, "
                f"model={model}, finish_reason='length', length={len(content)}"
            )
        logger.debug(f"LLM response ({model}): {content[:100]}...")
        return content

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        response_format: dict | None = None,
        **kwargs: Any,
    ) -> str:
        """
        Send a chat completion request and return the full response text.

        Args:
            model: Model name (e.g., "llama-3.1-8b-instant" or "gemini-3.6-flash")
            messages: Chat messages [{"role": "system", "content": "..."}, ...]
            temperature: Sampling temperature (0.0 = deterministic, 1.0 = creative)
            max_tokens: Maximum tokens in the response
            response_format: Optional JSON schema for structured output
            **kwargs: Additional parameters passed to the API

        Returns:
            The model's response text.
        """
        if self.settings.llm_provider == LLMProvider.GROQ and self._groq_client:
            return await self._send_groq_chat(
                client=self._groq_client,
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
                **kwargs,
            )
        elif self.settings.llm_provider == LLMProvider.GEMINI:
            groq_fallback = self._get_groq_client()
            try:
                return await self._send_http_chat(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format=response_format,
                    provider_name="gemini",
                    **kwargs,
                )
            except Exception as exc:
                if groq_fallback and self._is_eligible_for_fallback(exc):
                    groq_model = self._resolve_groq_model(model)
                    logger.warning(
                        f"Gemini provider failure ({type(exc).__name__}: {self._sanitize_error_for_log(exc)}). "
                        f"Falling back to Groq provider with model '{groq_model}'."
                    )
                    try:
                        return await self._send_groq_chat(
                            client=groq_fallback,
                            model=groq_model,
                            messages=messages,
                            temperature=temperature,
                            max_tokens=max_tokens,
                            response_format=response_format,
                            **kwargs,
                        )
                    except Exception as groq_exc:
                        is_model_not_found = (
                            getattr(groq_exc, "status_code", None) == 404
                            or "model_not_found" in str(groq_exc).lower()
                            or "not found" in str(groq_exc).lower()
                        )
                        if is_model_not_found:
                            logger.error(
                                f"Groq fallback model '{groq_model}' not found (HTTP 404 / model_not_found). "
                                f"Please update GROQ_FALLBACK_MODEL in settings or .env to a supported model. "
                                f"Error: {self._sanitize_error_for_log(groq_exc)}"
                            )
                        else:
                            logger.error(
                                f"Groq fallback failed after Gemini failure: "
                                f"{type(groq_exc).__name__}: {self._sanitize_error_for_log(groq_exc)}"
                            )
                        raise groq_exc from exc
                raise
        else:
            return await self._send_http_chat(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
                **kwargs,
            )

    async def _stream_groq(
        self,
        client: AsyncGroq,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs: Any,
    ) -> AsyncGenerator[str, None]:
        self.last_finish_reason = None
        self.last_provider = "groq"
        self.last_model = model
        visible_len = 0
        chunk_count = 0
        full_text = ""
        response = await self._call_with_retry(
            client.chat.completions.create,
            _model_name=model,
            _operation="chat_stream",
            _provider="groq",
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
            **kwargs,
        )
        async for chunk in response:
            if chunk.choices:
                c0 = chunk.choices[0]
                if getattr(c0, "finish_reason", None):
                    self.last_finish_reason = _normalize_finish_reason(c0.finish_reason)
                if c0.delta and c0.delta.content:
                    chunk_count += 1
                    full_text += c0.delta.content
                    visible_len += len(c0.delta.content)
                    yield c0.delta.content

        completed_normally = (self.last_finish_reason == "stop")
        self.last_stream_result = StreamResult(
            text=full_text,
            finish_reason=self.last_finish_reason or "unknown",
            completed_normally=completed_normally,
            provider="groq",
            model=model,
            chunk_count=chunk_count,
            visible_len=visible_len,
        )

        if self.last_finish_reason == "length":
            logger.warning(
                f"[Stream Diagnostics] Provider: groq | Model: {model} | Chunks: {chunk_count} | "
                f"Finish reason: length | Visible output length: {visible_len} chars | Stream ended normally: false (truncated)"
            )
        elif self.last_finish_reason and self.last_finish_reason != "stop":
            logger.warning(
                f"[Stream Diagnostics] Provider: groq | Model: {model} | Chunks: {chunk_count} | "
                f"Finish reason: {self.last_finish_reason} | Visible output length: {visible_len} chars | Stream ended normally: false"
            )
        else:
            logger.info(
                f"[Stream Diagnostics] Provider: groq | Model: {model} | Chunks: {chunk_count} | "
                f"Finish reason: {self.last_finish_reason or 'stop'} | Visible output length: {visible_len} chars | Stream ended normally: true"
            )

    async def _stream_http(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        provider_name: str = "",
        **kwargs: Any,
    ) -> AsyncGenerator[str, None]:
        url = f"{self._base_url}/chat/completions"
        effective_provider = provider_name or self.settings.llm_provider.value
        self.last_finish_reason = None
        self.last_provider = effective_provider
        self.last_model = model
        visible_len = 0
        chunk_count = 0
        full_text = ""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            **kwargs,
        }
        if effective_provider == "gemini" and "reasoning_effort" not in payload:
            payload["reasoning_effort"] = "low"
        assert self._http_client is not None

        async def _open_stream() -> httpx.Response:
            assert self._http_client is not None
            req = self._http_client.build_request("POST", url, json=payload)
            resp = await self._http_client.send(req, stream=True)
            try:
                if resp.is_error:
                    await resp.aread()
                resp.raise_for_status()
                return resp
            except Exception:
                await resp.aclose()
                raise

        resp = await self._call_with_retry(
            _open_stream,
            _model_name=model,
            _operation="chat_stream",
            _provider=effective_provider,
        )
        try:
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk_data = json.loads(data_str)
                    choices = chunk_data.get("choices", [])
                    if choices:
                        c0 = choices[0]
                        if c0.get("finish_reason"):
                            self.last_finish_reason = _normalize_finish_reason(c0["finish_reason"])
                        delta_content = c0.get("delta", {}).get("content", "")
                        if delta_content:
                            chunk_count += 1
                            full_text += delta_content
                            visible_len += len(delta_content)
                            yield delta_content
                except json.JSONDecodeError:
                    continue
        finally:
            await resp.aclose()

        completed_normally = (self.last_finish_reason == "stop")
        self.last_stream_result = StreamResult(
            text=full_text,
            finish_reason=self.last_finish_reason or "unknown",
            completed_normally=completed_normally,
            provider=effective_provider,
            model=model,
            chunk_count=chunk_count,
            visible_len=visible_len,
        )

        if self.last_finish_reason == "length":
            logger.warning(
                f"[Stream Diagnostics] Provider: {effective_provider} | Model: {model} | Chunks: {chunk_count} | "
                f"Finish reason: length | Visible output length: {visible_len} chars | Stream ended normally: false (truncated)"
            )
        elif self.last_finish_reason and self.last_finish_reason != "stop":
            logger.warning(
                f"[Stream Diagnostics] Provider: {effective_provider} | Model: {model} | Chunks: {chunk_count} | "
                f"Finish reason: {self.last_finish_reason} | Visible output length: {visible_len} chars | Stream ended normally: false"
            )
        else:
            logger.info(
                f"[Stream Diagnostics] Provider: {effective_provider} | Model: {model} | Chunks: {chunk_count} | "
                f"Finish reason: {self.last_finish_reason or 'stop'} | Visible output length: {visible_len} chars | Stream ended normally: true"
            )

    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs: Any,
    ) -> AsyncGenerator[str, None]:
        """
        Stream a chat completion response token-by-token.

        Yields:
            Individual text chunks as they arrive from the model.
        """
        if self.settings.llm_provider == LLMProvider.GROQ and self._groq_client:
            async for chunk in self._stream_groq(
                client=self._groq_client,
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **kwargs,
            ):
                yield chunk
        elif self.settings.llm_provider == LLMProvider.GEMINI:
            groq_fallback = self._get_groq_client()
            if not groq_fallback:
                async for chunk in self._stream_http(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    provider_name="gemini",
                    **kwargs,
                ):
                    yield chunk
                return

            yielded_any = False
            try:
                async for chunk in self._stream_http(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    provider_name="gemini",
                    **kwargs,
                ):
                    yielded_any = True
                    yield chunk
            except Exception as exc:
                if not yielded_any and self._is_eligible_for_fallback(exc):
                    groq_model = self._resolve_groq_model(model)
                    logger.warning(
                        f"Gemini streaming failure before yielding ({type(exc).__name__}: {self._sanitize_error_for_log(exc)}). "
                        f"Falling back to Groq stream with model '{groq_model}'."
                    )
                    try:
                        async for chunk in self._stream_groq(
                            client=groq_fallback,
                            model=groq_model,
                            messages=messages,
                            temperature=temperature,
                            max_tokens=max_tokens,
                            **kwargs,
                        ):
                            yield chunk
                        return
                    except Exception as groq_exc:
                        is_model_not_found = (
                            getattr(groq_exc, "status_code", None) == 404
                            or "model_not_found" in str(groq_exc).lower()
                            or "not found" in str(groq_exc).lower()
                        )
                        if is_model_not_found:
                            logger.error(
                                f"Groq streaming fallback model '{groq_model}' not found (HTTP 404 / model_not_found). "
                                f"Please update GROQ_FALLBACK_MODEL in settings or .env to a supported model. "
                                f"Error: {self._sanitize_error_for_log(groq_exc)}"
                            )
                        else:
                            logger.error(
                                f"Groq stream fallback failed after Gemini failure: "
                                f"{type(groq_exc).__name__}: {self._sanitize_error_for_log(groq_exc)}"
                            )
                        raise groq_exc from exc
                else:
                    if yielded_any:
                        logger.error(
                            f"Gemini stream interrupted after partial output yielded ({type(exc).__name__}: {self._sanitize_error_for_log(exc)}). "
                            "Cannot fall back to Groq to avoid corrupted or duplicate output."
                        )
                    raise
        else:
            async for chunk in self._stream_http(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **kwargs,
            ):
                yield chunk

    async def chat_json(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
        max_tokens: int = 2048,
        **kwargs: Any,
    ) -> dict | list:
        """
        Send a chat request expecting a JSON response.
        Parses the response and returns the Python dict/list.

        Uses lower temperature by default for more deterministic structured output.
        """
        try:
            response_text = await self.chat(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
                **kwargs,
            )
        except QuotaExhaustedError:
            logger.warning(
                f"chat_json aborted for model '{model}': "
                f"daily quota exhausted, skipping standard-chat fallback."
            )
            raise
        except Exception as e:
            cause = getattr(e, "__cause__", None)
            is_model_not_found = (
                getattr(e, "status_code", None) == 404
                or "model_not_found" in str(e).lower()
                or getattr(cause, "status_code", None) == 404
                or "model_not_found" in str(cause).lower()
            )
            if isinstance(e, QuotaExhaustedError) or isinstance(cause, QuotaExhaustedError) or is_model_not_found:
                logger.error(
                    f"chat_json aborted for model '{model}': "
                    f"underlying provider failure ({e}), skipping standard-chat retry."
                )
                raise

            logger.warning(
                f"JSON mode request failed ({e}); retrying with standard chat and JSON extraction..."
            )
            response_text = await self.chat(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **kwargs,
            )

        # Strip any <think>...</think> reasoning blocks
        cleaned_text = re.sub(r"<think>.*?</think>", "", response_text, flags=re.DOTALL).strip()
        try:
            return json.loads(cleaned_text or response_text)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse JSON from LLM response: {e}\nResponse: {response_text[:500]}")
            return self._extract_json(cleaned_text or response_text)

    async def _call_with_retry(
        self,
        func,
        _model_name: str = "",
        _operation: str = "",
        _provider: str = "",
        **kwargs: Any,
    ) -> Any:
        """
        Call an API function with exponential backoff on rate limit errors.
        Immediately stops and raises QuotaExhaustedError on non-transient daily quota exhaustion.
        """
        max_retries = self.settings.groq_max_retries
        base_delay = self.settings.groq_retry_delay
        model = _model_name or kwargs.get("model", "unknown")
        operation = _operation or "chat"
        provider = _provider or self.settings.llm_provider.value

        for attempt in range(max_retries + 1):
            try:
                return await func(**kwargs)
            except (RateLimitError, httpx.HTTPStatusError) as e:
                if isinstance(e, httpx.HTTPStatusError) and e.response.status_code != 429:
                    logger.error(f"HTTP error {e.response.status_code}: {e.response.text}")
                    raise

                # Check if this 429 is a non-transient daily quota exhaustion
                is_daily_quota, quota_info = self._classify_429_error(e)
                if is_daily_quota:
                    q_metric = quota_info.get("quota_metric")
                    q_id = quota_info.get("quota_id")
                    r_delay = quota_info.get("retry_delay")
                    logger.error(
                        f"Daily quota exhausted for provider={provider}, "
                        f"model={model}, operation={operation}: "
                        f"status=429 RESOURCE_EXHAUSTED, quota_id={q_id}, "
                        f"quota_metric={q_metric}, retryDelay={r_delay}s. "
                        f"Stopping immediately without retries."
                    )
                    raise QuotaExhaustedError(
                        message=(
                            f"Daily quota exhausted for provider '{provider}', "
                            f"model '{model}' ({q_id or 'Free Tier quota'}). "
                            f"Reset in approximately {int(r_delay or 0)}s."
                        ),
                        provider=provider,
                        model=model,
                        quota_metric=q_metric,
                        quota_id=q_id,
                        retry_delay=r_delay,
                        raw_error=e,
                    )

                if attempt == max_retries:
                    logger.error(f"Rate limit exceeded after {max_retries} retries for model={model}")
                    raise

                delay = base_delay * (2 ** attempt)
                logger.warning(
                    f"Rate limited (attempt {attempt + 1}/{max_retries + 1}) for model={model}. "
                    f"Retrying in {delay:.1f}s..."
                )
                await asyncio.sleep(delay)
            except Exception as e:
                if not isinstance(e, QuotaExhaustedError):
                    logger.error(f"LLM API error: {type(e).__name__}: {e}")
                raise

    @staticmethod
    def _extract_json(text: str) -> dict:
        """
        Try to extract JSON from a text response that may contain extra content.
        Handles cases where models wrap JSON in markdown code blocks or output reasoning tokens.
        """
        clean_text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", clean_text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group(1))
            except json.JSONDecodeError:
                pass

        for start_char, end_char in [("{", "}"), ("[", "]")]:
            start_idx = clean_text.find(start_char)
            end_idx = clean_text.rfind(end_char)
            if start_idx != -1 and end_idx > start_idx:
                try:
                    return json.loads(clean_text[start_idx : end_idx + 1])
                except json.JSONDecodeError:
                    continue

        logger.error(f"Could not extract JSON from response: {text[:200]}")
        return {}


# ─── Singleton ───────────────────────────────────────────────────
_llm_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    """Get or create the global LLM client instance."""
    global _llm_client
    if _llm_client is None:
        _llm_client = LLMClient()
    return _llm_client
