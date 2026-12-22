import json
import shutil
from pathlib import Path

import pymupdf

from scripts.pipeline import deduplicate_files, ingest_sources, merge_pdfs


def _make_pdf(path: Path, texts: list[str], width: float = 453.5, height: float = 255.1) -> Path:
    doc = pymupdf.open()
    for t in texts:
        page = doc.new_page(width=width, height=height)
        page.insert_text((36, 60), t, fontsize=14)
    doc.save(path)
    doc.close()
    return path


def test_deduplicate_files_skips_identical_copies(tmp_path: Path):
    f1 = _make_pdf(tmp_path / "PS01.pdf", ["Slide 1"])
    f2 = tmp_path / "PS01 (1).pdf"
    shutil.copy2(f1, f2)
    f3 = _make_pdf(tmp_path / "PS02.pdf", ["Slide 2"])

    unique, skipped = deduplicate_files([f1, f2, f3])
    assert unique == [f1, f3]
    assert len(skipped) == 1
    assert skipped[0]["file"] == str(f2)
    assert skipped[0]["duplicate_of"] == str(f1)


def test_merge_pdfs_adds_toc_bookmarks(tmp_path: Path):
    p1 = _make_pdf(tmp_path / "d1.pdf", ["A1", "A2"])
    p2 = _make_pdf(tmp_path / "d2.pdf", ["B1"])
    out = tmp_path / "merged.pdf"

    info = merge_pdfs([("Deck 1", p1), ("Deck 2", p2)], out)
    assert info["pages"] == 3
    assert info["toc_count"] == 2
    assert out.exists()

    with pymupdf.open(out) as doc:
        toc = doc.get_toc()
        assert toc == [[1, "Deck 1", 1], [1, "Deck 2", 3]]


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
    assert summary["total_batches"] == 3  # Ch01: 2+1, Ch02: 2
    assert Path(summary["merged_pdf"]).exists()

    saved_manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert len(saved_manifest["batches"]) == 3
    for batch in saved_manifest["batches"]:
        for page in batch["pages"]:
            assert Path(page["png_abs"]).exists()
