"""Merge both Edge runs and check actual RGB equality before reporting."""
from html import escape
import json
from pathlib import Path
from PIL import Image, ImageChops

root = Path(__file__).resolve().parents[3]
target = root / "apps/desktop/src-tauri/target"
reports = ["prism-report-017", "prism-report-017-390"]


def read_report(folder, size):
    path = target / folder
    data = json.loads((path / "metrics.json").read_text(encoding="utf8"))
    assert not data["errors"]
    assert [row[0] for row in data["rows"]] == list(range(65))
    for i, title, pct, header, overflow in data["rows"]:
        assert not overflow, title
        with Image.open(path / f"live-{i}.png") as live, Image.open(path / f"source-{i}.png") as ref:
            assert live.size == ref.size == size
            if pct == 0:
                assert ImageChops.difference(live.convert("RGB"), ref.convert("RGB")).getbbox() is None
    return data["rows"]


desktop = read_report(reports[0], (1440, 900))
mobile = read_report(reports[1], (390, 860))
intro = ("Pengujian internal di Edge membandingkan piksel RGB pada area layar dengan Kiln-Prism-Studio.html. "
         "Angka mencakup data dinamis, animasi dan perbedaan tata letak. Tidak ada galat JavaScript atau "
         "luapan horizontal dokumen. Tes ini tidak memeriksa semua kontrol atau konten di bawah layar.")
lines = ["# Verifikasi visual Windows 0.1.7", "", intro, "",
         "| Rute | Tampilan | Selisih 1440 × 900 | Selisih 390 × 860 |", "|---|---|---:|---:|"]
html = ["""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Kiln Prism · 65 tampilan</title>
<style>body{background:#090c1d;color:#e6e9ff;font:16px/1.5 system-ui;max-width:900px;margin:auto;padding:3%}
a{color:#b4aaff}table{width:100%;border-collapse:collapse}td,th{padding:8px;text-align:right;border-bottom:1px solid #293251}
td:first-child,th:first-child{text-align:left}th{background:#1b2140;position:sticky;top:0}tr:hover{background:#192345}
input{padding:10px;border-radius:8px;margin:12px 0}</style>
<h1>Kiln Prism · 65 tampilan</h1>""", f"<p>{intro}</p>",
        """Pilih persentase untuk membandingkan HTML di kiri dengan aplikasi di kanan.<br>
<input type=search placeholder="Cari tampilan" oninput="for(const row of document.querySelectorAll('tbody tr')) row.hidden=!row.cells[0].textContent.toLowerCase().includes(this.value.toLowerCase())">
<table><thead><tr><th>Tampilan</th><th>1440 × 900</th><th>390 × 860</th></tr></thead><tbody>"""]
for a, b in zip(desktop, mobile):
    assert a[:2] == b[:2]
    lines.append(f"| #p{a[0]} | {a[1]} | {a[2]:.3f}% | {b[2]:.3f}% |")
    link = ""
    html.append(f"<tr><td>#{a[0]} · {escape(a[1])}{link}</td>")
    for folder, row in zip(reports, (a, b)):
        html.append(f'<td><a href="{folder}/index.html#p{row[0]}">{row[2]:.3f}%</a></td>')
    html.append("</tr>")
html.append("</tbody></table>")
(target / "prism-qa-017.html").write_text("\n".join(html), encoding="utf8")
(root / "docs/prism-visual-0.1.7.md").write_text("\n".join(lines) + "\n", encoding="utf8")
for rows in (desktop, mobile):
    print("Identical", [r[1] for r in rows if r[2] == 0], "Projects", rows[2][2])
