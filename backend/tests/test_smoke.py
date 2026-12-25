from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import get_settings
from app.db import connect, init_db
from app.main import create_app
from app.security.auth import set_credential
from app.worker.backends.mock_backend import MockInferenceBackend
from app.worker.runner import run_once


@pytest.fixture()
def studio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    models_dir = tmp_path / "models"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MODELS_DIR", str(models_dir))
    monkeypatch.setenv("INFERENCE_BACKEND", "mock")
    monkeypatch.setenv("ENABLE_CHAT_PHASE15", "false")
    monkeypatch.setenv("ENABLE_PHASE2_EDIT", "false")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("CSRF_SECRET", "test-secret-key-for-smoke-tests")
    get_settings.cache_clear()

    settings = get_settings()
    settings.ensure_dirs()
    init_db(settings)

    conn = connect(settings)
    try:
        set_credential(conn, "admin", "admin-pass-123")
        set_credential(conn, "user", "user-pass-123")
    finally:
        conn.close()

    app = create_app()
    yield app, settings
    get_settings.cache_clear()


def _login_user(client: TestClient, passcode: str = "user-pass-123") -> str:
    r = client.get("/api/auth/csrf")
    assert r.status_code == 200
    pre_csrf = r.json()["csrf_token"]
    lr = client.post(
        "/api/auth/login",
        json={"passcode": passcode},
        headers={"X-CSRF-Token": pre_csrf},
    )
    assert lr.status_code == 200, lr.text
    return lr.json()["csrf_token"]


def _login_admin(client: TestClient, password: str = "admin-pass-123") -> str:
    r = client.get("/api/auth/csrf")
    assert r.status_code == 200
    pre_csrf = r.json()["csrf_token"]
    lr = client.post(
        "/api/auth/admin/login",
        json={"password": password},
        headers={"X-CSRF-Token": pre_csrf},
    )
    assert lr.status_code == 200, lr.text
    return lr.json()["csrf_token"]


