from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import Field, SecretStr, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.core.config import get_settings
from app.core.errors import AppError
from app.models import TextGeneration, TextUsageLedger, User
from app.provider_schemas import ModelProviderUpdate
from app.schemas import WireModel
from app.services.cloudbase_database import gateway_enabled
from app.services.cloudbase_text import CloudBaseTextRepository
from app.services.model_provider_repository import CloudBaseModelProviderRepository
from app.services.projects import require_project
from app.services.providers import connection, update_provider
from app.services.text_generation import adopt_image_prompt, apply_text_job, create_text_job, require_text_job, resume_text_job, stop_text_job, text_view
from app.services.text_provider import MODEL, TaskKind, price_catalog
from app.services.wan import MAX_REFERENCE_IMAGES


router = APIRouter(tags=["text-generations"])


class TextSettingsUpdate(WireModel):
    provider: Literal["deepseek"] = "deepseek"
    model: Literal["deepseek-flash"] = "deepseek-flash"
    api_key: SecretStr


class TextSettingsView(WireModel):
    configured: bool
    provider: str
    model: str
    prices: dict[str, Any]
    billing_policy_configured: bool
    can_manage: bool


class VideoPromptInputs(WireModel):
    first_frame_node_id: str | None = Field(default=None, min_length=1, max_length=100)
    last_frame_node_id: str | None = Field(default=None, min_length=1, max_length=100)
    reference_video_node_id: str | None = Field(default=None, min_length=1, max_length=100)
    reference_image_node_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] | None = Field(default=None, max_length=MAX_REFERENCE_IMAGES)
    video_input_mode: Literal["text", "reference", "edit", "extend"] | None = None


class TextCreate(WireModel):
    model_profile_id: str | None = Field(default=None, min_length=1, max_length=100)
    scene_id: str = Field(min_length=1, max_length=100)
    source_node_id: str = Field(min_length=1, max_length=100)
    output_node_id: str = Field(min_length=1, max_length=100)
    prompt: str = Field(max_length=20000)
    task: TaskKind = "text"
    video_prompt_inputs: VideoPromptInputs | None = None
    expected_revision: int = Field(ge=1, strict=True)
    operation_id: str = Field(min_length=1, max_length=100)
    max_tokens: int | None = Field(default=None, ge=64, le=32768, strict=True)

    @model_validator(mode="after")
    def video_inputs_require_video_prompt(self):
        if self.video_prompt_inputs is not None and self.task != "video_prompt":
            raise ValueError("视频素材分配仅用于视频提示词任务")
        return self


class TextApply(WireModel):
    expected_revision: int = Field(ge=1, strict=True)
    operation_id: str = Field(min_length=1, max_length=100)


class ImagePromptAdopt(TextApply):
    reviewed_prompt: str = Field(min_length=1, max_length=20000)


class ImagePromptAdoptResult(WireModel):
    revision: int


class TextJobView(WireModel):
    id: str
    project_id: str
    scene_id: str
    source_node_id: str
    output_node_id: str
    task: TaskKind
    project_revision: int
    status: Literal["queued", "starting", "submitting", "running", "ready", "interrupted", "submission_unknown", "failed", "conflict"]
    input: dict[str, Any]
    result: dict[str, Any] | None
    output_text: str | None
    partial_text: str
    provider: str
    model: str
    remote_request_id: str | None
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cache_hit_tokens: int
    cache_miss_tokens: int
    usage: dict[str, Any]
    cost_micros: int | None
    reserved_cost_micros: int
    billing_policy_configured: bool
    quality_issues: list[str]
    applied_revision: int | None
    stop_requested: bool
    error: dict[str, str] | None
    created_at: str
    updated_at: str
    started_at: str | None
    finished_at: str | None


class TextJobResult(WireModel):
    text_generation: TextJobView


class TextJobList(WireModel):
    text_generations: list[TextJobView]


class TextUsageEntry(WireModel):
    generation_id: str
    remote_request_id: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cache_hit_tokens: int
    cache_miss_tokens: int
    cost_micros: int
    price: dict[str, Any]


class TextUsageView(WireModel):
    billing_policy_configured: bool
    currency: Literal["CNY"]
    cost_unit: Literal["microYuan"]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_micros: int
    entries: list[TextUsageEntry]


def settings_view(configured: bool) -> dict:
    return {"configured": configured, "provider": "deepseek", "model": MODEL, "prices": price_catalog(),
        "billingPolicyConfigured": False, "canManage": True}


