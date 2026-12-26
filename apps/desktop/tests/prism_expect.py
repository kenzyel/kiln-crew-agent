"""Independent route and UI expectations for the seeded desktop sweep."""
import json
from pathlib import Path

rows=json.loads((Path(__file__).parents[1]/"src/app/prism/layout.json").read_text(encoding="utf8"))["rows"]
routes={row["title"]:i for i,row in enumerate(rows)}
routes.update({
    "Chat":0,"Tugas":4,"Alur kerja →":4,"＋ Buat agen":15,"Detail":16,
    "＋ Buka / buat proyek":17,"Buka ruang kode →":3,"Git":59,"Anggaran":38,
    "Kebijakan":36,"Atur mode dan anggaran":9,"Pilih dan uji model":39,
    "Buka percakapan":0,"Jelajahi katalog":39,"Kelola koneksi":33,"Cancel":1,
    "Tambahkan ke grup":12,"Edit agen":15,"Jelajahi Model Hub":39,"＋ Grup baru":12,
    "＋ Buat grup":12,"Kembali":58,"Impor lokal":22,"Akses Hub":46,"Direktori":1,
    "Profil":34,"Analitik":6,"Status UI":25,"Kurangi konteks":34,"Uji ulang":33,
    "Audit":24,"Diff":18,"Pulihkan":62,"Graf":47,"Buka Model Hub":39,
    "＋ Daftarkan model":22,"Atur rute":36,"Impor":22,"Model":5,"Tinjau":55,
    "Ke percakapan":0,"Privasi":35,"main.py":3,
})
special={(1,"+ Grup"):12,(4,"Riwayat"):58,(12,"Batal"):0,(14,"Batal"):13,
         (35,"Atur"):36,(5,"Atur"):9,(5,"Kelola"):33,(5,"Tambah"):33,(5,"Hubungkan"):33}
for origin,destination in [(2,27),(3,19),(7,24),(26,0),(27,27)]:
    special[origin,"Buka"]=destination

