def verify(page, url, auth):
    page.evaluate("localStorage.setItem('kiln.setup.v4','done')")
    page.reload()
    page.set_default_timeout(6000)
    def click(name):
        page.get_by_role("button",name=name,exact=True).click()
    def action(label):
        click("Menu grup Orbit Studio")
        page.get_by_role("menuitem",name=label,exact=True).click()
    def group():
        groups=page.request.get(url+"conversations",headers=auth).json()
        return next((c for c in groups if c["title"]=="Orbit Studio"),None)
    def mutate(label,method="PATCH"):
        with page.expect_response(lambda r: r.request.method==method and "/conversations/" in r.url) as response:
            if method=="PATCH": action(label)
            else: click(label)
        assert response.value.ok,response.value.status
    mutate("Sematkan")
    page.reload()
    assert group()["pinned"]
    mutate("Lepas sematan")
    assert not group()["pinned"]
    mutate("Arsipkan")
    assert group()["archived"]
    page.evaluate("location.hash='p26'")
    click("Arsip")
    mutate("Pulihkan")
    assert not group()["archived"]
    click("Semua")
    action("Hapus grup")
    click("Batal")
    assert group()
    action("Hapus grup")
    mutate("Hapus permanen","DELETE")
    page.reload()
    page.get_by_role("button",name="Menu grup Kiln Core").wait_for()
    assert not group()
    assert not page.get_by_role("button",name="Menu grup Orbit Studio").count()
    print("Pin, unpin, archive, restore, cancel, delete, reload OK")

    page.evaluate("location.hash='p43'")
    name="qwen2.5:0.5b"
    models=page.request.get(url+"models/resident",headers=auth)
    assert models.ok,models.text()
    row=page.get_by_text(name,exact=True).first.locator("../../..")
    if name not in models.json():
        with page.expect_response(lambda r:"models/resident?" in r.url,timeout=95000) as result:
            row.get_by_role("button",name="Load",exact=True).click()
        assert name in result.value.json()
        with page.expect_response(lambda r:"models/resident?" in r.url,timeout=95000) as result:
            row.get_by_role("button",name="Unload",exact=True).click()
        assert result.value.ok
        print("Ollama load and unload OK")
    else:
        row.get_by_role("button",name="Unload",exact=True).wait_for()
        print("Ollama resident state matched")
