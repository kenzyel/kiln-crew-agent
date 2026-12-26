import json
import re

from pydantic import Field

from app.orchestration.state import ManagerPlanSchema, PlannedTaskSchema


class GroupPlan(ManagerPlanSchema):
    tasks: list[PlannedTaskSchema] = Field(min_length=1, max_length=200)


REV = "\nArahan terbaru klien: "
ROLES = {
    "ux-researcher": (
        "ux|riset|usability|pengguna",
        "Berikan satu skenario uji pengguna dan kriteria keberhasilan.",
    ),
    "ui-designer": (
        "ui|desain|design|warna|tombol|layar|tampilan|antarmuka|visual",
        (
            "Hanya spesifikasi visual: teks, posisi, warna latar hex dan warna teks. "
            "Jangan sebut angka rasio kontras. Tanpa kode program."
        ),
    ),
    "fullstack-developer": (
        "web|api|database|fullstack|aplikasi|penyimpanan|backend|frontend|website|luring",
        (
            "Jelaskan hanya alur data, struktur penyimpanan dan penanganan kegagalan "
            "sesuai permintaan klien, tanpa kode tampilan."
        ),
    ),
    "mobile-developer": (
        "android|ios|mobile|ponsel|kotlin|flutter|swift",
        "Tulis kode mobile konkret sesuai platform dan keputusan desain rekan.",
    ),
    "code-reviewer": (
        "review|periksa|cek|tinjau|audit|validasi|risiko",
        "Periksa hasil rekan. Sebutkan risiko spesifik dan koreksi yang tepat.",
    ),
    "code-explainer": (
        "jelaskan|penjelasan|terangkan|arti|pemula",
        "Jelaskan cara kerja rancangan rekan untuk klien. Belum diuji. Tanpa menyalin kode.",
    ),
}
HEX = re.compile(r"#[0-9a-f]{6}\b", re.I)


def is_order(text):
    return bool(
        re.search(
            (
                r"\b(buat(?:kan)?|bikin(?:kan)?|siapkan|kerjakan|kembangkan|bangun|"
                r"rancang(?:kan)?|desain(?:kan)?|implementasi(?:kan)?|susun(?:kan)?|"
                r"delegasikan|tugaskan|tolong|minta|bantu|perbaiki|analisis|evaluasi|"
                r"tinjau|review|create|build|implement|design|plan|develop|tagall|"
                r"saya ingin|aku ingin|saya mau|aku mau|bagi tugas|tolong koordinasikan)\b"
            ),
            text,
            re.I,
        )
    )


def plan(goal, agents, suggested, targets):
    roster = {a.name: a for a in agents if a.name != "manager"}
    names = [
        k
        for k, a in roster.items()
        if a.id in targets or re.search(r"\b" + re.escape(a.display_name) + r"\b", goal, re.I)
    ]
    if (
        re.search(r"(?<!\w)(@all|tagall|semua agen|seluruh tim|semua anggota)\b", goal, re.I)
        and not targets
    ):
        names = list(roster)
    if not names:
        names = [
            k
            for k, (pattern, _) in ROLES.items()
            if k in roster and re.search(r"\b(" + pattern + r")\b", goal, re.I)
        ]
        if not names:
            names.extend(k for k in suggested if k in roster)
    order = list(ROLES)
    names = sorted(names or list(roster)[:1], key=lambda k: order.index(k) if k in order else 2)
    tasks = []
    for i, k in enumerate(names):
        a = roster[k]
        desc = ROLES[k][1] if k in ROLES else a.description or a.role
        tasks.append(
            PlannedTaskSchema(
                task_key=f"t{i + 1}",
                title=a.display_name[:160],
                description=desc[:4000],
                assigned_agent_slug=k,
                depends_on=[f"t{j + 1}" for j in range(max(0, i - 8), i)],
                priority=i + 1,
            )
        )
    return GroupPlan(
        title=goal.strip()[:100] or "Tim", summary="Serah terima berurutan.", tasks=tasks
    )


def color(goal):
    for part in reversed(goal.split(REV)):
        codes = HEX.findall(part)
        if codes:
            return codes[-1]
        for label, value in [
            ("hijau tua", "#14532D"),
            ("biru tua", "#1E3A8A"),
            ("merah tua", "#991B1B"),
        ]:
            if label in part.lower():
                return value
    return ""


def label(goal):
    matches = re.findall(
        r'\b(?:[Ll]abel|[Tt]ombol)\s*[:=]?\s*["“]?([A-Z][A-Z0-9]*(?: [A-Z][A-Z0-9]*)*)\b', goal
    )
    return matches[-1] if matches else ""


