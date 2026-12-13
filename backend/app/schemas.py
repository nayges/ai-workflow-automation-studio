from pydantic import BaseModel, EmailStr, Field


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class DemoLoginIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=40)


class WorkflowIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)
    category: str = Field(default="general", max_length=60)
    manual_minutes_per_run: float = Field(default=10, ge=0, le=10000)
    definition: dict | None = None


class WorkflowPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    manual_minutes_per_run: float | None = Field(default=None, ge=0, le=10000)
    definition: dict | None = None
    status: str | None = Field(default=None, pattern="^(draft|active|archived)$")


class RunIn(BaseModel):
    input: dict = Field(default_factory=dict)


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    comment: str | None = Field(default=None, max_length=1000)


class ImportIn(BaseModel):
    document: dict
    name: str | None = Field(default=None, max_length=120)


class DatasetIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    csv: str = Field(min_length=1, max_length=1_500_000)


class DraftIn(BaseModel):
    variant_rank: int = Field(default=1, ge=1, le=10)
    name: str | None = Field(default=None, max_length=120)


class NoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)
