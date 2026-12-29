from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time as day_time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.agent_models import AgentRun
from app.codex_image_models import CodexImageJob
from app.conversation_models import ConversationMessage
from app.core.errors import AppError
from app.image_models import ImageJob
from app.material_models import MaterialMessage
from app.models import AccountLogin, Asset, Generation, Operation, Project, ProjectExperienceEvent, TextGeneration, User
from app.publication_models import Publication
from app.transfer_models import TransferJob


ZONE = ZoneInfo("Asia/Shanghai")
STEPS = ("registered", "project", "editor", "submitted", "result", "play", "delivered")
ACTIVE = {"queued", "claimed", "submitting", "submitted", "running", "downloading", "waiting_connection"}
ACTIVITIES = (*STEPS, "login", "save", "ask", "material_chat", "script", "rewrite", "text",
              "canvas", "upload", "timeline", "published", "waiting_connection", "failed", "stopped")


def timeline_changed(before, after):
    def content(timeline):
        if not timeline:
            return None
        tracks = [(track["type"], track.get("mediaRole"), track["name"], track.get("muted", False),
                   track.get("hidden", False), track["clips"]) for track in timeline["tracks"]]
        return timeline["duration"], timeline.get("bookmarks", []), tracks

    old = {n["id"]: n["data"].get("timeline") for n in before["graphData"]["nodes"]}
    for node in after["graphData"]["nodes"]:
        timeline = node["data"].get("timeline")
        previous = old.get(node["id"])
        if previous and content(previous) != content(timeline):
            return True
        if not previous and timeline and (timeline.get("bookmarks") or any(track["clips"] for track in timeline["tracks"])):
            return True
    return False


def script_content(canvas):
    result = {}
    for node in canvas.get("nodes", []):
        meta = node.get("metadata")
        if isinstance(meta, dict) and ("scriptRows" in meta or meta.get("dramaTask") in {"writing", "plot"} or meta.get("scriptVersion")):
            result[node["id"]] = (meta.get("scriptRows"), meta.get("composerContent"), node.get("content"), node.get("texts"))
    return result


def test_account(email):
    domain = email.rsplit("@", 1)[-1].casefold()
    return domain in {"example.org", "example.com", "example.net"} or domain.endswith((".test", ".invalid"))


@dataclass(frozen=True)
class Milestone:
    stage: str
    at: float
    status: str = "completed"


def observed_range(start: date | None, end: date | None):
    now = datetime.now(ZONE)
    today = now.date()
    end = end or today
    start = start or end - timedelta(days=29)
    if end > today or start > end or (end - start).days >= 90:
        raise AppError(422, "ANALYTICS_RANGE_INVALID", "请选择截至今天、最长 90 天的日期范围")
    lower = datetime.combine(start, day_time.min, ZONE).timestamp()
    upper = min(now.timestamp(), datetime.combine(end + timedelta(days=1), day_time.min, ZONE).timestamp())
    return start, end, lower, upper


def add_event(session, owner_id: str, project_id: str, event: str, operation_id: str):
    session.add(ProjectExperienceEvent(owner_id=owner_id, project_id=project_id, event=event, operation_id=operation_id))


def display_status(status: str):
    if status == "waiting_connection":
        return status
    if status in ACTIVE:
        return "running"
    if status in {"failed", "timeout", "timed_out", "policy_blocked", "conflict", "blocked"}:
        return "failed"
    if status in {"cancelled", "stopped", "interrupted"}:
        return "stopped"
    if status in {"ready", "completed"}:
        return "completed"
    return "unknown"