def spec_in_history(goal, history):
    return bool(color(goal) and color(goal).lower() in history.lower() and label(goal) in history)


def local_save(goal):
    return bool(
        re.search(r"\b(kotlin|android)\b", goal, re.I)
        and re.search(r"\b(lokal|offline)\b", goal, re.I)
        and re.search("simpan|nyimpan|save", goal, re.I)
    )


def fixed_key(history):
    match = re.search(r'\.putString\(\s*"([^"$]+)"\s*,', history)
    return match[1] if match and "getSharedPreferences(" in history else None


def prompt(name, desc, goal, history, slug=""):
    key = fixed_key(history)
    if key and slug == "code-explainer":
        return (
            f"Jelaskan untuk klien dalam dua kalimat bahasa Indonesia: kode rekan memakai "
            f"SharedPreferences dengan satu kunci tetap {key!r}. Menyimpan catatan kedua "
            "menimpa catatan pertama. Jelaskan batasan ini saja, tanpa contoh kode."
        )
    if slug == "mobile-developer" and "kotlin" in goal.lower() and "tombol" in goal.lower():
        desc += (
            " Kotlin Android: hanya cuplikan singkat memakai Button yang sudah "
            "tersedia. Atur button.text dan "
            "button.setBackgroundColor(Color.parseColor(...))."
        )
    if label(goal):
        desc += " Label terbaru: " + label(goal) + "."
    if "lokal" in goal.lower() or "offline" in goal.lower():
        desc += " Penyimpanan hanya di perangkat."
    if slug == "code-reviewer":
        desc += " Jangan mengarang masalah. Periksa kode aktual terhadap arahan terbaru."
        if "kotlin" in goal.lower() and "tombol" in goal.lower() and spec_in_history(goal, history):
            desc = (
                "Label dan warna sudah sesuai, jangan membahas atau mengubahnya. Tinjau "
                "hanya satu risiko saat menjalankan cuplikan Kotlin Android dari Mobile "
                "Developer dan berikan langkah uji di perangkat. Tanpa menulis ulang "
                "kode."
            )
    if local_save(goal):
        if slug in ("fullstack-developer", "mobile-developer") and not re.search(
            "room|sqlite|datastore", goal, re.I
        ):
            desc += " Untuk satu catatan gunakan SharedPreferences. "
        if slug == "mobile-developer":
            history = history[-850:]
            desc += (
                " Tulis hanya isi onCreate setelah layout siap. button dan input sudah "
                "ada. Sertakan setOnClickListener dan penyimpanan teks input nyata. "
                "Gunakan getSharedPreferences, edit().putString(key, "
                "input.text.toString()).apply() kecuali klien menentukan teknologi lain. "
                "Tanpa import, kelas, komentar atau Toast."
            )
        if slug == "code-reviewer":
            desc += (
                " Periksa apakah data bertahan setelah aplikasi ditutup lalu dibuka lagi "
                "dengan membaca kembali kunci yang sama. Penyimpanan ini lokal."
            )
    spec = color(goal)
    if (
        slug == "ui-designer"
        and spec
        and "tombol" in goal.lower()
        and "warna teks" not in goal.lower()
    ):
        desc += f" Warna LATAR tombol wajib {spec}. Pilih teks kontras."
    if (
        slug == "code-reviewer"
        and "kotlin" in goal.lower()
        and "tombol" in goal.lower()
        and spec_in_history(goal, history)
    ):
        code = history.split("Mobile Developer]")[-1].split("\x60\x60\x60\n")[0]
        if fixed_key(code):
            return (
                f"Review singkat: SharedPreferences.putString memakai kunci tetap "
                f"{fixed_key(code)!r}. Jelaskan dalam dua kalimat bahasa Indonesia mengapa "
                "catatan sebelumnya tertimpa dan bagaimana memakai tabel Room dengan ID "
                "per catatan untuk menyimpan riwayat. Tanpa kode atau langkah pengujian."
            )
        logic = "\n".join(
            line for line in code.splitlines() if not HEX.search(line) and ".text =" not in line
        )
        return (
            "Tinjau logika Android berikut:\n"
            + logic[-1000:]
            + "\n"
            + desc
            + "\nBahasa Indonesia. Hanya satu risiko runtime dan satu langkah pengujian. "
            "Tidak ada hasil pengujian aktual."
        )
    if slug == "mobile-developer" and local_save(goal) and "kotlin" in goal.lower():
        if label(goal) and spec and not re.search("room|sqlite|datastore", goal, re.I):
            store = (
                "SharedPreferences"
                if "sharedpreferences" in history.lower()
                else "penyimpanan lokal"
            )
            return (
                f"Klien: {goal}\nKeputusan tim: {store}.\n"
                "Jawab dengan satu blok Kotlin Android di Activity. Sudah ada button: Button "
                "dan input: EditText. Tulis tiga langkah dalam kode, tanpa penjelasan:\n"
                f'1. button.text = "{label(goal)}"\n'
                f'2. button.setBackgroundColor(Color.parseColor("{spec}"))\n'
                "3. button.setOnClickListener untuk menyimpan input.text.toString() "
                "ke getSharedPreferences dengan edit().putString dan apply()."
            )
    return (
        f"Anda hanya {name}. Jawab dalam bahasa Indonesia. Tulis hanya hasil bagian Anda, "
        "bukan rencana atau jawaban atas nama rekan. Maksimal 80 kata. Tanpa "
        "JSON atau placeholder. "
        "Jangan mengaku sudah menjalankan kode.\n"
        f"Permintaan klien: {goal[:1500]}\nRiwayat kerja rekan:\n{history[-2400:]}\n"
        f"Arahan terakhir mengesampingkan arahan lama: {goal.split(REV)[-1][-800:]}\n"
        f"Tugas Anda: {desc}\n"
        + (f"Gunakan warna {spec}." if spec and slug in ("ui-designer", "mobile-developer") else "")
        + " Jawab hanya dalam bahasa Indonesia."
    )


