"""Offline HTML notebook workflow. Only constrained array expressions enter the UI."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from app.orchestration.state import ManagerPlanSchema, PlannedTaskSchema

STEPS = [
    ("palette", "ui-designer", "Pilih warna aksen untuk antarmuka catatan gelap."),
    ("prototype", "fullstack-developer", "Implementasikan tambah dan hapus catatan versi awal."),
    ("audit", "code-reviewer", "Periksa hasil uji browser dan sumber masalah."),
    ("revision", "fullstack-developer", "Perbaiki validasi penambahan berdasarkan hasil uji."),
]


def requested(goal, agents):
    text = goal.split("\n\nCatatan grup:")[0].lower()
    return (
        all(
            word in text
            for word in ("buat", "aplikasi", "catatan", "html", "uji", "duplikat", "hapus")
        )
        and not re.search(r"@(?:tag)?all|tagall|semua agen|jangan (?:buat|uji|jalankan)", text)
        and all(slug in agents for _, slug, _ in STEPS)
    )


def plan(agents):
    tasks = []
    for i, (key, slug, desc) in enumerate(STEPS):
        tasks.append(
            PlannedTaskSchema(
                task_key=key,
                assigned_agent_slug=slug,
                title=agents[slug].display_name,
                description=desc,
                priority=i + 1,
                depends_on=[t.task_key for t in tasks],
            )
        )
    return ManagerPlanSchema(title="Catatan lokal · HTML", tasks=tasks)


def prompt(key, goal, history):
    instructions = {
        "palette": "Pilih satu warna aksen terang untuk latar gelap. Hanya satu kode hex #RRGGBB.",
        "prototype": (
            "Implement JavaScript array operations. Return EXACTLY two lines of JS expressions "
            "without declarations or function wrappers. Variables: items (array of strings), "
            "text (new string), index (number). First line: append text using concat. "
            "Second line: remove by position using filter with arrow parameters (item, i). "
            "Return new arrays. No explanations."
        ),
        "audit": (
            "Tinjau kode dan hasil uji Edge berikut. Jelaskan penyebab kegagalan dan satu "
            "perbaikan dengan includes. Fokus HANYA duplikat. Validasi kosong sudah lulus. "
            "Jawab dalam bahasa Indonesia tanpa JSON, kode, atau nama berkas. Dua kalimat.\n"
            + history[-1200:]
        ),
        "revision": (
            "Reviewer feedback: "
            + history.split("[audit:")[-1][:400]
            + "\nFix ONLY the JavaScript add operation. "
            "Return ONLY one JavaScript ternary expression. Given string array items "
            "and string text, use includes to return items unchanged if text exists, "
            "otherwise append text with concat. No declarations or function wrapper.\n"
            "Begin directly with items.includes(text) ?"
        ),
    }
    return "Permintaan klien: " + goal[:600] + "\nTugas Anda saja: " + instructions[key]


def expressions(raw, count):
    # Extract only the permitted expressions from a fenced response or explanation.
    compact = re.sub(r"\s+", "", raw)
    addition = r"(?:items\.concat\((?:text|\[text\])\)|\[\.\.\.items,text\])"
    revised = re.search(
        r"items\.includes\(text\)\?items:"
        + addition
        + r"|!items\.includes\(text\)\?"
        + addition
        + ":items",
        compact,
    )
    if count == 1 and revised:
        return [revised[0]]
    if count == 2:
        add = revised or re.search(addition, compact)
        remove = re.search(
            r"items\.filter\(\((?:_|item|value|note|x|el|element),([a-zA-Z]{1,20})\)=>\1!==?index\)",
            compact,
        )
        if add and remove:
            return [add[0], remove[0]]
    if count == 1:
        raise ValueError("Return one ternary: items.includes(text) ? items : items.concat(text)")
    raise ValueError("Use items.concat(text) and filter((item, i) => ...) comparing i !== index.")


HTML = Path(__file__).with_name("notebook.html").read_text(encoding="utf8")

TEST = """<script>
const results=[];
function check(label,ok){results.push([label,ok])}
function enter(s){box.value=s;q('form button').click()}
enter('  ');check('Tolak kosong',notes.length===0);
enter(' A ');enter('B');check('Tambah dua',notes.join('|')==='A|B');
notes=[];read();check('Baca ulang lokal',notes.join('|')==='A|B');
q('li button').click();check('Hapus terpilih',notes.join('|')==='B');
notes=[];read();check('Hapus permanen',notes.join('|')==='B');
enter('<b>aman</b>');check('Teks literal',!q('li b')&&notes[1]==='<b>aman</b>');
enter(' B ');check('Tolak duplikat',notes.length===2);
document.title='KILN'+JSON.stringify(results);
</script>"""


def render(color, add, remove):
    if not re.fullmatch("#[a-fA-F0-9]{6}", color):
        raise ValueError("Warna tidak valid")
    add, remove = expressions(add + "\n" + remove, 2)
    rgb = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lum = sum(
        w * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4)
        for x, w in zip(rgb, [0.2126, 0.7152, 0.0722], strict=True)
    )
    return (
        HTML.replace("ACCENT", color)
        .replace("INK", "#000" if lum > 0.179 else "#fff")
        .replace("ADD", add)
        .replace("REMOVE", remove)
    )


def test_page(html):
    edge = next(
        (
            p
            for root in ("ProgramFiles(x86)", "ProgramFiles")
            if os.environ.get(root)
            and (p := Path(os.environ[root]) / "Microsoft/Edge/Application/msedge.exe").is_file()
        ),
        None,
    )
    if not edge:
        raise ValueError("Microsoft Edge tidak ditemukan.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        path = Path(temp) / "test.html"
        path.write_text(html.replace("</html>", TEST + "</html>"), encoding="utf8")
        result = subprocess.run(
            [
                str(edge),
                "--headless",
                "--no-first-run",
                "--disable-extensions",
                "--disable-background-networking",
                "--disable-gpu",
                "--user-data-dir=" + temp + "/profile",
                "--dump-dom",
                path.as_uri(),
            ],
            capture_output=True,
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        found = re.search(r"<title>KILN(\[.*?\])</title>", result.stdout.decode(errors="replace"))
        if not found or result.returncode:
            raise ValueError("Uji browser tidak menghasilkan bukti.")
        cases = json.loads(found[1])
        if len(cases) != 7:
            raise ValueError("Uji browser tidak lengkap.")
        return dict(cases)


def verify(folder, key, raw):
    folder.mkdir(parents=True, exist_ok=True)
    if key == "palette":
        color = re.search("#[0-9a-fA-F]{6}\\b", raw)
        if not color:
            raise ValueError("Berikan satu warna hex enam digit.")
        (folder / "accent.txt").write_text(color[0])
        return "Aksen tombol: " + color[0], {}
    if key == "audit":
        if len(raw.strip()) < 15 or "task_key" in raw:
            raise ValueError("Berikan ulasan konkret.")
        if re.search(r"(?:tidak|belum).{0,60}kosong|task_key", raw, re.I):
            raise ValueError("Bahas duplikat saja sesuai hasil Edge.")
        fields = re.findall(
            r'"(?:Description|Fix|solution|issue|rekomendasi)"\s*:\s*"([^"]+)"', raw, re.I
        )
        review = " ".join(fields) if fields else raw.strip()
        if not re.search(r"dupli|includes|sudah ada|already|yang sama", review, re.I):
            raise ValueError("Jelaskan risiko duplikat dan cara pencegahannya.")
        if re.search(r"src/|\.jsx?\b|^\s*[\[{]", review):
            raise ValueError("Hanya ulasan teks tentang duplikat, tanpa nama berkas.")
        return review[:600], {}
    if key == "prototype":
        add, remove = expressions(raw, 2)
    else:
        add = expressions(raw, 1)[0]
        remove = json.loads((folder / "prototype.json").read_text())["remove"]
    html = render((folder / "accent.txt").read_text(), add, remove)
    cases = test_page(html)
    data = dict(
        add=add, remove=remove, cases=cases, sha256=hashlib.sha256(html.encode()).hexdigest()
    )
    (folder / (key + ".json")).write_text(json.dumps(data, indent=2))
    failed = [k for k, v in cases.items() if not v]
    if failed and (key == "revision" or failed != ["Tolak duplikat"]):
        raise ValueError("Edge gagal: " + ", ".join(failed))
    name = "index.html" if key == "revision" else "prototype.html"
    (folder / name).write_bytes(html.encode())
    return (
        f"Tambah: {add}\nHapus: {remove}\nEdge: {sum(cases.values())}/7 lulus. "
        + ("Gagal: " + ", ".join(failed) if failed else "Semua skenario lulus.")
    ), data


def report(folder, tasks):
    first = json.loads((folder / "prototype.json").read_text())
    final = json.loads((folder / "revision.json").read_text())
    path = folder / "index.html"
    if hashlib.sha256(path.read_bytes()).hexdigest() != final["sha256"]:
        raise ValueError("Berkas berubah setelah diuji.")
    return (
        f"Laporan Manager · Catatan lokal\n\nAplikasi: {path}\n\n"
        f"Uji awal Edge: {sum(first['cases'].values())}/7. "
        f"Uji akhir: {sum(final['cases'].values())}/7.\n"
        + " · ".join(final["cases"])
        + "\n\nTim: "
        + " → ".join(t.title for t in tasks)
        + (
            "\nPerbaikan: duplikat yang diterima versi awal kini ditolak."
            if not first["cases"]["Tolak duplikat"]
            else ""
        )
        + "\n\nValidasi tambah setelah revisi: "
        + final["add"]
        + "\nData disimpan di browser pada perangkat ini. Tidak ada sinkronisasi cloud."
    )
