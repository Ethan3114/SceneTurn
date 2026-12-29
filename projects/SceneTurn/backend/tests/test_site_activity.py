import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from fastapi.testclient import TestClient


def test_activity_and_restart(tmp_path):
    environment = dict(os.environ, SCENETURN_DATA_DIR=str(tmp_path / "data"),
                       SCENETURN_WORKER_ENABLED="false", SCENETURN_FRONTEND_ORIGIN="http://testserver")
    for step in ("create", "restart"):
        subprocess.run([sys.executable, __file__, step],
                       env=dict(environment, PYTHONPATH=str(Path(__file__).resolve().parents[1])), check=True)


def run(step):
    from sqlalchemy import select

    from app.core.config import get_settings
    from app.db import SessionLocal
    from app.main import app
    from app.models import User
    from app.api.experience_analytics import dashboard
    from app.schemas import UserView
    from fastapi import Response

    settings = get_settings()
    url = "/api/v1/admin/experience"
    origin = {"Origin": settings.frontend_origin}
    with TestClient(app, headers=origin) as client:
        if step == "restart":
            with SessionLocal() as db:
                owner = db.scalar(select(User).where(User.email == "owner@example.org"))
                data = dashboard(Response(), user=UserView(id=owner.id, email=owner.email, can_view_analytics=True),
                                 session=db, settings=settings, page=1)
                assert data["home_views"] == data["activities"]["login"] == data["activities"]["waiting_connection"] == 1
            return

        def register(email):
            credentials = {"email": email, "password": uuid4().hex}
            user = client.post("/api/v1/auth/register", json=credentials).raise_for_status().json()["user"]
            return user["id"], credentials

        assert client.get(url).status_code == 401
        admin, account = register("owner@example.org")
        settings.analytics_admin_user_id = admin
        excluded, _ = register("browser@example.com")
        client.post("/api/v1/auth/logout").raise_for_status()
        client.post("/api/v1/experience/home").raise_for_status()
        assert client.post("/api/v1/experience/home", headers={"Origin": "https://invalid.example"}).status_code == 403
        uid, creator = register(f"{uuid4().hex}@sceneturn.org")
        assert client.get(url, params={"include_tests": True}).status_code == 403
        client.post("/api/v1/experience/home").raise_for_status()
        client.post("/api/v1/auth/logout").raise_for_status()
        client.post("/api/v1/auth/login", json=creator).raise_for_status()
        created = client.post("/api/v1/projects", json={"title": "独立行为验证"}).raise_for_status().json()
        project = created["project"]
        path = "/api/v1/projects/" + project["id"]
        for event in ("editor", "play"):
            payload = {"event": event, "operationId": str(uuid4())}
            for _ in range(2):
                client.post(path + "/experience", json=payload).raise_for_status()
        client.post(path + "/assets", files={"file": ("story.txt", "第一幕，码头的钟声。".encode(), "text/plain")}).raise_for_status()
        current = client.get(path).raise_for_status().json()
        scene = current["canvases"][0]["sceneId"]
        current["project"]["graphData"]["nodes"][0]["data"]["timeline"] = {"version": 2, "duration": 24, "tracks": []}
        current["project"]["graphData"]["nodes"][1]["data"]["timeline"]["zoom"] = 64
        current = client.put(path, json={"project": current["project"], "expectedRevision": current["revision"],
                                         "operationId": str(uuid4())}).raise_for_status().json()
        current["project"]["graphData"]["nodes"][1]["data"]["timeline"]["duration"] = 12
        save = {"project": current["project"], "expectedRevision": current["revision"], "operationId": str(uuid4())}
        revision = client.put(path, json=save).raise_for_status().json()["revision"]
        canvas = {"nodes": [{"id": str(uuid4()), "type": "text", "position": {"x": 1, "y": 2},
                             "metadata": {"scriptRows": [{"title": "钟声"}]}}], "connections": [],
                  "viewport": {"x": 0, "y": 0, "k": 1}, "operationId": str(uuid4()), "expectedRevision": revision}
        for _ in range(2):
            revision = client.put(path + "/canvases/" + scene, json=canvas).raise_for_status().json()["revision"]
        chat = client.post(path + "/conversations", json={"operationId": str(uuid4())}).raise_for_status().json()["conversation"]
        client.post(path + "/conversations/" + chat["id"] + "/messages",
                    json={"operationId": str(uuid4()), "expectedRevision": revision, "content": "这个项目有几个场景？"}).raise_for_status()
        client.post("/api/v1/auth/logout").raise_for_status()
        client.post("/api/v1/auth/login", json=account).raise_for_status()
        response = client.get(url).raise_for_status()
        assert "private" in response.headers["cache-control"]
        data = response.json()
        assert data["total"] == data["homeViews"] == data["active"] == data["cumulative"] == 1
        assert data["returning"] == 0 and data["accounts"][0]["id"] == uid
        assert data["accounts"][0]["issues"] == ["waiting_connection"]
        assert data["scope"] == "active"
        assert [row["count"] for row in data["funnel"]] == [1, 1, 1, 0, 0, 1, 0]
        assert data["accounts"][0]["stage"] == "play"
        assert data["accounts"][0]["reached"] == ["registered", "project", "editor", "play"]
        assert client.get(url + "?stage=editor").raise_for_status().json()["total"] == 1
        assert client.get(url + "?stage=play").raise_for_status().json()["total"] == 1
        assert client.get(url + "?pending_only=true").raise_for_status().json()["total"] == 0
        strict = client.get(url + "?scope=new").raise_for_status().json()
        assert [row["count"] for row in strict["funnel"]] == [1, 1, 1, 0, 0, 0, 0]
        assert client.get(url + "?stage=play&scope=new").raise_for_status().json()["total"] == 0
        assert client.get(url + "?scope=all&include_admin=true").raise_for_status().json()["funnel"][0]["count"] == 2
        assert client.get(url + "?scope=invalid").status_code == 422
        for key in ("registered", "editor", "login", "ask", "play", "waiting_connection", "upload", "canvas", "script", "timeline"):
            assert data["activities"][key] == 1, key
        assert client.get(url + "?include_tests=true").json()["total"] == 2
        assert client.get(url + "?include_admin=true&include_tests=true").json()["total"] == 3
        assert client.get(url + "?activity=play").json()["total"] == 1
        assert client.get(url + "?activity=submitted").json()["total"] == 0
        assert client.get(url + "/accounts/" + excluded).status_code == 404
        history = client.get(url + "/accounts/" + uid).raise_for_status()
        assert creator["email"] not in history.text and "几个场景" not in history.text
        for key in ("play", "script", "editor", "canvas", "login", "timeline"):
            assert sum(event["stage"] == key for event in history.json()["events"]) == 1


if __name__ == "__main__":
    run(sys.argv[1])
