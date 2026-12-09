from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time as day_time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.codex_image_models import CodexImageJob
from app.core.errors import AppError
from app.image_models import ImageJob
from app.models import Asset, Generation, Project, ProjectExperienceEvent, User
from app.publication_models import Publication
from app.transfer_models import TransferJob


ZONE = ZoneInfo("Asia/Shanghai")
STEPS = ("registered", "project", "editor", "submitted", "result", "play", "delivered")
ACTIVE = {"queued", "claimed", "submitting", "submitted", "running", "downloading", "waiting_connection"}


@dataclass(frozen=True)
class Milestone:
    stage: str
    at: float
    status: str = "completed"


def observed_range(start: date | None, end: date | None):
    now = datetime.now(ZONE)
    today = now.date()
    end = end or today
    start = start or end - timedelta(days=6)
    if end > today or start > end or (end - start).days >= 90:
        raise AppError(422, "ANALYTICS_RANGE_INVALID", "请选择截至今天、最长 90 天的日期范围")
    lower = datetime.combine(start, day_time.min, ZONE).timestamp()
    upper = min(now.timestamp(), datetime.combine(end + timedelta(days=1), day_time.min, ZONE).timestamp())
    return start, end, lower, upper


def add_event(session, owner_id: str, project_id: str, event: str, operation_id: str):
    session.add(ProjectExperienceEvent(owner_id=owner_id, project_id=project_id, event=event, operation_id=operation_id))


def display_status(status: str):
    if status in ACTIVE:
        return "running"
    if status in {"failed", "timeout", "timed_out", "policy_blocked"}:
        return "failed"
    if status in {"cancelled", "stopped", "interrupted"}:
        return "stopped"
    if status == "ready":
        return "completed"
    return "unknown"


def experience_records(session, since, until, excluded, account_id=None):
    cohort = select(User.id).where(User.created_at >= since, User.created_at < until, User.id.not_in(excluded))
    if account_id is not None:
        cohort = cohort.where(User.id == account_id)
    identities = session.execute(select(User.id, User.email, User.created_at).where(User.id.in_(cohort))).all()
    project_events = defaultdict(list)
    job_events = defaultdict(list)

    def collect(owner, project, stage, at, status="completed"):
        if at is not None and at < until:
            project_events[(owner, project)].append(Milestone(stage, at, status))

    projects = session.execute(select(Project.id, Project.owner_id, Project.created_at)
                               .where(Project.owner_id.in_(cohort), Project.created_at < until)).all()
    for project, owner, timestamp in projects:
        collect(owner, project, "project", timestamp)
    activity = select(ProjectExperienceEvent.owner_id, ProjectExperienceEvent.project_id, ProjectExperienceEvent.event,
                      ProjectExperienceEvent.created_at, ProjectExperienceEvent.operation_id).where(
        ProjectExperienceEvent.owner_id.in_(cohort), ProjectExperienceEvent.created_at < until)
    submissions = {}
    for owner, project, event, timestamp, operation in session.execute(activity):
        if event == "submitted":
            submissions[operation] = timestamp
        else:
            collect(owner, project, event, timestamp)

    for model, submission_time, prefix, result_time in (
        (ImageJob, ImageJob.confirmed_at, "image", ImageJob.finished_at),
        (Generation, Generation.started_at, "video", Generation.finished_at),
        (CodexImageJob, CodexImageJob.updated_at, "codex", CodexImageJob.updated_at),
    ):
        jobs = select(model.id, model.owner_id, model.project_id, model.status, submission_time, result_time,
                      model.updated_at, model.asset_id, Asset.created_at).outerjoin(
            Asset, (Asset.id == model.asset_id) & (Asset.owner_id == model.owner_id) & (Asset.project_id == model.project_id)
        ).where(model.owner_id.in_(cohort), model.created_at < until, model.status != "awaiting_confirmation")
        if model is Generation:
            jobs = jobs.where(model.usage_json["localProcessing"].as_boolean().is_not(True))
        for job, owner, project, status, submitted_at, finished_at, updated_at, asset, asset_at in session.execute(jobs):
            submitted_at = submissions.get(f"{prefix}:{job}", submitted_at)
            if submitted_at is None or submitted_at >= until:
                continue
            collect(owner, project, "submitted", submitted_at)
            if status == "ready" and asset and asset_at is not None:
                collect(owner, project, "result", max(asset_at, submitted_at))
            known_at = finished_at if finished_at is not None and status not in ACTIVE else updated_at
            if known_at < until:
                job_events[(owner, project)].append(Milestone("generation_status", known_at, display_status(status)))

    exports = select(TransferJob.owner_id, TransferJob.project_id, TransferJob.updated_at, Publication.created_at).outerjoin(
        Publication, Publication.transfer_id == TransferJob.id
    ).where(TransferJob.owner_id.in_(cohort), TransferJob.kind == "game", TransferJob.status == "ready")
    for owner, project, exported, published in session.execute(exports):
        collect(owner, project, "delivered", min(exported, published) if published else exported)

    by_owner = defaultdict(list)
    for (owner, project), events in project_events.items():
        by_owner[owner].append((events, job_events[(owner, project)]))
    records = []
    for owner, email, registered_at in identities:
        registered = Milestone("registered", registered_at)
        candidates = [([registered], [], registered_at)]
        for events, statuses in by_owner[owner]:
            ordered = [registered]
            for event in sorted(events, key=lambda item: (item.at, STEPS.index(item.stage))):
                if event.at >= ordered[-1].at and len(ordered) < len(STEPS) and event.stage == STEPS[len(ordered)]:
                    ordered.append(event)
            if len(ordered) > 1:
                eligible_statuses = sorted((item for item in statuses if len(ordered) >= 4 and item.at >= ordered[3].at), key=lambda item: item.at)
                latest = max(item.at for item in [*events, *eligible_statuses, registered])
                candidates.append((ordered, eligible_statuses, latest))
        completed, statuses, last_at = max(candidates, key=lambda item: (len(item[0]), item[2]))
        label = f"体验用户 · {owner[:8].upper()}"
        last_status = (statuses[-1].status if statuses else "unknown") if completed[-1].stage == "submitted" else "completed"
        records.append({"id": owner, "label": label, "email": email, "completed": completed,
                        "status": last_status, "lastAt": last_at, "events": sorted([*completed, *statuses[-1:]], key=lambda item: item.at)})
    return sorted(records, key=lambda item: (-item["lastAt"], item["id"]))


def public_record(record):
    return {"id": record["id"], "label": record["label"], "stage": record["completed"][-1].stage,
            "status": record["status"], "lastAt": record["lastAt"]}
