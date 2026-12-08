import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from smoke import ComposedInput, GenerationBinding, validate_canvas_binding
from smoke_registry import EvidenceStore, write_private_json


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import sqlite_database_path
from app.models import Asset, Canvas, Generation, Operation, Project, ProjectVersion, TextGeneration, TextUsageLedger, User
from app.services.generation import _canvas_composition_snapshot, _compose_prompt, _historical_result_sources, _node_metadata, _resource_input, digest
from app.services.media_prompt_tasks import composition_options, freeze_prompt_review, model_input, text_output_node, video_prompt_mode
from app.services.prompts.text import (
    CHARACTER_SHEET_PROMPT_VERSION, LEGACY_PROFESSIONAL_PROMPT_VERSION, PROMPT_VERSION,
    PER_SECOND_VIDEO_VERSION, STRUCTURED_VIDEO_VERSIONS, TIMED_SHOTS_VERSION, text_prompt_version,
)
from app.services.text_generation import _format_result, parse_text_result, text_instruction
from app.services.text_provider import MODEL, RESULTS, Usage, cost_micros, current_price
from app.services.text_vision import rewrite_image_ids
from app.services.wan import MAX_REFERENCE_IMAGES
from smoke_text import verify_text_budget


# 这些哈希对应已保存的真实旧请求及其完整输出契约。
LEGACY_TEXT_PROMPT_CONTRACTS = {
    "openfmv-text-2026-11-13": {
        "text": {
            "systemSha256": "abca4ae7ee496113282f29ad0a0fbad070e2496972ae6142377532afcaf268b6",
            "resultSchemaSha256": "b60285c1e23c54024e7cfbd5f61532bd3256eeccb0d2bf4bf33376be2bbe1083",
            "priceVersion": "deepseek-flash-2026-11-13",
        },
    },
}
PROFESSIONAL_SYSTEM_DIGESTS = {
    "text": "380eff2b5cdce75d69f4beafa42448f1c3971a5c6fc353279a07e08ee25ee191",
    "translate": "c1197f382982366a0034032df5e5aa206562a9b1f5232c76b4e34c0eeb75fe19",
    "summary": "33bb81174219f3280707607f60c42dc893b321d9b74a231f9988619a9df52db7",
    "character": "9597989912fb1d6a75526578078b0b7266e4b49937eea9efdb5112f91bc61445",
    "prop": "45701b6ed69bbdca8e23f709e04749e067c2987e42bbb7c9c9c2e9b26e4c4c76",
    "scene": "99ce0c447dfd5ddd1c088becbef6d13b3613ff04ad0deb3619d0759e4171859d",
    "plot": "82a83e333fd2d1afb877035760b84633db4cf3a4aafdf24ab3dcb625f38b4634",
    "shot": "ad0008438949ce86f873f38f5d8863fa7cfa0d8b818a7c330638e4365691d596",
}
MATERIAL_PREVIEW_VERSION = "sceneturn-text-2026-12-03-material-skills"
PREVIOUS_CHARACTER_SHEET_VERSION = "sceneturn-text-2026-12-04-character-sheet-age"
VIDEO_SKIN_VERSION = "sceneturn-text-2026-12-04-sd25-skin"
PER_SECOND_VIDEO_SYSTEM_DIGESTS = {
    "text": "d5b9da40c7dcd575ea1623088a1f11c70527582adce7ec01d1558fd7511eb66b",
    "frames": "11f672578bddada426a38d0fc3732101ac3acfa928d3a11390e78a44b7312040",
    "reference": "c245fc47237f93e6055a8e559ec4c40a510b61e58d2b699c5dcffe32e39879da",
    "edit": "ba8ec2f9968927df6f92708436a9b197cbb91c4a9fffa3d96fdb78dab745f2b4",
    "extend": "c9af25ea83387c783692177d0490b3672fd4c26382db3fd41543fb96a8851e96",
}
TIMED_SHOTS_SYSTEM_DIGESTS = {
    "text": "3c0ed5d82a8cb619c5ee9b3755a06d6f607c3f3738d02bae84e6ac93f049546b",
    "frames": "c26393adef3fd0b3c5b6cee12252f279762ad696a487023635f6d646593a3b6d",
    "reference": "a36dbeb3b43992241d056c3a9ceff6c3d70f4cbf7629e1daaa06a53c8d1f3aa6",
    "edit": "45fe39b644a51ba9a0ed96bd9ebc62eeff857246eb6f8a034dcde385d114e786",
    "extend": "370e1ae96b6a6b03561002f0293fd3ff130ebdcc3c8fe91a7b5b80f6fe26fa49",
}
VIDEO_SKIN_SYSTEM_DIGESTS = {
    "text": "0442c3d9d414524e859597020bc2a56d3a7338b48c7afe5c55460b1c111cfeb2",
    "frames": "de6a2e560ab7219942099070d952377db0f87ffd1e7df9e857a49ccee9deb086",
    "reference": "f1fec5d1d198eb110440d6a8deb6f297d869feea77886592816df03185e3bd36",
    "edit": "42a6f4597029e20dbed27e909697c4fa2bd2b9514454356fb6db7d1da2f00529",
    "extend": "87f799f6df90aa263464a36411c8afd86444ac5d8b63eb3edcf5cc5cc86c4e3c",
}
CANVAS_PROMPT_VERSIONS = {PROMPT_VERSION, CHARACTER_SHEET_PROMPT_VERSION, PREVIOUS_CHARACTER_SHEET_VERSION,
                          *STRUCTURED_VIDEO_VERSIONS, VIDEO_SKIN_VERSION, MATERIAL_PREVIEW_VERSION}
