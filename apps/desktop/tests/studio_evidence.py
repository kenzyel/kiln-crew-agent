"""Cross-check individual trusted clicks from completed suites against the old and new inventories."""
import json
from html import escape
from pathlib import Path
from collections import Counter

desktop = Path(__file__).resolve().parents[1]
target = desktop/"src-tauri/target"


def read_json(file):
    return json.loads(file.read_text(encoding="utf8"))


def label(page, text):
    if page in (0, 26) and "Studio QA" in text:
        return "Studio QA"
    if page in (3, 18, 19, 20) and text.endswith("test.txt"):
        return "test.txt"
    return text


def trace(suite):
    folder=target/f"studio-010-{suite}"
    events=[json.loads(line) for line in (folder/"input.jsonl").read_text(encoding="utf8").splitlines()]
    assert events.pop()=={"suite":"passed"}, suite
    log=(target/f"qa010-{suite}.log").read_text(encoding="utf16")
    assert "Routes [] []" in log and "DELETE OK" in log, suite
    return [{**event,"suite":suite,"line":n} for n,event in enumerate(events,1)]


def match_controls(rows, suites):
    events=[event for suite in suites for event in trace(suite)]
    open_controls=read_json(Path(__file__).with_name("controls_019.json"))
    assert len(open_controls)==149
    results=[]
    seen=set()
    for control in open_controls:
        i,j=control["page"],control["j"]
        # Two project navigation links were restored below the file tree.
        k=j+2 if i in (3,18,19,20) and j>24 else j
        live=rows[i]["live"][k]
        assert live["j"]==k and live["action"]=="listener", (control,live)
        assert label(i,live["label"])==control["label"], (control,live)
        hits=[e for e in events if (e["page"],e["j"],label(i,e["label"]))==(i,k,control["label"])]
        assert hits and (i,k) not in seen, (i,k,control)
        seen.add((i,k))
        if i==43:
            assert len({e["row"] for e in hits})==1 and hits[0]["row"]
        proof=[{"suite":e["suite"],"line":e["line"],"row":e["row"]} for e in hits]
        results.append(dict(control,new_j=k,evidence=proof))
        live.update(click="passed",method="Edge",evidence=proof)
    return results