def check(slug, text, goal, history=""):
    s = text.strip()
    if slug in ("code-reviewer", "code-explainer", "manager") and fixed_key(history):
        if re.search(
            r"(?:memiliki|menggunakan) kunci unik|tidak (?:akan |ada risiko )?menimpa|"
            r"dua (?:buah )?aplikasi|kedua aplikasi",
            s,
            re.I,
        ):
            return "Gunakan satu aplikasi. Kunci tetap menyebabkan nilai lama tertimpa."
    if slug in ("code-explainer", "manager", "code-reviewer") and re.search(
        r"hasil (?:pengujian|uji|tes)\s*:|fungsi .{0,45}berhasil|(?:uji|tes) (?:lulus|berhasil)"
        r"|(?:sudah|telah) (?:teruji|diuji|dijalankan|dideploy|diterapkan)\b",
        s,
        re.I,
    ):
        return "Jelaskan hanya rancangan dan hal yang masih perlu diuji, tanpa klaim keberhasilan."
    if re.search(
        r"(?:telah|sudah|berhasil) (?:diuji|dijalankan|dideploy|diterapkan) (?:di|pada|dengan)",
        s,
        re.I,
    ):
        return "Jangan menyatakan pengujian yang tidak dilakukan."
    if len(s) < 4 or re.search(
        r"\[insert|placeholder|your[_ ](?:code|color)|\bTODO\b|#XXXXXX|<isi |<kode |task_key",
        s,
        re.I,
    ):
        return "Ganti isian sementara dengan hasil konkret."
    if re.match(r"^(?:\x60{3}json\s*)?[\[{]", s, re.I) and "json" not in goal.lower():
        return "Jawab dengan teks biasa tanpa JSON."
    if re.search(r"(.{40,240}?)\s*\1\s*\1", s[:4000]):
        return "Hapus pengulangan kalimat."
    if (
        slug == "code-reviewer"
        and spec_in_history(goal, history)
        and re.search(
            r"kesalahan warna|warna (?:yang digunakan |tombol )?(?:tidak|salah)|"
            r"label tombol belum sesuai|ubah warna|bukan penyimpanan lokal",
            s,
            re.I,
        )
    ):
        return "Fokus pada risiko runtime dan cara uji. Jangan ubah spesifikasi desain."
    if (
        slug in ("code-reviewer", "code-explainer", "manager")
        and color(goal)
        and any(
            c.lower() != color(goal).lower() and c.lower() not in history.lower()
            for c in HEX.findall(s)
        )
    ):
        return (
            "Jangan usulkan warna baru. Periksa fungsi saat digunakan dan jelaskan cara mengujinya."
        )
    if (
        slug == "code-reviewer"
        and local_save(goal)
        and re.search(r"mode pesawat|koneksi internet|penyimpanan eksternal", s, re.I)
    ):
        return "Penyimpanan lokal tidak memerlukan internet. Uji baca kembali saat offline."
    if slug in ("ui-designer", "ux-researcher", "code-explainer") and re.search(
        r"\x60{3}kotlin|\.setBackgroundColor\(|\.setTextColor\(", s, re.I
    ):
        return "Tulis hanya penjelasan sesuai peran tanpa kode program."
    if (
        slug in ("fullstack-developer", "mobile-developer")
        and re.search(r"\b(lokal|offline)\b", goal, re.I)
        and "firebase" in s.lower()
    ):
        return "Gunakan hanya penyimpanan lokal sesuai hasil rekan."
    if slug in ("ui-designer", "mobile-developer") and label(goal) and label(goal) not in s:
        return "Gunakan label persis " + label(goal) + "."
    if slug == "mobile-developer" and "kotlin" in goal.lower() and "tombol" in goal.lower():
        s = re.sub(r"/\*.*?\*/|//[^\n]*", "", s, flags=re.S)
        if local_save(goal):
            if not re.search(r"\.setOnClickListener\b", s) or not (
                re.search(r"\.putString\(", s)
                and re.search(r"\.(apply|commit)\(\)", s)
                or re.search(r"\.(insert|upsert|save|execSQL|writeText|appendText|updateData)\(", s)
            ):
                return (
                    "Implementasikan aksi klik nyata, bukan komentar. Gunakan "
                    "button.setOnClickListener dengan getSharedPreferences dan "
                    "edit().putString(...).apply()."
                )
        if label(goal) and not re.search(
            r'(?:\.text\s*=|setText\(|Text\(|text\s*=)\s*"' + re.escape(label(goal)) + '"', s
        ):
            return 'Tulis kode button.text = "' + label(goal) + '".'
        if (
            color(goal)
            and "warna teks" not in goal.lower()
            and not re.search(
                r"(?:setBackgroundColor|backgroundTintList|containerColor|backgroundColor)[^\n]*"
                + re.escape(color(goal)),
                s,
                re.I,
            )
        ):
            return (
                'Atur latar tombol dengan button.setBackgroundColor(Color.parseColor("'
                + color(goal)
                + '")).'
            )
    if slug in ("ui-designer", "mobile-developer") and re.search(
        "warna|hex|#[a-f0-9]{6}", goal, re.I
    ):
        expected = color(goal)
        if (
            slug == "ui-designer"
            and expected
            and "tombol" in goal.lower()
            and "warna teks" not in goal.lower()
        ):
            bg = re.search(r"(?:latar|background)[^#\n]{0,32}(#[0-9a-f]{6})", s, re.I)
            if bg and bg[1].lower() != expected.lower():
                return "Perbaiki warna latar tombol menjadi " + expected + "."
        if not expected and slug == "mobile-developer" and HEX.search(history):
            expected = HEX.search(history)[0]
        if not HEX.search(s) or expected and expected.lower() not in s.lower():
            return "Sertakan warna " + (expected or "hex enam digit") + " sesuai arahan."
    if (
        slug == "mobile-developer"
        and "kotlin" in goal.lower()
        and not re.search(
            r"\b(val|var|fun|Button|setOnClickListener|setBackgroundColor|Color|Text)\b", s
        )
    ):
        return "Sertakan cuplikan kode Kotlin."
    return ""