def experience_records(session, since, until, admin, tests, account_id=None, *, include_admin=False, include_tests=False):
    cohort = select(User.id).where(User.created_at < until)
    if account_id is not None:
        cohort = cohort.where(User.id == account_id)
    if not include_admin:
        cohort = cohort.where(User.id != admin)
    identities = session.execute(select(User.id, User.email, User.created_at).where(User.id.in_(cohort))).all()
    tests = tests | {uid for uid, email, _ in identities if test_account(email)}
    tests.discard(admin)
    if not include_tests:
        cohort = cohort.where(User.id.not_in(tests))
        identities = [row for row in identities if row.id not in tests]
    project_events = defaultdict(list)
    job_events = defaultdict(list)
    history = defaultdict(list)

    def collect(owner, project, stage, at, status="completed"):
        if at is not None and at < until:
            item = Milestone(stage, at, status)
            if stage in STEPS:
                project_events[(owner, project)].append(item)
            history[owner].append(item)

    for owner, at in session.execute(select(AccountLogin.owner_id, AccountLogin.created_at).where(
            AccountLogin.owner_id.in_(cohort), AccountLogin.created_at < until)):
        collect(owner, None, "login", at)

    actions = {"canvas.save": "canvas", "timeline.asset": "timeline", "project.save": "save", "scene.create": "save"}
    for owner, kind, at in session.execute(select(Operation.owner_id, Operation.kind, Operation.created_at).where(
            Operation.owner_id.in_(cohort), Operation.kind.in_(actions), Operation.created_at < until)):
        collect(owner, None, actions[kind], at)

    for model, stage in ((ConversationMessage, "ask"), (MaterialMessage, "material_chat")):
        messages = select(model.owner_id, model.created_at).where(model.owner_id.in_(cohort), model.created_at < until)
        if model is ConversationMessage:
            messages = messages.where(ConversationMessage.role == "user")
        for owner, at in session.execute(messages):
            collect(owner, None, stage, at)

    def task_state(owner, kind, status, at):
        if at < until:
            collect(owner, None, kind, at, display_status(status))

    for owner, status, at in session.execute(select(AgentRun.owner_id, AgentRun.status, AgentRun.updated_at).where(
            AgentRun.owner_id.in_(cohort), AgentRun.updated_at < until)):
        task_state(owner, "agent_status", status, at)

    texts = select(TextGeneration.owner_id, TextGeneration.task, TextGeneration.created_at,
                   TextGeneration.status, TextGeneration.updated_at).where(
        TextGeneration.owner_id.in_(cohort), TextGeneration.created_at < until)
    for owner, task, at, status, updated in session.execute(texts):
        kind = "rewrite" if task in {"video_prompt", "image_prompt"} else "script" if task in {"plot", "writing"} else "text"
        collect(owner, None, kind, at)
        task_state(owner, "text_status", status, updated)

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
            submissions[owner, project, operation] = timestamp
        else:
            collect(owner, project, event, timestamp)

    for model, submission_time, prefix, result_time in (
        (ImageJob, ImageJob.confirmed_at, "image", ImageJob.finished_at),
        (Generation, Generation.started_at, "video", Generation.finished_at),
        (CodexImageJob, CodexImageJob.result_json["accountUsageConfirmedAt"].as_float(), "codex", CodexImageJob.updated_at),
    ):
        jobs = select(model.id, model.owner_id, model.project_id, model.status, submission_time, result_time,
                      model.updated_at, model.asset_id, Asset.created_at).outerjoin(
            Asset, (Asset.id == model.asset_id) & (Asset.owner_id == model.owner_id) & (Asset.project_id == model.project_id)
        ).where(model.owner_id.in_(cohort), model.created_at < until, model.status != "awaiting_confirmation")
        if model is Generation:
            jobs = jobs.where(model.usage_json["localProcessing"].as_boolean().is_not(True))
        for job, owner, project, status, submitted_at, finished_at, updated_at, asset, asset_at in session.execute(jobs):
            submitted_at = submissions.get((owner, project, f"{prefix}:{job}"), submitted_at)
            if submitted_at is None or submitted_at >= until:
                continue
            collect(owner, project, "submitted", submitted_at)
            if status == "ready" and asset and asset_at is not None:
                collect(owner, project, "result", max(asset_at, submitted_at))
            known_at = finished_at if finished_at is not None and status not in ACTIVE else updated_at
            if known_at < until:
                task_state(owner, "generation_status", status, known_at)
                job_events[(owner, project)].append(Milestone("generation_status", known_at, display_status(status)))

    exports = select(TransferJob.owner_id, TransferJob.project_id, TransferJob.updated_at, Publication.created_at).outerjoin(
        Publication, Publication.transfer_id == TransferJob.id
    ).where(TransferJob.owner_id.in_(cohort), TransferJob.kind == "game", TransferJob.status == "ready")
    for owner, project, exported, published in session.execute(exports):
        collect(owner, project, "delivered", min(exported, published) if published else exported)
        if published is not None:
            collect(owner, project, "published", published)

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
        completed, statuses, _ = max(candidates, key=lambda item: (len(item[0]), item[2]))
        kind = "管理员" if owner == admin else "测试账号" if owner in tests else "体验用户"
        label = f"{kind} · {owner[:8].upper()}"
        last_status = (statuses[-1].status if statuses else "unknown") if completed[-1].stage == "submitted" else "completed"
        events = sorted([registered, *history[owner]], key=lambda event: event.at)
        observed = {event.stage for event in events}
        reached = [step for step in STEPS if step in observed]
        latest_generation = next((event.status for event in reversed(events) if event.stage == "generation_status"), "unknown")
        period = [e for e in events if e.at >= since]
        actions_taken = {e.stage for e in period if e.stage in ACTIVITIES}
        flags = {e.status for e in period if e.status in {"waiting_connection", "failed", "stopped"}}
        records.append({"id": owner, "label": label, "email": email, "completed": completed,
                        "reached": reached, "generation": latest_generation,
                        "status": last_status, "lastAt": events[-1].at, "events": events,
                        "activities": actions_taken | flags, "active": bool(actions_taken - {"result", "delivered"}),
                        "issues": sorted(flags)})
    return sorted(records, key=lambda item: (-item["lastAt"], item["id"]))


def public_record(record):
    stage = record["reached"][-1]
    return {"id": record["id"], "label": record["label"], "stage": stage, "reached": record["reached"],
            "status": record["generation"] if stage == "submitted" else "completed",
            "lastAt": record["lastAt"], "recent": record["events"][-1].stage,
            "recentStatus": record["events"][-1].status, "issues": record["issues"]}