@router.get("/settings/text", response_model=TextSettingsView)
def read_settings(user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    if gateway_enabled(settings):
        record = CloudBaseModelProviderRepository(settings).read(user.id).connections["deepseek"]
        return settings_view(record.configured)
    record = connection(session, user.id, "deepseek")
    return settings_view(bool(record and record.api_key_encrypted))


@router.put("/settings/text", response_model=TextSettingsView)
def update_settings(body: TextSettingsUpdate, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    secret = body.api_key.get_secret_value().strip()
    if not 8 <= len(secret) <= 2048 or any(character.isspace() for character in secret):
        raise AppError(422, "TEXT_KEY_INVALID", "请填写完整的DeepSeek API Key")
    if gateway_enabled(settings):
        repository = CloudBaseModelProviderRepository(settings)
        record = repository.read(user.id).connections["deepseek"]
        repository.update(user, "deepseek", ModelProviderUpdate(expected_revision=record.revision, api_key=body.api_key))
    else:
        record = connection(session, user.id, "deepseek")
        update_provider(session, user, "deepseek", ModelProviderUpdate(
            expected_revision=record.revision if record else 0, api_key=body.api_key), settings)
    return settings_view(True)


@router.post("/projects/{project_id}/text-generations", response_model=TextJobResult, status_code=201)
def create(project_id: str, body: TextCreate, tasks: BackgroundTasks, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    payload = body.model_dump(by_alias=True)
    if body.video_prompt_inputs is None:
        del payload["videoPromptInputs"]
    else:
        payload["videoPromptInputs"] = body.video_prompt_inputs.model_dump(by_alias=True, exclude_none=True)
    if gateway_enabled(settings):
        repository = CloudBaseTextRepository(settings)
        view, marker = repository.accept(user, project_id, payload)
        if marker is not None:
            tasks.add_task(repository.run, marker, immediate=True)
        return {"textGeneration": view}
    job = create_text_job(session, project_id, user, payload, settings)
    return {"textGeneration": text_view(job)}


@router.get("/projects/{project_id}/text-generations", response_model=TextJobList)
def list_jobs(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    if gateway_enabled(settings):
        return {"textGenerations": CloudBaseTextRepository(settings).list(user.id, project_id)}
    require_project(session, project_id, user.id)
    jobs = session.scalars(select(TextGeneration).where(TextGeneration.project_id == project_id, TextGeneration.owner_id == user.id).order_by(TextGeneration.created_at.desc())).all()
    return {"textGenerations": [text_view(job) for job in jobs]}


@router.get("/text-generations/{identifier}", response_model=TextJobResult)
def read_job(identifier: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    if gateway_enabled(settings):
        return {"textGeneration": CloudBaseTextRepository(settings).read(user.id, identifier)}
    return {"textGeneration": text_view(require_text_job(session, identifier, user.id))}


@router.post("/text-generations/{identifier}/stop", response_model=TextJobResult)
def stop(identifier: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    if gateway_enabled(settings):
        return {"textGeneration": CloudBaseTextRepository(settings).stop(user.id, identifier)}
    return {"textGeneration": text_view(stop_text_job(session, identifier, user.id))}


@router.post("/text-generations/{identifier}/resume", response_model=TextJobResult)
def resume(identifier: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    if gateway_enabled(settings):
        return {"textGeneration": CloudBaseTextRepository(settings).resume(user.id, identifier)}
    return {"textGeneration": text_view(resume_text_job(session, identifier, user.id))}


@router.post("/text-generations/{identifier}/apply", response_model=TextJobResult)
def apply(identifier: str, body: TextApply, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    if gateway_enabled(settings):
        return {"textGeneration": CloudBaseTextRepository(settings).apply(user.id, identifier, body.expected_revision, body.operation_id)}
    return {"textGeneration": text_view(apply_text_job(session, identifier, user.id, body.expected_revision, body.operation_id))}


@router.post("/text-generations/{identifier}/adopt-image-prompt", response_model=ImagePromptAdoptResult)
def adopt_image(identifier: str, body: ImagePromptAdopt, user: User = Depends(current_user), session: Session = Depends(get_db)):
    return adopt_image_prompt(session, identifier, user.id, body.expected_revision, body.operation_id, body.reviewed_prompt)


@router.get("/projects/{project_id}/text-usage", response_model=TextUsageView)
def usage(project_id: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    settings = get_settings()
    if gateway_enabled(settings):
        return CloudBaseTextRepository(settings).usage(user.id, project_id)
    require_project(session, project_id, user.id)
    entries = session.scalars(select(TextUsageLedger).where(TextUsageLedger.project_id == project_id, TextUsageLedger.owner_id == user.id).order_by(TextUsageLedger.created_at)).all()
    return {"billingPolicyConfigured": False, "currency": "CNY", "costUnit": "microYuan", "inputTokens": sum(item.input_tokens for item in entries), "outputTokens": sum(item.output_tokens for item in entries), "totalTokens": sum(item.total_tokens for item in entries), "costMicros": sum(item.cost_micros for item in entries), "entries": [{"generationId": item.generation_id, "remoteRequestId": item.remote_request_id, "inputTokens": item.input_tokens, "outputTokens": item.output_tokens, "totalTokens": item.total_tokens, "cacheHitTokens": item.cache_hit_tokens, "cacheMissTokens": item.cache_miss_tokens, "costMicros": item.cost_micros, "price": item.price_json} for item in entries]}
