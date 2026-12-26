from types import SimpleNamespace as NS

from app.orchestration import team


def test_client_task_detection():
    assert team.is_order("Buatkan aplikasi untuk Android")
    assert not team.is_order("siapa anggota tim ini?")
    assert not team.is_order("halo")


def test_manager_dispatch_and_handoffs():
    agents = [
        NS(name=k, id=k, display_name=k.replace("-", " ").title()) for k in ["manager", *team.ROLES]
    ]
    tasks = team.plan("Buat desain Android dan tinjau", agents, ["manager", "unknown"], []).tasks
    assert [t.assigned_agent_slug for t in tasks] == [
        "ui-designer",
        "mobile-developer",
        "code-reviewer",
    ]
    assert tasks[-1].depends_on == ["t1", "t2"]
    for mention in ("@all", "@tagall", "tagall", "semua agen"):
        tasks = team.plan(mention + " buat desain", agents, [], []).tasks
        assert len(tasks) == 6
        assert all(t.assigned_agent_slug != "manager" for t in tasks)


def test_client_revision_checks_actual_code():
    goal = (
        "Buat tombol SIMPAN warna hijau tua Kotlin"
        + team.REV
        + "label BAYAR SEKARANG warna #0284C7"
    )
    code = 'btn.text = "BAYAR SEKARANG"\nbtn.setBackgroundColor(Color.parseColor("#0284C7"))'
    assert not team.check("mobile-developer", code, goal)
    assert team.check("mobile-developer", code.replace("Background", "Text"), goal)
    assert team.check("mobile-developer", code.replace("BAYAR SEKARANG", "SIMPAN"), goal)
    assert team.check("code-reviewer", "Ubah warna #FFFFFF", goal, code)
    assert team.check("ui-designer", code, goal)


def test_invalid_output_is_not_success():
    for text in (
        "",
        "[Insert Hexadecimal Code Here]",
        '{"task_key":"t1"}',
        "Kata yang sama berulang terus menerus sebanyak tiga kali. " * 3,
    ):
        assert team.check("ui-designer", text, "Buat desain")
    tasks = [NS(title="Reviewer", status="failed", error_json='{"message":"Gagal"}')]
    report = team.report(tasks, '{"task_key":"t1","incorrect":true}')
    assert "0/1" in report and "Gagal" in report and "task_key" not in report


def test_commented_storage_is_not_persistence():
    goal = "Rancang tombol Android Kotlin penyimpanan lokal"
    code = "button.setOnClickListener {\n// dao.insert(note)\nToast.makeText()\n}"
    assert team.check("mobile-developer", code, goal)
    assert not team.check(
        "mobile-developer",
        code.replace(
            "// dao.insert(note)", 'prefs.edit().putString("note", input.text.toString()).apply()'
        ),
        goal,
    )


def test_team_cannot_claim_unperformed_tests():
    assert team.check("code-explainer", "Hasil pengujian: semua fungsi berhasil.", "Buat aplikasi")
    assert not team.check("code-reviewer", "Langkah uji: buka kembali aplikasi.", "Buat aplikasi")


def test_wrong_background_not_masked_by_right_foreground():
    goal = "Buat tombol warna #166534"
    assert team.check("ui-designer", "Warna Latar Hex: #FFFFFF\nWarna Teks: #166534", goal)


def test_explanation_must_match_storage_key():
    history = 'getSharedPreferences("Prefs", mode).edit().putString("note", text).apply()'
    assert team.check("code-explainer", "Setiap catatan memiliki kunci unik.", "", history)
    assert team.check("code-reviewer", "Buka dua aplikasi.", "", history)
    assert not team.check("code-reviewer", "Nilai lama akan tertimpa.", "", history)