def test_full_mock_lifecycle_and_isolation(studio):
    app, settings = studio
    client_a = TestClient(app)
    client_b = TestClient(app)

    # 1. Health & auth gate
    h = client_a.get("/api/health")
    assert h.status_code == 200
    assert h.json()["mock_mode"] is True
    assert client_a.get("/api/jobs").status_code == 401

    # 2. Login user A & submit job
    csrf_a = _login_user(client_a)
    jr = client_a.post(
        "/api/jobs",
        json={"prompt": "a cozy cabin in the snow", "width": 512, "height": 512, "steps": 2},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert jr.status_code == 201, jr.text
    job_id = jr.json()["id"]
    assert jr.json()["status"] == "QUEUED"

    # 3. Cross-session isolation: user B cannot see user A's job
    csrf_b = _login_user(client_b)
    assert client_b.get(f"/api/jobs/{job_id}").status_code == 404
    assert client_b.delete(f"/api/jobs/{job_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 404

    # 4. Worker processes job with mock backend
    worked = run_once(settings, MockInferenceBackend(step_delay_sec=0.0))
    assert worked is True

    detail = client_a.get(f"/api/jobs/{job_id}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "SUCCEEDED"

    # 5. Output & thumb download with hardened headers
    out = client_a.get(f"/api/jobs/{job_id}/output?download=1")
    assert out.status_code == 200
    assert out.headers["x-content-type-options"] == "nosniff"
    assert out.headers["cache-control"] == "no-store"
    assert out.content.startswith(b"\x89PNG")

    thumb = client_a.get(f"/api/jobs/{job_id}/thumb")
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/webp"

    # 6. Delete job scrubs files
    dr = client_a.delete(f"/api/jobs/{job_id}", headers={"X-CSRF-Token": csrf_a})
    assert dr.status_code == 200
    assert client_a.get(f"/api/jobs/{job_id}").status_code == 404
    assert not (settings.outputs_dir / f"{job_id}.png").exists()
    assert not (settings.thumbs_dir / f"{job_id}.webp").exists()


def test_cancel_queued_job_and_upload_validator(studio):
    app, _settings = studio
    client = TestClient(app)
    csrf = _login_user(client)

    jr = client.post(
        "/api/jobs",
        json={"prompt": "cancel me", "width": 512, "height": 512, "steps": 2},
        headers={"X-CSRF-Token": csrf},
    )
    job_id = jr.json()["id"]
    cr = client.post(f"/api/jobs/{job_id}/cancel", headers={"X-CSRF-Token": csrf})
    assert cr.status_code == 200
    assert cr.json()["status"] == "CANCELLED"

    # Valid PNG upload
    buf = io.BytesIO()
    Image.new("RGB", (128, 128), (10, 20, 30)).save(buf, format="PNG")
    ok = client.post(
        "/api/jobs/validate-upload",
        files={"file": ("test.png", buf.getvalue(), "image/png")},
        headers={"X-CSRF-Token": csrf},
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True

    # Invalid bytes rejected
    bad = client.post(
        "/api/jobs/validate-upload",
        files={"file": ("bad.png", b"not-an-image", "image/png")},
        headers={"X-CSRF-Token": csrf},
    )
    assert bad.status_code in (415, 422)


def test_admin_stepup_and_invite_flow(studio):
    app, _settings = studio
    admin = TestClient(app)
    csrf = _login_admin(admin)

    # Blocked before step-up
    r_denied = admin.post(
        "/api/admin/invites",
        json={"label": "guest-1", "max_uses": 1},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_denied.status_code == 403
    assert r_denied.json()["error"]["code"] == "ADMIN_STEPUP_REQUIRED"

    # Step-up succeeds
    su = admin.post(
        "/api/admin/step-up",
        json={"password": "admin-pass-123"},
        headers={"X-CSRF-Token": csrf},
    )
    assert su.status_code == 200

    # Create invite & backup DB
    inv = admin.post(
        "/api/admin/invites",
        json={"label": "phone-lan", "max_uses": 1},
        headers={"X-CSRF-Token": csrf},
    )
    assert inv.status_code == 201
    invite_code = inv.json()["code"]

    bk = admin.post("/api/admin/db/backup", headers={"X-CSRF-Token": csrf})
    assert bk.status_code == 201

    # Guest logs in using invite code
    guest = TestClient(app)
    gcsrf = guest.get("/api/auth/csrf").json()["csrf_token"]
    gl = guest.post(
        "/api/auth/login",
        json={"invite_code": invite_code},
        headers={"X-CSRF-Token": gcsrf},
    )
    assert gl.status_code == 200


def test_comfyui_qwen21_workflow_graph(studio):
    from app.worker.backends.base import JobRequest
    from app.worker.backends.comfyui_backend import ComfyUIBackend

    _app, settings = studio
    backend = ComfyUIBackend(settings)
    wf = backend._build_workflow(
        JobRequest(
            job_id="abc123",
            task_type="txt2img",
            model_id="qwen_image_2_1_turbo_t2i",
            prompt="a lantern at night",
            negative_prompt="blurry",
            width=1024,
            height=1024,
            steps=8,
            cfg=1.0,
            seed=42,
        )
    )
    assert wf["2"]["class_type"] == "QwenImage21Cache"
    assert wf["5"]["class_type"] == "TextEncodeQwenImage21"
    assert wf["5"]["inputs"]["prompt"] == "a lantern at night"
    assert wf["5"]["inputs"]["negative_prompt"] == "blurry"
    assert wf["6"]["inputs"]["positive"] == ["5", 0]
    assert wf["6"]["inputs"]["negative"] == ["5", 1]
    assert wf["6"]["inputs"]["latent_image"] == ["5", 2]


def test_chat_phase15_and_gpu_switch(studio):
    app, settings = studio
    a = TestClient(app)
    b = TestClient(app)
    csrf_a = _login_user(a)
    csrf_b = _login_user(b)

    st = a.get("/api/chat/status")
    assert st.status_code == 200
    assert st.json()["gpu_mode"] == "IMAGE"

    r = a.post(
        "/api/chat",
        json={"message": "hello qwen4", "reasoning": True},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert r.status_code == 200, r.text
    assert r.json()["gpu_mode"] == "CHAT"
    assert "MOCK CHAT" in r.json()["reply"]

    # Session isolation: user B sees empty chat history
    assert b.get("/api/chat").json()["messages"] == []
    assert len(a.get("/api/chat").json()["messages"]) == 2

    # Queuing and running an image job switches GPU mode back to IMAGE
    jr = a.post(
        "/api/jobs",
        json={"prompt": "back to image mode", "width": 512, "height": 512, "steps": 1},
        headers={"X-CSRF-Token": csrf_a},
    )
    assert jr.status_code == 201
    assert run_once(settings, MockInferenceBackend(step_delay_sec=0.0)) is True
    assert a.get("/api/chat/status").json()["gpu_mode"] == "IMAGE"

    # Clear chat history
    assert a.delete("/api/chat", headers={"X-CSRF-Token": csrf_a}).status_code == 200
    assert a.get("/api/chat").json()["messages"] == []


def test_phase2_edit_upload_gate(studio, monkeypatch: pytest.MonkeyPatch):
    app, settings = studio
    client = TestClient(app)
    csrf = _login_user(client)

    buf = io.BytesIO()
    Image.new("RGB", (256, 256), (40, 80, 120)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    # Disabled by default
    r_off = client.post(
        "/api/jobs/edit",
        data={"prompt": "make it sunset"},
        files={"file": ("in.png", png_bytes, "image/png")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_off.status_code == 403

    # Enabled queues an img2img job with sanitized input
    monkeypatch.setenv("ENABLE_PHASE2_EDIT", "true")
    get_settings.cache_clear()
    r_on = client.post(
        "/api/jobs/edit",
        data={"prompt": "make it sunset"},
        files={"file": ("in.png", png_bytes, "image/png")},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_on.status_code == 201, r_on.text
    assert r_on.json()["task_type"] == "img2img"
    assert r_on.json()["model_id"] == "qwen_image_2_1_turbo_edit"
    get_settings.cache_clear()


def test_input_min_max_boundaries(studio):
    app, _settings = studio
    client = TestClient(app)
    csrf = _login_user(client)
    hdr = {"X-CSRF-Token": csrf}

    # Chat boundaries (1..4000 chars)
    assert client.post("/api/chat", json={"message": ""}, headers=hdr).status_code == 422
    assert client.post("/api/chat", json={"message": "   "}, headers=hdr).status_code == 422
    assert client.post("/api/chat", json={"message": "x" * 4001}, headers=hdr).status_code == 422
    assert client.post("/api/chat", json={"message": "a"}, headers=hdr).status_code == 200
    assert client.post("/api/chat", json={"message": "x" * 4000}, headers=hdr).status_code == 200

    # Image & upload boundaries
    assert client.post("/api/jobs", json={"prompt": ""}, headers=hdr).status_code == 422
    assert client.post("/api/jobs", json={"prompt": "p" * 2001}, headers=hdr).status_code == 422
    assert client.post("/api/jobs", json={"prompt": "ok", "width": 255}, headers=hdr).status_code == 422
    assert client.post("/api/jobs", json={"prompt": "ok", "width": 2049}, headers=hdr).status_code == 422
    assert client.post("/api/jobs", json={"prompt": "ok", "steps": 0}, headers=hdr).status_code == 422
    assert client.post("/api/jobs", json={"prompt": "ok", "steps": 51}, headers=hdr).status_code == 422
    buf = io.BytesIO()
    Image.new("RGB", (32, 32)).save(buf, format="PNG")
    assert client.post(
        "/api/jobs/validate-upload",
        files={"file": ("small.png", buf.getvalue(), "image/png")},
        headers=hdr,
    ).status_code == 422


def test_chat_sse_streaming(studio):
    app, _settings = studio
    client = TestClient(app)
    csrf = _login_user(client)
    r = client.post(
        "/api/chat/stream",
        json={"message": "stream test", "reasoning": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    assert '"delta":' in r.text
    assert '"done": true' in r.text
    hist = client.get("/api/chat").json()["messages"]
    assert len(hist) == 2 and "MOCK CHAT" in hist[1]["content"]


def test_chatgpt_features_conversations_extract_regenerate_and_attach(studio):
    app, _settings = studio
    client = TestClient(app)
    csrf = _login_user(client)
    hdr = {"X-CSRF-Token": csrf}

    # 1. Create conversation + system prompt + rename
    conv = client.post(
        "/api/chat/conversations",
        json={"title": "Initial", "system_prompt": "Be concise"},
        headers=hdr,
    )
    assert conv.status_code == 200
    cid = conv.json()["id"]
    upd = client.patch(f"/api/chat/conversations/{cid}", json={"title": "Renamed Chat"}, headers=hdr)
    assert upd.status_code == 200 and upd.json()["title"] == "Renamed Chat"

    # 2. Extract text file attachment
    ext = client.post(
        "/api/chat/extract-file",
        files={"file": ("notes.md", b"# Hello\nThis is test content.", "text/markdown")},
        headers=hdr,
    )
    assert ext.status_code == 200
    assert "Hello" in ext.json()["text"]

    # 3. Stream with reasoning + attachment + regenerate
    s1 = client.post(
        "/api/chat/stream",
        json={
            "message": "Summarize this",
            "reasoning": True,
            "conversation_id": cid,
            "attachment_name": "notes.md",
            "attachment_text": ext.json()["text"],
        },
        headers=hdr,
    )
    assert s1.status_code == 200
    assert '"reasoning":' in s1.text and '"delta":' in s1.text

    s2 = client.post(
        "/api/chat/stream",
        json={"regenerate": True, "reasoning": False, "conversation_id": cid},
        headers=hdr,
    )
    assert s2.status_code == 200
    msgs = client.get(f"/api/chat?conversation_id={cid}").json()["messages"]
    assert len(msgs) == 2  # regenerate replaced assistant turn

    # 4. Attach image job to conversation & delete conversation
    att = client.post(
        "/api/chat/attach-job",
        json={"conversation_id": cid, "prompt": "a cat", "job_id": "deadbeef1234", "label": "Generated image"},
        headers=hdr,
    )
    assert att.status_code == 200
    assert client.delete(f"/api/chat/conversations/{cid}", headers=hdr).status_code == 200
    assert client.get("/api/chat/conversations").json()["conversations"] == []


def test_memory_fts5_private_redaction_and_ssrf_guard(studio):
    from app.web_tools import is_safe_public_url

    app, _settings = studio
    client = TestClient(app)
    csrf = _login_user(client)
    hdr = {"X-CSRF-Token": csrf}

    # SSRF guard blocks loopback & LAN private IPs
    assert is_safe_public_url("http://127.0.0.1:8188/prompt")[0] is False
    assert is_safe_public_url("http://192.168.1.192:8443")[0] is False
    assert is_safe_public_url("file:///C:/Windows/win.ini")[0] is False

    # Create memory with <private> block stripped
    m = client.post(
        "/api/memory",
        json={
            "title": "GPU Hardware",
            "facts": "Uses RTX 5070 12GB <private>secret-key-123</private> on Windows 11",
            "category": "fact",
            "pinned": True,
        },
        headers=hdr,
    )
    assert m.status_code == 200, m.text
    mid = m.json()["id"]
    assert "secret-key-123" not in m.json()["facts"]
    assert "[redacted]" in m.json()["facts"]

    # FTS5 search finds it
    hits = client.get("/api/memory?q=RTX+5070").json()["memories"]
    assert any(h["id"] == mid for h in hits)

    # /remember in chat persists automatically
    r = client.post(
        "/api/chat",
        json={"message": "/remember Favorite coffee is bac xiu", "use_memory": True},
        headers=hdr,
    )
    assert r.status_code == 200
    assert r.json()["memory_saved"] is not None
    assert client.delete(f"/api/memory/{mid}", headers=hdr).status_code == 200


def test_auto_web_and_browser_use_suggestion():
    from app.web_tools import _looks_incomplete, parse_planned_queries, should_auto_web

    assert should_auto_web("hi") is False
    assert should_auto_web("/remember my cat is Miu") is False
    assert should_auto_web("What is the latest Python release?") is True
    assert _looks_incomplete("Please enable JavaScript to continue.") is True
    assert _looks_incomplete("short") is True
    assert _looks_incomplete("A" * 260) is False
    assert parse_planned_queries("NONE") == []
    assert parse_planned_queries("1. RTX 5070 ComfyUI benchmark\n2. Qwen-Image 2.1 VRAM") == [
        "RTX 5070 ComfyUI benchmark",
        "Qwen-Image 2.1 VRAM",
    ]


def test_user_isolation_memory_and_chat_history(studio):
    app, _settings = studio
    admin_pc = TestClient(app)
    admin_phone = TestClient(app)
    invite_client = TestClient(app)
    passcode_client = TestClient(app)

    csrf_a1 = _login_admin(admin_pc)
    hdr_a1 = {"X-CSRF-Token": csrf_a1}

    # Admin creates an invite + saves private memory & chat
    assert admin_pc.post("/api/admin/step-up", json={"password": "admin-pass-123"}, headers=hdr_a1).status_code == 200
    inv_code = admin_pc.post(
        "/api/admin/invites",
        json={"label": "friend-1", "max_uses": 2},
        headers=hdr_a1,
    ).json()["code"]

    am = admin_pc.post(
        "/api/memory",
        json={"title": "Admin Secret", "facts": "Admin prefers dark theme", "pinned": True},
        headers=hdr_a1,
    )
    assert am.status_code == 200
    admin_mem_id = am.json()["id"]
    ac = admin_pc.post("/api/chat", json={"message": "Admin private chat"}, headers=hdr_a1)
    assert ac.status_code == 200

    # Admin logging in from a second device (phone) shares Admin's own memory & conversations
    _login_admin(admin_phone)
    assert any(m["id"] == admin_mem_id for m in admin_phone.get("/api/memory").json()["memories"])
    assert len(admin_phone.get("/api/chat/conversations").json()["conversations"]) == 1

    # Invite user logs in -> sees ZERO of Admin's memory or chat, cannot delete Admin's memory
    g_pre = invite_client.get("/api/auth/csrf").json()["csrf_token"]
    g_csrf = invite_client.post(
        "/api/auth/login", json={"invite_code": inv_code}, headers={"X-CSRF-Token": g_pre}
    ).json()["csrf_token"]
    hdr_g = {"X-CSRF-Token": g_csrf}
    assert invite_client.get("/api/memory").json()["memories"] == []
    assert invite_client.get("/api/chat/conversations").json()["conversations"] == []
    assert invite_client.delete(f"/api/memory/{admin_mem_id}", headers=hdr_g).status_code == 404

    # Invite user creates own memory -> Admin does NOT see it
    gm = invite_client.post(
        "/api/memory",
        json={"title": "Guest Pref", "facts": "Guest likes green tea", "pinned": True},
        headers=hdr_g,
    )
    assert gm.status_code == 200
    assert all(m["id"] != gm.json()["id"] for m in admin_pc.get("/api/memory").json()["memories"])

    # Shared passcode user sees neither Admin nor Invite data
    _login_user(passcode_client)
    assert passcode_client.get("/api/memory").json()["memories"] == []
    assert passcode_client.get("/api/chat/conversations").json()["conversations"] == []
