from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import get_settings
from app.db import connect
from app.security.deps import AuthContext, require_session

router = APIRouter(prefix="/api", tags=["models"])


@router.get("/models")
def list_models(_ctx: AuthContext = Depends(require_session)):
    settings = get_settings()
    conn = connect(settings)
    try:
        rows = conn.execute("SELECT * FROM models ORDER BY task_type, id").fetchall()
        art_rows = conn.execute("SELECT * FROM model_artifacts").fetchall()
    finally:
        conn.close()

    artifacts_by_model: dict[str, list[dict]] = {}
    for a in art_rows:
        file_path = settings.models_dir / a["rel_path"]
        artifacts_by_model.setdefault(a["model_id"], []).append(
            {
                "artifact_role": a["artifact_role"],
                "filename": a["filename"],
                "rel_path": a["rel_path"],
                "present": file_path.exists(),
                "sha256": a["sha256"],
                "size_bytes": a["size_bytes"],
                "source_url": a["source_url"],
            }
        )

    items = []
    for r in rows:
        if r["backend"] == "mock" and settings.inference_backend != "mock":
            continue
        arts = artifacts_by_model.get(r["id"], [])
        all_present = True if r["backend"] == "mock" else (len(arts) > 0 and all(x["present"] for x in arts))
        items.append(
            {
                "id": r["id"],
                "display_name": r["display_name"],
                "task_type": r["task_type"],
                "backend": r["backend"],
                "enabled": bool(r["enabled"]),
                "artifacts_ready": all_present,
                "default_steps": r["default_steps"],
                "default_cfg": r["default_cfg"],
                "default_width": r["default_width"],
                "default_height": r["default_height"],
                "notes": r["notes"],
                "artifacts": arts,
            }
        )
    return {"models": items}
