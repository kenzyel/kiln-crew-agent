"""Generate self-contained web apps. Browser checks are independent of model code."""

import hashlib
import html
import json
import re
from decimal import Decimal
from typing import Literal

from playwright.sync_api import Error, sync_playwright
from pydantic import BaseModel, Field

from app.orchestration.state import ManagerPlanSchema, PlannedTaskSchema

STEPS = [
    ("design", "ui-designer", "Rancang antarmuka dan skenario pengujian sebelum implementasi."),
    ("prototype", "fullstack-developer", "Tulis aplikasi web lengkap dari berkas kosong."),
    ("audit", "code-reviewer", "Periksa kode dan bukti uji browser. Usulkan perbaikan spesifik."),
    (
        "revision",
        "fullstack-developer",
        "Perbaiki aplikasi sesuai ulasan, lalu serahkan untuk uji ulang.",
    ),
]


def requested(goal, agents):
    text = goal.split("\n\nCatatan grup:")[0].lower()
    return (
        bool(
            re.search(
                r"\b(buat(?:kan)?|bikin(?:kan)?|bangun|kembangkan|create|build|implementasikan)\b",
                text,
            )
        )
        and bool(re.search(r"\b(aplikasi|app|web|website|html|game|permainan)\b", text))
        and not re.search(
            r"@(?:tag)?all|tagall|semua agen|jangan (?:buat|uji|jalankan)|"
            r"\b(android|ios|kotlin|flutter|swift|server|backend|python)\b",
            text,
        )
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
    return ManagerPlanSchema(title="Aplikasi web lokal", tasks=tasks)


def brief(goal):
    return goal.split("\n\nCatatan grup:")[0].strip()


def instructions(goal):
    parts = re.split(r"(?i)\b(?:uji|tes|tests):\s*", brief(goal), maxsplit=1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def parse_steps(text):
    steps = []
    for item in re.split(r"[;\n]", text.strip()):
        item = item.strip().strip("\x60").strip()
        if not item:
            continue
        match = re.fullmatch(
            r"(klik|isi|cek)\s+#([A-Za-z][\w-]{0,63})(?:\s*=\s*(.{1,120}))?", item, re.I
        )
        if not match:
            raise ValueError("Gunakan hanya klik #id; isi #id=nilai; cek #id=hasil")
        action, element, value = match.groups()
        if (action.lower() == "klik") != (value is None):
            raise ValueError("Periksa format aksi uji.")
        steps.append((action.lower(), element, value))
    if (
        len(steps) > 32
        or not any(a == "klik" for a, _, _ in steps)
        or not any(a == "cek" for a, _, _ in steps)
    ):
        raise ValueError("Sertakan klik dan cek hasil, maksimal 32 langkah.")
    return steps


class Action(BaseModel):
    action: Literal["isi", "klik", "cek"]
    id: str
    value: str


class Design(BaseModel):
    design: str
    steps: list[Action] = Field(min_length=2, max_length=18)


def schema(key, goal):
    if key == "design" and not instructions(goal)[1]:
        return Design.model_json_schema()


def prompt(key, goal, folder, retry=False):
    request, contract = instructions(goal)
    parts = re.split(r"(?i)\bRevisi:\s*", request, maxsplit=1)
    if key == "design":
        return (
            "Sebagai UI Designer, rancang tampilan ringkas untuk: "
            + request
            + (
                "\nID dan skenario tetap: "
                + contract
                + "\nBerikan ide tata letak dan warna dalam dua kalimat saja."
                if contract
                else "\nReturn JSON. design: one sentence on layout and colors. steps: ordered "
                "browser tests with simple HTML id names. isi = fill input with value, "
                "klik = click button with empty value, cek = assert exact expected visible "
                "text in a result element. Include all requested numerical examples. "
                "Always click before checking the result. No units unless requested."
            )
        )
    design = (folder / "design.txt").read_text(encoding="utf8")
    tests = (folder / "tests.txt").read_text(encoding="utf8")
    if key == "prototype" and len(parts) > 1:
        request = parts[0]
        design = design.split("UJI:")[0]
    design = design.split("UJI:")[0]
    context = ""
    if key == "revision" and (folder / "revision.json").exists():
        previous = json.loads((folder / "revision.json").read_text(encoding="utf8"))
        code = (folder / "revision.txt").read_text(encoding="utf8")
        failures = [k for k, v in previous["cases"].items() if v is not True]
        if failures and all(". 1. cek " in k or "px 1. cek " in k for k in failures):
            return (
                "Only initial page rendering fails. All click tests passed. "
                "Find the existing function that renders initial values and call it "
                "once at startup. Return ONLY the missing JavaScript function call "
                "with parentheses and semicolon, no prose.\n" + code[:4500]
            )
        if retry:
            problems = {k: v for k, v in previous["cases"].items() if v is not True}
            context = (
                f"\nCurrent HTML:\n{code[:3450]}\nBrowser failures: "
                f"{json.dumps(problems, ensure_ascii=False)[:400]}. "
                "Identify the faulty event handler. Fix the logic, preserve passing behavior."
            )
    if key in ("audit", "revision") and not retry:
        data = json.loads((folder / "prototype.json").read_text(encoding="utf8"))
        code = (folder / "prototype.txt").read_text(encoding="utf8")
        feedback = (
            json.dumps(
                {k: v for k, v in data["cases"].items() if v is not True}, ensure_ascii=False
            )
            or "No failures"
        )
        if key == "audit":
            return (
                f"Permintaan: {request}\nSumber:\n{code[:3600]}\nHasil Edge: {feedback}\n"
                "Angka px adalah lebar layar. Hanya kegagalan ditampilkan, jangan menebak. "
                "Tulis dua kalimat bahasa Indonesia: temuan berdasarkan hasil tersebut dan "
                "saran konkret. Tanpa JSON, tanpa kode. Jangan mengarang nama berkas."
            )
        review = (folder / "review.txt").read_text(encoding="utf8")
        context = (
            f"\nPrevious source:\n{code[:3700]}\nEdge failures: {feedback}\n"
            f"Review: {review[:420]}\nFix failures. Preserve working features."
        )
        if "JavaScript" in data["cases"]:
            context = f"\nReimplement cleanly. Edge failures: {feedback}"
    if key == "prototype" and len(parts) > 1:
        tests = tests.split("||")[0]
    sequence = "; ".join(
        {"klik": "click", "isi": "fill", "cek": "expect"}[a] + " " + el + ("=" + v if v else "")
        for a, el, v in parse_steps(tests.replace("||", ";"))
    )
    roles = {"klik": "button", "isi": "input", "cek": "output with exact text"}
    controls = dict.fromkeys(
        f'{roles[a]} id="{el}"' for a, el, _ in parse_steps(tests.replace("||", ";"))
    )
    return (
        f"Write a complete offline single-page HTML app for: {request}\n"
        f"Design: {design[:300]}\nRequired visible elements: " + ", ".join(controls) + ". "
        "Display numbers alone in output elements; keep labels outside them. "
        "No simulated clicks, no test code, no hardcoded answers. Only respond to user input."
        + context
        + "\nVerify logic against this sequential case (each click is a separate user action): "
        + sequence[:750]
        + ". No test code. Use a stack of previous states for Undo if requested."
        + "\nReturn the ENTIRE HTML document starting with <!doctype html> and ending </html>. "
        "Inline concise CSS and vanilla JavaScript. No libraries, no external resources, "
        "no storage APIs, no forms, no alert(). Show errors inline. Use document.getElementById. "
        "Use Indonesian labels. Responsive, polished. Under 550 tokens. Only code. "
        "Exact element IDs: " + ", ".join(controls)
    )


def source(raw):
    match = re.search(r"(?is)(?:<!doctype\s+html>\s*)?<html\b.*?</html\s*>", raw)
    if not match:
        raise ValueError(
            "HTML incomplete. Return a shorter complete HTML document, including </html>."
        )
    code = match[0]
    if not re.search(r"<script\b", code, re.I):
        raise ValueError("Tambahkan JavaScript untuk fungsi interaktif.")
    if blocked := re.search(
        r"<(?:iframe|object|embed|base|link|frame|portal)\b|http-equiv|"
        r"\b(?:fetch|open|eval|import|require|confirm|prompt)\s*\(|"
        r"\b(?:location|localStorage|sessionStorage|XMLHttpRequest|WebSocket|Worker|"
        r"sendBeacon|RTCPeerConnection|indexedDB|postMessage)\b|"
        r"\b(?:href|action|src)\s*=\s*['\"]?(?!['\"#])[^ >]+",
        code,
        re.I,
    ):
        raise ValueError(
            f"Hapus {blocked[0][:30]}. Gunakan kode lokal saja tanpa navigasi atau jaringan."
        )
    return code


def isolated(code):
    # The container supplies permissions only. All UI and behavior come from the agent.
    policy = (
        "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "img-src data:; frame-src 'self' about:; base-uri 'none'; form-action 'none'"
    )
    return (
        "<!doctype html><meta charset=utf-8>"
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="Content-Security-Policy" content="' + policy + '">'
        "<style>body{margin:0}iframe{display:block;border:none;width:100%;height:100vh}</style>"
        '<iframe title="Aplikasi lokal" sandbox="allow-scripts" srcdoc="'
        + html.escape(code)
        + '"></iframe>'
    )


def matches(actual, expected):
    if actual == expected:
        return True
    # A single numeric result may be formatted with a label, unit and trailing zeros.
    number = r"[+-]?\d+(?:\.\d+)?"
    if not re.fullmatch(number, expected):
        return False
    result = re.fullmatch(r"(?:[\w\s]+:\s*)?(" + number + r")\s*(?:°?[a-zA-Z]+|%)?", actual)
    return bool(result and Decimal(result[1]) == Decimal(expected))


def run_tests(path, steps):
    cases = {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True, timeout=15000)
        try:
            ctx = browser.new_context(offline=True, accept_downloads=False, service_workers="block")
            ctx.route(
                "**/*", lambda r: r.continue_() if r.request.url == path.as_uri() else r.abort()
            )
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)[:120]))
            page.set_default_timeout(1200)
            page.goto(path.as_uri(), timeout=6000)
            for width in (1080, 390):
                page.set_viewport_size({"width": width, "height": 820})
                if width == 390:
                    page.reload(timeout=6000)
                frame = page.frame_locator("iframe")
                for i, (action, element, value) in enumerate(steps):
                    label = f"{width}px {i + 1}. {action} #{element}" + (
                        "=" + value if value else ""
                    )
                    try:
                        target = frame.locator("#" + element)
                        if action == "klik":
                            target.click()
                        elif action == "isi":
                            target.fill(value)
                        else:
                            target.wait_for(state="visible")
                            page.wait_for_timeout(80)
                            actual = target.evaluate("el=>String(el.value ?? el.innerText).trim()")
                            if not matches(actual, value):
                                cases[label] = "terbaca " + actual[:60]
                                continue
                        cases[label] = True
                    except Error:
                        cases[label] = "elemen tidak dapat digunakan"
                        break
                cases[f"{width}px tata letak"] = frame.locator("body").evaluate(
                    "el=>el.ownerDocument.documentElement.scrollWidth<=el.ownerDocument.documentElement.clientWidth+1"
                )
            if errors:
                cases["JavaScript"] = errors[0]
        finally:
            browser.close()
    return cases


