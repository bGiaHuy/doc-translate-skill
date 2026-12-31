from pathlib import Path

from scripts.tex_tools import (
    assemble_master_tex,
    generate_style_template,
    sanitize_tex,
    validate_tex_chunk,
)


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


def test_sanitize_inserts_caption_break_only_before_plain_caption_text():
    sample = (
        "\\includegraphics[width=\\linewidth]{images/plot.png}\n"
        "{\\scriptsize Chú thích dưới biểu đồ}\n"
        "\\includegraphics[width=\\linewidth]{images/plot2.png}\n"
        "\\caption{Chú thích chuẩn LaTeX}\n"
        "\\includegraphics[width=\\linewidth]{images/plot3.png}\n"
        "\\captionof{figure}{Chú thích inline}\n"
        "\\includegraphics[width=\\linewidth]{images/plot4.png}\n"
        "\\end{center}\n"
    )
    cleaned, _ = sanitize_tex(sample)
    assert "images/plot.png}\\par\\vspace{3pt}\n{\\scriptsize Chú thích dưới biểu đồ}" in cleaned
    assert "images/plot2.png}\\par" not in cleaned
    assert "images/plot3.png}\\par" not in cleaned
    assert "images/plot4.png}\\par" not in cleaned


def test_sanitize_protects_brackets_inside_tcolorbox_titles():
    raw = "\\begin{tdef}[Phân phối đều trên $[a, b]$ và $X \\sim N(\\mu, \\sigma^2)$]\nNội dung\n\\end{tdef}"
    cleaned, _ = sanitize_tex(raw)
    assert "[Phân phối đều trên {$[a, b]$} và $X \\sim N(\\mu, \\sigma^2)$]" in cleaned
    # Running sanitize again should be idempotent (no double braces)
    cleaned2, _ = sanitize_tex(cleaned)
    assert cleaned2 == cleaned


def test_validate_tex_chunk_article_pass_and_failures(tmp_path: Path):
    img = tmp_path / "images" / "a.png"
    img.parent.mkdir(parents=True)
    img.write_bytes(b"fake")

    valid = (
        "\\section{Giới thiệu}\n"
        "\\begin{figure}[t]\n"
        "\\includegraphics[width=0.5\\columnwidth]{images/a.png}\n"
        "\\caption{Hình mẫu.}\n"
        "\\end{figure}\n"
    )
    res_ok = validate_tex_chunk(valid, mode="article", assets_root=tmp_path)
    assert res_ok["ok"] is True
    assert res_ok["errors"] == []

    bad = (
        "\\documentclass{article}\n"
        "\\chapter{Không hợp lệ trong article}\n"
        "\\begin{figure*}[t]\n"
        "\\begin{minipage}{0.5\\textwidth}\n"
        "\\includegraphics{images/missing.png}\n"
        "\\end{figure*}\n"
    )
    res_bad = validate_tex_chunk(bad, mode="article", assets_root=tmp_path)
    assert res_bad["ok"] is False
    joined = "\n".join(res_bad["errors"])
    assert "\\documentclass" in joined
    assert "\\chapter" in joined
    assert "Unbalanced environment 'minipage'" in joined
    assert "Missing image path: images/missing.png" in joined


def test_generate_style_template_and_assemble(tmp_path: Path):
    profile = {
        "geometry": {
            "width_pt": 612.0,
            "height_pt": 792.0,
            "page_size_guess": "letter",
            "layout_columns": 2,
            "margin_left_pt": 54.0,
            "margin_right_pt": 54.0,
            "margin_top_pt": 54.0,
            "margin_bottom_pt": 54.0,
            "columnsep_pt": 27.0,
        },
        "typography": {
            "body_font_size_pt": 10.0,
            "leading_ratio": 1.15,
            "vietnamese_font_suggestion": "Liberation Serif",
            "installed_fonts": {
                "serif": "Liberation Serif",
                "sans-serif": "Liberation Sans",
                "monospace": "DejaVu Sans Mono",
            },
        },
        "palette": {
            "background": "#FFFFFF",
            "body_text": "#000000",
            "accent_text": [],
            "accent_fills": [],
        },
    }
    tpl_path = tmp_path / "template_matched.tex"
    info = generate_style_template(profile, tpl_path, doc_class="auto")
    assert info["ok"] is True
    assert info["doc_class"] == "article"
    assert info["columns"] == 2
    tpl_txt = tpl_path.read_text(encoding="utf-8")
    assert "twocolumn" in tpl_txt
    assert "left=54.0pt" in tpl_txt
    assert "columnsep=27.0pt" in tpl_txt
    assert "Consolas" not in tpl_txt
    assert "Segoe UI" not in tpl_txt

    chunk = tmp_path / "chunks" / "c01.tex"
    chunk.parent.mkdir(parents=True)
    chunk.write_text("\\section{Mở đầu}\nNội dung tiếng Việt.\n", encoding="utf-8")

    art_out = assemble_master_tex(
        template_path=tpl_path,
        chunks=[("Bài báo 1", [chunk])],
        out_tex=tmp_path / "paper.tex",
        title="Bài báo A",
        author="Tác giả",
        font="Liberation Serif",
        mode="article",
    )
    art_txt = art_out.read_text(encoding="utf-8")
    assert "%%TITLE%%" not in art_txt
    assert "%%SECTIONS_CONTENT%%" not in art_txt
    assert "\\chapter{" not in art_txt
    assert "\\input{chunks/c01}" in art_txt

    book_out = assemble_master_tex(
        template_path=tpl_path,
        chunks=[("Chương 1", [chunk])],
        out_tex=tmp_path / "book.tex",
        title="Giáo trình A",
        author="Tác giả",
        font="Liberation Serif",
        mode="book",
    )
    book_txt = book_out.read_text(encoding="utf-8")
    assert "\\chapter{Chương 1}" in book_txt
    assert "\\input{chunks/c01}" in book_txt
