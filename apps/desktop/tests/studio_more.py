"""Test additional controls against a temporary project without downloading any models."""
import re


def more(page,nav,click):
    page.set_default_timeout(18000)
    def ready(i):
        page.locator(f"#p{i}[data-ready=true]").wait_for()
    def see_dialog():
        page.locator("dialog[open]").wait_for()
        assert "belum terhubung" not in page.locator("dialog").inner_text()
        page.keyboard.press("Escape")
    def again(btn):
        page.evaluate("window.oldFrame=document.querySelector('section[data-ready=true] .frame');true")
        btn.click()
        page.wait_for_function("()=>!window.oldFrame.isConnected")
    for i in [0,26]:
        nav(i)
        for label in ("Arsip","Pin","Semua"):
            click(label)
            assert page.locator(f"#p{i} button.item.group").count()==(0 if label=="Arsip" else 1)
        page.locator(f"#p{i} button.item.group").first.click()
        ready(0)
    nav(26)
    click("Patch")
    ready(17)
    for i in [3,18,19,20]:
        for label,target in [("Proyek",2),("test.txt",3),("Alur kerja \u2192",4),("Tinjau patch",18),("Git",59)]:
            nav(i)
            page.locator(f"#p{i} aside,#p{i} article").get_by_role("button",name=label,exact=True).first.click()
            ready(target)
    print("PASS workspace navigation and group filters",flush=True)
    for i in [7,18,29]:
        nav(i)
        page.locator(f"#p{i} main").get_by_role("button",name="Log audit",exact=True).first.click()
        ready(24)
    nav(20)
    click("Buka tugas")
    ready(4)
    nav(25)
    again(page.get_by_role("button",name="Coba lagi",exact=True))
    click("Mode lokal")
    see_dialog()
    nav(27)
    click("Diff")
    see_dialog()
    click("Ruang kode")
    ready(3)
    nav(30)
    click("Diff")
    ready(18)
    nav(38)
    click("Lihat tugas")
    ready(21)
    nav(55)
    click("Tetap lokal")
    see_dialog()
    nav(10)
    click("\u25cb Nonaktif")
    click("\u25cf Aktif")
    for i in [33,35,36]:
        nav(i)
        click("\u25cf Aktif")
        see_dialog()
    nav(35)
    click("\u25cb Nonaktif")
    nav(30)
    click("\u25cb Nonaktif")
    print("PASS privacy recovery and activity links",flush=True)
    for i in [15,16]:
        nav(i)
        if i==15:again(page.get_by_role("button",name="Duplikat",exact=True))
        else:click("Duplikat")
        ready(15)
        page.wait_for_function("()=>document.querySelector('#p15 input')?.value.length>0")
    nav(16)
    for j in range(2):
        toggle=page.locator("#p16 .line .plain").nth(j)
        initial=toggle.inner_text()
        again(toggle)
        assert initial!=toggle.inner_text()
        again(toggle)
        assert initial==toggle.inner_text()
    nav(22)
    click("Konfirmasi unduhan")
    ready(39)
    print("PASS agent duplication and toggles",flush=True)
    nav(46)
    click("Uji koneksi")
    page.locator("dialog").get_by_text(re.compile("Katalog terhubung")).wait_for()
    see_dialog()
    click("Simpan")
    see_dialog()
    nav(39)
    page.locator("#msearch").fill("Qwen2.5-0.5B-Instruct-GGUF")
    click("Cari")
    cards=page.locator("#p39 .model button")
    cards.first.wait_for()
    for j in range(cards.count()-1,-1,-1):
        cards.nth(j).click()
        ready(40)
        assert page.locator("#p40 .chosen").inner_text().strip()
        if j:nav(39)
    click("Lihat")
    page.locator("dialog pre").wait_for()
    see_dialog()
    click("Pilih berkas \u2192")
    ready(41)
    files=page.locator("#p41 .qopt")
    for j in range(files.count()):
        name=page.locator("#p41 .line b").nth(j).inner_text()
        files.nth(j).click()
        page.locator("#variant").get_by_text(re.compile(re.escape(name))).wait_for(timeout=30000)
    dismissed=[]
    def cancel(dialog):
        dismissed.append(dialog.message)
        dialog.dismiss()
    page.once("dialog",cancel)
    click("Mulai unduhan")
    assert dismissed and "Unduh" in dismissed[0]
    click("Lisensi")
    ready(56)
    click("Kartu model")
    page.locator("dialog pre").wait_for()
    see_dialog()
    print("PASS Hub catalog and all available variants with cancelled download",flush=True)
    nav(5)
    details=page.locator("#p5 main").get_by_role("button",name="Detail",exact=True)
    for j in range(details.count()):
        details.nth(j).click()
        ready(44)
        nav(5)
    nav(43)
    rows=page.locator("#p43 .line")
    for j in range(rows.count()):
        row=rows.nth(j)
        name=row.locator("b").inner_text()
        if not name.startswith("kiln-") and name!="qwen2.5:0.5b":continue
        load=row.locator(".loadBtn")
        if load.inner_text()=="Load":
            again(load)
            assert load.inner_text()=="Unload"
        if load.get_attribute("title"):
            assert load.inner_text()=="Unload"
            prompt=[]
            def cancel_unload(dialog):
                prompt.append(dialog.message)
                dialog.dismiss()
            if name=="qwen2.5:0.5b":
                page.once("dialog",lambda dialog:dialog.accept())
                again(load)
                assert load.inner_text()=="Load"
                again(load)
                assert load.inner_text()=="Unload"
                print("PASS unload and reload Qwen",flush=True)
                continue
            page.once("dialog",cancel_unload)
            load.click()
            assert prompt and "qwen2.5:0.5b" in prompt[0]
            assert load.inner_text()=="Unload"
            print("PASS Ollama alias and cancel shared unload",flush=True)
        elif name.startswith("kiln-"):
            again(load)
            assert load.inner_text()=="Load"
        else:
            assert load.inner_text()=="Unload"
    print("PASS local model details and residency",flush=True)