def check(page,row,ordinal):
    i,label=row["page"],row["label"]
    dest=special.get((i,label),routes.get(label))
    if i==0:
        title={"+ Grup":"Grup baru","Pusat lampiran":"Pusat lampiran",
               "Menu grup":"Info dan pengaturan grup","Detail percakapan":"Info dan pengaturan grup"}.get(label)
        if label.startswith("Info "): title="Info dan pengaturan grup"
        if title:
            page.get_by_role("dialog",name=title,exact=True).wait_for()
            row.update(status="pass",action="Dialog "+title)
            return
        if label.startswith("Grup /"):
            page.locator(".prism-chat").get_by_role("heading",name=label.splitlines()[1],exact=True).wait_for()
            row.update(status="pass",action="Judul grup terpilih")
        if label=="Panggil agen":
            page.wait_for_function("""()=>document.querySelector('#chat-composer:focus')?.value.endsWith('@')""")
            row.update(status="pass",action="Fokus dan tanda @")
        if label in ["Semua","Pin","Arsip grup","Aktivitas"]:
            name="Kembali ke grup aktif" if label=="Arsip grup" else label
            from playwright.sync_api import expect
            expect(page.get_by_role("button",name=name,exact=True)).to_have_attribute(
                "aria-pressed","false" if label=="Aktivitas" else "true",timeout=2500)
            row.update(status="pass",action="Status tombol "+label)
        if label.startswith("Ruang kode"): dest=3
    from playwright.sync_api import expect
    button=page.get_by_role("button",name=label,exact=True)
    if (i,label)==(24,"Permintaan"): dest=7
    if (i,label)==(50,"Jeda pemantauan"):
        page.get_by_role("button",name="Lanjutkan pemantauan").wait_for()
        row.update(status="pass",action="Pemantauan dijeda")
    if i in (39,40,41) and label.startswith(("Urutkan /","Filter /")):
        replacement={"Filter / Semua":"Filter / Publik","Urutkan / Relevansi":"Urutkan / Unduhan","Urutkan / Unduhan":"Urutkan / Relevansi"}[label]
        page.get_by_role("button",name=replacement,exact=True).wait_for()
        row.update(status="pass",action=replacement)
    if i==33 and label=="Add Cloud Provider":
        page.get_by_role("dialog",name=label).wait_for()
        row.update(status="pass",action="Formulir penyedia")
    if i==45 and label in ("Grup","Agen"):
        expect(button.and_(page.locator("button[aria-pressed]"))).to_have_attribute("aria-pressed","true")
        row.update(status="pass",action="Cakupan "+label)
    if (i==11 and label in ("Lokal","Hybrid","Cloud")) or (i==26 and label in ("Semua","Pin","Arsip")):
        expect(button).to_have_class("cta")
        row.update(status="pass",action="Opsi terpilih")
    if i==21 and label!="Refresh":
        page.locator('button.font-semibold').filter(has_text=label).first.wait_for()
        row.update(status="pass",action="Filter tugas terpilih")
    if i==27 and label=="Buka":
        page.get_by_role("heading",name=row["project"],exact=True).wait_for()
        row.update(status="pass",action="Nama proyek aktif")
    if i==27 and label=="Hapus":
        assert "prompt" in row["events"]
        page.get_by_role("button",name="Hapus",exact=True).wait_for()
        row.update(status="pass",action="Konfirmasi dibatalkan")
    if i==35 and label.startswith("Unduh diagnostik"):
        assert "download" in row["events"]
        row.update(status="pass",action="Unduhan dimulai lalu dibatalkan")
    if (i,label) in ((27,"Edit"),(31,"New Agent")):
        title="Edit Project" if i==27 else "Create Custom Agent"
        page.get_by_role("dialog",name=title,exact=True).wait_for()
        row.update(status="pass",action=title)
    if i==31 and (label.startswith("Run History") or label in ("Test Prompt","Configuration")):
        page.get_by_role("tab",name=label,exact=True,selected=True).wait_for()
        row.update(status="pass",action="Tab aktif")
    if i==5 and label=="Uji": dest=44
    if i in (3,18,19,20,29,59):
        if label=="Berkas":
            expanded="false" if i in (3,18,19,20) else "true"
            page.locator(f'.prism-workbench button[aria-expanded="{expanded}"]').first.wait_for()
            page.locator(".prism-workbench aside:not(.workspace-activity)").wait_for(state="visible" if expanded=="true" else "hidden")
            row.update(status="pass",action="Visibilitas panel berkas")
        if label in ("Search","Files"):
            page.locator("#workspace-search-input" if label=="Search" else ".prism-workbench aside:not(.workspace-activity)").wait_for()
            if label=="Files": page.get_by_role("button",name="main.py",exact=True).wait_for()
            row.update(status="pass",action="Isi panel "+label)
        if label=="Riwayat" or (dest==i and label!="main.py"):
            page.get_by_role("tab",name=label,exact=True,selected=True).wait_for()
            row.update(status="pass",action="Tab aktif")
    if i==32 and label.startswith("Pilih tim "): dest=12
    if i==53 and "\n" in label: dest=15
    if i==36 and label=="Atur": dest=[45,33][ordinal]
    if i==63 and label=="Buka": dest=ordinal+(ordinal>=63)
    if i==31 and "\n" in label:
        page.get_by_role("heading",name=label.splitlines()[1],exact=True).wait_for()
        row.update(status="pass",action="Nama agen terpilih")
    if i==31 and label.startswith("Disable "):
        other="Enable "+label[8:]
        page.get_by_label(other,exact=True).click()
        page.get_by_label(label,exact=True).wait_for()
        row["restored"]=True
    if dest is None or dest==i and label!="main.py": return
    page.locator(f"#prism[data-page='{dest}'] section#p{dest}").wait_for()
    page.wait_for_function("n=>location.hash==='#p'+n",arg=dest)
    if label=="main.py":
        page.locator('[data-editor="true"]').wait_for()
    row.update(status="pass",target=f"#p{dest}",action="Navigasi ke "+rows[dest]["title"])

