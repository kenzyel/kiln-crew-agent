import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelInfo:
    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    modified_at: str | None = None


@dataclass(frozen=True)
class ProviderStreamChunk:
    delta: str = ""
    done: bool = False
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int | None = None
    cost_amount: float | None = None
    cost_currency: str | None = None
    cost_is_estimated: bool = False


class BaseProvider(ABC):
    provider_name: str = "base"

    @abstractmethod
    async def list_models(self, base_url: str) -> list[ModelInfo]:
        raise NotImplementedError

    @abstractmethod
    async def check_health(self, base_url: str, use_cache: bool = False) -> tuple[bool, str | None]:
        raise NotImplementedError

    @abstractmethod
    def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None,
        cancel_event: asyncio.Event,
        num_ctx: int | None = None,
        response_schema: dict | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        raise NotImplementedError