def verify(folder, key, raw, goal):
    folder.mkdir(parents=True, exist_ok=True)
    if key == "design":
        _, tests = instructions(goal)
        if not tests:
            draft = Design.model_validate_json(raw)
            pairs = re.findall(
                r"([+-]?\d+(?:\.\d+)?)\s*(?:menjadi|->|→)\s*([+-]?\d+(?:\.\d+)?)", goal
            )
            if pairs and len({s.id for s in draft.steps if s.action == "isi"}) == 1:
                cycle = []
                for action in draft.steps:
                    cycle.append(action)
                    if action.action == "cek":
                        break
                if [s.action for s in cycle] == ["isi", "klik", "cek"]:
                    draft.steps = [
                        step.model_copy(update={"value": value})
                        for first, last in pairs
                        for step, value in zip(cycle, [first, "", last], strict=True)
                    ]
            tests = "; ".join(
                f"{s.action} #{s.id.lstrip('#')}" + ("=" + s.value if s.action != "klik" else "")
                for s in draft.steps
            )
            raw = draft.design + "\nUJI: " + tests
        parse_steps(tests.replace("||", ";"))
        (folder / "tests.txt").write_text(tests, encoding="utf8")
        (folder / "design.txt").write_text(raw[:600], encoding="utf8")
        return raw[:600], {}
    if key == "audit":
        if len(raw.strip()) < 15 or "task_key" in raw:
            raise ValueError("Tulis ulasan singkat berdasarkan uji Edge.")
        (folder / "review.txt").write_text(raw, encoding="utf8")
        return raw[:600], {}
    if key == "revision" and (folder / "revision.txt").exists():
        call = re.fullmatch(
            r"(?:\x60{3}(?:javascript|js)?\s*)?([a-zA-Z_$][\w$]*\(\));?\s*(?:\x60{3})?", raw.strip()
        )
        if call:
            old = (folder / "revision.txt").read_text(encoding="utf8")
            if "function " + call[1] not in old:
                raise ValueError("Panggil fungsi tampilan yang sudah didefinisikan.")
            before, sep, after = old.rpartition("</script>")
            raw = before + "\n" + call[1] + ";\n" + sep + after
    code = source(raw)
    payload = isolated(code).encode()
    steps = parse_steps((folder / "tests.txt").read_text(encoding="utf8").replace("||", ";"))
    candidate = folder / (key + ".html")
    (folder / (key + ".txt")).write_text(code, encoding="utf8")
    candidate.write_bytes(payload)
    try:
        cases = run_tests(candidate, steps)
    except Error as exc:
        raise ValueError("Browser gagal menjalankan dokumen: " + str(exc)[:160]) from exc
    data = {"cases": cases, "sha256": hashlib.sha256(payload).hexdigest()}
    (folder / (key + ".json")).write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8"
    )
    failed = [f"{k}: {v}" for k, v in cases.items() if v is not True]
    summary = f"Edge: {len(cases) - len(failed)}/{len(cases)} lulus. " + (
        " | ".join(failed[:3]) if failed else "Desktop dan ponsel lulus."
    )
    if key == "revision":
        if failed:
            raise ValueError(summary)
        (folder / "index.html").write_bytes(payload)
    return f"Sumber HTML: {len(code)} karakter.\n" + summary, data


def report(folder, tasks):
    path = folder / "index.html"
    first, final = [
        json.loads((folder / (k + ".json")).read_text(encoding="utf8"))
        for k in ("prototype", "revision")
    ]
    if hashlib.sha256(path.read_bytes()).hexdigest() != final["sha256"] or not all(
        v is True for v in final["cases"].values()
    ):
        raise ValueError("Bukti uji akhir tidak cocok.")
    failed = [k for k, v in first["cases"].items() if v is not True]
    return (
        f"Laporan Manager · Aplikasi web lokal\n\n{path}\n\n"
        + "Tim: "
        + " → ".join(t.title for t in tasks)
        + f"\nUji awal: {len(first['cases']) - len(failed)}/{len(first['cases'])}. "
        + ("Kendala: " + ", ".join(failed[:3]) if failed else "")
        + f"\nUji setelah revisi: {len(final['cases'])}/{len(final['cases'])}"
        " lulus di Edge (1080 dan 390 px)."
        + "\nPengujian terbatas pada skenario di tests.txt. Data hanya selama halaman terbuka."
    )
