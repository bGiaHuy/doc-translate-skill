import json
from pathlib import Path

import pymupdf

from scripts.cli import main as cli_main
from scripts.pdf_verify import compare_pdfs, parse_page_spec, verify_pdf


def _create_pdf(path: Path, pages: list[str], width: float, height: float, toc: list | None = None):
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page(width=width, height=height)
        if text:
            page.insert_text((36, 60), text, fontsize=11)
    if toc:
        doc.set_toc(toc)
    doc.save(path)
    doc.close()


def _make_sample_png(path: Path) -> Path:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 80), False)
    pix.clear_with(200)
    pix.save(path)
    return path


def test_parse_page_spec_variants():
    assert parse_page_spec("sample", 10) == [1, 2, 5, 7, 10]
    assert parse_page_spec("1,3,5-7,-1", 10) == [1, 3, 5, 6, 7, 10]
    assert parse_page_spec("all", 3) == [1, 2, 3]
    assert parse_page_spec("sample", 0) == []


def test_verify_pdf_pass_and_defects(tmp_path: Path):
    good = tmp_path / "doc_ok.pdf"
    _create_pdf(
        good,
        ["Trang 1", "Trang 2"],
        width=595.3,
        height=841.9,
        toc=[[1, "Muc 1", 1]],
    )
    res_ok = verify_pdf(good, expected_pages=2, aspect_ratio="a4", min_toc=1)
    assert res_ok["ok"] is True
    assert res_ok["blank_pages"] == []
    assert res_ok["overflow_pages"] == []
    assert res_ok["overlap_pages"] == []
    assert res_ok["untranslated_pages"] == []
    assert res_ok["pua_chars"] == 0

    # Test margin overflow + text-on-image overlap + untranslated English leakage
    img_path = _make_sample_png(tmp_path / "box.png")
    bad = tmp_path / "doc_bad.pdf"
    doc = pymupdf.open()
    # Page 1: overflow right edge + text overlapping image
    p1 = doc.new_page(width=400, height=500)
    p1.insert_image(pymupdf.Rect(50, 50, 250, 200), filename=str(img_path))
    p1.insert_text((70, 120), "Overlapping body text right on top of image", fontsize=11)
    p1.insert_text((350, 300), "Overflowing far outside the right edge of the page!", fontsize=11)
    # Page 2: untranslated English paragraph (not in References)
    p2 = doc.new_page(width=400, height=500)
    p2.insert_textbox(
        pymupdf.Rect(30, 40, 370, 260),
        "This is a long untranslated English paragraph that discusses the method and results "
        "of our experiments for this paper in detail with the data from our benchmark.",
        fontsize=11,
    )
    # Page 3: References in English should NOT trigger untranslated leakage
    p3 = doc.new_page(width=400, height=500)
    p3.insert_textbox(
        pymupdf.Rect(30, 40, 370, 260),
        "References\n\nSmith, J. 2024. The method and results of our experiments for this paper "
        "in detail with the data from our benchmark in modern agriculture.",
        fontsize=11,
    )
    doc.save(bad)
    doc.close()

    res_bad = verify_pdf(bad)
    assert res_bad["ok"] is False
    assert 1 in res_bad["overflow_pages"]
    assert 1 in res_bad["overlap_pages"]
    assert res_bad["untranslated_pages"] == [2]


