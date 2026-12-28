import asyncio
import time
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.connections import current_connection
from app.api.deps import current_user, get_db
from app.connection_models import CodexConnection
from app.core.config import get_settings
from app.core.errors import AppError
from app.local_video_models import LocalVideoJob
from app.models import Asset, User, new_id
from app.schemas import WireModel
from app.services.asset_ingest import register_asset
from app.services.connections import assert_connection_active
from app.services.media import resolve_asset_path, save_upload
from app.services.object_storage import private_storage
from app.services.projects import lock_write, require_project


router = APIRouter(tags=["local-video"])
CAPABILITY = "local_video_v1"
LEASE_SECONDS = 90


class Progress(WireModel):
    attempt: UUID
    progress: int = Field(ge=0, le=99)
    failed: bool = False


def job_view(job: LocalVideoJob) -> dict:
    status = "queued" if job.status == "running" and (job.lease_until or 0) <= time.time() else job.status
    return {"id": job.id, "projectId": job.project_id, "sourceId": job.source_id, "status": status,
            "progress": 0 if status == "queued" else job.progress, "assetId": job.result_id, "error": job.error}


def user_source(session: Session, owner_id: str, project_id: str, asset_id: str) -> Asset:
    require_project(session, project_id, owner_id)
    asset = session.scalar(select(Asset).where(Asset.id == asset_id, Asset.owner_id == owner_id, Asset.project_id == project_id))
    if asset is None or not asset.mime_type.startswith("video/"):
        raise AppError(404, "LOCAL_VIDEO_NOT_FOUND", "当前项目没有此视频")
    return asset


def latest_job(session: Session, asset_id: str) -> LocalVideoJob | None:
    return session.scalar(select(LocalVideoJob).where(LocalVideoJob.source_id == asset_id)
                          .order_by(LocalVideoJob.created_at.desc()).limit(1))


