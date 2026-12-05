from sqlalchemy import select

from app.core.errors import AppError
from app.models import Canvas, TextGeneration
from app.services.canvas_video_inputs import requested_media
from app.services.prompt_body_validation import media_prompt_error
from app.services.projects import payload_digest


def review_input_digest(source, composition):
    metadata = source.get("metadata", {})
    keys = ("generationMode", "dramaTask", "composerTask", "filmGuidance", "modelProfileId", "imageWidth", "imageHeight", "videoSourceMode", "firstFrameNodeId",
            "lastFrameNodeId", "referenceVideoNodeId", "videoReferenceImageNodeIds", "generateAudio",
            "seconds", "vquality", "videoRatio", "frameSequenceId", "frameSegmentKey")
    return payload_digest({
        "sourcePrompt": composition["sourcePrompt"],
        "settings": {key: metadata[key] for key in keys if key in metadata},
        "inputs": [{key: item[key] for key in ("nodeId", "type", "title", "text", "label", "assetId", "storageKey")
                    if item.get(key) is not None} for item in composition["inputs"]],
    })


def apply_reviewed_prompt(session, project, scene_id, source, composition, request, task, *, require_draft=False):
    identifier = request.get("reviewedPromptTaskId")
    text = request.get("reviewedPrompt")
    scope = (TextGeneration.owner_id == project.owner_id, TextGeneration.project_id == project.id,
             TextGeneration.scene_id == scene_id, TextGeneration.source_node_id == source["id"], TextGeneration.task == task)
    if identifier is None and text is None:
        if require_draft or session.scalar(select(TextGeneration.id).where(*scope).limit(1)):
            raise AppError(409, "PROMPT_REVIEW_REQUIRED", "请在提示词节点核对正文后确认本次生成")
        return
    if not identifier or not isinstance(text, str) or not text.strip() or len(text) > 20000:
        raise AppError(422, "PROMPT_REVIEW_INVALID", "请同时提供提示词任务和已经确认的完整正文")
    job = session.scalar(select(TextGeneration).where(*scope, TextGeneration.id == identifier))
    if job is None or job.status != "ready" or not job.output_text:
        raise AppError(409, "PROMPT_REVIEW_NOT_READY", "当前节点需要已完成的提示词任务")
    if job.input_json.get("reviewInputDigest") != review_input_digest(source, composition):
        raise AppError(409, "PROMPT_REVIEW_INPUT_CHANGED", "创作要求或参考素材已经变化，请重新生成提示词")
    if task == "video_prompt":
        draft_inputs = job.input_json["request"].get("videoPromptInputs") or {}
        current_mode = request.get("videoInputMode") or ("frames" if request.get("firstFrameNodeId") else "text")
        draft_mode = draft_inputs.get("videoInputMode") or ("frames" if draft_inputs.get("firstFrameNodeId") else "text")
        if current_mode != draft_mode or requested_media(draft_inputs) != requested_media(request):
            raise AppError(409, "PROMPT_REVIEW_INPUT_CHANGED", "生成方式或参考素材的顺序已经变化，请重新生成视频提示词")
    canvas = session.scalar(select(Canvas).where(Canvas.owner_id == project.owner_id,
        Canvas.project_id == project.id, Canvas.scene_id == scene_id))
    target = next((item for item in canvas.data_json["nodes"] if item["id"] == job.output_node_id and item["type"] == "text"), None)
    node_data = target.get("metadata", {}) if target else {}
    if node_data.get("textGenerationId") != job.id or node_data.get("content") != text:
        raise AppError(409, "PROMPT_REVIEW_TEXT_CHANGED", "请保存提示词正文，再核对当前版本")
    issue = media_prompt_error(task, text, composition["sourcePrompt"], job.input_json)
    if issue:
        raise AppError(422, *issue)
    composition["prompt"] = text
    composition["reviewedPromptTaskId"] = job.id
