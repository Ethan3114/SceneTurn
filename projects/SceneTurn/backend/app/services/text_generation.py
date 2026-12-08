import asyncio
import copy
import json
import time
import uuid
from collections import Counter

from pydantic import ValidationError
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.db import poll_worker_database
from app.models import Asset, Budget, Canvas, Operation, Project, TextGeneration, TextUsageLedger, User
from app.services.material_references import validate_reference_assets
from app.services.media import resolve_asset_path
from app.services.media_prompt_tasks import MEDIA_PROMPT_TASKS, composition_options, freeze_prompt_review, image_rewrite_metadata, model_input, text_output_node, video_prompt_mode
from app.services.prompt_body_validation import media_prompt_error
from app.services.prompt_review import apply_reviewed_prompt
from app.services.generation import COMPOSER_REFERENCE, _canvas_composition, digest
from app.services.projects import get_operation, iso_timestamp, lock_write, record_project_version, require_project, require_revision, save_operation
from app.services.prompts.text import PER_SECOND_VIDEO_VERSIONS, STRUCTURED_VIDEO_VERSIONS, VIDEO_PROMPT_VERSION, text_prompt_version
from app.services.video_prompt_result import TimedVideoPromptResult, VideoPromptResult, VisualVideoPromptResult
from app.services.text_provider import RESULTS, TITLES, Completion, TextProviderFailure, complete_text, cost_micros, current_price, task_instructions
from app.services.providers import freeze_selection, frozen_key, profile, project_defaults
from app.services.qwen import complete_qwen, endpoint as qwen_endpoint, request_body as qwen_request_body
from app.services.text_vision import preview_url, rewrite_image_ids, vision_messages, vision_token_allowance
from app.services.wan import MAX_REFERENCE_IMAGES


def text_view(job: TextGeneration) -> dict:
    usage = job.usage_json or {}
    return {
        "id": job.id, "projectId": job.project_id, "sceneId": job.scene_id, "sourceNodeId": job.source_node_id,
        "outputNodeId": job.output_node_id, "task": job.task, "projectRevision": job.project_revision,
        "status": job.status, "input": job.input_json, "result": job.result_json, "outputText": job.output_text,
        "partialText": job.partial_text, "provider": job.provider, "model": job.model,
        "remoteRequestId": job.remote_request_id, "inputTokens": job.input_tokens, "outputTokens": job.output_tokens,
        "totalTokens": job.total_tokens, "cacheHitTokens": usage.get("prompt_cache_hit_tokens", 0),
        "cacheMissTokens": usage.get("prompt_cache_miss_tokens", 0), "usage": usage,
        "costMicros": job.cost_micros if usage.get("settled") else None, "reservedCostMicros": job.reserved_cost_micros,
        "billingPolicyConfigured": False, "qualityIssues": usage.get("qualityIssues", []),
        "appliedRevision": job.applied_revision, "stopRequested": bool(job.stop_requested),
        "error": {"code": job.error_code, "message": job.error_message} if job.error_code else None,
        "createdAt": iso_timestamp(job.created_at), "updatedAt": iso_timestamp(job.updated_at),
        "startedAt": iso_timestamp(job.started_at) if job.started_at else None,
        "finishedAt": iso_timestamp(job.finished_at) if job.finished_at else None,
    }


def require_text_job(session: Session, identifier: str, owner_id: str) -> TextGeneration:
    job = session.get(TextGeneration, identifier)
    if job is None or job.owner_id != owner_id:
        raise AppError(404, "TEXT_GENERATION_NOT_FOUND", "文本任务不存在")
    require_project(session, job.project_id, owner_id)
    return job


def reserve_text_budget(session: Session, amount: int, settings: Settings, owner_id: str) -> str:
    # 调用方在写入锁内创建账户和预留记录。
    budget_id = f"txt:{owner_id}"
    if session.get(Budget, budget_id) is None:
        session.add(Budget(id=budget_id, limit_cents=settings.budget_cents))
        session.flush()
    total = Budget.text_spent_micros + Budget.text_reserved_micros + amount
    result = session.execute(update(Budget).where(
        Budget.id == budget_id,
        total <= Budget.limit_cents * 10000,
        total <= settings.budget_cents * 10000,
    ).values(text_reserved_micros=Budget.text_reserved_micros + amount))
    if result.rowcount != 1:
        raise AppError(402, "BUDGET_EXCEEDED", "本次文本请求将超过你的累计预算，已停止新增收费请求")
    return budget_id