def test_compare_pdfs_flagged_pages_and_partial_source_slice(tmp_path: Path):
    src = tmp_path / "orig.pdf"
    tr = tmp_path / "trans.pdf"
    img_path = _make_sample_png(tmp_path / "fig.png")

    # Source has 4 pages: p1 has text, p2 pure text, p3 has image + Figure 1, p4 pure text
    sdoc = pymupdf.open()
    for idx in range(4):
        p = sdoc.new_page(width=595.3, height=841.9)
        p.insert_textbox(pymupdf.Rect(50, 50, 540, 110), f"Trang {idx + 1} " + ("alpha " * 30), fontsize=10)
        if idx == 2:
            p.insert_image(pymupdf.Rect(50, 120, 250, 260), filename=str(img_path))
            p.insert_text((50, 290), "Figure 1: Sample plot.", fontsize=10)
    sdoc.save(src)
    sdoc.close()

    # Translated matches all 4 pages
    tdoc = pymupdf.open()
    for idx in range(4):
        p = tdoc.new_page(width=595.3, height=841.9)
        p.insert_textbox(pymupdf.Rect(50, 50, 540, 110), f"Trang {idx + 1} " + ("noi dung " * 25), fontsize=10)
        if idx == 2:
            p.insert_image(pymupdf.Rect(50, 120, 250, 260), filename=str(img_path))
            p.insert_text((50, 290), "Figure 1: Bieu do mau.", fontsize=10)
    tdoc.save(tr)
    tdoc.close()

    cmp_dir = tmp_path / "cmp_flagged"
    res = compare_pdfs(src, tr, out_dir=cmp_dir, page_spec="flagged", dpi=72, check_untranslated=False)
    assert res["ok"] is True
    assert res["mismatched_pages"] == []
    # Page 2 is pure text with no issues -> NOT flagged; pages 1 (first), 3 (visual), 4 (last) ARE flagged!
    assert res["flagged_pages"] == [1, 3, 4]
    assert len(res["rendered"]) == 3

    # Test partial source slice (e.g. Batch 1 calibration for pages 1-2)
    tr_b1 = tmp_path / "trans_b1.pdf"
    b1_doc = pymupdf.open()
    for idx in range(2):
        p = b1_doc.new_page(width=595.3, height=841.9)
        p.insert_textbox(pymupdf.Rect(50, 50, 540, 110), f"Trang {idx + 1} " + ("noi dung " * 25), fontsize=10)
    b1_doc.save(tr_b1)
    b1_doc.close()
    res_b1 = compare_pdfs(src, tr_b1, source_page_range="1-2", check_untranslated=False)
    assert res_b1["ok"] is True
    assert res_b1["source_pages"] == 2
    assert res_b1["translated_pages"] == 2


def test_compare_pdfs_handles_scanned_source(tmp_path: Path):
    img_path = _make_sample_png(tmp_path / "scan.png")
    src = tmp_path / "scanned.pdf"
    doc = pymupdf.open()
    p = doc.new_page(width=595.3, height=841.9)
    p.insert_image(pymupdf.Rect(20, 20, 575, 820), filename=str(img_path))
    doc.save(src)
    doc.close()

    tr = tmp_path / "translated.pdf"
    _create_pdf(tr, ["Noi dung da dich tu tai lieu scan."], width=595.3, height=841.9)

    res = compare_pdfs(src, tr, check_untranslated=False)
    assert res["ok"] is True
    assert res["source_is_scanned"] is True
    assert res["flagged_pages"] == [1]


def test_cli_end_to_end_commands(tmp_path: Path, capsys):
    assert cli_main(["doctor"]) == 0
    doc_out = json.loads(capsys.readouterr().out)
    assert "pymupdf" in doc_out
    assert "installed_fonts" in doc_out

    chunks_dir = tmp_path / "chunks"
    chunks_dir.mkdir()
    c1 = chunks_dir / "c01.tex"
    c2 = chunks_dir / "c02.tex"
    c1.write_text("\\section{A}\nA ≤ B\n", encoding="utf-8")
    c2.write_text("\\section{B}\nC → D\n", encoding="utf-8")

    # Batch sanitize & validate on directory
    assert cli_main(["sanitize", str(chunks_dir), "--in-place"]) == 0
    san_out = json.loads(capsys.readouterr().out)
    assert san_out["ok"] is True
    assert san_out["count"] == 2
    assert "$\\le$" in c1.read_text(encoding="utf-8")

    assert cli_main(["validate-tex", str(chunks_dir), "--mode", "article"]) == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["ok"] is True
    assert val_out["count"] == 2

    pdf = tmp_path / "sample.pdf"
    _create_pdf(pdf, ["Page 1", "Page 2"], width=595.3, height=841.9, toc=[[1, "Ch 1", 1]])

    tpl = tmp_path / "template_matched.tex"
    assert cli_main(["init-template", str(pdf), "--out", str(tpl)]) == 0
    tpl_out = json.loads(capsys.readouterr().out)
    assert tpl_out["ok"] is True
    assert tpl.exists()

    crop_png = tmp_path / "fig.png"
    assert cli_main(["crop-figure", str(pdf), "--page", "1", "--bbox", "0.05,0.05,0.5,0.3", "--out", str(crop_png)]) == 0
    crop_out = json.loads(capsys.readouterr().out)
    assert crop_out["ok"] is True
    assert crop_png.exists()

    assert cli_main(["verify", str(pdf), "--aspect-ratio", "a4", "--expected-pages", "2"]) == 0
    ver_out = json.loads(capsys.readouterr().out)
    assert ver_out["ok"] is True
