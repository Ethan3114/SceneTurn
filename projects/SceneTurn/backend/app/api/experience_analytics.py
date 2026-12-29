from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import LEGACY_SESSION_COOKIE, SESSION_COOKIE, current_user, get_db, login_token_hash
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db import lock_write
from app.models import HomeDaily, ProjectExperienceEvent, Session as LoginSession
from app.schemas import OkResult, UserView, WireModel
from app.services.experience_analytics import ACTIVITIES, STEPS, ZONE, add_event, experience_records, observed_range, public_record
from app.services.projects import require_project


router = APIRouter(tags=["experience analytics"])
Stage = Literal["registered", "project", "editor", "submitted", "result", "play", "delivered"]
State = Literal["completed", "running", "failed", "stopped", "unknown", "waiting_connection"]
PAGE_SIZE = 12


class ExperienceVisit(WireModel):
    event: Literal["editor", "play"]
    operation_id: UUID


class ProgressRow(WireModel):
    id: str
    label: str
    stage: Stage
    reached: list[Stage]
    status: State
    last_at: float
    recent: str
    recent_status: State
    issues: list[State]


class StageCount(WireModel):
    stage: Stage
    count: int
    previous: int | None


class JourneyEvent(WireModel):
    stage: str
    status: State
    at: float


class JourneyDetail(WireModel):
    account: ProgressRow
    events: list[JourneyEvent]


class AnalyticsView(WireModel):
    start: date
    end: date
    scope: Literal["active", "all", "new"]
    as_of: float
    funnel: list[StageCount]
    accounts: list[ProgressRow]
    page: int
    page_size: int
    total: int
    pending_generation: dict[State, int]
    cumulative: int
    active: int
    returning: int
    activities: dict[str, int]
    home_views: int | None
    tracking_since: float


def require_analytics_admin(user: UserView = Depends(current_user)):
    if not user.can_view_analytics:
        raise AppError(403, "ANALYTICS_ADMIN_REQUIRED", "当前账号没有管理后台访问权限")
    return user


def cohort_records(session, user, settings, start, end, include_admin, include_tests, account_id=None):
    start, end, since, until = observed_range(start, end)
    tests = set(filter(None, settings.analytics_excluded_user_ids.split(",")))
    return start, end, until, experience_records(session, since, until, user.id, tests, account_id,
                                                include_admin=include_admin, include_tests=include_tests)


@router.post("/experience/home", response_model=OkResult)
def record_home(request: Request, session: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not settings.analytics_admin_user_id:
        return OkResult()
    if request.headers.get("origin") != settings.frontend_origin:
        raise AppError(403, "ORIGIN_NOT_ALLOWED", "首页来源无效")
    now = datetime.now(ZONE)
    if request.cookies.get(SESSION_COOKIE) or request.cookies.get(LEGACY_SESSION_COOKIE):
        login = session.get(LoginSession, login_token_hash(request))
        if login and login.expires_at > now.timestamp():
            return OkResult()
    lock_write(session)
    row = session.get(HomeDaily, now.date())
    if row is None:
        session.add(HomeDaily(day=now.date(), views=1))
    else:
        row.views += 1
    session.commit()
    return OkResult()


@router.post("/projects/{project_id}/experience", response_model=OkResult)
def record_visit(project_id: UUID, body: ExperienceVisit, user: UserView = Depends(current_user),
                 session: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if not settings.analytics_admin_user_id:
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
              include_admin: bool = False, include_tests: bool = False, activity: str = "",
              scope: Literal["active", "all", "new"] = "active", pending_only: bool = False,
              user: UserView = Depends(require_analytics_admin), session: Session = Depends(get_db),
              settings: Settings = Depends(get_settings)):
    response.headers["Cache-Control"] = "private, no-store"
    if activity and activity not in (*ACTIVITIES, "active", "returning"):
        raise AppError(422, "ANALYTICS_ACTIVITY_INVALID", "请选择有效的行为")
    start, end, until, accounts = cohort_records(session, user, settings, start, end, include_admin, include_tests)
    records = []
    for item in accounts:
        if item["active"]:
            item["activities"].add("active")
            if "registered" not in item["activities"]:
                item["activities"].add("returning")
        if scope == "new":
            if "registered" not in item["activities"]:
                continue
            item["steps"] = [event.stage for event in item["completed"]]
        else:
            if scope == "active" and not item["active"]:
                continue
            item["steps"] = item["reached"]
        records.append(item)
    totals = {key: sum(key in item["activities"] for item in accounts) for key in (*ACTIVITIES, "active", "returning")}
    tracking_since = session.scalar(select(func.min(HomeDaily.started_at)))
    home_views = session.scalar(select(func.sum(HomeDaily.views)).where(HomeDaily.day.between(start, end)))
    counts = [sum(step in item["steps"] for item in records) for step in STEPS]
    funnel = [{"stage": step, "count": counts[index], "previous": counts[index - 1] if index and scope == "new" else None}
              for index, step in enumerate(STEPS)]
    pending = {name: 0 for name in ("running", "failed", "stopped", "unknown", "waiting_connection")}
    awaiting = [item for item in records if "submitted" in item["steps"] and "result" not in item["steps"]]
    for item in awaiting:
        status = item["status"] if scope == "new" else item["generation"]
        pending[status if status in pending else "unknown"] += 1
    query = q.strip().casefold()
    candidates = awaiting if pending_only else records if stage else accounts
    filtered = [item for item in candidates if (stage is None or stage in item["steps"])
                and (not activity or activity in item["activities"])
                and (not query or query in item["label"].casefold() or query in item["id"] or query == item["email"].casefold())]
    page = min(page, max(1, (len(filtered) + PAGE_SIZE - 1) // PAGE_SIZE))
    offset = (page - 1) * PAGE_SIZE
    return {"start": start, "end": end, "as_of": until, "scope": scope, "funnel": funnel, "page": page, "page_size": PAGE_SIZE,
            "cumulative": len(accounts), "active": totals["active"], "returning": totals["returning"],
            "activities": totals, "tracking_since": tracking_since, "home_views": (home_views or 0) if tracking_since < until else None,
            "pending_generation": pending, "total": len(filtered), "accounts": [public_record(item) for item in filtered[offset:offset + PAGE_SIZE]]}


@router.get("/admin/experience/accounts/{account_id}", response_model=JourneyDetail)
def account_progress(account_id: UUID, response: Response, start: date | None = None, end: date | None = None,
                     include_admin: bool = False, include_tests: bool = False,
                     user: UserView = Depends(require_analytics_admin), session: Session = Depends(get_db),
                     settings: Settings = Depends(get_settings)):
    response.headers["Cache-Control"] = "private, no-store"
    _, _, _, records = cohort_records(session, user, settings, start, end, include_admin, include_tests, str(account_id))
    if not records:
        raise AppError(404, "ANALYTICS_ACCOUNT_NOT_FOUND", "该账号不在当前统计范围内")
    record = records[0]
    return {"account": public_record(record), "events": [JourneyEvent(stage=event.stage, status=event.status, at=event.at)
                                                        for event in reversed(record["events"])]}
