"""Build a local verification report from actual rendered states. No data is uploaded."""
from collections import Counter
from html import escape
from pathlib import Path
import json

folder=Path(__file__).resolve().parents[1]/"src-tauri/target/studio-019-retest"
raw=json.loads((folder/"audit.json").read_text(encoding="utf8"))
labels=json.loads((Path(__file__).resolve().parents[1]/"src/app/prism/layout.json").read_text(encoding="utf8"))["rows"]
report=[]
total=Counter()
for i,record in enumerate(raw):
    buttons=record["live"]
    passed=sum(b.get("click")=="passed" for b in buttons)
    untested=[b.get("label") or b["action"] for b in buttons if b.get("click")!="passed"]
    groups=Counter(untested)
    other=" · ".join(escape(k)+(f" × {count}" if count>1 else "") for k,count in groups.items())
    total.update({"passed":passed,"live":len(buttons),"other":len(untested),"original":len(record["original"])})
    report.append(f"""<tr><td><a href="index.html#p{i}">{i:02d}　{escape(labels[i]['title'])}</a></td>
<td>{len(record["original"])}</td><td>{len(buttons)}</td><td>{passed}</td>
<td><a href="diff{i}.png">{record['pixels']:,}</a></td><td>{other or '—'}</td></tr>""")
assert len(raw)==65
print(total)
(folder/"verification.html").write_text(f"""<!doctype html><meta charset="utf-8"><title>Pemeriksaan Prism Studio</title>
<style>body{{font:15px/1.55 system-ui;color:#eee;background:#0a0c1b;margin:3%}}th,td{{padding:.8em;border-bottom:1px solid #383555;text-align:left}}th{{position:sticky;top:0;background:#272443}}td:first-child{{min-width:210px}}table{{border-collapse:collapse;width:100%}}a{{color:#ac9eff}}b{{color:#61eaca}}</style>
<h1>Kiln Prism Studio 0.1.9 · pengujian privat</h1>
<p><b>{total['passed']:,} klik terprogram lulus</b> dari {total['live']:,} tombol yang terdeteksi pada 65 halaman.
{total['other']} tombol di luar matriks klik. Sebagiannya diuji dalam alur terpisah. Inventaris menyertakan navigasi berulang dan tombol tersembunyi untuk layar kecil. Dialog dan kondisi yang tidak dibuka tidak dihitung.</p>
<p><a href="index.html">Perbandingan gambar</a> · <a href="audit.json">Data pemeriksaan</a>. Hasil visual dihitung dari 1.296.000 piksel per halaman, termasuk perbedaan isi data. Klik terprogram memeriksa navigasi atau perubahan keadaan, bukan posisi fisik dan keterjangkauan semua tombol.</p>
<table><thead><tr><th>Halaman</th><th>HTML</th><th>Aplikasi</th><th>Lulus matriks</th><th>Piksel berbeda</th><th>Di luar matriks klik</th></tr></thead><tbody>{''.join(report)}</tbody></table>""",encoding="utf8")