MATERIAL_PREVIEW_SYSTEM_DIGESTS = {
    "image_prompt": "cb2a27f1769628380eff433d1172085d64115de80543da17a8e893e452f678c1",
    "video_prompt": "2463368322c7576aa3eb2104be4623b89b3a001ce62df72fec2ce44d38dd3021",
}
EARLY_CHARACTER_IMAGE_DIGEST = "a31a31399a514892bb66d8c0baf396aba767d99fe0da2f7eb5a53b9438e2aa94"
# 同一旧版本下各角色请求的系统正文。参考图数量到两张时启用多参考规则。
PREVIOUS_CHARACTER_SYSTEM_DIGESTS = {
    ("character", 0): {"f471f97e4a9f2472174ebd83b0a72797319c6922faa2a7181726ac3ab663d2cf"},
    ("character", 1): {"85d46dad9449d5f1348c9108e2704d1c86eb03ad102f7ef88386ec1a00269115"},
    ("character", 2): {"bcab30fe64f62d058acebe6341cbadd3da4745e00661cefba24398d290f3404c"},
    ("image_prompt", 0): {"118431109518236c1c1f9207cd5900f5b9231b11b579fdcf03c30dbf8464d83e",
                          EARLY_CHARACTER_IMAGE_DIGEST},
    ("image_prompt", 1): {"ec9f7885098a0491641ed4b791ba79eafac20206651022d05a4f22b9e0a08c4c",
                          EARLY_CHARACTER_IMAGE_DIGEST,
                          "cc8329ba42a081e1fca5e711dbc8c3d9d1b351809a29931ab6fdda8c368008f9"},
    ("image_prompt", 2): {"43a319898dd436cffc8c0db5178561d79b705721299d064f779c4e8a56149408"},
}
CHARACTER_AGE_SYSTEM_DIGESTS = {
    ("character", 0): "daad29806a0c5465ea02b1db31e9cceaf148da8a199a563e2e822cd7de011957",
    ("character", 1): "27f5d48ed006b364ff595cf5bdaab74ffed3e7ff59d286b77b7f5a4341a1e427",
    ("character", 2): "c7b0e6b8ddc7f8e034a24215e898f592222e9a6792646d3bc69e17f933d860ca",
    ("image_prompt", 0): "f8f0fd3032ec784214460536c40a1ad5218448612ba533a6a98410b4fe540ddd",
    ("image_prompt", 1): "4f8bd46bd0192066586b4d14e482466a4c0513baa443c28cbdb1c19c608c1fa1",
    ("image_prompt", 2): "d126b8c85e17672d47d845e4ac9c01df023147869452766e7119b5abd8eb0577",
}
# 历史首尾帧任务实际冻结过四份导演规则，其他模式按原发布内容校验。
PREVIOUS_VIDEO_SYSTEM_DIGESTS = {
    "text": {"732b0bb4f80b57c0f81fc1df1cf7c502f68b380ff0b8ce388f1b1da364a8f86c"},
    "frames": {"55b93b572aad403abdc35517083184bc82ed84c7170cdeafa2a7f8de840db9bc",
               "1bf27e330ea237ecad33e1b5b7238c8bbf44a0692862bd61e0f0b66126521c75",
               "5059a8472d1d1df42983e4693717887af14efe5e6a2514e7b020105dcf02f0af",
               "d5b7244b4ad7a6182b14509a49c51db55e35d80d4e96df00b75c3bccd1791b1d"},
    "reference": {"27cc4e13364c242d06e6ee3a2f03337c6e58f9e615e3a1d8bf065a74bc062c5b"},
    "edit": {"918c01494062789ac61cc2c38d86f8cb25bed69ee76daba36a3e8fdd936d562b"},
    "extend": {"7755de12a081471a955b6978f84ee9bbb147778a9cf2d6efbe98fe289e2a89fa"},
}


class ServiceIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    baseUrl: str
    pid: int = Field(gt=0)
    processStarted: str = Field(min_length=1)
    healthVersion: str
    dataDirectory: str


class RestartSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    schemaVersion: Literal[1]
    capturedAt: datetime
    dataDirectory: str
    generationId: str
    remoteRequestId: str
    service: ServiceIdentity
    fingerprints: dict[str, str]


def fingerprint(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def material_preview_input(task: str, frozen: dict, source: dict) -> str:
    references = frozen.get("videoPromptAssets")
    if references is None:
        references = [{"reference": item["label"], "title": item["title"]} for item in frozen["inputs"] if item["type"] == "image"]
    parts = [frozen["prompt"]]
    if references:
        parts.append("本次按实际投递顺序分配的素材。reference 是成片提示词使用的编号，title 是用户提供的名称。\n"
                     + json.dumps(references, ensure_ascii=False))
    count = len(frozen.get("imageReferences", []))
    parts.append(f"本次文字模型收到 {count} 张可查看的图片，未收到视频和音频文件。"
                 "未提供的画面和声音细节只按用户描述编写。画布标签【文本N】指向创作资料，请把其中相关内容写进正文。")
    seconds = source.get("metadata", {}).get("seconds")
    if task == "video_prompt" and str(seconds).isdigit() and 1 <= int(seconds) <= 30:
        parts.append(f"当前画布中本段时长为 {seconds} 秒，供安排动作密度。")
    return "\n\n".join(parts)


def verify_text_prompt_contract(task: str, frozen: dict, source: dict | None = None) -> None:
    if frozen["maxAttempts"] != 1:
        raise ValueError("真实文本请求缺少已固定的调用次数上限")
    version = frozen["promptVersion"]
    messages = frozen["messages"]
    if not isinstance(messages, list) or len(messages) != 2 or not isinstance(messages[0], dict) or not isinstance(messages[0].get("content"), str):
        raise ValueError("真实文本任务缺少完整的冻结模型输入")
    instruction = messages[0]["content"]
    user_content = frozen["prompt"]
    if version in CANVAS_PROMPT_VERSIONS:
        if source is None:
            raise ValueError("验收当前文本任务需要冻结版本的来源节点")
        request = frozen["request"]
        reference_count = sum(item["type"] == "image" for item in frozen["inputs"])
        if task == "video_prompt" and frozen.get("visionInputVersion") == 1:
            reference_count = len(frozen.get("imageReferences", []))
        if version != MATERIAL_PREVIEW_VERSION:
            user_content = model_input(request, source, frozen, len(frozen.get("imageReferences", [])),
                                       apply_current_material_guidance=version in {*STRUCTURED_VIDEO_VERSIONS, VIDEO_SKIN_VERSION, CHARACTER_SHEET_PROMPT_VERSION},
                                       video_version=version)
            current_version = text_prompt_version(task, source)
            system_digest = hashlib.sha256(instruction.encode()).hexdigest()
            if version == current_version:
                instruction = text_instruction(task, source, request["prompt"], reference_count, video_prompt_mode(request))
            elif version in {VIDEO_SKIN_VERSION, TIMED_SHOTS_VERSION, PER_SECOND_VIDEO_VERSION} and task == "video_prompt":
                digests = {VIDEO_SKIN_VERSION: VIDEO_SKIN_SYSTEM_DIGESTS, TIMED_SHOTS_VERSION: TIMED_SHOTS_SYSTEM_DIGESTS,
                           PER_SECOND_VIDEO_VERSION: PER_SECOND_VIDEO_SYSTEM_DIGESTS}[version]
                if system_digest != digests[video_prompt_mode(request)]:
                    raise ValueError("视频提示词与该模式的历史规则不一致")
            elif version == PREVIOUS_CHARACTER_SHEET_VERSION and current_version == CHARACTER_SHEET_PROMPT_VERSION:
                if system_digest != CHARACTER_AGE_SYSTEM_DIGESTS[(task, min(reference_count, 2))]:
                    raise ValueError("角色提示词与原年龄和版式规则不一致")
            elif version == PROMPT_VERSION and task == "video_prompt":
                if system_digest not in PREVIOUS_VIDEO_SYSTEM_DIGESTS.get(video_prompt_mode(request), set()):
                    raise ValueError("视频提示词与该模式的历史规则不一致")
            elif version == PROMPT_VERSION and current_version == CHARACTER_SHEET_PROMPT_VERSION:
                expected = PREVIOUS_CHARACTER_SYSTEM_DIGESTS[(task, min(reference_count, 2))]
                if system_digest not in expected:
                    raise ValueError("角色提示词与该版本的已知契约不一致")
                if system_digest == EARLY_CHARACTER_IMAGE_DIGEST:
                    user_content = material_preview_input(task, frozen, source)
            else:
                raise ValueError("提示词版本与画布任务类型不一致")
        else:
            user_content = material_preview_input(task, frozen, source)
            if hashlib.sha256(instruction.encode()).hexdigest() != MATERIAL_PREVIEW_SYSTEM_DIGESTS.get(task):
                raise ValueError("真实素材提示词与该版本的已知契约不一致")
    elif version in {"sceneturn-text-2026-11-13-professional", LEGACY_PROFESSIONAL_PROMPT_VERSION}:
        if hashlib.sha256(instruction.encode()).hexdigest() != PROFESSIONAL_SYSTEM_DIGESTS.get(task):
            raise ValueError("真实文本提示词与该版本的专业任务契约不一致")
        if task == "translate":
            user_content = frozen["request"]["prompt"]
    else:
        contract = LEGACY_TEXT_PROMPT_CONTRACTS.get(version, {}).get(task)
        if contract is None:
            raise ValueError("真实文本请求的提示词版本或任务没有已知历史契约")
        if hashlib.sha256(instruction.encode()).hexdigest() != contract["systemSha256"]:
            raise ValueError("真实旧文本请求的系统提示词与已知历史契约不一致")
        if fingerprint(RESULTS[task].model_json_schema()) != contract["resultSchemaSha256"] or frozen["price"]["version"] != contract["priceVersion"]:
            raise ValueError("真实旧文本请求的结果结构或价表版本与已知历史契约不一致")
    if messages != [{"role": "system", "content": instruction}, {"role": "user", "content": user_content}]:
        raise ValueError("真实文本任务的最终模型输入与冻结输入不一致")


def private_permissions(directory: Path) -> dict:
    result = {}
    database = sqlite_database_path(directory)
    paths = {"dataDirectory": directory, "database": database, "secretDirectory": directory / "secrets", "secretMaster": directory / "secrets" / "master.key"}
    for suffix in ("-wal", "-shm"):
        path = database.with_name(database.name + suffix)
        if path.exists():
            paths["database" + suffix] = path
    for name, path in paths.items():
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(directory) or resolved.stat().st_uid != os.getuid() or stat.S_IMODE(resolved.stat().st_mode) & 0o077:
            raise ValueError("真实任务数据或认证存储的文件权限不符合本人私有范围")
        result[name] = f"{stat.S_IMODE(resolved.stat().st_mode):04o}"
    return result


def historical_ready_videos(session: Session, job: TextGeneration) -> dict[str, dict]:
    rows = session.execute(select(
        Generation.id, Generation.source_node_id, Generation.input_json["outputNodeId"].as_string().label("output_node_id"),
        Generation.status, Generation.finished_at, Asset.id.label("asset_id"), Asset.owner_id, Asset.project_id, Asset.generation_id, Asset.mime_type,
    ).outerjoin(Asset, Asset.id == Generation.asset_id).where(Generation.owner_id == job.owner_id, Generation.project_id == job.project_id, Generation.scene_id == job.scene_id, Generation.created_at <= job.created_at).order_by(Generation.created_at.desc(), Generation.id.desc())).all()
    resources, seen = {}, set()
    for row in rows:
        node_id = row.output_node_id or row.source_node_id
        if node_id in seen:
            continue
        seen.add(node_id)
        if row.status == "ready" and row.finished_at is not None and row.finished_at <= job.created_at and row.asset_id and row.owner_id == job.owner_id and row.project_id == job.project_id and row.generation_id == row.id and row.mime_type.startswith("video/"):
            resources[node_id] = {"assetId": row.asset_id, "generationId": row.id}
    return resources


def recompose_history(session: Session, job: TextGeneration, canvas: dict) -> None:
    nodes, connections = canvas["nodes"], canvas["connections"]
    by_id = {node["id"]: node for node in nodes}
    source, output = by_id[job.source_node_id], by_id[job.output_node_id]
    if source["type"] == "config" and _node_metadata(source).get("generationMode") not in {None, "text"}:
        raise ValueError("冻结历史中的来源节点没有选择文本生成")
    ready_videos = historical_ready_videos(session, job)

    def connected(target_id):
        inputs, links = [], []
        for link in connections:
            if link["toNodeId"] != target_id:
                continue
            node = by_id[link["fromNodeId"]]
            if node["type"] == "group":
                children = [resource for child in nodes if _node_metadata(child).get("groupId") == node["id"] and (resource := _resource_input(child, ready_videos)) is not None]
                resource = {"nodeId": node["id"], "type": "group", "title": node.get("title", ""), "children": children} if children else None
            else:
                resource = _resource_input(node, ready_videos)
            if resource is not None:
                inputs.append(resource)
                links.append(link)
        return inputs, links

    config_link = next((link for link in connections if link["fromNodeId"] == source["id"] and by_id[link["toNodeId"]]["type"] == "config"), None)
    config, inputs, input_links = None, [], []
    if config_link is not None:
        config = by_id[config_link["toNodeId"]]
        config_inputs, config_links = connected(config["id"])
        for resource, link in zip(config_inputs, config_links, strict=True):
            if resource["nodeId"] != source["id"]:
                inputs.append(resource)
                input_links.append(link)
    if not inputs:
        inputs, input_links = connected(source["id"])
        config, config_link = None, None
    prompt, selected = _compose_prompt(source, inputs, job.input_json["sourcePrompt"])
    if prompt != job.input_json["prompt"] or selected != job.input_json["inputs"]:
        raise ValueError("真实历史连线重组输入与实际提交输入不一致")
    expected = digest({"node": source, "inputs": inputs, "connections": input_links, "config": config, "configConnection": config_link, "outputNode": output})
    if expected != job.source_digest:
        raise ValueError("真实历史来源摘要与文本任务冻结摘要不一致")


def task_record(job: TextGeneration) -> dict:
    keys = ("id", "owner_id", "project_id", "scene_id", "source_node_id", "output_node_id", "operation_id", "task", "project_revision", "source_digest", "input_json", "result_json", "output_text", "partial_text", "status", "provider", "model", "remote_request_id", "input_tokens", "output_tokens", "total_tokens", "reserved_cost_micros", "cost_micros", "usage_json", "applied_revision", "error_code", "error_message", "stop_requested", "started_at", "finished_at", "created_at", "updated_at")
    return {key: getattr(job, key) for key in keys}


def verify_text_data(data_directory: Path, task_id: str) -> tuple[dict, dict[str, str]]:
    directory = (ROOT / data_directory).resolve(strict=True)
    if not directory.is_relative_to(ROOT):
        raise ValueError("只读验收的数据目录必须位于本产品目录中")
    modes = private_permissions(directory)
    database = sqlite_database_path(directory).resolve(strict=True)
    engine = create_engine(f"sqlite:///{database.as_uri()}?mode=ro&uri=true")
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA query_only = ON")
        connection.exec_driver_sql("BEGIN")
        with Session(bind=connection, autoflush=False) as session:
            job = session.get(TextGeneration, task_id)
            if job is None or job.status != "ready" or job.provider != "deepseek" or job.model != MODEL or not job.remote_request_id or job.applied_revision is None or job.started_at is None or job.finished_at is None or job.finished_at < job.started_at:
                raise ValueError("指定真实文本任务尚未完成生成、结构校验和固定目标写入")
            project = session.get(Project, job.project_id)
            if project is None or project.owner_id != job.owner_id or session.scalar(select(User.id).where(User.id == job.owner_id)) is None:
                raise ValueError("真实文本任务、账号和项目归属不一致")
            binding = GenerationBinding.model_validate({"projectId": job.project_id, "sceneId": job.scene_id, "sourceNodeId": job.source_node_id, "outputNodeId": job.output_node_id, "projectRevision": job.project_revision, "input": job.input_json})
            request = job.input_json["request"]
            for key, value in {"sceneId": job.scene_id, "sourceNodeId": job.source_node_id, "outputNodeId": job.output_node_id, "task": job.task, "expectedRevision": job.project_revision, "operationId": job.operation_id, "prompt": job.input_json["sourcePrompt"]}.items():
                if request[key] != value:
                    raise ValueError("真实文本请求与持久任务绑定不一致")
            operation = session.scalar(select(Operation).where(Operation.owner_id == job.owner_id, Operation.project_id == job.project_id, Operation.operation_id == job.operation_id))
            if operation is None or operation.kind != "text.generate" or operation.payload_hash != digest(request) or operation.response_json != {"textGenerationId": job.id}:
                raise ValueError("真实文本任务缺少对应的幂等操作记录")
            history = session.scalar(select(ProjectVersion).where(ProjectVersion.project_id == job.project_id, ProjectVersion.owner_id == job.owner_id, ProjectVersion.revision == job.project_revision))
            applied = session.scalar(select(ProjectVersion).where(ProjectVersion.project_id == job.project_id, ProjectVersion.owner_id == job.owner_id, ProjectVersion.revision == job.applied_revision))
            if history is None or applied is None or history.data_json["id"] != job.project_id or applied.data_json["id"] != job.project_id:
                raise ValueError("真实文本任务缺少冻结输入或目标写入的项目历史")
            frozen_canvas = next(canvas for canvas in history.canvases_json if canvas["sceneId"] == job.scene_id)
            source = next(node for node in frozen_canvas["nodes"] if node["id"] == job.source_node_id)
            verify_text_prompt_contract(job.task, job.input_json, source)
            if job.input_json["promptVersion"] in CANVAS_PROMPT_VERSIONS:
                _, source_digest, composition = _canvas_composition_snapshot(
                    frozen_canvas, job.source_node_id, request["prompt"], text_output_node(request),
                    ready_videos=historical_ready_videos(session, job),
                    historical_sources=_historical_result_sources(session, project, job.scene_id, frozen_canvas["nodes"]),
                    **composition_options(request),
                )
                freeze_prompt_review(request, source, composition, structured_video=job.input_json["promptVersion"] in STRUCTURED_VIDEO_VERSIONS)
                if job.input_json.get("visionInputVersion") == 1:
                    identifiers = rewrite_image_ids(request, composition, MAX_REFERENCE_IMAGES)
                    if identifiers != [item["assetId"] for item in job.input_json.get("imageReferences", [])]:
                        raise ValueError("真实画布选择的参考图与模型附件的编号或顺序不一致")
                if source_digest != job.source_digest or any(job.input_json.get(key) != value for key, value in composition.items()):
                    raise ValueError("真实历史画布重组的素材、提示词或来源摘要与冻结输入不一致")
            else:
                ComposedInput.model_validate(job.input_json)
                validate_canvas_binding(history.canvases_json, binding, output_type="text")
                recompose_history(session, job, frozen_canvas)
            try:
                parsed = RESULTS[job.task].model_validate(job.result_json).model_dump()
                if job.task == "video_prompt" and job.input_json["promptVersion"] in STRUCTURED_VIDEO_VERSIONS:
                    rendered, body, error = parse_text_result(job.task, job.input_json["sourcePrompt"], job.partial_text, job.input_json)
                    if error:
                        raise ValueError(error[1])
                else:
                    rendered = RESULTS[job.task].model_validate_json(job.partial_text).model_dump()
                    body = _format_result(job.task, rendered)
            except ValueError:
                raise ValueError("真实供应商原始输出或保存结果没有通过结构校验") from None
            if rendered != parsed or parsed != job.result_json or body != job.output_text:
                raise ValueError("真实供应商输出、结构化结果与显示正文不一致")
            written_canvas = next(canvas for canvas in applied.canvases_json if canvas["sceneId"] == job.scene_id)
            target = next(node for node in written_canvas["nodes"] if node["id"] == job.output_node_id)
            metadata = target.get("metadata", {})
            if text_output_node(request) is None:
                rewrite_key = "inlineVideoRewrite" if job.task == "video_prompt" else "inlineImageRewrite"
                expected_node = {**source, "metadata": {**source.get("metadata", {}), **job.input_json[rewrite_key],
                    "composerContent": job.output_text}}
                expected_nodes = [expected_node if item["id"] == job.source_node_id else item for item in frozen_canvas["nodes"]]
                if written_canvas != {**frozen_canvas, "nodes": expected_nodes}:
                    raise ValueError("同框改写后的节点、提示词或原素材连线与冻结画布不一致")
            elif target["type"] != "text" or metadata.get("content") != job.output_text or metadata.get("result") != job.result_json or metadata.get("textGenerationId") != job.id:
                raise ValueError("真实文本未写入所绑定的独立文字结果节点")
            usage = Usage.model_validate(job.usage_json)
            if not job.usage_json.get("settled") or job.reserved_cost_micros != 0 or (job.input_tokens, job.output_tokens, job.total_tokens) != (usage.prompt_tokens, usage.completion_tokens, usage.total_tokens):
                raise ValueError("真实文本Token账目没有完整结算")
            if usage.prompt_tokens > job.input_json["inputTokenUpperBound"] or usage.completion_tokens > job.input_json["maxTokens"]:
                raise ValueError("真实文本用量超出请求冻结上界")
            price = job.input_json["price"]
            if price != current_price(job.started_at) or job.usage_json.get("price") != price:
                raise ValueError("真实文本用量的冻结价表与实际提交时段不一致")
            calculated = cost_micros(usage.prompt_cache_hit_tokens, usage.prompt_cache_miss_tokens, usage.completion_tokens, price)
            ledger = session.scalars(select(TextUsageLedger).where(TextUsageLedger.generation_id == job.id)).all()
            if len(ledger) != 1:
                raise ValueError("真实文本任务缺少唯一Token费用账本")
            ledger = ledger[0]
            if (ledger.owner_id, ledger.project_id, ledger.remote_request_id, ledger.provider, ledger.input_tokens, ledger.output_tokens, ledger.total_tokens, ledger.cache_hit_tokens, ledger.cache_miss_tokens, ledger.cost_micros, ledger.price_json) != (job.owner_id, job.project_id, job.remote_request_id, job.provider, usage.prompt_tokens, usage.completion_tokens, usage.total_tokens, usage.prompt_cache_hit_tokens, usage.prompt_cache_miss_tokens, calculated, price) or job.cost_micros != calculated or ledger.model not in {MODEL, "DeepSeek-V4.1-Flash-1017"}:
                raise ValueError("真实文本任务、供应商Token与费用账本不一致")
            verify_text_budget(session, job.input_json.get("textBudgetId", "global"))
            canvas = session.scalar(select(Canvas).where(Canvas.project_id == job.project_id, Canvas.scene_id == job.scene_id, Canvas.owner_id == job.owner_id))
            current_target = next((node for node in canvas.data_json["nodes"] if node["id"] == job.output_node_id), None) if canvas is not None else None
            ledger_data = {key: getattr(ledger, key) for key in ("id", "generation_id", "owner_id", "project_id", "remote_request_id", "provider", "model", "input_tokens", "output_tokens", "total_tokens", "cache_hit_tokens", "cache_miss_tokens", "cost_micros", "price_json", "created_at")}
            fingerprints = {"task": fingerprint(task_record(job)), "ledger": fingerprint(ledger_data), "frozenHistory": fingerprint({"project": history.data_json, "canvases": history.canvases_json}), "appliedHistory": fingerprint({"project": applied.data_json, "canvases": applied.canvases_json}), "outputText": hashlib.sha256(job.output_text.encode()).hexdigest(), "result": fingerprint(job.result_json), "input": fingerprint(job.input_json), "currentTarget": fingerprint(current_target)}
            started = datetime.fromtimestamp(job.started_at, timezone.utc)
            finished = datetime.fromtimestamp(job.finished_at, timezone.utc)
            record = {"kind": "text", "provider": job.provider, "generationId": job.id, "remoteRequestId": job.remote_request_id, "projectId": job.project_id, "sceneId": job.scene_id, "sourceNodeId": job.source_node_id, "outputNodeId": job.output_node_id, "projectRevision": job.project_revision, "appliedRevision": job.applied_revision, "task": job.task, "model": ledger.model, "requestedModel": job.model, "usage": usage.model_dump(), "costMicros": job.cost_micros, "price": price, "retryCount": 0, "startedAt": started.isoformat(), "finishedAt": finished.isoformat(), "elapsedSeconds": (finished - started).total_seconds(), "fingerprints": {key: value for key, value in fingerprints.items() if key != "currentTarget"}, "targetWritten": True, "filePermissions": modes}
    engine.dispose()
    return record, fingerprints


def service_identity(base_url: str, data_directory: Path) -> ServiceIdentity:
    parsed = urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"} or parsed.port is None or parsed.username or parsed.password:
        raise ValueError("实际重启证明仅接受本机固定HTTP预览服务")
    response = httpx.get(base_url.rstrip("/") + "/health", timeout=5, follow_redirects=False, trust_env=False)
    response.raise_for_status()
    health = response.json()
    if health.get("status") != "ok":
        raise ValueError("本机预览服务尚未健康")
    listener = subprocess.run(["lsof", "-nP", "-t", f"-iTCP:{parsed.port}", "-sTCP:LISTEN"], check=True, capture_output=True, text=True)
    pid = int(listener.stdout.strip())
    command = subprocess.run(["ps", "-p", str(pid), "-o", "command="], check=True, capture_output=True, text=True).stdout
    if "app.main:app" not in command or str(parsed.port) not in command:
        raise ValueError("健康端口未归属本产品后端进程")
    directory = (ROOT / data_directory).resolve(strict=True)
    if not directory.is_relative_to(ROOT):
        raise ValueError("进程验证的数据目录必须位于本产品范围内")
    opened = subprocess.run(["lsof", "-nP", "-t", "-a", "-p", str(pid), str(sqlite_database_path(directory))], check=True, capture_output=True, text=True)
    if int(opened.stdout.strip()) != pid:
        raise ValueError("健康后端进程没有打开本次验收的真实数据库")
    started = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], check=True, capture_output=True, text=True).stdout.strip()
    return ServiceIdentity(baseUrl=base_url.rstrip("/"), pid=pid, processStarted=started, healthVersion=health["version"], dataDirectory=str(directory))