def settle_text_budget(session: Session, budget_id: str, reserved: int, actual: int):
    return session.execute(update(Budget).where(Budget.id == budget_id, Budget.text_reserved_micros >= reserved).values(
        text_reserved_micros=Budget.text_reserved_micros - reserved,
        text_spent_micros=Budget.text_spent_micros + actual,
    )).rowcount


def _settle(session: Session, job: TextGeneration, actual: int, usage: dict | None = None) -> None:
    if job.usage_json.get("settled"):
        return
    if actual < 0 or actual > job.reserved_cost_micros:
        raise AppError(409, "TEXT_COST_OUT_OF_BOUNDS", "供应商费用超出已保存的预留上界，原预留继续保留并等待核实")
    budget_id = job.input_json.get("textBudgetId", "global")
    if settle_text_budget(session, budget_id, job.reserved_cost_micros, actual) != 1:
        raise AppError(409, "TEXT_BUDGET_INCONSISTENT", "文本费用预留与账目不一致，已终止结算")
    job.reserved_cost_micros = 0
    job.cost_micros = actual
    job.usage_json = {**(usage or {}), "settled": True}


def text_instruction(task: str, source: dict, instruction: str = "", reference_count: int = 0, video_mode: str = "text") -> str:
    metadata = source.get("metadata", {})
    legacy_writing = "composerTask" not in metadata and (source.get("type") == "text" or metadata.get("scriptVersion") == "legacy")
    if task == "text" and metadata.get("generationMode") == "text" and (metadata.get("dramaTask") == "writing" or legacy_writing):
        return '根据用户指令和参考素材完成写作或翻译。仅返回形如 {"text":"正文"} 的 JSON 对象，正文保留要求的结构。'
    return task_instructions(task, instruction, reference_count, image_kind=metadata.get("dramaTask"), video_mode=video_mode)


def _text_image_messages(session: Session, project: Project, frozen: dict, settings: Settings, *, qwen: bool) -> list[dict]:
    references = frozen.get("imageReferences", [])
    if not references:
        return vision_messages(frozen["messages"], frozen, [])
    try:
        limit = 5 if qwen else MAX_REFERENCE_IMAGES
        validate_reference_assets(session, project, [item["assetId"] for item in references], settings, references, limit=limit)
        urls = []
        for reference in references:
            asset = session.get(Asset, reference["assetId"])
            path = resolve_asset_path(settings, asset.relpath)
            urls.append(preview_url(path.read_bytes(), reference["sha256"], max_side=1024 if qwen else 1600,
                                    legacy=frozen.get("visionInputVersion") != 1))
    except OSError as error:
        raise AppError(422, "MATERIAL_REFERENCE_IMAGE_INVALID", "参考图片文件无法完整读取") from error
    return vision_messages(frozen["messages"], frozen, urls)


