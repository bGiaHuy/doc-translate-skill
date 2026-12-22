from pathlib import Path

from scripts.tex_tools import assemble_master_tex, sanitize_tex, validate_tex_chunk

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_sanitize_strips_pua_and_replaces_unicode_outside_math():
    raw = (
        "```latex\n"
        "A \uf0b7 B\u200b\u00a0≤ 5 → OK ✅ và công thức $x ≤ 5 → y$ với:\n"
        "\\begin{align*}a ≤ b\\end{align*}\n"
        "```"
    )
    cleaned, issues = sanitize_tex(raw)
    assert issues == []
    assert "\uf0b7" not in cleaned
    assert "\u200b" not in cleaned
    assert "```" not in cleaned
    assert "$\\le$" in cleaned
    assert "$\\rightarrow$" in cleaned
    assert "[OK]" in cleaned
    # Inside math spans, original symbols are preserved untouched
    assert "$x ≤ 5 → y$" in cleaned
    assert "\\begin{align*}a ≤ b\\end{align*}" in cleaned


def test_sanitize_inserts_caption_break_only_before_caption_text():
    sample = (
        "\\includegraphics[width=\\linewidth]{images/plot.png}\n"
        "{\\scriptsize Chú thích dưới biểu đồ}\n"
        "\\includegraphics[width=\\linewidth]{images/plot2.png}\n"
        "\\end{center}\n"
        "\\includegraphics[width=\\linewidth]{images/plot3.png}\n"
        "\\\\\n"
    )
    cleaned, _ = sanitize_tex(sample)
    assert "images/plot.png}\\par\\vspace{3pt}\n{\\scriptsize Chú thích dưới biểu đồ}" in cleaned
    assert "images/plot2.png}\\par" not in cleaned
    assert "images/plot3.png}\\par" not in cleaned


def test_sanitize_protects_brackets_inside_tcolorbox_titles():
    raw = "\\begin{sdef}[Phân phối đều trên $[a, b]$ và $X \\sim N(\\mu, \\sigma^2)$]\nNội dung\n\\end{sdef}"
    cleaned, _ = sanitize_tex(raw)
    assert "[Phân phối đều trên {$[a, b]$} và $X \\sim N(\\mu, \\sigma^2)$]" in cleaned
    # Running sanitize again should be idempotent (no double braces)
    cleaned2, _ = sanitize_tex(cleaned)
    assert cleaned2 == cleaned


def test_validate_tex_chunk_beamer_pass_and_failures(tmp_path: Path):
    img = tmp_path / "images" / "a.png"
    img.parent.mkdir(parents=True)
    img.write_bytes(b"fake")

    valid = (
        "\\begin{frame}{Slide 1}{}\n"
        "\\begin{sdef}[Khái niệm]Hello\\end{sdef}\n"
        "\\includegraphics[width=0.5\\textwidth]{images/a.png}\n"
        "\\end{frame}\n"
        "\\begin{frame}{Slide 2}{}\nWorld\n\\end{frame}\n"
    )
    res_ok = validate_tex_chunk(valid, mode="beamer", expected_frames=2, assets_root=tmp_path)
    assert res_ok["ok"] is True
    assert res_ok["frames"] == 2
    assert res_ok["errors"] == []

    bad = (
        "\\documentclass{beamer}\n"
        "\\section{Nope}\n"
        "\\begin{frame}{Only 1}{}\n"
        "\\begin{itemize}\\item Missing end\n"
        "\\includegraphics{images/missing.png}\n"
        "\\end{frame}\n"
    )
    res_bad = validate_tex_chunk(bad, mode="beamer", expected_frames=2, assets_root=tmp_path)
    assert res_bad["ok"] is False
    joined = "\n".join(res_bad["errors"])
    assert "Frame count mismatch" in joined
    assert "\\documentclass" in joined
    assert "\\section" in joined
    assert "Unbalanced environment 'itemize'" in joined
    assert "Missing image path: images/missing.png" in joined


def test_assemble_master_tex_for_both_templates(tmp_path: Path):
    chunk = tmp_path / "chunks" / "c01.tex"
    chunk.parent.mkdir(parents=True)
    chunk.write_text("\\begin{frame}{Demo}{}\\end{frame}\n", encoding="utf-8")

    beamer_out = assemble_master_tex(
        template_path=REPO_ROOT / "templates" / "beamer-16x9.tex",
        chunks=[("Chương 1", [chunk])],
        out_tex=tmp_path / "slides.tex",
        title="Môn học A",
        subtitle="Phụ đề",
        author="Tác giả",
        font="Segoe UI",
        mode="beamer",
    )
    beamer_txt = beamer_out.read_text(encoding="utf-8")
    assert "%%TITLE%%" not in beamer_txt
    assert "%%SECTIONS_CONTENT%%" not in beamer_txt
    assert "\\section{Chương 1}" in beamer_txt
    assert "\\input{chunks/c01}" in beamer_txt

    book_out = assemble_master_tex(
        template_path=REPO_ROOT / "templates" / "textbook-book.tex",
        chunks=[("Chương 1", [chunk])],
        out_tex=tmp_path / "book.tex",
        title="Giáo trình A",
        subtitle="Bản đầy đủ",
        author="Tác giả",
        font="Segoe UI",
        mode="textbook",
    )
    book_txt = book_out.read_text(encoding="utf-8")
    assert "%%TITLE%%" not in book_txt
    assert "\\chapter{Chương 1}" in book_txt
    assert "\\input{chunks/c01}" in book_txt
