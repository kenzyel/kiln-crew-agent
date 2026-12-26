from pydantic import BaseModel, Field


class ModelItemOut(BaseModel):
    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    modified_at: str | None = None


class ModelsListOut(BaseModel):
    provider: str = "ollama"
    connected: bool
    base_url: str
    models: list[ModelItemOut]
    error: str | None = None


class TestConnectionRequest(BaseModel):
    base_url: str = Field(min_length=1, max_length=512)


class TestConnectionOut(BaseModel):
    connected: bool
    base_url: str
    error: str | None = None
