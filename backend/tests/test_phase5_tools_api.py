import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import AppConfig
from app.main import create_app


@pytest.mark.asyncio
async def test_workspace_tools_api_patch_approval_terminal_and_tests(tmp_path: Path) -> None:
    proj_dir = tmp_path / "demo_project"
    proj_dir.mkdir()
    (proj_dir / "hello.py").write_text("x = 1\n", encoding="utf-8")
    (proj_dir / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (proj_dir / "test_demo.py").write_text("def test_ok():\n    assert 2 == 2\n", encoding="utf-8")

    cfg = AppConfig(db_path=str(tmp_path / "tools_api.db"), api_token="tok-5")
    app = create_app(settings=cfg)
    headers = {"X-Kiln-Token": "tok-5"}

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            r_proj = await client.post(
                "/api/v1/projects",
                headers=headers,
                json={"name": "Demo", "root_path": str(proj_dir)},
            )
            assert r_proj.status_code == 201
            project_id = r_proj.json()["id"]

            # 1. File tree & read
            r_tree = await client.get(f"/api/v1/projects/{project_id}/files/tree", headers=headers)
            assert r_tree.status_code == 200
            assert any(n["name"] == "hello.py" for n in r_tree.json())

            r_read = await client.get(
                f"/api/v1/projects/{project_id}/files/content?path=hello.py", headers=headers
            )
            assert r_read.status_code == 200
            sha1 = r_read.json()["sha256"]

            # 2. Propose patch -> disk untouched -> approve -> disk updated + file_changes
            r_prop = await client.post(
                f"/api/v1/projects/{project_id}/patches/propose",
                headers=headers,
                json={
                    "path": "hello.py",
                    "change_type": "modify",
                    "new_content": "x = 2\n",
                    "expected_sha256": sha1,
                },
            )
            assert r_prop.status_code == 201
            approval_id = r_prop.json()["approval"]["id"]
            assert "+x = 2" in r_prop.json()["approval"]["preview_text"]
            assert (proj_dir / "hello.py").read_text(encoding="utf-8") == "x = 1\n"

            r_app = await client.post(f"/api/v1/approvals/{approval_id}/approve", headers=headers)
            assert r_app.status_code == 200
            assert r_app.json()["tool_call"]["status"] == "completed"
            assert (proj_dir / "hello.py").read_text(encoding="utf-8") == "x = 2\n"

            # Double approve rejected with 409
            r_dup = await client.post(f"/api/v1/approvals/{approval_id}/approve", headers=headers)
            assert r_dup.status_code == 409

            r_hist = await client.get(
                f"/api/v1/projects/{project_id}/file-changes", headers=headers
            )
            assert r_hist.status_code == 200
            assert len(r_hist.json()) == 1

            # 3. Direct editor save via PUT
            r_read2 = await client.get(
                f"/api/v1/projects/{project_id}/files/content?path=hello.py", headers=headers
            )
            r_save = await client.put(
                f"/api/v1/projects/{project_id}/files/content",
                headers=headers,
                json={
                    "path": "hello.py",
                    "content": "x = 3\n",
                    "expected_sha256": r_read2.json()["sha256"],
                },
            )
            assert r_save.status_code == 200
            assert (proj_dir / "hello.py").read_text(encoding="utf-8") == "x = 3\n"

            # 4. Terminal propose & approve (with secret redaction)
            cmd = f'"{sys.executable}" -c "print(\'ok sk-secret1234567890\')"'
            r_term = await client.post(
                f"/api/v1/projects/{project_id}/terminal/propose",
                headers=headers,
                json={"command": cmd},
            )
            assert r_term.status_code == 201
            term_ap_id = r_term.json()["approval"]["id"]
            r_term_run = await client.post(
                f"/api/v1/approvals/{term_ap_id}/approve", headers=headers
            )
            assert r_term_run.status_code == 200
            out = r_term_run.json()["tool_call"]["output"]
            assert "sk-secret1234567890" not in out["stdout"]
            assert "[REDACTED]" in out["stdout"]

            # 5. Test detect & run
            r_det = await client.get(f"/api/v1/projects/{project_id}/tests/detect", headers=headers)
            assert r_det.status_code == 200
            runners = r_det.json()
            assert len(runners) == 1
            r_run = await client.post(
                f"/api/v1/projects/{project_id}/tests/run",
                headers=headers,
                json={"runner_id": runners[0]["id"]},
            )
            assert r_run.status_code == 200
            assert r_run.json()["status"] == "passed"
            assert r_run.json()["exit_code"] == 0
