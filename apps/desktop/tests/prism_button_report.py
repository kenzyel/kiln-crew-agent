"""Summarize actual Edge clicks without treating a click as functional verification."""
from collections import Counter
from html import escape
from pathlib import Path
import json

root=Path(__file__).resolve().parents[3]
target=root/"apps/desktop/src-tauri/target"
names=json.loads((root/"apps/desktop/src/app/prism/layout.json").read_text(encoding="utf8"))["rows"]


def read(name):
    result=json.loads((target/name).read_text(encoding="utf8"))
    assert not result["errors"], result["errors"]
    return result["buttons"]


nav=read("prism-buttons.json")
assert {r["page"] for r in nav}==set(range(65))
other=read("prism-interactions-v6-0.json")
if (target/"prism-interactions-v6-33.json").exists() and max(r["page"] for r in other)<33:
    other+=read("prism-interactions-v6-33.json")
assert max(r["page"] for r in other)==64
# A targeted rerun replaces only the screens it actually exercised.
supplements=[f for f in target.glob("prism-interactions-v6-*.json")
             if f.stem.rsplit("-",1)[-1] not in {"0","33"}]
for path in sorted(supplements,key=lambda p:p.stat().st_mtime_ns):
    supplement=read(path.name)
    screens={r["page"] for r in supplement}
    assert screens and screens<=set(range(65))
    other=[row for row in other if row["page"] not in screens]+supplement
verified=Counter(tuple(x) for x in json.loads((target/"model-clicks-v6.json").read_text()))
conditional_path=target/"prism-conditional-v6.json"
conditional={(i,label):note for i,label,note in json.loads(conditional_path.read_text(encoding="utf8"))} if conditional_path.exists() else {}
for row in other:
    key=(row["page"],row["label"])
    if row["status"] in ("failed","blocked"): continue
    if row["status"]=="disabled" and key in conditional:
        row.update(status="pass",action="Skenario terpisah. "+conditional[key])
    if verified[key]:
        verified[key]-=1
        row.update(status="pass",action="Pengaturan dibaca kembali" if key[1]=="Set as Default" else "API model")
    if row.get("restored") and any(e.startswith("200 PATCH agents/") for e in row["events"]):
        row.update(status="pass",action="Nonaktifkan dan aktifkan kembali")
search=[r for r in other if r["page"]==63 and r["label"]=="Buka"]
assert len(search)==64
for row,screen in zip(search,[i for i in range(65) if i!=63]):
    assert row["target"]==f"#p{screen}"
    assert row["status"]=="pass"
rows=[r for r in nav if r["action"]]+other
labels={"pass":"Pemeriksaan lulus","clicked":"Diklik","disabled":"Nonaktif","changed":"Kontrol berubah","blocked":"Klik terhalang"}
def result(r):
    status=r["status"].split(":")[0]
    if status=="clicked" and not r.get("changed") and not r.get("events"):
        return "Tanpa perubahan teramati"
    return labels.get(status,"Gagal")
inventory=Counter((r["page"],r["label"]) for r in nav if not r["action"])
tested=Counter((r["page"],r["label"][:80]) for r in other)
assert not inventory-tested, inventory-tested
stats=Counter(map(result,rows))
print(stats)
out=["""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Uji kontrol Kiln 0.1.6</title><style>
body{background:#090c1d;color:#eee;font:15px/1.5 system-ui;margin:3% auto;padding:0 4%;max-width:980px}
details{background:#171933;padding:12px;border-radius:8px;margin:8px 0}
details:target{outline:2px solid #61eaca}summary{cursor:pointer}table{width:100%;border-collapse:collapse}td{padding:6px;border-bottom:1px solid #373656;overflow-wrap:anywhere}
td:first-child{width:34%}td:nth-child(2){width:26%}small{color:#bbc0ed}b{color:#61eaca}
</style><h1>Uji kontrol Kiln 0.1.6</h1>
<p>Edge · 1440 × 900 · data sementara. Setiap halaman memuat tombol navigasi berulang. Setiap pemeriksaan hanya mencakup hasil yang tertulis di barisnya. Navigasi memeriksa halaman tujuan. Skenario terpisah menggunakan data yang mengaktifkan kontrol. Diklik hanya membuktikan klik diterima. Respons API bisa berasal dari pemuatan halaman. Dialog konfirmasi dibatalkan. Tombol yang baru muncul dalam dialog dan status lain tidak dihitung otomatis.</p>"""]
out.append(" · ".join(f"<b>{n}</b> {label}" for label,n in stats.items()))
for i,name in enumerate(names):
    items=[r for r in rows if r["page"]==i]
    out.append(f'<details id="p{i}"><summary>#{i} {escape(name["title"])} · {len(items)} kontrol</summary><table>')
    for r in items:
        signals=[s for s in r.get("events",[]) if not s.startswith("200 GET")]
        note=" ".join([r.get("action",""),r.get("target",""),*signals])
        if r["status"].startswith("failed"):
            note=r.get("reason",r["status"])
        out.append(f'<tr><td>{escape(r["label"])}</td><td>{result(r)}</td><td><small>{escape(note)}</small></td></tr>')
    out.append("</table></details>")
out.append("<script>const reveal=()=>{const el=document.querySelector('details:target');if(el)el.open=true};onhashchange=reveal;reveal()</script>")
(target/"prism-buttons.html").write_text("\n".join(out),encoding="utf8")
