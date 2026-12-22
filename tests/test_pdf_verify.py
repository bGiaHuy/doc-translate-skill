import json
from pathlib import Path

import pymupdf

from scripts.cli import main as cli_main
from scripts.pdf_verify import parse_page_spec, verify_pdf


def _create_pdf(path: Path, pages: list[str], width: float, height: float, toc: list | None = None):
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page(width=width, height=height)
        if text:
            page.insert_text((36, 60), text, fontsize=12)
    if toc:
        doc.set_toc(toc)
    doc.save(path)
    doc.close()


def test_parse_page_spec_variants():
    assert parse_page_spec("sample", 10) == [1, 2, 5, 7, 10]
    assert parse_page_spec("1,3,5-7,-1", 10) == [1, 3, 5, 6, 7, 10]
    assert parse_page_spec("all", 3) == [1, 2, 3]
    assert parse_page_spec("sample", 0) == []


def test_verify_pdf_pass_and_failure_checks(tmp_path: Path):
    good = tmp_path / "slides_ok.pdf"
    _create_pdf(
        good,
        ["Slide 1", "Slide 2"],
        width=453.5,
        height=255.1,
        toc=[[1, "Section 1", 1]],
    )
    res_ok = verify_pdf(good, expected_pages=2, aspect_ratio="16:9", min_toc=1)
    assert res_ok["ok"] is True
    assert res_ok["blank_pages"] == []
    assert res_ok["pua_chars"] == 0

    bad = tmp_path / "slides_bad.pdf"
    _create_pdf(bad, ["Hello", "", "Broken \uf0b7"], width=595.0, height=842.0)
    res_bad = verify_pdf(bad, expected_pages=2, aspect_ratio="16:9", min_toc=1)
    assert res_bad["ok"] is False
    assert res_bad["blank_pages"] == [2]
    assert any("Aspect ratio mismatch" in f for f in res_bad["failures"])
    assert any("Expected 2 pages" in f for f in res_bad["failures"])
    assert any("TOC" in f for f in res_bad["failures"])


def test_cli_doctor_verify_render_sanitize_and_validate(tmp_path: Path, capsys):
    assert cli_main(["doctor"]) == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert "pymupdf" in doc_out
    assert doc_out["templates_present"]["beamer"] is True
    assert doc_out["templates_present"]["textbook"] is True

    tex_file = tmp_path / "chunk.tex"
    tex_file.write_text("\\begin{frame}{T}{}\nA ≤ B\n\\end{frame}\n", encoding="utf-8")
    assert cli_main(["sanitize", str(tex_file), "--in-place"]) == 0
    _ = capsys.readouterr()
    assert "$\\le$" in tex_file.read_text(encoding="utf-8")

    assert cli_main(["validate-tex", str(tex_file), "--mode", "beamer", "--expected-frames", "1"]) == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["ok"] is True

    pdf = tmp_path / "sample.pdf"
    _create_pdf(pdf, ["Page 1", "Page 2"], width=595.3, height=841.9, toc=[[1, "Ch 1", 1]])
    assert cli_main(["verify", str(pdf), "--aspect-ratio", "a4", "--expected-pages", "2"]) == 0
    ver_out = json.loads(capsys.readouterr().out)
    assert ver_out["ok"] is True

    prev_dir = tmp_path / "preview"
    assert cli_main(["render", str(pdf), "--out-dir", str(prev_dir), "--pages", "1,-1", "--dpi", "72"]) == 0
    ren_out = json.loads(capsys.readouterr().out)
    assert ren_out["count"] == 2
    for img_path in ren_out["rendered"]:
        assert Path(img_path).exists()
