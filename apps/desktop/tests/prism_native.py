"""Launch a separate local QA copy with a disposable WebView2 profile."""
import os, shutil, socket, subprocess, tempfile, time, json
from pathlib import Path
from playwright.sync_api import sync_playwright, Error

target=Path(__file__).resolve().parents[1]/"src-tauri/target"
out=target/"prism-native"
out.mkdir(exist_ok=True)
exe=target/"Kiln-0.1.6-QA.exe"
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
        page.locator("#prism").wait_for()
        page.get_by_text("Lewati penyiapan",exact=True).click()
        for i in range(65):
            page.evaluate("(i)=>location.hash='p'+i",i)
            page.locator(f"#prism[data-page='{i}'] section#p{i}").wait_for(timeout=6000)
            page.wait_for_timeout(350)
            page.screenshot(path=out/f"native-{i}.png",animations="disabled")
            if page.locator('[role=dialog]').count(): page.keyboard.press("Escape")
        (out/"result.json").write_text(json.dumps(dict(count=i+1,errors=errors)))
        assert not errors,errors
        print("WebView2 completed",i+1)
    finally:
        subprocess.run(["powershell","-NoProfile","-Command",f"(Get-Process -Id {proc.pid}).CloseMainWindow()"])
        proc.wait(timeout=15)