def create_text_job(session: Session, project_id: str, user: User, payload: dict, settings: Settings) -> TextGeneration:
    lock_write(session)
    project = require_project(session, project_id, user.id)
    if payload.get("modelProfileId") is None:
        payload = {key: value for key, value in payload.items() if key != "modelProfileId"}
    operation = session.scalar(select(Operation).where(Operation.owner_id == user.id, Operation.project_id == project_id, Operation.operation_id == payload["operationId"]))
    if operation is not None:
        if operation.kind != "text.generate" or operation.payload_hash != digest(payload):
            raise AppError(409, "OPERATION_CONFLICT", "该操作标识已用于不同操作")
        return require_text_job(session, operation.response_json["textGenerationId"], user.id)
    if project.revision != payload["expectedRevision"]:
        raise AppError(409, "PROJECT_REVISION_CONFLICT", "项目已有新编辑，请保存并重新提交文本任务")
    output_id = text_output_node(payload)
    if output_id is None and session.scalar(select(TextGeneration.id).where(
        TextGeneration.project_id == project.id, TextGeneration.scene_id == payload["sceneId"],
        TextGeneration.owner_id == user.id, TextGeneration.task == payload["task"],
        TextGeneration.source_node_id == payload["sourceNodeId"], TextGeneration.output_node_id == payload["sourceNodeId"],
        TextGeneration.status.in_(("queued", "submitting", "running")),
    ).limit(1)):
        raise AppError(409, f"{payload['task'].upper()}_REWRITE_ACTIVE", "当前节点正在改写提示词")
    model_id = payload.get("modelProfileId") or project_defaults(project)["text"]
    qwen = profile(model_id, "text")["providerId"] == "aliyun-qwen"
    source, source_digest, composition = _canvas_composition(session, project, payload["sceneId"], payload["sourceNodeId"], payload["prompt"],
        output_id, requested_task=payload["task"], **composition_options(payload, qwen))
    selection = freeze_selection(session, user.id, project, "text", model_id)
    freeze_prompt_review(payload, source, composition)
    reference_ids = [item.get("storageKey") or item.get("assetId") for item in composition["inputs"] if item["type"] == "image"]
    limit = selection["capabilities"]["maxReferences"] if qwen else MAX_REFERENCE_IMAGES
    if payload["task"] in MEDIA_PROMPT_TASKS:
        previews = rewrite_image_ids(payload, composition, limit)
    else:
        previews = reference_ids if qwen and payload["task"] != "translate" else []
    references = validate_reference_assets(session, project, previews, settings, limit=limit)
    if references:
        composition["imageReferences"] = references
    maximum = payload.get("maxTokens") or settings.text_max_output_tokens
    if maximum > settings.text_max_output_tokens:
        raise AppError(422, "TEXT_OUTPUT_LIMIT", "本次输出Token上限超过平台配置")
    reference_count = len(references) if payload["task"] == "video_prompt" else len(reference_ids)
    instruction = text_instruction(payload["task"], source, payload["prompt"], reference_count, video_prompt_mode(payload))
    messages = [{"role": "system", "content": instruction}, {"role": "user", "content": model_input(payload, source, composition, len(references))}]
    input_upper_bound = sum(len(item["content"].encode("utf-8")) for item in messages) + 1024
    qwen_body = qwen_request_body(messages, maximum) if qwen else None
    if qwen:
        input_upper_bound = len(json.dumps(qwen_body, ensure_ascii=False).encode("utf-8")) + 2048
    input_upper_bound += vision_token_allowance(composition, len(references), qwen=qwen)
    upper_price = selection["price"] if qwen else {"cacheHitMicrosPerMillion": 40000, "cacheMissMicrosPerMillion": 2000000, "outputMicrosPerMillion": 8000000}
    reserved = cost_micros(0, input_upper_bound, maximum, upper_price)
    if reserved > settings.max_generation_cents * 10000:
        raise AppError(422, "TEXT_COST_LIMIT", "本次文本费用上界超过单次最高费用")
    budget_id = reserve_text_budget(session, reserved, settings, user.id)
    inputs = {**composition, "request": payload, "messages": messages, "maxTokens": maximum, "maxAttempts": 1,
        "promptVersion": text_prompt_version(payload["task"], source), "inputTokenUpperBound": input_upper_bound,
        "providerRevision": selection["connectionRevision"], "textProviderSnapshot": selection, "textBudgetId": budget_id,
        "price": selection["price"] if qwen else current_price(time.time())}
    if qwen:
        inputs.update(requestBody=qwen_body, providerEndpoint=qwen_endpoint(selection["workspaceId"], selection["region"]))
    job = TextGeneration(owner_id=user.id, project_id=project_id, scene_id=payload["sceneId"], source_node_id=payload["sourceNodeId"],
        output_node_id=payload["outputNodeId"], operation_id=payload["operationId"], task=payload["task"], project_revision=project.revision,
        source_digest=source_digest, input_json=inputs, provider=selection["providerId"], model=selection["model"],
        reserved_cost_micros=reserved, status="queued", usage_json={}, events_json=[])
    session.add(job)
    session.flush()
    session.add(Operation(owner_id=user.id, project_id=project_id, operation_id=payload["operationId"], kind="text.generate", payload_hash=digest(payload), response_json={"textGenerationId": job.id}))
    session.commit()
    return job