def snapshot_path(path: Path, task_id: str) -> Path:
    selected = path or ROOT / ".intermediate" / "smoke-restart" / f"{task_id}.before.json"
    selected = (ROOT / selected).resolve()
    if not selected.is_relative_to(ROOT / ".intermediate"):
        raise ValueError("实际重启基线必须保存在本产品.intermediate目录中")
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(description="只读复核已有真实DeepSeek任务；实际重启后首次登记，多次复核保持记录不变")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--base-url", default="http://127.0.0.1:8310/api/v1")
    parser.add_argument("--snapshot-file", type=Path)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--capture-before-restart", action="store_true")
    actions.add_argument("--verify-after-restart", action="store_true")
    parser.add_argument("--register", action="store_true")
    parser.add_argument("--stage", choices=["阶段2-1", "阶段3-1"], default="阶段2-1")
    arguments = parser.parse_args()
    if arguments.register and not arguments.verify_after_restart:
        raise ValueError("正式首次登记必须先完成实际重启前后验证")
    record, fingerprints = verify_text_data(arguments.data_dir, arguments.task_id)
    summary = {"generationId": record["generationId"], "remoteRequestId": record["remoteRequestId"], "model": record["model"], "startedAt": record["startedAt"], "finishedAt": record["finishedAt"], "inputTokens": record["usage"]["prompt_tokens"], "outputTokens": record["usage"]["completion_tokens"], "totalTokens": record["usage"]["total_tokens"], "costMicros": record["costMicros"], "readonlyVerified": True}
    if arguments.capture_before_restart or arguments.verify_after_restart:
        path = snapshot_path(arguments.snapshot_file, arguments.task_id)
        identity = service_identity(arguments.base_url, arguments.data_dir)
        data_directory = str((ROOT / arguments.data_dir).resolve())
        if arguments.capture_before_restart:
            snapshot = RestartSnapshot(schemaVersion=1, capturedAt=datetime.now(timezone.utc), dataDirectory=data_directory, generationId=record["generationId"], remoteRequestId=record["remoteRequestId"], service=identity, fingerprints=fingerprints)
            if path.exists():
                previous = RestartSnapshot.model_validate_json(path.read_text(encoding="utf-8"))
                if previous.model_dump(exclude={"capturedAt"}) != snapshot.model_dump(exclude={"capturedAt"}):
                    raise ValueError("已有实际重启基线对应其他状态，请使用新的中间文件路径")
            else:
                path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                write_private_json(path, snapshot.model_dump(mode="json"))
            summary.update(snapshotFile=str(path.relative_to(ROOT)), servicePid=identity.pid, beforeRestartCaptured=True)
        else:
            if not path.is_file() or path.stat().st_mode & 0o077:
                raise ValueError("实际重启基线不存在或权限超过0600")
            previous = RestartSnapshot.model_validate_json(path.read_text(encoding="utf-8"))
            if previous.dataDirectory != data_directory or previous.generationId != record["generationId"] or previous.remoteRequestId != record["remoteRequestId"] or previous.fingerprints != fingerprints or previous.service.baseUrl != identity.baseUrl:
                raise ValueError("实际重启前后的任务、账本、输入历史或目标正文不一致")
            if previous.service.pid == identity.pid or previous.service.processStarted == identity.processStarted:
                raise ValueError("尚无后端实际停止并重新启动的进程证据")
            record.update(verifiedAt=datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S"), restartVerified=True, restartVerification={"capturedAt": previous.capturedAt.isoformat(), "verifiedAt": datetime.now(timezone.utc).isoformat(), "beforeService": previous.service.model_dump(), "afterService": identity.model_dump(), "snapshotFile": str(path.relative_to(ROOT)), "currentTargetFingerprint": fingerprints["currentTarget"]})
            summary.update(restartVerified=True, beforePid=previous.service.pid, afterPid=identity.pid)
            if arguments.register:
                summary["firstRegistered"] = EvidenceStore(ROOT, arguments.stage).register(record)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
