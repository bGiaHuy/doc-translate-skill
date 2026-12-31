import json
import shutil
from pathlib import Path

import pymupdf

from scripts.pipeline import (
    crop_pdf_region,
    deduplicate_files,
    ingest_sources,
    inspect_pdf_style,
    merge_pdfs,
)


def _make_pdf(path: Path, texts: list[str], width: float = 595.3, height: float = 841.9) -> Path:
    doc = pymupdf.open()
    for t in texts:
        page = doc.new_page(width=width, height=height)
        page.insert_text((54, 64), t, fontsize=11)
    doc.save(path)
    doc.close()
    return path


def test_deduplicate_files_skips_identical_copies(tmp_path: Path):
    f1 = _make_pdf(tmp_path / "PS01.pdf", ["Page 1"])
    f2 = tmp_path / "PS01 (1).pdf"
    shutil.copy2(f1, f2)
    f3 = _make_pdf(tmp_path / "PS02.pdf", ["Page 2"])

    unique, skipped = deduplicate_files([f1, f2, f3])
    assert unique == [f1, f3]
    assert len(skipped) == 1
    assert skipped[0]["file"] == str(f2)
    assert skipped[0]["duplicate_of"] == str(f1)


def test_merge_pdfs_adds_toc_bookmarks(tmp_path: Path):
    p1 = _make_pdf(tmp_path / "d1.pdf", ["A1", "A2"])
    p2 = _make_pdf(tmp_path / "d2.pdf", ["B1"])
    out = tmp_path / "merged.pdf"

    info = merge_pdfs([("Doc 1", p1), ("Doc 2", p2)], out)
    assert info["pages"] == 3
    assert info["toc_count"] == 2
    assert out.exists()

    with pymupdf.open(out) as doc:
        toc = doc.get_toc()
        assert toc == [[1, "Doc 1", 1], [1, "Doc 2", 3]]


def test_ingest_sources_end_to_end_on_pdfs(tmp_path: Path):
    src_dir = tmp_path / "in"
    src_dir.mkdir()
    p1 = _make_pdf(src_dir / "Ch01.pdf", ["C1-1", "C1-2", "C1-3"])
    shutil.copy2(p1, src_dir / "Ch01_copy.pdf")
    _make_pdf(src_dir / "Ch02.pdf", ["C2-1", "C2-2"])

    out_dir = tmp_path / "work"
    manifest = ingest_sources(
        inputs=[src_dir],
        out_dir=out_dir,
        merge_pdf=out_dir / "orig.pdf",
        dpi=72,
        batch_size=2,
        extract_images=False,
    )
    summary = manifest["summary"]
    assert summary["source_files"] == 3
    assert summary["unique_decks"] == 2
    assert summary["duplicates_skipped"] == 1
    assert summary["total_pages"] == 5
    assert summary["total_batches"] == 3
    assert Path(summary["merged_pdf"]).exists()

    saved_manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert len(saved_manifest["batches"]) == 3
    assert saved_manifest["style_profile"]["ok"] is True
    assert saved_manifest["style_profile"]["geometry"]["page_size_guess"] == "a4"
    for batch in saved_manifest["batches"]:
        for page in batch["pages"]:
            assert Path(page["png_abs"]).exists()


def test_inspect_pdf_style_measures_margins_leading_and_crop_region(tmp_path: Path):
    pdf_path = tmp_path / "styled.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595.3, height=841.9)  # A4 portrait
    page.draw_rect(pymupdf.Rect(0, 0, 595.3, 40), color=(0.1, 0.2, 0.5), fill=(0.1, 0.2, 0.5))
    page.insert_text((50, 80), "Main Heading Title", fontsize=18, fontname="times-bold", color=(0.1, 0.2, 0.5))
    page.insert_text(
        (50, 120),
        "Body paragraph line one in Times serif font for testing style extraction.\n"
        "Body paragraph line two in Times serif font for measuring line height.",
        fontsize=11,
        fontname="times-roman",
        color=(0, 0, 0),
    )
    doc.save(pdf_path)
    doc.close()

    profile = inspect_pdf_style(pdf_path)
    assert profile["ok"] is True
    assert profile["is_scanned"] is False
    geom = profile["geometry"]
    assert geom["page_size_guess"] == "a4"
    assert geom["orientation"] == "portrait"
    assert 40.0 <= geom["margin_left_pt"] <= 60.0
    assert geom["margin_top_pt"] >= 40.0
    typo = profile["typography"]
    assert typo["dominant_family"] == "serif"
    assert typo["line_height_pt"] > 10.0
    assert "serif" in typo["installed_fonts"]
    assert profile["palette"]["body_text"] == "#000000"
    assert "#1A3380" in profile["palette"]["accent_text"]
    assert "#1A3380" in profile["palette"]["accent_fills"]

    crop_out = tmp_path / "cropped.png"
    crop_res = crop_pdf_region(pdf_path, page_num=1, bbox=(0.05, 0.05, 0.95, 0.25), out_path=crop_out, dpi=120)
    assert crop_res["ok"] is True
    assert crop_out.exists()
    assert crop_res["width_px"] > 100