def _apply_output(session: Session, job: TextGeneration, project: Project) -> None:
    canvas = session.scalar(select(Canvas).where(Canvas.project_id == project.id, Canvas.scene_id == job.scene_id, Canvas.owner_id == job.owner_id))
    if canvas is None:
        raise AppError(409, "TEXT_OUTPUT_MISSING", "原剧情画布已移除，文本结果继续保存在任务记录中")
    data = copy.deepcopy(canvas.data_json)
    target = next((node for node in data["nodes"] if node["id"] == job.output_node_id), None)
    rewrite = job.input_json.get("inlineImageRewrite", job.input_json.get("inlineVideoRewrite"))
    if rewrite is not None:
        allowed_types = {"config", "video"} if job.task == "video_prompt" else {"config"}
        if target is None or target["type"] not in allowed_types or project.revision != job.project_revision:
            raise AppError(409, f"{job.task.upper()}_INPUT_CHANGED", "改写期间画布已有新的编辑，请使用当前输入重新改写")
        target["metadata"] = {**target.get("metadata", {}), **rewrite, "composerContent": job.output_text}
    else:
        if target is None or target["type"] != "text" or target["id"] == job.source_node_id:
            raise AppError(409, "TEXT_OUTPUT_MISSING", "原文字结果节点已移除或类型已变化，文本结果继续保留")
        target["metadata"] = {**target.get("metadata", {}), "content": job.output_text, "status": "success", "pendingResult": False, "textGenerationId": job.id, "result": job.result_json}
    if job.task == "translate":
        source = next((node for node in data["nodes"] if node["id"] == job.source_node_id), None)
        if source and source.get("metadata", {}).get("composerContent") == job.input_json["sourcePrompt"]:
            source["metadata"]["composerContent"] = job.output_text
    if job.task == "plot" and isinstance(job.result_json, dict):
        target["metadata"]["scriptVersion"] = "current"
        target["metadata"]["scriptRows"] = [{"id": str(uuid.uuid4()), "duration": None, "title": "", "visual": shot["text"], "action": "", "dialogue": ""} for shot in job.result_json["shots"]]
    canvas.data_json = data
    canvas.updated_at = time.time()
    project.revision += 1
    project.updated_at = time.time()
    job.applied_revision = project.revision
    job.status = "ready"
    job.error_code = None
    job.error_message = None
    session.flush()
    record_project_version(session, project)


def apply_text_job(session: Session, identifier: str, owner_id: str, expected_revision: int, operation_id: str) -> TextGeneration:
    lock_write(session)
    job = require_text_job(session, identifier, owner_id)
    payload = {"textGenerationId": identifier, "expectedRevision": expected_revision}
    operation = session.scalar(select(Operation).where(Operation.owner_id == owner_id, Operation.project_id == job.project_id, Operation.operation_id == operation_id))
    if operation is not None:
        if operation.kind != "text.apply" or operation.payload_hash != digest(payload):
            raise AppError(409, "OPERATION_CONFLICT", "该操作标识已用于不同操作")
        return job
    if job.result_json is None or job.output_text is None:
        raise AppError(409, "TEXT_NOT_READY", "当前任务没有可采用的有效文本结果")
    if job.applied_revision is None:
        project = require_project(session, job.project_id, owner_id)
        if project.revision != expected_revision:
            raise AppError(409, "PROJECT_REVISION_CONFLICT", "项目已有新编辑，请重新读取后采用文本")
        _apply_output(session, job, project)
    session.add(Operation(owner_id=owner_id, project_id=job.project_id, operation_id=operation_id, kind="text.apply", payload_hash=digest(payload), response_json={"textGenerationId": job.id}))
    session.commit()
    return job


def adopt_image_prompt(session: Session, identifier: str, owner_id: str, expected_revision: int, operation_id: str, text: str) -> dict:
    lock_write(session)
    job = require_text_job(session, identifier, owner_id)
    if job.task != "image_prompt" or job.status != "ready":
        raise AppError(409, "PROMPT_REVIEW_NOT_READY", "请采用已经完成的图片提示词")
    payload = {"jobId": identifier, "expectedRevision": expected_revision, "reviewedPrompt": text}
    replay = get_operation(session, owner_id, job.project_id, operation_id, "image.prompt.adopt", payload)
    if replay is not None:
        return replay
    project = require_project(session, job.project_id, owner_id)
    require_revision(project, expected_revision)
    source, _, composition = _canvas_composition(session, project, job.scene_id, job.source_node_id, job.input_json["sourcePrompt"],
        job.output_node_id, generation_mode="image", output_type="text")
    if source["type"] != "config":
        raise AppError(422, "CANVAS_IMAGE_SOURCE_INVALID", "请选择原图片生成节点采用提示词")
    apply_reviewed_prompt(session, project, job.scene_id, source, composition,
        {"reviewedPromptTaskId": identifier, "reviewedPrompt": text}, "image_prompt")
    canvas = session.scalar(select(Canvas).where(Canvas.owner_id == owner_id, Canvas.project_id == project.id, Canvas.scene_id == job.scene_id))
    data = copy.deepcopy(canvas.data_json)
    metadata = next(node["metadata"] for node in data["nodes"] if node["id"] == source["id"])
    metadata.update(image_rewrite_metadata(source, composition), composerContent=text)
    canvas.data_json = data
    canvas.updated_at = project.updated_at = time.time()
    project.revision += 1
    record_project_version(session, project)
    result = {"revision": project.revision}
    save_operation(session, owner_id, project.id, operation_id, "image.prompt.adopt", payload, result)
    session.commit()
    return result


