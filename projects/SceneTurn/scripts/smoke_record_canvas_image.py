import argparse
import fcntl
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings
from app.db import SessionLocal
from app.image_models import ImageJob
from app.models import Asset, Canvas
from app.services.image_queue import finalize_response
from app.services.material_references import validate_reference_assets
from app.services.projects import require_project


def record(identifier):
    settings = get_settings()
    with SessionLocal() as session:
        job = session.get(ImageJob, identifier)
        if job is None or job.status != "ready" or job.run_id or not all((job.confirmed_at, job.submitted_at, job.finished_at)):
            raise ValueError("需要一项已由供应商返回图片的画布任务")
        request = job.request_json
        if request["canvas"].get("imagePromptSource") != "direct" or request["modelProfile"]["providerId"] != "sensetime":
            raise ValueError("需要使用商汤套餐和输入框正文生成的图片")
        finalize_response(session, job, settings)
        project = require_project(session, job.project_id, job.owner_id)
        validate_reference_assets(session, project, job.reference_asset_ids, settings, request["referenceAssets"])
        canvas = session.scalars(select(Canvas).where(Canvas.project_id == project.id, Canvas.scene_id == job.scene_id)).one()
        output = next(node for node in canvas.data_json["nodes"] if node["id"] == request["canvas"]["outputNodeId"])
        metadata = output["metadata"]
        if (metadata.get("inlineResultOf"), metadata.get("storageKey"), metadata.get("imageGenerationId")) != (job.node_id, job.asset_id, job.id):
            raise ValueError("供应商回执、画布内成图与项目素材的归属不一致")
        asset = session.get(Asset, job.asset_id)
        model = request["modelProfile"]["model"]
        with (settings.data_dir / job.response_relpath).open(encoding="utf-8") as receipt:
            usage = json.load(receipt).get("usage") or {}
        tokens = "供应商未返回"
        if "input_tokens" in usage and "output_tokens" in usage:
            tokens = f"输入 {usage['input_tokens']}，输出 {usage['output_tokens']}"
        started = datetime.fromtimestamp(job.submitted_at, ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
        row = (f"| {started} | 图片节点直接生成 | {model} | {tokens} | {job.finished_at - job.submitted_at:.2f} 秒 "
               f"| {len(job.reference_asset_ids)} 张参考图，{asset.width} × {asset.height} PNG，原回执与素材字节一致 "
               f"| {job.attempt_count - 1} | {job.id} |\n")
    evidence = ROOT / "docs/evidence/阶段4/冒烟记录.md"
    with evidence.open("a+", encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        previous = stream.read()
        if identifier in previous:
            return
        if not previous:
            stream.write(f"# 真实模型调用记录\n\n- 模型：{model}\n\n"
                         "| 调用时间（北京时间） | 操作 | 模型 | Token 用量 | 耗时 | 结果核查 | 重试次数 | 任务编号 |\n"
                         "| --- | --- | --- | --- | --- | --- | --- | --- |\n")
        stream.write(row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="根据保存的商汤画布生图回执、原参考图及成图登记实测记录")
    parser.add_argument("job_id")
    record(parser.parse_args().job_id)
