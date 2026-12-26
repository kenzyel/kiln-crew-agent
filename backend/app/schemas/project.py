from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    workspace_id: str | None = None
    name: str = Field(min_length=1, max_length=160)
    root_path: str = Field(min_length=1, max_length=1024)
    description: str | None = Field(default=None, max_length=2000)
    read_enabled: bool = True
    local_only: bool = False


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    root_path: str | None = Field(default=None, min_length=1, max_length=1024)
    description: str | None = Field(default=None, max_length=2000)
    read_enabled: bool | None = None
    local_only: bool | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    name: str
    root_path: str
    description: str | None
    read_enabled: bool = True
    local_only: bool = False
    created_at: str
    updated_at: str
