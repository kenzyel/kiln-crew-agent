"""Launch a separate local QA copy with a disposable WebView2 profile."""
import os, shutil, socket, subprocess, tempfile, time, json
from pathlib import Path
from playwright.sync_api import sync_playwright, Error

target=Path(__file__).resolve().parents[1]/"src-tauri/target"
out=target/"studio-native"
out.mkdir(exist_ok=True)
exe=target/"Kiln-Prism-Studio-Web.exe"
if os.getenv("KILN_NATIVE_INSTALLER"):
    installer=Path(os.environ["KILN_NATIVE_INSTALLER"]).resolve(strict=True)
    seven=target/"tools-019/full/7z.exe"
    content=subprocess.check_output([seven,"x","-so",installer,"kiln-crew-desktop.exe"])
    assert content.startswith(b"MZ") and len(content)>1_000_000
    exe.write_bytes(content)
else:
    shutil.copy2(target/"release/kiln-crew-desktop.exe",exe)
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port=sock.getsockname()[1]
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, sync_playwright() as driver:
    env=dict(os.environ,KILN_DATA_DIR=str(Path(tmp)/"data"),WEBVIEW2_USER_DATA_FOLDER=str(Path(tmp)/"web"),
             WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={port} --remote-debugging-address=127.0.0.1")
    info=subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow=0
    proc=subprocess.Popen([str(exe)],env=env,startupinfo=info)
    try:
        for _ in range(50):
            try:
                browser=driver.chromium.connect_over_cdp(f"http://127.0.0.1:{port}",timeout=2000)
                page=browser.contexts[0].pages[0]
                break
            except (IndexError,Error):
                time.sleep(.4)
        else: raise RuntimeError("WebView2 unavailable")
        errors=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.set_default_timeout(8000)
        def nav(i):
            page.evaluate("i=>location.hash='p'+i",i)
            page.locator(f"#p{i}[data-ready=true]").wait_for()
        def click(label):
            page.get_by_role("button",name=label,exact=True).first.click()
        page.set_default_timeout(30000)
        page.locator("#p11[data-ready=true]").wait_for()
        click("Buka grup")
        page.locator("#p26[data-ready=true]").wait_for()
        nav(12)
        page.locator("#p12 main input").first.fill("Windows QA")
        click("Simpan grup")
        page.get_by_text("Windows QA",exact=True).first.wait_for()
        click("Menu grup Windows QA")
        click("Sematkan")
        page.locator("#p0 .groups b").get_by_text("\u25c6 Windows QA",exact=True).wait_for()
        page.keyboard.press("Control+k")
        page.locator("dialog .menuQuery").fill("Model saya")
        page.keyboard.press("Enter")
        page.locator("#p43[data-ready=true]").wait_for()
        for i in range(65):
            nav(i)
        assert not errors,errors
        print("WebView2 65 routes, group creation and palette OK")
    except Exception:
        print(page.url,ascii(page.locator("body").inner_text()[:400]),errors,flush=True)
        raise
    finally:
        subprocess.run(["powershell","-NoProfile","-Command",f"(Get-Process -Id {proc.pid}).CloseMainWindow()"])
        proc.wait(timeout=15)
