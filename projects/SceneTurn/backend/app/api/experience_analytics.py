from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db import lock_write
from app.models import ProjectExperienceEvent
from app.schemas import OkResult, UserView, WireModel
from app.services.experience_analytics import STEPS, add_event, experience_records, observed_range, public_record
from app.services.projects import require_project


router = APIRouter(tags=["experience analytics"])
Stage = Literal["registered", "project", "editor", "submitted", "result", "play", "delivered"]
State = Literal["completed", "running", "failed", "stopped", "unknown"]
PAGE_SIZE = 12


class ExperienceVisit(WireModel):
    event: Literal["editor", "play"]
    operation_id: UUID


class ProgressRow(WireModel):
    id: str
    label: str
    stage: Stage
    status: State
    last_at: float


class StageCount(WireModel):
    stage: Stage
    count: int
    previous: int | None


class JourneyEvent(WireModel):
    stage: Stage | Literal["generation_status"]
    status: State
    at: float


class JourneyDetail(WireModel):
    account: ProgressRow
    events: list[JourneyEvent]


class AnalyticsView(WireModel):
    start: date
    end: date
    as_of: float
    funnel: list[StageCount]
    accounts: list[ProgressRow]
    page: int
    page_size: int
    total: int
    pending_generation: dict[State, int]


def require_analytics_admin(user: UserView = Depends(current_user)):
    if not user.can_view_analytics:
        raise AppError(403, "ANALYTICS_ADMIN_REQUIRED", "当前账号没有管理后台访问权限")
    return user


def cohort_records(session, user, settings, start, end, account_id=None):
    start, end, since, until = observed_range(start, end)
    excluded = {user.id, *filter(None, settings.analytics_excluded_user_ids.split(","))}
    return start, end, until, experience_records(session, since, until, excluded, account_id)


@router.post("/projects/{project_id}/experience", response_model=OkResult)
def record_visit(project_id: UUID, body: ExperienceVisit, user: UserView = Depends(current_user),
                 session: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not settings.analytics_admin_user_id or user.can_view_analytics or user.id in settings.analytics_excluded_user_ids.split(","):
        return OkResult()
    lock_write(session)
    project = require_project(session, str(project_id), user.id)
    operation_id = str(body.operation_id)
    stored = session.scalar(select(ProjectExperienceEvent.id).where(
        ProjectExperienceEvent.owner_id == user.id, ProjectExperienceEvent.operation_id == operation_id))
    if stored is None:
        add_event(session, user.id, project.id, body.event, operation_id)
    session.commit()
    return OkResult()


@router.get("/admin/experience", response_model=AnalyticsView)
def dashboard(response: Response, start: date | None = None, end: date | None = None, stage: Stage | None = None,
              q: Annotated[str, Query(max_length=100)] = "", page: Annotated[int, Query(ge=1)] = 1,
              user: UserView = Depends(require_analytics_admin), session: Session = Depends(get_db),
              settings: Settings = Depends(get_settings)):
    response.headers["Cache-Control"] = "private, no-store"
    start, end, until, records = cohort_records(session, user, settings, start, end)
    counts = [sum(len(item["completed"]) > index for item in records) for index in range(len(STEPS))]
    funnel = [{"stage": step, "count": counts[index], "previous": counts[index - 1] if index else None}
              for index, step in enumerate(STEPS)]
    pending = {name: 0 for name in ("running", "failed", "stopped", "unknown")}
    for item in records:
        if item["completed"][-1].stage == "submitted":
            state = item["status"] if item["status"] in pending else "unknown"
            pending[state] += 1
    query = q.strip().casefold()
    filtered = [item for item in records if (stage is None or item["completed"][-1].stage == stage)
                and (not query or query in item["label"].casefold() or query in item["id"] or query == item["email"].casefold())]
    page = min(page, max(1, (len(filtered) + PAGE_SIZE - 1) // PAGE_SIZE))
    offset = (page - 1) * PAGE_SIZE
    return {"start": start, "end": end, "as_of": until, "funnel": funnel, "page": page, "page_size": PAGE_SIZE,
            "pending_generation": pending, "total": len(filtered), "accounts": [public_record(item) for item in filtered[offset:offset + PAGE_SIZE]]}


@router.get("/admin/experience/accounts/{account_id}", response_model=JourneyDetail)
def account_progress(account_id: UUID, response: Response, start: date | None = None, end: date | None = None,
                     user: UserView = Depends(require_analytics_admin), session: Session = Depends(get_db),
                     settings: Settings = Depends(get_settings)):
    response.headers["Cache-Control"] = "private, no-store"
    _, _, _, records = cohort_records(session, user, settings, start, end, str(account_id))
    if not records:
        raise AppError(404, "ANALYTICS_ACCOUNT_NOT_FOUND", "该账号不在当前统计范围内")
    record = records[0]
    return {"account": public_record(record), "events": [JourneyEvent(stage=event.stage, status=event.status, at=event.at)
                                                        for event in record["events"]]}
