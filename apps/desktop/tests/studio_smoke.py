import os
import sys
import json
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
    mcp_server=None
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
        page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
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
        page.on("console",lambda msg:print(msg.text[:180],flush=True) if msg.type=="error" else None)
        output=root/"apps/desktop/src-tauri/target"/os.getenv("KILN_OUTPUT","studio-local")
        output.mkdir(exist_ok=True)
        trace=output/"input.jsonl"
        trace.write_text("",encoding="utf8")
        def record_click(event):
            with trace.open("a",encoding="utf8") as file:
                file.write(json.dumps(event,ensure_ascii=False)+"\n")
        page.expose_function("recordKilnClick",record_click)
        page.add_init_script("""document.addEventListener('click',e=>{
          const b=e.target.closest('button'),s=b?.closest('section[data-ready=true]')
          if(!e.isTrusted||!s||b.disabled)return
          const label=b.innerText.trim().slice(0,80)||b.getAttribute('aria-label')||b.title
          const row=b.closest('.line,.model')?.querySelector('b')?.innerText||''
          window.recordKilnClick({page:Number(s.id.slice(1)),j:[...s.querySelectorAll('button')].indexOf(b),label,row})
        },true)""")
        page.goto(ui_url)
        page.wait_for_timeout(1100)
        print("START",errors,ascii(page.locator("body").inner_text()[:155]),flush=True)
        def nav(i):
            page.evaluate("i=>location.hash='p'+i",i)
            page.locator(f"#p{i}[data-ready=true]").wait_for(timeout=9000)
            page.wait_for_timeout(80)
        def click(label):
            page.get_by_role("button",name=label,exact=True).first.click(timeout=4000)
        page.locator("#p11[data-ready=true]").wait_for(timeout=22000)
        click("Buka grup")
        page.locator("#p26[data-ready=true]").wait_for()
        page.goto(ui_url)
        page.locator("#p0[data-ready=true]").wait_for()
        print("ONBOARDING OK",flush=True)
        nav(12)
        form=page.locator("#p12 main input")
        for j,v in enumerate(["Studio QA","QA","Local only"]):form.nth(j).fill(v)
        click("Simpan grup")
        page.locator("#gn").get_by_text("Studio QA",exact=True).wait_for(timeout=4000)
        print("CREATED",flush=True)
        click("Menu grup Studio QA")
        click("Sematkan")
        page.locator("#p0 .groups b").get_by_text("Studio QA").first.wait_for()
        page.reload()
        nav(0)
        assert "Studio QA" in page.locator("#gn").inner_text()
        auth={"x-kiln-token":token}
        def threads():return page.request.get(api_url+"/api/v1/conversations",headers=auth).json()
        assert threads()[0]["pinned"] and threads()[0]["description"]=="Local only"
        page.request.patch(api_url+"/api/v1/settings",headers=auth,data={"default_model":"qwen2.5:0.5b","ai_mode":"local"})
        page.reload()
        nav(0)
        page.locator("#txt").fill("What is 2 plus 2? Answer with the number only.")
        click("Kirim")
        page.wait_for_timeout(600)
        page.locator("#p0 .timeline .msg").nth(1).locator("p").get_by_text(re.compile("4")).first.wait_for(timeout=45000)
        print("INFERENCE OK",flush=True)
        page.reload()
        nav(0)
        assert "4" in page.locator("#p0 .timeline .msg").nth(1).locator("p").inner_text()
        click("Menu grup Studio QA")
        click("Arsipkan")
        page.get_by_role("button",name="Menu grup Studio QA").wait_for(state="hidden")
        nav(26)
        click("Arsip")
        click("Menu grup Studio QA")
        click("Pulihkan")
        page.wait_for_timeout(350)
        assert not threads()[0]["archived"]
        nav(14)
        page.locator("#p14 input").nth(1).fill("QB")
        page.locator("#p14 select").nth(4).select_option(index=1)
        page.locator("#p14 input").last.fill("2048")
        click("Simpan grup")
        page.locator("#p0[data-ready=true]").wait_for()
        g=threads()[0]
        assert g["initials"]=="QB" and g["context_limit"]==2048 and not g["memory_enabled"]
        nav(30)
        page.locator("#p30 select").nth(0).select_option("fts5")
        page.locator("#p30 select").nth(1).select_option("7")
        click("Simpan")
        page.locator("dialog[open]").get_by_text("Tersimpan.",exact=True).wait_for()
        page.keyboard.press("Escape")
        saved=threads()[0]["policy"]
        assert saved["context_source"]=="fts5" and saved["history_days"]==7
        assert page.locator("#p30 select").nth(0).input_value()=="fts5"
        print("MEMORY OPTIONS OK",flush=True)
        nav(15)
        page.locator("#p15 input").first.fill("QA Reviewer")
        page.locator("#p15 input").nth(1).fill("Reviewer")
        page.locator("#p15 textarea").fill("Review the provided text.")
        click("Simpan agen")
        page.locator("#p16[data-ready=true]").wait_for()
        assert "QA Reviewer" in page.locator("#p16 main").inner_text()
        nav(17)
        folder=Path(tmp)/"source"
        folder.mkdir()
        (folder/"test.txt").write_text("Hello")
        page.locator("#p17 input").nth(0).fill(str(folder))
        page.locator("#p17 input").nth(1).fill("QA")
        click("Buka proyek")
        page.locator("#p27 .hero").wait_for(timeout=4000)
        nav(3)
        click("test.txt")
        page.get_by_role("textbox",name="test.txt",exact=True).wait_for()
        assert page.get_by_role("textbox",name="test.txt",exact=True).input_value()=="Hello"
        page.get_by_role("textbox",name="test.txt",exact=True).fill("Hello approved")
        click("Usulkan patch")
        page.locator("#p18[data-ready=true]").wait_for()
        assert (folder/"test.txt").read_text()=="Hello"
        click("Izinkan sekali")
        page.wait_for_timeout(500)
        assert (folder/"test.txt").read_text()=="Hello approved"
        nav(38)
        page.locator("#p38 input").nth(1).fill("16")
        page.locator("#p38 input").nth(5).fill("180")
        click("Simpan & tinjau izin")
        nav_after=lambda i:page.locator(f"#p{i}[data-ready=true]").wait_for()
        nav_after(7)
        assert threads()[0]["step_limit"]==16 and threads()[0]["policy"]["timeout"]==180
        nav(45)
        page.locator("#p45 select").nth(1).select_option(index=1)
        page.locator("#p45 select").nth(2).select_option("qwen2.5:0.5b")
        click("Terapkan")
        page.get_by_text("Penugasan tersimpan.",exact=True).wait_for()
        page.keyboard.press("Escape")
        assert "qwen2.5:0.5b" in threads()[0]["policy"]["models"].values()
        nav(34)
        page.locator("#p34 input").last.fill("4096")
        click("Simpan")
        page.get_by_text("Pengaturan tersimpan.",exact=True).wait_for()
        page.keyboard.press("Escape")
        assert page.request.get(api_url+"/api/v1/settings",headers=auth).json()["context_limit"]==4096
        nav(44)
        page.locator("#p44 select").select_option("qwen2.5:0.5b")
        page.locator("#p44 input").first.fill("What is 3+3? Just answer with a single number.")
        page.locator("#p44 input").nth(1).fill("0")
        click("Kirim uji")
        page.locator("#p44 .msg p").nth(1).get_by_text(re.compile("6")).first.wait_for(timeout=45000)
        print("POLICY AND SANDBOX OK",flush=True)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1",0))
            mcp_port=probe.getsockname()[1]
        mcp_server=subprocess.Popen([sys.executable,str(Path(__file__).with_name("studio_mcp.py")),str(folder),str(mcp_port)], stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for attempt in range(50):
            assert mcp_server.poll() is None
            try:
                with socket.create_connection(("127.0.0.1",mcp_port),timeout=.2):break
            except OSError:time.sleep(.2)
        nav(12)
        page.locator("#p12 input").first.fill("QA Tools")
        page.locator("#p12 select").first.select_option(index=1)
        click("Simpan grup")
        nav_after(0)
        nav(37)
        page.locator("#p37 input").nth(0).fill("MCP QA")
        page.locator("#p37 input").nth(1).fill(f"http://localhost:{mcp_port}/mcp")
        page.locator("#p37 input").nth(2).fill(str(folder))
        page.locator("#p37 select").select_option(label="QA Tools")
        click("Uji koneksi")
        page.locator("dialog").get_by_text(re.compile("Kiln QA filesystem")).wait_for()
        page.keyboard.press("Escape")
        page.locator("#p37 .line button").last.click()
        click("Simpan")
        page.get_by_text("MCP QA",exact=True).wait_for()
        for tool in ("read_text_file","write_file"):
            nav(8)
            click("Alat")
            page.locator("dialog select").select_option(tool)
            page.locator("dialog input").fill("test.txt")
            if tool=="write_file":page.locator("dialog textarea").fill("MCP approved")
            click("Tinjau")
            nav_after(7)
            assert (folder/"test.txt").read_text()=="Hello approved"
            click("Izinkan sekali")
            page.locator("dialog pre").get_by_text(re.compile("Hello approved" if tool=="read_text_file" else "Saved")).wait_for()
            page.keyboard.press("Escape")
        assert (folder/"test.txt").read_text()=="MCP approved"
        print("MCP READ AND WRITE OK",flush=True)
        nav(26)
        click("Menu grup QA Tools")
        click("Hapus grup")
        click("Hapus permanen")
        page.get_by_role("button",name="Menu grup QA Tools").wait_for(state="hidden")
        nav(26)
        click("Semua")
        click("Menu grup Studio QA")
        click("Hapus grup")
        click("Batal")
        assert threads()
        nav(0)
        page.locator("#p0 article button").first.click()
        nav_after(4)
        nav(0)
        if os.getenv("KILN_EXTENDED"):
            nav(49)
            for n in [2,1,0]:
                page.get_by_role("button",name="Gunakan tema").nth(n).click()
                assert page.locator("body").get_attribute("data-theme")==str(n)
            nav(63)
            page.locator("#p63 main input").fill("Studio QA")
            page.locator("#p63 main input").press("Enter")
            nav_after(0)
            nav(19)
            page.locator("#p19 main input").fill("git status")
            click("Tinjau perintah")
            nav_after(29)
            click("Tolak")
            page.get_by_text("Tidak ada perintah tertunda.",exact=True).wait_for()
            nav(35)
            click("Cadangkan")
            page.get_by_text("Cadangan lokal dibuat.",exact=True).wait_for()
            page.keyboard.press("Escape")
            click("Pulihkan")
            page.locator("dialog .line").first.wait_for()
            page.keyboard.press("Escape")
            print("THEMES SEARCH COMMAND BACKUP OK",flush=True)
            nav(0)
            page.locator("#txt").fill("@all Answer the question 2 + 2 in a short phrase.")
            page.locator("#txt").press("Enter")
            nav_after(4)
            for attempt in range(100):
                runs=page.request.get(api_url+"/api/v1/workflows",headers=auth).json()
                if runs and runs[0]["status"] in ["failed","completed","cancelled","paused"]:break
                page.wait_for_timeout(1500)
            print("WORKFLOW",runs[0]["status"],ascii(runs[0].get("error")),flush=True)
            if runs[0]["status"]!="completed":
                detail=page.request.get(api_url+"/api/v1/workflows/"+runs[0]["id"],headers=auth).json()
                print("RUN ERROR",ascii([(x["status"],x["error"]) for x in detail["tasks"]]),ascii(detail.get("latest_checkpoint"))[:360],flush=True)
            assert runs[0]["status"]=="completed"
            nav(28)
            assert "Belum ada laporan." not in page.locator("#p28 .hero").inner_text()
        if os.getenv("KILN_HUB"):
            nav(39)
            page.locator("#msearch").fill("Qwen2.5-0.5B-Instruct-GGUF")
            click("Cari")
            page.locator("#p39 .model button").first.click(timeout=24000)
            nav_after(40)
            click("Pilih berkas \u2192")
            nav_after(41)
            page.locator("#p41 .qopt").first.click()
            page.locator("#p41 p").get_by_text(re.compile("SHA-256")).wait_for(timeout=30000)
            click("Lisensi")
            nav_after(56)
            assert len(page.locator("#p56 input").last.input_value())==40
            print("HUB METADATA OK",flush=True)
        if os.getenv("KILN_CHANGED"):
            nav(29)
            page.locator("#p29 main").get_by_role("button",name="Terminal",exact=True).click()
            nav_after(19)
            nav(29)
            page.locator("#p29 main").get_by_role("button",name="Log audit",exact=True).click()
            nav_after(24)
            for label,destination in [("Hubungkan",46),("Kelola",43),("Katalog",39)]:
                nav(62)
                page.locator("#p62 main").get_by_role("button",name=label,exact=True).click()
                nav_after(destination)
            print("PASS terminal links and transfer status",flush=True)
        if os.getenv("KILN_RECHECK"):
            from studio_recheck import recheck
            recheck(page,nav,output)
        if os.getenv("KILN_LAYOUT"):
            from studio_layout import layout
            layout(page,nav,output)
        if os.getenv("KILN_MORE"):
            from studio_more import more
            more(page,nav,click)
        if os.getenv("KILN_ACTIONS"):
            from studio_actions import check_actions
            check_actions(page,nav,click,folder,output)
        if os.getenv("KILN_REGRESSION"):
            nav(53)
            colors=page.locator("#p53 main .avatar").evaluate_all("els=>els.map(e=>getComputedStyle(e).color)")
            assert len(set(colors))>=20
            for route in [10,60,58,45,6,0]:
                page.evaluate("i=>location.hash='p'+i",route)
                page.wait_for_function("i=>document.querySelector('#p'+i+' .frame')?.innerText.trim().length>0",arg=route,timeout=2000)
                nav_after(route)
            print("PASS avatar palette and navigation recording",flush=True)
        failed=[]
        for i in range(65):
            try:
                nav(i)
                if os.getenv("KILN_CAPTURE"):
                    page.screenshot(path=output/f"p{i}.png",animations="disabled")
                extra=page.locator(f"#p{i} .frame").evaluate("""r=>[...r.querySelectorAll('[data-prism-click]')].map(b=>b.dataset.prismClick).filter(k=>! /^(go|fold|menu|profile|groupMenu|inspectChat|motionSwitch|theme)\\(/.test(k))""")
                if extra:raise AssertionError(ascii(extra))
                text=page.locator(f"#p{i} .frame").inner_text()
                if re.search("orbit-web|Qwen Coder|Hero.tsx|contoh|simulasi|Astra|RUN 042",text,re.I):print("STATIC",i,flush=True)
            except Exception as exc:failed.append(i);print(ascii(str(exc))[:100]);print("FAIL",i,ascii(page.locator("body").inner_text()[-200:]),flush=True)
        print("Routes",failed,errors,flush=True)
        if os.getenv("KILN_CAPTURE"):
            import json
            labels=json.loads((root/"apps/desktop/src/app/prism/layout.json").read_text(encoding="utf8"))["rows"]
            from html import escape
            (output/"index.html").write_text("""<!doctype html><meta charset="utf-8"><title>Kiln 0.1.10</title>
<style>body{font:16px system-ui;color:white;background:#0a0c1b;max-width:1250px;margin:auto;padding:3%}img{width:100%;border-radius:12px}h2{margin-top:45px}a{color:#ac9eff}</style><h1>Prism Studio 0.1.10</h1><p>65 tampilan dari aplikasi Edge 1440 &times; 900 dengan data pengujian sementara.</p>"""+"".join(f'<h2 id="p{j}">{j} &middot; {escape(label["title"])}</h2><a href="p{j}.png"><img src="p{j}.png" loading="lazy"></a>' for j,label in enumerate(labels)),encoding="utf8")
        if os.getenv("KILN_AUDIT"):
            from studio_audit import audit
            audit(page,browser,output,nav)
        assert not failed and not errors
        nav(0)
        click("Menu grup Studio QA")
        click("Hapus grup")
        click("Hapus permanen")
        page.get_by_role("button",name="Menu grup Studio QA").wait_for(state="hidden")
        assert not threads()
        record_click({"suite":"passed"})
        print("DELETE OK")
        browser.close()
    except Exception:
        if "page" in locals() and not page.is_closed():print(ascii(page.locator("body").inner_text()[-360:]),flush=True)
        raise
    finally:
        for proc in (web, backend, mcp_server):
            if not proc:continue
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
