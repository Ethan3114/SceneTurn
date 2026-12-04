import argparse
import json
import sys
import time
from pathlib import Path

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings
from smoke_text import personal_deepseek


def main():
    parser = argparse.ArgumentParser(description="通过指定账号的个人 DeepSeek API Key 检查模型列表连接")
    parser.add_argument("--email", required=True, help="本机已保存个人 DeepSeek API Key 的账号邮箱")
    args = parser.parse_args()
    settings = Settings(data_dir=ROOT / "data")
    engine = create_engine(settings.database_url)
    with Session(engine) as session:
        _, key = personal_deepseek(session, args.email, settings)
    engine.dispose()
    started = time.monotonic()
    with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client:
        response = client.get("https://api.deepseek.com/models", headers={"Authorization": f"Bearer {key}"})
        response.raise_for_status()
    payload = response.json()
    print(json.dumps({"httpStatus": response.status_code, "seconds": round(time.monotonic() - started, 3),
        "models": [item["id"] for item in payload["data"]]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