def stop_text_job(session: Session, identifier: str, owner_id: str) -> TextGeneration:
    lock_write(session)
    job = require_text_job(session, identifier, owner_id)
    if job.status == "queued":
        _settle(session, job, 0)
        job.status = "interrupted"
        job.finished_at = time.time()
    if job.status in {"queued", "submitting", "running", "interrupted"}:
        job.stop_requested = 1
    job.updated_at = time.time()
    session.commit()
    return job


def resume_text_job(session: Session, identifier: str, owner_id: str) -> TextGeneration:
    job = require_text_job(session, identifier, owner_id)
    if job.status in {"ready", "conflict", "queued", "running", "submitting"}:
        return job
    raise AppError(409, "TEXT_NOT_RESUMABLE", "该同步文本请求无法继续查询；请保留原任务核实费用，再以新任务明确重新生成")


def _format_result(task: str, parsed: dict) -> str:
    if task == "plot":
        return "分镜情节\n" + "\n".join(f"镜头 {shot['no']}｜{shot['text']}" for shot in parsed["shots"])
    if task == "shot":
        return f"单镜提示词\n镜头 {parsed['no']}｜{parsed['text']}"
    return f"{TITLES[task]}\n{parsed['text']}" if task in TITLES else parsed["text"]


def parse_text_result(task: str, source_prompt: str, raw: str, composition: dict) -> tuple[dict | None, str | None, tuple[str, str] | None]:
    try:
        version = composition.get("promptVersion")
        if task == "video_prompt" and version in STRUCTURED_VIDEO_VERSIONS:
            selected = composition.get("videoPromptAssets", [])
            if version == VIDEO_PROMPT_VERSION and any(item["reference"].startswith("@图片") for item in selected):
                video = VisualVideoPromptResult.model_validate_json(raw)
                try:
                    asset_text = video.asset_lines(selected)
                except ValueError:
                    return None, None, ("TEXT_REFERENCE_CHANGED", "参考素材的编号、数量或顺序与本次选择不符")
            else:
                schema = VideoPromptResult if version in PER_SECOND_VIDEO_VERSIONS else TimedVideoPromptResult
                video = schema.model_validate_json(raw)
                asset_text = video.assets
            duration = composition.get("videoPromptSeconds")
            if duration is not None and video.shots[-1].end != duration:
                return None, None, ("VIDEO_PROMPT_DURATION_CHANGED", "镜头时间段须覆盖画布指定的完整时长")
            if error := media_prompt_error(task, asset_text, source_prompt, composition):
                return None, None, error
            result = RESULTS[task].model_validate({"text": video.render(asset_text)}).model_dump()
        else:
            result = RESULTS[task].model_validate_json(raw).model_dump()
    except ValidationError:
        return None, None, ("TEXT_RESULT_INVALID", "真实文本结果未通过结构校验，原始输出及Token费用继续保留")
    if task == "translate" and Counter(COMPOSER_REFERENCE.findall(result["text"])) != Counter(COMPOSER_REFERENCE.findall(source_prompt)):
        return None, None, ("TEXT_REFERENCE_CHANGED", "译文中的素材引用发生变化，已保留原提示词")
    if error := media_prompt_error(task, result.get("text", ""), source_prompt, composition):
        return None, None, error
    return result, _format_result(task, result), None


def parse_text_completion(task: str, source_prompt: str, response: Completion, composition: dict | None = None) -> tuple[dict | None, str | None, tuple[str, str] | None]:
    choice = response.choices[0]
    if choice.finish_reason != "stop" or choice.message.tool_calls:
        return None, None, ("TEXT_RESULT_INCOMPLETE", "供应商没有返回完整的纯文本结果，真实Token和费用已记录")
    return parse_text_result(task, source_prompt, choice.message.content or "", composition or {})


