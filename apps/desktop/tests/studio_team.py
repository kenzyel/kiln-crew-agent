"""Opt-in Ollama integration test. Defaults to a disposable backup of the local profile."""

import sqlite3
import os, sys, json, subprocess, tempfile, time, secrets, socket
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[3]
source = Path(os.environ["LOCALAPPDATA"]) / "KilnCrewAgent"
live = "--live" in sys.argv
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    src = sqlite3.connect(
        (source / "kiln.db").as_uri() + "?mode=ro", uri=True, isolation_level=None
    )
    (cid,) = src.execute(
        "select id from conversations where title='tes codex'"
    ).fetchone()
    if live:
        assert not src.execute(
            "select id from workflows where status in ('planning','running')"
        ).fetchone()
    dest = (
        source / ("before-team-" + secrets.token_hex(5) + ".db")
        if live
        else Path(tmp) / "kiln.db"
    )
    db = sqlite3.connect(dest)
    src.backup(db)
    assert db.execute("pragma quick_check").fetchone() == ("ok",)
    db.close()
    db = src if live else sqlite3.connect(dest, isolation_level=None)
    api_port, ui_port = 18864, 1496
    token = secrets.token_hex(32)
    api_url = f"http://127.0.0.1:{api_port}"
    ui_url = f"http://127.0.0.1:{ui_port}"
    runtime = (
        Path(os.environ["KILN_TEST_RUNTIME"])
        if "KILN_TEST_RUNTIME" in os.environ
        else root / "backend"
    )
    log = open(root / "apps/desktop/src-tauri/target/team-server.log", "w")
    backend = subprocess.Popen(
        [
            runtime
            / (
                "python.exe"
                if "KILN_TEST_RUNTIME" in os.environ
                else ".venv/Scripts/python.exe"
            ),
            "-m",
            "uvicorn",
            "app.main:app",
            "--no-access-log",
            "--port",
            str(api_port),
        ],
        cwd=runtime,
        env=dict(
            os.environ,
            KILN_DATA_DIR=str(source if live else tmp),
            KILN_CORS_ORIGINS=json.dumps([ui_url]),
            KILN_API_TOKEN=token,
        ),
        stdout=log,
        stderr=log,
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
        for i in range(60):
            try:
                urlopen(api_url + "/api/v1/health", timeout=1).close()
                break
            except OSError:
                time.sleep(0.4)
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1500, "height": 900})
        page.on("pageerror", lambda e: print("ERROR", str(e)))
        page.on(
            "response", lambda r: print(r.status, r.url) if r.status >= 400 else None
        )
        page.route(
            "http://127.0.0.1:8765/**",
            lambda r: r.continue_(
                url=r.request.url.replace("http://127.0.0.1:8765", api_url),
                headers={**r.request.headers, "x-kiln-token": token},
            ),
        )
        page.goto(ui_url)
        page.locator("#p0 .item.group").filter(has_text="tes codex").first.click(
            timeout=9000
        )
        page.wait_for_timeout(600)
        inp = page.locator("#p0 #txt")

        def send(msg):
            inp.fill(msg, timeout=4000)
            with page.expect_response(
                "**/conversations/" + cid + "/orchestrate", timeout=8000
            ) as ev:
                inp.press("Enter")
            v = ev.value.json()
            if not v.get("workflow"):
                raise ValueError(str(v)[:300])
            wid = v["workflow"]["id"]
            print("run", wid, flush=True)
            page.wait_for_timeout(600)
            return wid

        def wait(wid, partial=False):
            for i in range(360):
                st, report = db.execute(
                    "select status,final_report_message_id from workflows where id=?",
                    (wid,),
                ).fetchone()
                rows = db.execute(
                    "select title,status,output_summary,error_json from tasks where workflow_id=? order by task_key",
                    (wid,),
                ).fetchall()
                if (
                    partial
                    and any(r[1] == "completed" for r in rows)
                    and st == "running"
                ):
                    return
                if st not in ["planning", "running"]:
                    for r in rows:
                        print(ascii(r)[:450], flush=True)
                    assert report, st
                    page.locator("#p0 .timeline").get_by_text(
                        "Laporan Manager", exact=False
                    ).last.wait_for(timeout=6000)
                    text = db.execute(
                        "select content from messages where id=?", (report,)
                    ).fetchone()[0]
                    print(st, ascii(text[:350]), flush=True)
                    page.wait_for_function(
                        "t=>document.querySelector('#p0 .timeline').innerText.includes(t)",
                        arg=text[:130],
                        timeout=8000,
                    )
                    assert st == "completed"
                    assert all(r[1] == "completed" for r in rows)
                    return rows
                page.wait_for_timeout(450)
            raise TimeoutError()

        if "--webapp" in sys.argv:
            wid = os.getenv("KILN_RETRY_WEB_RUN")
            if wid:
                (tid,) = db.execute(
                    "select t.id from tasks t join workflows w on w.id=t.workflow_id where w.id=? and w.conversation_id=? and t.task_key='revision' and t.status='failed'",
                    (wid, cid),
                ).fetchone()
                r = page.request.post(
                    api_url + f"/api/v1/workflows/{wid}/tasks/{tid}/retry",
                    headers={"x-kiln-token": token},
                )
                assert r.ok, r.text()
                page.reload()
                page.locator("#p0 #txt").wait_for()
            else:
                wid = send(
                    os.getenv(
                        "KILN_WEB_GOAL",
                        "Buat aplikasi web papan skor dua tim dari nol. Mulai 0:0, klik tombol Merah atau Biru menambah skor masing-masing satu, tombol Reset mengatur keduanya ke nol. Tampilkan angka skor masing-masing di elemen terpisah. Revisi: setelah uji awal tambahkan tombol Undo untuk membatalkan poin terakhir. Uji: cek #red=0; klik #plusRed; cek #red=1; klik #plusBlue; cek #blue=1; klik #reset; cek #red=0; cek #blue=0 || klik #plusRed; klik #plusBlue; klik #undo; cek #red=1; cek #blue=0",
                    )
                )
            page.evaluate("""()=>{window.samples=[];window.timer=setInterval(()=>{
            const p=document.querySelector('#p0 p[data-typing]');
            if(p)window.samples.push(p.textContent.length)},25)}""")
            wait(wid)
            page.wait_for_timeout(2300)
            sizes = page.evaluate("()=>{clearInterval(timer);return samples}")
            print("typing lengths", len(set(sizes)), flush=True)
            assert len(set(sizes)) > 3
            app = (source if live else Path(tmp)) / "artifacts" / wid / "index.html"
            assert app.is_file()
            preview = browser.new_page(viewport={"width": 960, "height": 700})
            preview.goto(app.as_uri())
            frame = preview.frame_locator("iframe")
            if not os.getenv("KILN_WEB_GOAL"):
                for name in ["plusBlue", "plusBlue", "plusRed", "undo"]:
                    frame.locator("#" + name).click(timeout=3000)
                assert frame.locator("#red").inner_text().strip().endswith("0")
                assert frame.locator("#blue").inner_text().strip().endswith("2")
                frame.locator("#reset").click()
                assert frame.locator("#blue").inner_text().strip().endswith("0")
            preview.screenshot(path=str(app.parent / "preview.png"))
            print("APP", app, flush=True)
        elif "--app" in sys.argv:
            wid = send(
                "Buat aplikasi catatan HTML sederhana yang bisa langsung dibuka secara offline. Simpan berkasnya, sediakan tambah dan hapus, penyimpanan lokal, tolak catatan kosong serta duplikat. Uji di browser, minta perbaikan, uji ulang lalu laporkan hasilnya."
            )
            rows = wait(wid)
            app = (source if live else Path(tmp)) / "artifacts" / wid / "index.html"
            assert app.is_file()
            preview = browser.new_page(viewport={"width": 390, "height": 844})
            preview.goto(app.as_uri())

            def save(value):
                preview.locator("textarea").fill(value)
                preview.get_by_text("Simpan", exact=True).click()

            save("   ")
            assert preview.locator("li").count() == 0
            save("Satu")
            save(" Satu ")
            save("<b>Dua</b>")
            preview.reload()
            assert (
                preview.locator("li").count() == 2
                and preview.locator("li b").count() == 0
            )
            preview.locator("li button").first.click()
            preview.reload()
            assert (
                preview.locator("li").count() == 1
                and "<b>Dua</b>" in preview.locator("li").inner_text()
            )
            assert preview.evaluate("document.documentElement.scrollWidth<=innerWidth")
            preview.locator("li button").click()
            preview.reload()
            assert preview.locator("li").count() == 0
            print("Edge real reload + mobile passed", app, flush=True)
        elif "--all" not in sys.argv:
            first = send(
                "Buat desain tombol SIMPAN hijau tua untuk Android, tuliskan kode Kotlin memakai warna tersebut dan tinjau hasilnya."
            )
            inp.fill("Catatan klien")
            wait(first, True)
            assert inp.input_value() == "Catatan klien"
            second = send(
                "Revisi klien: gunakan warna #166534 dan label SIMPAN CATATAN."
            )
            rows = wait(second)
            assert (
                db.execute(
                    "select status from workflows where id=?", (first,)
                ).fetchone()[0]
                == "cancelled"
            )
            assert {"UI Designer", "Mobile Developer", "Code Reviewer"} <= set(
                r[0] for r in rows
            )
            assert all(
                "#166534" in r[2]
                for r in rows
                if r[0] in ["UI Designer", "Mobile Developer"]
            )
        if not set(sys.argv).intersection({"--revision", "--app", "--webapp"}):
            assert (
                len(
                    wait(
                        send(
                            "@all Rancang tombol SIMPAN CATATAN untuk Android dengan kode Kotlin, warna hijau tua #166534 serta penyimpanan lokal. Tinjau dan jelaskan hasilnya."
                        )
                    )
                )
                == 6
            )
    finally:
        web.terminate()
        backend.terminate()
        web.wait()
        backend.wait()
        db.close()
        src.close()
        log.close()
