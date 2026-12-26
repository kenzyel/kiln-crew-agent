import os
import re
import subprocess
import tempfile
import time
import secrets
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[3]
if not (root / "apps/desktop/dist/index.html").exists():
    raise RuntimeError("Build the desktop frontend before testing")
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    token = secrets.token_hex(32)
    import socket

    api_port=int(os.getenv("KILN_TEST_PORT","8765"))
    ui_port=int(os.getenv("KILN_TEST_UI_PORT","1437"))
    api_url=f"http://127.0.0.1:{api_port}"
    ui_url=f"http://127.0.0.1:{ui_port}"
    for port in (api_port, ui_port):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    packaged = os.getenv("KILN_TEST_RUNTIME")
    runtime = Path(packaged).resolve(strict=True) if packaged else root / "backend"
    executable = runtime / ("python.exe" if packaged else ".venv/Scripts/python.exe")
    backend = subprocess.Popen(
        [
            executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--port",
            str(api_port),
        ],
        cwd=runtime,
        env=dict(os.environ, KILN_DATA_DIR=tmp, KILN_CORS_ORIGINS=f'["{ui_url}"]', KILN_API_TOKEN=token),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    web = subprocess.Popen(
        [
            "node",
            "node_modules/vite/bin/vite.js",
            "preview",
            "--host",
            "127.0.0.1",
            "--port",
            str(ui_port),
            "--strictPort",
        ],
        cwd=root / "apps/desktop",
        stdout=subprocess.DEVNULL,
    )
    try:
        for i in range(45):
            assert backend.poll() is None and web.poll() is None
            try:
                urlopen(api_url+"/api/v1/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise TimeoutError("Backend unavailable")
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route(
            "http://127.0.0.1:8765/**",
            lambda route: route.continue_(
                url=route.request.url.replace("http://127.0.0.1:8765/",api_url+"/",1),
                headers={**route.request.headers, "x-kiln-token": token}
            ),
        )
        page.goto(ui_url)
        if os.getenv("KILN_MODEL_BUTTONS"):
            import json
            page.evaluate("localStorage.setItem('kiln.setup.v4','done')")
            page.reload()
            verified=[]
            for screen in [23,43,46]:
                page.evaluate("i=>location.hash='p'+i",screen)
                page.locator(f"#prism[data-page='{screen}']").wait_for()
                refresh=page.get_by_role("button",name="Refresh",exact=True).first
                with page.expect_response(lambda r:"/api/v1/models" in r.url and r.request.method=="GET") as reply:
                    refresh.click()
                assert reply.value.ok
                verified.append([screen,"Refresh"])
                refresh.wait_for()
                if screen==46:
                    continue
                choices=page.get_by_role("button",name="Set as Default",exact=True)
                choices.first.wait_for()
                names=page.get_by_role("button",name=re.compile("^(Set as Default|Default Active)$")).evaluate_all("bs=>bs.sort((a,b)=>Number(a.disabled)-Number(b.disabled)).map(b=>b.parentElement.querySelector('span').innerText.trim())")
                for name in names:
                    row=page.locator("div").filter(has=page.get_by_text(name,exact=True)).filter(has=choices).last
                    with page.expect_response(lambda r:r.url.endswith("/settings") and r.request.method=="PATCH") as patch:
                        row.get_by_role("button",name="Set as Default",exact=True).click()
                    assert patch.value.ok
                    settings=page.request.get(api_url+"/api/v1/settings",headers={"x-kiln-token":token}).json()
                    assert settings["default_model"]==name
                    verified.append([screen,"Set as Default"])
            assert not errors,errors
            (root/"apps/desktop/src-tauri/target/model-clicks-v6.json").write_text(json.dumps(verified))
            print(verified)
            browser.close()
            raise SystemExit(0)
        if os.getenv("KILN_VISUAL"):
            from prism_visual import compare
            if os.getenv("KILN_INVENTORY"):
                from studio_inventory import compare
            if os.getenv("KILN_BUTTONS"):
                from prism_buttons import audit as compare
            if os.getenv("KILN_INTERACTIONS"):
                from prism_interactions import sweep as compare
            url=api_url+"/api/v1/"
            auth={"x-kiln-token":token}
            agents=page.request.get(url+"agents",headers=auth).json()
            manager=next(a["id"] for a in agents if a["name"]=="manager")
            members=[manager]+[a["id"] for a in agents if a["enabled"] and a["id"]!=manager][:4]
            for name in ["kiln-core","atlas","orbit-web"]:
                project_dir=Path(tmp)/name
                project_dir.mkdir()
                (project_dir/"main.py").write_text("print('Kiln')")
                response=page.request.post(url+"projects",headers=auth,data={
                    "name":name,"root_path":str(project_dir),"local_only":True})
                assert response.ok,response.text()
            project=response.json()
            for title in ["Dokumentasi","Brand Lab","Riset model","Atlas Mobile","Kiln Core","Orbit Studio"]:
                response=page.request.post(url+"conversations",headers=auth,data={
                    "title":title,"project_id":project["id"] if title in ("Brand Lab","Orbit Studio") else None,
                    "member_ids":members})
                assert response.ok,response.text()
            page.evaluate("(id)=>localStorage.setItem('kiln.conversation',id)",response.json()["id"])
            if os.getenv("KILN_GROUP_ACTIONS"):
                from group_actions import verify
                verify(page,url,auth)
                assert not errors,errors
            else:
                compare(page, browser, root, errors)
            browser.close()
            raise SystemExit(0)
        button = lambda label: page.get_by_role("button", name=label, exact=True)
        def navigate(label):
            target = {"Chat":"Percakapan","Models":"Model Hub","Settings":"Pengaturan",
                      "Workspace":"Ruang kode","Projects":"Proyek","Agents":"Direktori agen",
                      "Tasks":"Tugas & proses","Monitor":"Pemakaian"}.get(label,label)
            page.keyboard.press("Control+k")
            dialog=page.get_by_role("dialog")
            dialog.get_by_role("button",name=target,exact=True).first.click()
            dialog.wait_for(state="hidden")
        for choice in ("Lokal dengan Ollama", "Cloud atau hibrida"):
            button(choice).click()
            button("Kembali").click()
        button("Lewati penyiapan").click()
        for team, count in [("Studio desain",2),("Tim aplikasi",3),("Riset",2)]:
            navigate("Grup kosong")
            button("Pilih tim "+team).click()
            page.get_by_label("Nama grup").wait_for()
            assert page.locator('input[name="members"]:checked').count()==count, team
            button("Batal").click()
            page.locator("#prism[data-page='0']").wait_for()
        for name in ["Alpha", "Beta"]:
            button("+ Grup").click()
            page.get_by_label("Nama grup").fill(name)
            if name == "Beta" and os.getenv("KILN_TEST_LOCAL_MODEL"):
                page.locator('input[name="member"]').nth(0).check()
                page.locator('input[name="member"]').nth(1).check()
            button("Buat grup").click()
            page.get_by_role("heading", name=name, exact=True).wait_for()
        if model := os.environ.get("KILN_TEST_LOCAL_MODEL"):
            navigate("Penugasan model")
            page.get_by_label("Model lokal",exact=True).select_option(model)
            button("Simpan penugasan").click()
            page.get_by_text("Penugasan tersimpan.",exact=True).wait_for()
            listing=page.request.get(api_url+"/api/v1/conversations",headers={"x-kiln-token":token}).json()
            assert next(c for c in listing if c["title"]=="Beta")["default_model_name"]==model
            page.locator("main").get_by_role("button",name="Agen",exact=True).click()
            target_agent=page.get_by_label("Agen tujuan").input_value()
            page.get_by_label("Model lokal",exact=True).select_option(model)
            button("Simpan penugasan").click()
            page.get_by_text("Penugasan tersimpan.",exact=True).wait_for()
            agents_now=page.request.get(api_url+"/api/v1/agents",headers={"x-kiln-token":token}).json()
            assert next(a for a in agents_now if a["id"]==target_agent)["model_preferences"][0]["model_name"]==model
            page.locator("main").get_by_role("button",name="Grup",exact=True).click()
            assert page.get_by_label("Grup tujuan").is_visible()
            assert page.get_by_label("Model lokal",exact=True).input_value()==model
            navigate("Uji percakapan")
            page.get_by_label("Model lokal",exact=True).select_option(model)
            page.get_by_label("Pesan uji").fill("Reply briefly with a greeting.")
            button("Kirim").click()
            page.locator("main .line small").filter(has_text="token keluar").wait_for(timeout=90000)
            assert page.locator("main .line p").inner_text().strip()
            navigate("Chat")
            page.get_by_label("Local model", exact=True).select_option(model)
            prompt = "KilnArithmeticCheck What is 2 plus 2? Answer using digits."
            page.get_by_label("Message prompt").fill(prompt)
            button("Send").click()
            answer = page.locator("article[id^=message-]").nth(1)
            answer.get_by_text(re.compile(r"\b4\b")).first.wait_for(timeout=90000)
            page.reload()
            answer.get_by_text(re.compile(r"\b4\b")).first.wait_for()
            assert page.locator(".chat-thread .message-avatar").count()>=2
            listing=page.request.get(api_url+"/api/v1/conversations",headers={"x-kiln-token":token}).json()
            assert "4" in next(c["last_message"] for c in listing if c["title"]=="Beta")
            assert not next(c["last_message"] for c in listing if c["title"]=="Alpha")
            page.locator("#group-sidebar .chat-options summary").click()
            button("Chat baru").wait_for()
            page.locator("#group-sidebar .chat-options summary").click()
            page.screenshot(path=root/"apps/desktop/src-tauri/target/chat-ollama.png",animations="disabled")
            button("Tugas").first.click()
            page.locator("#prism[data-page='4']").wait_for()
            navigate("Chat")
            button("Grup / Alpha").click()
            page.get_by_role("heading", name="Alpha", exact=True).wait_for()
            assert not page.locator("article[id^=message-]").count()
            page.keyboard.press("Control+k")
            palette = page.get_by_role("dialog")
            palette.locator("input").fill("KilnArithmeticCheck")
            palette.get_by_role("button").filter(has_text="KilnArithmeticCheck").first.click()
            page.get_by_role("heading", name="Beta", exact=True).wait_for()
            page.locator("article[id^=message-]:focus").wait_for()
            navigate("Benchmark")
            row = page.get_by_text(model, exact=True).first.locator("../../..")
            row.get_by_role("button", name="Benchmark 3 putaran").click()
            row.get_by_text(re.compile("^structured / Lulus 3 dari 3")).wait_for(timeout=90000)
            row.get_by_label("Kemampuan wajib").select_option("structured")
            row.get_by_role("button", name="Tetapkan ke Beta").click()
            row.get_by_text("Model tersimpan untuk Beta").wait_for(timeout=30000)
            navigate("Chat")
            page.get_by_label("Message prompt").fill(
                "@api-engineer @automation-tester Give a one-line Python function add(a,b) returning the sum. No tools."
            )
            with page.expect_response(lambda r: r.url.endswith("/orchestrate") and r.request.method == "POST") as res:
                button("Send").click()
            detail = res.value.json()["workflow"]
            endpoint = api_url+"/api/v1/workflows/" + detail["id"]
            last_state = None
            for _ in range(250):
                detail = page.request.get(endpoint, headers={"x-kiln-token": token}).json()
                state = (detail["status"],[t["status"] for t in detail["tasks"]])
                if state!=last_state:
                    print("workflow",state,flush=True)
                    last_state=state
                if detail["status"] in ("failed", "completed", "paused"):
                    break
                time.sleep(1)
            assert detail["status"] == "completed", (detail["status"],detail.get("error"),[(t["status"],t.get("error")) for t in detail["tasks"]])
            assert len(detail["tasks"]) == 2 and all(t["status"] == "completed" for t in detail["tasks"])
            assert detail["final_report_message_id"] and len(detail["agent_messages"]) >= 2
            navigate("Tasks")
            button("Tinjau").first.click()
            page.get_by_text("Status　completed",exact=True).wait_for()
            button("Semua tugas").click()
            button("Riwayat").click()
            button("Laporan").first.click()
            page.locator("#prism[data-page='28'] pre").wait_for()
            navigate("Notifikasi")
            button("Tandai semua dibaca").click()
            page.get_by_text("Sudah dibaca",exact=True).first.wait_for()
            navigate("Log audit")
            with page.expect_download() as capture:
                button("Ekspor log").click()
            import json
            audit_rows=json.loads(capture.value.path().read_text(encoding="utf8"))
            assert any(row["id"]==detail["id"] for row in audit_rows)
            assert token not in json.dumps(audit_rows)
            navigate("Notifikasi")
            page.get_by_text("Sudah dibaca",exact=True).first.wait_for()
            assert button("Tandai semua dibaca").is_disabled()
            navigate("Jaringan agen")
            page.get_by_text("Semua pesan", exact=True).wait_for()
            assert page.locator("svg line").count() >= 2
            page.locator("button.absolute[aria-pressed=false]").first.click()
            page.get_by_text("Semua pesan", exact=True).wait_for(state="hidden")
            navigate("Chat")
        page.locator(".prism-composer").get_by_role("button",name="Pusat lampiran",exact=True).click()
        page.get_by_label("Berkas teks lokal").set_input_files(
            {"name": "source.txt", "mimeType": "text/plain", "buffer": b"sample content"}
        )
        button("Masukkan ke draf").click()
        page.get_by_role("dialog").wait_for(state="hidden")
        assert "sample content" in page.get_by_label("Message prompt").input_value()
        page.get_by_label("Message prompt").fill("Beta draft")
        button("Grup / Alpha").click()
        assert page.get_by_label("Message prompt").input_value() == ""
        button("Grup / Beta").click()
        assert page.get_by_label("Message prompt").input_value() == "Beta draft"
        page.reload()
        page.get_by_role("heading", name="Beta", exact=True).wait_for()
        button("Info Alpha").click()
        page.get_by_label("Nama grup").fill("Gamma")
        page.get_by_label("Memori grup").fill("Isolated note")
        page.get_by_label("Batas langkah per proses").fill("7")
        button("Simpan").click()
        button("Info Gamma").click()
        assert page.get_by_label("Memori grup").input_value() == "Isolated note"
        assert page.get_by_label("Batas langkah per proses").input_value() == "7"
        button("Arsipkan").click()
        page.get_by_role("dialog").wait_for(state="hidden")
        button("Arsip grup").click()
        button("Info Gamma").click()
        button("Pulihkan").click()
        page.get_by_role("dialog").wait_for(state="hidden")
        button("Kembali ke grup aktif").click()
        button("Grup / Gamma").wait_for()
        for tab in [
            "Projects",
            "Agents",
            "Tasks",
            "Models",
            "Settings",
            "Workspace",
            "Monitor",
            "Integrasi",
            "Personalisasi",
            "Chat",
        ]:
            navigate(tab)
            if tab == "Projects":
                folder = Path(tmp) / "test_project"
                folder.mkdir()
                def git(*args):
                    return subprocess.check_output(["git", *args], cwd=folder, text=True).strip()
                git("init", "-q")
                git("config", "user.name", "Kiln QA")
                git("config", "user.email", "qa@example.invalid")
                git("config", "commit.gpgSign", "false")
                git("config", "core.hooksPath", ".git/disabled-hooks")
                (folder / "pytest.ini").write_text("[pytest]\n")
                (folder / "test_patch.py").write_text(
                    "from pathlib import Path\ndef test_text():\n"
                    "    assert Path('hello.txt').read_text() == 'hello approved'\n"
                )
                (folder / ".gitignore").write_text(".pytest_cache/\n__pycache__/\n")
                (folder / "hello.txt").write_text("hello")
                if packaged:
                    # Use project dependencies just as a user project with a local venv would.
                    subprocess.run(["uv", "venv", "--offline", "--python", "3.12", ".venv"],
                                   cwd=folder, check=True)
                    subprocess.run(["uv", "pip", "install", "--offline", "--python",
                                    ".venv/Scripts/python.exe", "pytest"], cwd=folder, check=True)
                    with (folder / ".gitignore").open("a") as ignore:
                        ignore.write(".venv/\n")
                git("add", ".")
                git("commit", "-q", "-m", "Fixture")
                page.get_by_role("button",name=re.compile("buat proyek")).click()
                page.locator("main input[name=name]").fill("Test Project")
                page.locator("main input[name=path]").fill(str(folder))
                assert page.locator("main input[name=local]").is_checked()
                page.locator("main").get_by_role("button",name="Buka proyek",exact=True).click()
                page.get_by_role("heading",name="Test Project",exact=True).wait_for()
            if tab == "Workspace":
                button("hello.txt").click()
                editor = page.locator(".cm-content")
                editor.wait_for()
                page.locator(".cm-line").filter(has_text="hello").first.wait_for()
                editor.click()
                editor.press("Control+a")
                assert page.evaluate("String(window.getSelection())")=="hello"
                page.keyboard.insert_text("hello approved")
                assert editor.inner_text().strip()=="hello approved",editor.inner_text()
                page.get_by_role("tab",name="Terminal",exact=True).click()
                page.locator("#prism[data-page='19']").wait_for()
                page.get_by_role("tab",name="Ruang kode",exact=True).click()
                page.locator("#prism[data-page='3']").wait_for()
                assert editor.inner_text().strip()=="hello approved"
                assert (folder/"hello.txt").read_text()=="hello"
                button("Usulkan patch").click()
                page.locator("article").get_by_role("button", name="Approve", exact=True).wait_for()
                assert (folder / "hello.txt").read_text() == "hello"
                page.locator("article").get_by_role("button", name="Reject", exact=True).click()
                page.locator("article").get_by_role("button", name="Approve", exact=True).wait_for(state="hidden")
                assert (folder / "hello.txt").read_text() == "hello"
                button("Usulkan patch").click()
                page.locator("article").get_by_role("button", name="Approve", exact=True).click()
                page.locator("article").get_by_role("button", name="Approve", exact=True).wait_for(state="hidden")
                for _ in range(50):
                    if (folder / "hello.txt").read_text()=="hello approved": break
                    page.wait_for_timeout(100)
                assert (folder / "hello.txt").read_text() == "hello approved", repr((folder / "hello.txt").read_text())
                page.get_by_role("tab", name="Terminal", exact=True).click()
                page.get_by_label("Terminal command").fill("python --version")
                button("Propose Command").click()
                page.locator("article").get_by_role("button", name="Approve", exact=True).click()
                page.locator("article").get_by_role("button", name="Approve", exact=True).wait_for(state="hidden")
                page.get_by_role("tab", name="Terminal", exact=True).click()
                page.get_by_text(re.compile(r"Python 3\.")).first.wait_for()
                page.get_by_role("tab", name="Hasil tes", exact=True).click()
                button("Run Tests").click()
                page.get_by_text(re.compile(r"1 passed")).first.wait_for(timeout=30000)
                page.get_by_role("tab", name="Git", exact=True).click()
                button("View All Diff").click()
                page.get_by_label("Checkpoint label").fill("Verified patch")
                button("Propose Checkpoint").click()
                approve = page.locator("article").get_by_role("button", name="Approve", exact=True)
                approve.click()
                approve.wait_for(state="hidden")
                assert git("log", "-1", "--pretty=%s") == "kiln-checkpoint: Verified patch"
                assert not git("status", "--porcelain")
                page.get_by_role("tab", name="Riwayat", exact=True).click()
            if tab == "Agents":
                page.get_by_role("button",name=re.compile("Buat agen")).click()
                page.get_by_role("heading",name="Agent Builder",exact=True).wait_for()
                navigate("Uji agen")
                page.get_by_role("tab", name="Test Prompt").click()
                if os.getenv("KILN_TEST_LOCAL_MODEL"):
                    page.locator("#test-model-override").fill(os.environ["KILN_TEST_LOCAL_MODEL"])
                    page.locator("#test-prompt-input").fill("Reply with a short greeting.")
                    button("Run Test").click()
                    page.get_by_text("Model: "+os.environ["KILN_TEST_LOCAL_MODEL"],exact=True).wait_for(timeout=90000)
                    result=page.locator("main pre").last
                    result.wait_for()
                    assert result.inner_text().strip() not in ("","(Empty response)")
                page.get_by_role("tab", name="Run History").click()
            if tab == "Models" and os.getenv("KILN_TEST_PUBLIC_HUB") == "1":
                page.get_by_label("Nama model GGUF").fill("qwen2.5-0.5b")
                button("Cari di Hugging Face").click()
                page.locator("details.break-all summary").first.click(timeout=18000)
                page.get_by_role("button", name="Baca kartu model").first.click()
                page.get_by_role("button", name="Tutup kartu model").first.wait_for(timeout=19000)
                page.locator("details.break-all").get_by_role("button",name="Detail model",exact=True).first.click()
                page.locator("#prism[data-page='40']").wait_for()
                button("Pilih berkas →").first.click()
                page.locator("#prism[data-page='41']").wait_for()
                page.locator("details li button").first.click()
                page.get_by_role("dialog", name="Tinjau unduhan").wait_for(
                    timeout=18000
                )
                page.keyboard.press("Escape")
            if tab == "Integrasi":
                page.get_by_role("heading", name="Penyiapan awal").wait_for()
            if tab == "Monitor":
                navigate("Monitor perangkat")
                page.get_by_text(re.compile("^RAM tersedia")).wait_for()
                button("Jeda pemantauan").click()
                button("Lanjutkan pemantauan").click()
                button("Profil").click()
                page.locator("#prism[data-page='34']").wait_for()
                for panel in [
                    "Persetujuan",
                    "Log audit",
                    "Pusat pemulihan",
                    "Aktivitas agen",
                    "Jaringan agen",
                    "Notifikasi",
                    "Pemakaian",
                ]:
                    navigate(panel)
                    page.get_by_role("heading", name=panel, exact=True).first.wait_for()
                    if panel == "Pusat pemulihan":
                        button("Kurangi konteks").click()
                        page.locator("#prism[data-page='34']").wait_for()
            if tab == "Personalisasi":
                for i,theme in [(2,"Sunset"),(1,"Lagoon"),(0,"Prism")]:
                    page.locator(f'[data-action="theme({i})"]').click()
                    assert page.locator("html").get_attribute("data-theme")==theme
                navigate("Privasi & cadangan")
                with page.expect_download() as download:
                    button("Unduh diagnostik tanpa isi pesan").click()
                import json
                diagnostic = json.loads(download.value.path().read_text())
                assert set(diagnostic) == {"version", "viewport", "theme", "motion", "ollama", "streams"}
                button("Buat cadangan").click()
                button("Pulihkan").first.wait_for()
                navigate("Model & penyedia")
                button("Deteksi lokal").click()
                page.locator("main [role=status]").wait_for()
                button("Atur rute").click()
                page.get_by_label("Mode AI",exact=True).select_option("hybrid")
                page.get_by_label("Fallback cloud",exact=True).check()
                page.get_by_label("Anggaran bulanan (USD)").fill("9")
                button("Simpan").click()
                page.get_by_text("Rute model tersimpan.").wait_for()
                def read_policy():
                    return page.request.get(api_url+"/api/v1/settings",headers={"x-kiln-token":token}).json()
                policy=read_policy()
                assert policy["ai_mode"]=="hybrid" and policy["allow_cloud_fallback"]
                assert policy["monthly_budget_usd"]==9
                button("Tinjau").click()
                button("Tetap lokal").click()
                page.get_by_text("Mode lokal aktif.",exact=False).wait_for()
                assert read_policy()["ai_mode"]=="local" and not read_policy()["allow_cloud_fallback"]
                button("Privasi").click()
                page.get_by_role("heading",name="Cadangan lokal").wait_for()
        for width in [
            1440,
            1261,
            1260,
            1259,
            1101,
            1100,
            1099,
            1001,
            1000,
            999,
            391,
            390,
            389,
        ]:
            page.set_viewport_size({"width": width, "height": 860})
            page.keyboard.press("Control+k")
            page.get_by_role("dialog").wait_for()
            page.keyboard.press("Escape")
            page.get_by_role("dialog").wait_for(state="hidden")
            if width == 390:
                assert not page.get_by_label(
                    "Runtime inspector", exact=True
                ).is_visible()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.set_viewport_size({"width": 1440, "height": 900})
        navigate("Grup baru")
        page.locator("main input[name=name]").fill("Prism Team")
        button("Simpan grup").click()
        page.get_by_role("heading",name="Prism Team",exact=True).wait_for()
        navigate("Edit grup")
        page.locator("main input[name=name]").fill("Prism Updated")
        page.locator("main textarea[name=memory]").fill("Group note")
        page.locator("main input[name=limit]").fill("9")
        button("Simpan grup").click()
        page.get_by_role("heading",name="Prism Updated",exact=True).wait_for()
        navigate("Memori grup")
        assert page.locator("main textarea").input_value()=="Group note"
        assert not page.locator("main").get_by_role("button",name="Memori grup",exact=True).count()
        navigate("Anggaran proses")
        assert page.locator("main input[type=number]").input_value()=="9"
        assert not page.locator("main").get_by_role("button",name="Anggaran proses",exact=True).count()
        navigate("Pusat lampiran")
        picker=page.get_by_label("Berkas teks lokal")
        assert button("Lepaskan").is_disabled()
        picker.set_input_files({"name":"memo.txt","mimeType":"text/plain","buffer":b"Removed draft"})
        button("Lepaskan").click()
        assert picker.input_value()==""
        assert button("Masukkan ke draf").is_disabled()
        page.get_by_label("Berkas teks lokal").set_input_files(
            {"name":"memo.txt","mimeType":"text/plain","buffer":b"Prism test attachment"})
        button("Masukkan ke draf").click()
        assert "Prism test attachment" in page.get_by_label("Message prompt").input_value()
        assert "Removed draft" not in page.get_by_label("Message prompt").input_value()
        navigate("Buka proyek")
        second=Path(tmp)/"second"
        second.mkdir()
        page.locator("main input[name=name]").fill("Second workspace")
        page.locator("main input[name=path]").fill(str(second))
        page.locator("main").get_by_role("button",name="Buka proyek",exact=True).click()
        page.get_by_role("heading",name="Second workspace",exact=True).wait_for()
        navigate("Pencarian global")
        page.get_by_placeholder("Cari layar dan perintah").fill("KilnArithmeticCheck" if model else "Direktori agen")
        page.locator("main .line").first.get_by_role("button",name="Buka").click()
        if model:
            page.locator("article[id^=message-]:focus").wait_for()
        else:
            page.get_by_role("heading",name="Direktori agen").wait_for()
        with socket.socket() as offline:
            offline.bind(("127.0.0.1", 0))
            navigate("Settings")
            page.locator("#ollama-url").fill("http://127.0.0.1:" + str(offline.getsockname()[1]))
            page.locator("#ai-mode").select_option("cloud")
            button("Save Settings").click()
            page.get_by_text("Settings saved.", exact=True).wait_for()
            page.reload()
            navigate("Chat")
            page.locator("#chat-model-select option", has_text="No local models").wait_for(state="attached")
            navigate("Integrasi")
            page.get_by_text(re.compile("^Offline")).first.wait_for()
            page.get_by_text(re.compile("^Mode AI .*cloud")).wait_for()
            navigate("Settings")
            page.locator("#ai-mode").select_option("local")
            page.locator("#ollama-url").fill("http://127.0.0.1:11434")
            button("Save Settings").click()
            page.get_by_text("Settings saved.", exact=True).wait_for()
        assert not errors, errors
        if os.getenv("KILN_TEST_LOCAL_MODEL"):
            (root/"apps/desktop/src-tauri/target/prism-conditional-v6.json").write_text(json.dumps([
                [0,"Send","Balasan Ollama tersimpan di grup yang benar"],
                [19,"Propose Command","Persetujuan dan keluaran versi Python"],
                [24,"Ekspor log","ID proses ada di JSON dan token API tidak ikut"],
                [31,"Run Test","Respons model lokal berisi teks"],
                [48,"Tandai semua dibaca","Status dibaca bertahan saat halaman dibuka lagi"],
                [60,"Lepaskan","Pilihan berkas dikosongkan"],
                [60,"Masukkan ke draf","Draf memuat hanya isi berkas yang dipilih"]
            ]),encoding="utf8")
        print("Edge UI checks passed")
        browser.close()
    finally:
        for proc in (web, backend):
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