def text_quality_issues(task: str, result: dict) -> list[str]:
    if task == "plot" and (len(result["shots"]) != 3 or [shot["no"] for shot in result["shots"]] != [1, 2, 3]):
        return [f"本次返回{len(result['shots'])}个镜头，请核对数量和编号是否符合本次要求；完整分镜均已保留"]
    return []


def _save_completion(session: Session, job: TextGeneration, response: Completion) -> None:
    usage = response.usage.model_dump()
    actual = cost_micros(response.usage.prompt_cache_hit_tokens, response.usage.prompt_cache_miss_tokens, response.usage.completion_tokens, job.input_json["price"])
    job.remote_request_id = response.id
    job.input_tokens, job.output_tokens, job.total_tokens = response.usage.prompt_tokens, response.usage.completion_tokens, response.usage.total_tokens
    job.partial_text = response.choices[0].message.content or ""
    _settle(session, job, actual, {**usage, "price": job.input_json["price"], "costEstimate": True})
    session.add(TextUsageLedger(generation_id=job.id, owner_id=job.owner_id, project_id=job.project_id, remote_request_id=response.id, provider=job.provider, model=response.model, input_tokens=job.input_tokens, output_tokens=job.output_tokens, total_tokens=job.total_tokens, cache_hit_tokens=response.usage.prompt_cache_hit_tokens, cache_miss_tokens=response.usage.prompt_cache_miss_tokens, cost_micros=actual, price_json=job.input_json["price"]))
    result, output, error = parse_text_completion(job.task, job.input_json["sourcePrompt"], response, job.input_json)
    if error is not None:
        job.status, job.error_code, job.error_message = "failed", *error
        return
    job.result_json, job.output_text = result, output
    if quality_issues := text_quality_issues(job.task, result):
        job.usage_json = {**job.usage_json, "qualityIssues": quality_issues}
    project = require_project(session, job.project_id, job.owner_id)
    if job.stop_requested:
        job.status, job.error_code, job.error_message = "interrupted", "TEXT_STOPPED", "任务已停止自动采用，已提交的真实输出和费用继续保留"
    elif project.revision != job.project_revision:
        job.status, job.error_code, job.error_message = "conflict", "PROJECT_REVISION_CONFLICT", "生成期间项目已有人工编辑，文本结果已保存，请核对后采用"
    else:
        try:
            _apply_output(session, job, project)
        except AppError as error:
            job.status, job.error_code, job.error_message = "conflict", error.code, error.message