def report(name="release", suites=("a6","b2","release")):
    folder=target/f"studio-010-{name}"
    rows=read_json(folder/"audit.json")
    assert [r["page"] for r in rows]==list(range(65))
    controls=match_controls(rows,suites)
    counts=Counter()
    summary=[]
    details=[]
    labels=read_json(desktop/"src/app/prism/layout.json")["rows"]
    for row in rows:
        i=row["page"]
        live=row["live"]
        for b in live:
            if b.get("click")!="passed":
                raise ValueError((i,b))
            b.setdefault("method","Edge" if i==41 and b["j"]>=25 and b["label"]!="Lisensi" else "DOM")
            counts[b["method"]]+=1
        changed=row["layout"]["changed"]
        counts["layout"]+=int(not changed)
        counts["hidden"]+=sum(not b["visible"] for b in live)
        counts["pixels"]+=row["pixels"]
        counts["identical"]+=int(row["pixels"]==0)
        title=escape(labels[i]["title"])
        summary.append(f'<tr><td><a href="#c{i}">{i:02d}　{title}</a></td><td>{len(row["original"])}</td>'
                       f'<td>{len(live)}</td><td>{sum(b["method"]=="Edge" for b in live)}</td>'
                       f'<td>{escape(", ".join(changed)) or "Sesuai"}</td>'
                       f'<td><a href="index.html#p{i}">{row["pixels"]:,}</a></td></tr>')
        lines=[]
        for b in live:
            proof=", ".join(f'{e["suite"]} #{e["line"]}' for e in b.get("evidence",[]))
            if not proof:
                proof="studio_recheck.py" if b["method"]=="Edge" else "studio_matrix.py"
            lines.append(f'<tr><td>{b["j"]}</td><td>{escape(b["label"] or b["action"])}</td>'
                         f'<td>{escape(b["action"])}</td><td>{b["method"]}</td><td>{proof}</td><td>Lulus</td></tr>')
        details.append(f'<section id="c{i}"><h2>{i:02d} · {title}</h2><a href="#top">Ke ringkasan</a> · '
                       f'<a href="index.html#p{i}">Lihat gambar</a><table><tr><th>No.</th><th>Tombol</th>'
                       f'<th>Aksi</th><th>Metode</th><th>Bukti</th><th>Hasil</th></tr>{"".join(lines)}</table></section>')
    for file,contents in [("controls-149.json",controls),("verified.json",rows)]:
        (folder/file).write_text(json.dumps(contents,ensure_ascii=False,indent=1),encoding="utf8")
    print(counts,"old positions covered",len(controls))
    (folder/"verification.html").write_text(f"""<!doctype html><html lang="id"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Kiln Prism 0.1.10 · Bukti uji</title>
<style>body{{background:#0b0d1e;color:#ebebff;font:15px/1.55 system-ui;margin:auto;padding:3%;max-width:1150px}}
h1,h2{{letter-spacing:-.03em}}a{{color:#c0b4ff}}strong{{color:#59dfc6}}p{{max-width:85ch}}
table{{width:100%;border-collapse:collapse;margin:20px 0 60px}}td,th{{padding:.65em;text-align:left;border-bottom:1px solid #343449;overflow-wrap:anywhere}}
th{{background:#242343;position:sticky;top:0}}section{{padding-top:1em}}tr:hover{{background:#1f213d}}</style>
<h1 id="top">Kiln Prism 0.1.10 · Pengujian internal</h1>
<p><strong>149 dari 149 posisi yang sebelumnya terbuka memiliki bukti klik di Edge.</strong> Bukti mencantumkan nomor baris dalam rekaman sesi di folder evidence. Kode a6, b2 dan release sesuai dengan nama berkas .jsonl. Semua sesi yang dihitung lulus pemeriksaan akhir.</p>
<p>Matriks memuat {counts["Edge"]+counts["DOM"]:,} posisi tombol pada 65 layar. {counts["Edge"]} diuji melalui klik browser dan {counts["DOM"]:,} melalui klik DOM terprogram. Angka tersebut mencakup navigasi berulang dan {counts["hidden"]} tombol yang tidak terlihat pada lebar desktop saat inventaris dibuat. Kontrol tambahan dalam dialog atau keadaan lain berada di luar inventaris.</p>
<p>Uji ini mencakup pembatalan di layar konfirmasi unduhan, persetujuan berkas dan pengiriman Git ke repositori lokal sementara. Uji ini tidak menyatakan bahwa semua jalur eksternal dan semua keadaan data telah diuji.</p>
<p>Pada ukuran 1440 × 900, {counts["layout"]}/65 halaman cocok untuk posisi, ukuran dan sejumlah properti CSS panel utama. {counts["identical"]}/65 cocok di seluruh piksel. Selisih mencakup data nyata, label, isi panel, dan dekorasi. Pilih nama halaman untuk rincian tombol atau jumlah piksel untuk melihat gambar.</p>
<p>Pemeriksaan piksel per area menghasilkan 65 header dan 64 sidebar yang identik. Pada 10 layar, area di antara header dan footer identik. Footer berbeda 792 piksel di tiap layar. Sebanyak {counts["pixels"]:,} dari 84.240.000 piksel berbeda pada keseluruhan galeri. Hasil per area ada dalam <a href="regions.json">regions.json</a>.</p>
<a href="index.html">Galeri 65 layar</a> · <a href="controls-149.json">149 posisi</a> · <a href="verified.json">Semua hasil</a>
<table><tr><th>Halaman</th><th>HTML</th><th>Aplikasi</th><th>Klik Edge</th><th>Panel utama</th><th>Piksel berbeda</th></tr>
{''.join(summary)}</table>{''.join(details)}</html>""",encoding="utf8")


if __name__=="__main__":
    report()