def report(tasks, summary, goal=""):
    count = sum(t.status == "completed" for t in tasks)
    lines = [f"Laporan Manager · {count}/{len(tasks)} hasil lolos pemeriksaan teks."]
    evidence = "\n".join(t.output_summary or "" for t in tasks if t.status == "completed")
    key = fixed_key(evidence)
    if key:
        lines.append(
            f'Pemeriksaan kode: kunci tetap "{key}" hanya menyimpan nilai terakhir. '
            "Uji dengan menyimpan A lalu B dalam aplikasi yang sama dan baca ulang kunci itu."
        )
    if label(goal) or color(goal):
        lines.append("Arahan klien: " + " · ".join(filter(None, [label(goal), color(goal)])))
    if (
        count == len(tasks)
        and 25 < len(summary.strip()) < 600
        and not check("manager", summary, goal, evidence)
        and not re.search(
            r"telah (dibuat|di|berhasil)|sudah (di|berhasil)|belum diubah|task_key", summary, re.I
        )
    ):
        lines.append(summary.strip()[:900])
    for t in tasks:
        result = (t.output_summary or "").strip() if t.status == "completed" else ""
        reason = json.loads(t.error_json or "{}").get("message")
        lines.append(
            f"• {t.title}: " + (result[:450] or reason or "Belum selesai karena dependensi.")
        )
    lines.append("Kode belum dijalankan atau diterapkan ke proyek.")
    return "\n\n".join(lines)