@router.get("/projects/{project_id}/video-enhancements/{asset_id}")
def status(project_id: str, asset_id: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    user_source(session, user.id, project_id, asset_id)
    job = latest_job(session, asset_id)
    return {"job": job_view(job) if job else None}


@router.post("/projects/{project_id}/video-enhancements/{asset_id}", status_code=202)
def create(project_id: str, asset_id: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    lock_write(session)
    asset = user_source(session, user.id, project_id, asset_id)
    if not asset.duration_ms or asset.duration_ms > 60_000 or not asset.width or not asset.height or max(asset.width, asset.height) > 1920:
        raise AppError(422, "LOCAL_VIDEO_INPUT_UNSUPPORTED", "本机增强目前支持最长 60 秒、长边不超过 1920 像素的视频")
    job = latest_job(session, asset_id)
    if job is None or job.status in {"failed", "cancelled"} or (job.status == "ready" and not job.result_id):
        job = LocalVideoJob(owner_id=user.id, project_id=project_id, source_id=asset_id)
        session.add(job)
        session.commit()
    return {"job": job_view(job)}


@router.post("/projects/{project_id}/video-enhancements/{asset_id}/cancel")
def cancel(project_id: str, asset_id: str, user: User = Depends(current_user), session: Session = Depends(get_db)):
    lock_write(session)
    user_source(session, user.id, project_id, asset_id)
    job = latest_job(session, asset_id)
    if job is None:
        raise AppError(404, "LOCAL_VIDEO_JOB_NOT_FOUND", "暂无本机增强任务")
    if job.status in {"queued", "running"}:
        job.status = "cancelled"
        session.commit()
    return {"job": job_view(job)}


def leased_job(session: Session, connection: CodexConnection, identifier: str, attempt: str, *, complete=False):
    assert_connection_active(connection)
    job = session.scalar(select(LocalVideoJob).where(LocalVideoJob.id == identifier,
        LocalVideoJob.owner_id == connection.owner_id, LocalVideoJob.project_id == connection.project_id,
        LocalVideoJob.connection_id == connection.id, LocalVideoJob.attempt == attempt))
    if job is None or not (complete and job.status == "ready" or job.status == "running" and (job.lease_until or 0) > time.time()):
        raise AppError(409, "LOCAL_VIDEO_LEASE_LOST", "本机任务已取消或需要重新领取")
    require_project(session, job.project_id, job.owner_id)
    return job


@router.post("/connections/video-enhancements/claim")
def claim(connection: CodexConnection = Depends(current_connection), session: Session = Depends(get_db)):
    if CAPABILITY not in connection.capabilities_json:
        return {"job": None}
    now = time.time()
    lock_write(session)
    session.refresh(connection)
    assert_connection_active(connection)
    require_project(session, connection.project_id, connection.owner_id)
    scope = (LocalVideoJob.project_id == connection.project_id, LocalVideoJob.owner_id == connection.owner_id)
    if session.scalar(select(LocalVideoJob.id).where(*scope, LocalVideoJob.status == "running", LocalVideoJob.lease_until > now).limit(1)):
        return {"job": None}
    job = session.scalar(select(LocalVideoJob).where(*scope, or_(LocalVideoJob.status == "queued",
        and_(LocalVideoJob.status == "running", LocalVideoJob.lease_until <= now)))
        .order_by(LocalVideoJob.created_at).limit(1))
    if job is None:
        return {"job": None}
    source = session.get(Asset, job.source_id)
    job.connection_id, job.attempt = connection.id, new_id()
    job.status, job.progress, job.lease_until = "running", 0, now + LEASE_SECONDS
    session.commit()
    return {"job": {**job_view(job), "attempt": job.attempt, "sha256": source.sha256, "bytes": source.bytes}}


@router.post("/connections/video-enhancements/{identifier}/progress")
def progress(identifier: str, body: Progress, connection: CodexConnection = Depends(current_connection), session: Session = Depends(get_db)):
    lock_write(session)
    session.refresh(connection)
    job = leased_job(session, connection, identifier, str(body.attempt))
    job.progress = max(job.progress, body.progress)
    job.lease_until = time.time() + LEASE_SECONDS
    if body.failed:
        job.status, job.error = "failed", "本机处理未完成。请检查助手、磁盘空间和原视频格式后重试。"
    session.commit()
    return {"job": job_view(job)}


@router.get("/connections/video-enhancements/{identifier}/source")
def download(identifier: str, attempt: UUID, request: Request, connection: CodexConnection = Depends(current_connection), session: Session = Depends(get_db)):
    job = leased_job(session, connection, identifier, str(attempt))
    asset = session.get(Asset, job.source_id)
    settings = get_settings()
    storage = private_storage(settings)
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if storage is not None:
        return storage.response(asset.relpath, media_type=asset.mime_type, headers=headers, range_header=request.headers.get("range"), filename=asset.name)
    return FileResponse(resolve_asset_path(settings, asset.relpath), media_type=asset.mime_type, headers=headers)


@router.post("/connections/video-enhancements/{identifier}/result")
async def result(identifier: str, attempt: UUID = Form(), file: UploadFile = File(),
                 connection: CodexConnection = Depends(current_connection), session: Session = Depends(get_db)):
    connection_id = connection.id
    job = leased_job(session, connection, identifier, str(attempt), complete=True)
    if job.status == "ready":
        return {"job": job_view(job)}
    source = session.get(Asset, job.source_id)
    file.filename = f"{source.name.rsplit('.', 1)[0][:140]}-超分插帧.mp4"
    session.rollback()
    settings = get_settings()
    media = await save_upload(file, settings)
    try:
        lock_write(session)
        connection = session.get(CodexConnection, connection_id)
        job = leased_job(session, connection, identifier, str(attempt), complete=True)
        if job.status == "ready":
            return {"job": job_view(job)}
        source = session.get(Asset, job.source_id)
        if media.mime_type != "video/mp4" or abs(media.duration_ms - source.duration_ms) > 150 or min(media.width or 0, media.height or 0) < 2:
            raise AppError(422, "LOCAL_VIDEO_RESULT_INVALID", "增强结果的格式或时长与原片不符")
        project = require_project(session, job.project_id, job.owner_id)
        asset = register_asset(session, project, media, is_upload=False)
        job.result_id, job.status, job.progress = asset.id, "ready", 100
        session.commit()
        return {"job": job_view(job)}
    finally:
        session.rollback()
        if session.scalar(select(Asset.id).where(Asset.relpath == media.relpath)) is None:
            storage = private_storage(settings)
            for path in (media.relpath, media.poster_relpath):
                if path:
                    if storage is not None:
                        await asyncio.to_thread(storage.delete, path)
                    (settings.data_dir / path).unlink(missing_ok=True)