async def _run_text(settings: Settings, factory: sessionmaker, worker_id: str, identifier: str) -> None:
    with factory() as session:
        lock_write(session)
        job = session.get(TextGeneration, identifier)
        if job is None or job.status != "queued":
            session.rollback()
            return
        project = require_project(session, job.project_id, job.owner_id)
        snapshot = job.input_json.get("textProviderSnapshot")
        if not snapshot or (snapshot.get("providerId"), snapshot.get("model")) != (job.provider, job.model):
            _settle(session, job, 0)
            job.status, job.error_code, job.error_message = "interrupted", "TEXT_PERSONAL_CONFIGURATION_REQUIRED", "请配置你的模型凭据后重新生成，原任务尚未提交，费用预留已释放"
            job.finished_at, job.updated_at = time.time(), time.time()
            session.commit()
            return
        qwen = snapshot["providerId"] == "aliyun-qwen"
        if project.revision != job.project_revision:
            _settle(session, job, 0)
            job.status, job.error_code, job.error_message = "interrupted", "TEXT_INPUT_CHANGED", "提交前项目已变化，请重新提交当前输入"
            job.finished_at, job.updated_at = time.time(), time.time()
            session.commit()
            return
        _, source_digest, _ = _canvas_composition(session, project, job.scene_id, job.source_node_id, job.input_json["sourcePrompt"],
            text_output_node(job.input_json["request"]), **composition_options(job.input_json["request"], qwen))
        if source_digest != job.source_digest:
            _settle(session, job, 0)
            job.status, job.error_code, job.error_message = "interrupted", "TEXT_INPUT_CHANGED", "提交前来源或引用已变化，请重新提交当前输入"
            session.commit()
            return
        try:
            messages = _text_image_messages(session, project, job.input_json, settings, qwen=qwen)
        except AppError as error:
            _settle(session, job, 0)
            job.status, job.error_code, job.error_message = "failed", error.code, error.message
            job.updated_at = job.finished_at = time.time()
            session.commit()
            return
        key = frozen_key(session, job.owner_id, snapshot, settings)
        job.status, job.lease_owner, job.lease_expires_at = "submitting", worker_id, time.time() + settings.text_timeout + 60
        job.started_at, job.updated_at = time.time(), time.time()
        job.input_json = {**job.input_json, "price": snapshot["price"] if qwen else current_price(time.time()), "submittedAt": iso_timestamp(time.time())}
        maximum = job.input_json["maxTokens"]
        session.commit()
    try:
        response = await complete_qwen(key, snapshot["workspaceId"], snapshot["region"], messages, maximum, settings) if qwen else await complete_text(key, messages, maximum, settings)
    except TextProviderFailure as error:
        with factory() as session:
            lock_write(session)
            job = session.get(TextGeneration, identifier)
            if job.lease_owner != worker_id:
                raise AppError(409, "TEXT_LEASE_LOST", "文本任务执行权已变化")
            if not error.unknown:
                _settle(session, job, 0)
            job.status = "submission_unknown" if error.unknown else "failed"
            job.error_code, job.error_message = error.code, error.message
            job.finished_at, job.updated_at, job.lease_expires_at = time.time(), time.time(), None
            session.commit()
        return
    with factory() as session:
        lock_write(session)
        job = session.get(TextGeneration, identifier)
        if job.lease_owner != worker_id or job.status != "submitting":
            raise AppError(409, "TEXT_LEASE_LOST", "文本任务执行权已变化")
        reported_cost = cost_micros(response.usage.prompt_cache_hit_tokens, response.usage.prompt_cache_miss_tokens, response.usage.completion_tokens, job.input_json["price"])
        if response.usage.prompt_tokens > job.input_json["inputTokenUpperBound"] or reported_cost > job.reserved_cost_micros:
            job.remote_request_id = response.id
            job.input_tokens, job.output_tokens, job.total_tokens = response.usage.prompt_tokens, response.usage.completion_tokens, response.usage.total_tokens
            job.partial_text = response.choices[0].message.content or ""
            job.usage_json = {**response.usage.model_dump(), "reportedCostMicros": reported_cost, "settled": False, "price": job.input_json["price"]}
            job.status, job.error_code, job.error_message = "submission_unknown", "TEXT_USAGE_OUT_OF_BOUNDS", "供应商上报用量超出请求预留上界，真实上报值已保存，请核实原请求；系统不会自动重发"
        else:
            _save_completion(session, job, response)
        job.finished_at, job.updated_at, job.lease_expires_at = time.time(), time.time(), None
        session.commit()


def _next_text_generation(factory: sessionmaker) -> str | None:
    with factory() as session:
        lock_write(session)
        expired = session.scalars(select(TextGeneration).where(TextGeneration.status.in_(["submitting", "running"]), or_(TextGeneration.lease_expires_at.is_(None), TextGeneration.lease_expires_at < time.time()))).all()
        for job in expired:
            job.status, job.error_code, job.error_message = "submission_unknown", "TEXT_SUBMISSION_UNKNOWN", "服务重启后原文本请求结果待核实，预留继续保留，系统不会自动重发"
            job.updated_at = time.time()
        identifier = session.scalar(select(TextGeneration.id).where(TextGeneration.status == "queued").order_by(TextGeneration.created_at).limit(1))
        session.commit()
        return identifier


async def text_worker_loop(settings: Settings, factory: sessionmaker, stop_event: asyncio.Event) -> None:
    worker_id = str(uuid.uuid4())
    while not stop_event.is_set():
        identifier = await poll_worker_database(_next_text_generation, factory)
        if identifier is not None:
            try:
                await _run_text(settings, factory, worker_id, identifier)
            except AppError as error:
                with factory() as session:
                    lock_write(session)
                    job = session.get(TextGeneration, identifier)
                    if job is not None and job.status in {"queued", "submitting"}:
                        if job.status == "queued":
                            _settle(session, job, 0)
                            job.status = "failed"
                        else:
                            job.status = "submission_unknown"
                        job.error_code, job.error_message = error.code, error.message
                        job.updated_at, job.finished_at = time.time(), time.time()
                        session.commit()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=0.5)
        except TimeoutError:
            pass
