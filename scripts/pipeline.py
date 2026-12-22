"""Ingestion pipeline: deduplication, LibreOffice conversion, PDF merge, PNG render."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Iterable

import pymupdf

SUPPORTED_EXTS = {".pdf", ".ppt", ".pptx", ".docx"}
CONVERT_EXTS = {".ppt", ".pptx", ".docx"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def natural_sort_key(text: str) -> list[int | str]:
    parts = re.split(r"(\d+)", text.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def find_soffice() -> str | None:
    for name in ("soffice", "soffice.com", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    win_candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.com",
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.com",
    ]
    for cand in win_candidates:
        if os.path.exists(cand):
            return cand
    return None


def convert_to_pdf(
    src: Path,
    out_dir: Path,
    soffice_path: str | None = None,
    timeout: int = 180,
) -> Path:
    src = Path(src).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".pdf":
        target = out_dir / src.name
        if src != target:
            shutil.copy2(src, target)
        return target

    soffice = soffice_path or find_soffice()
    if not soffice:
        raise RuntimeError(
            "LibreOffice (soffice) not found. Install LibreOffice to convert "
            f"{src.suffix} files to PDF."
        )

    with tempfile.TemporaryDirectory(prefix="lo_profile_") as tmp_prof:
        profile_uri = Path(tmp_prof).resolve().as_uri()
        cmd = [
            soffice,
            "--headless",
            f"-env:UserInstallation={profile_uri}",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(src),
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        expected = out_dir / f"{src.stem}.pdf"
        if res.returncode != 0 or not expected.exists():
            raise RuntimeError(
                f"LibreOffice conversion failed for {src.name} "
                f"(exit={res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        return expected


def collect_source_files(inputs: Iterable[Path], recursive: bool = False) -> list[Path]:
    found: list[Path] = []
    for raw in inputs:
        p = Path(raw).resolve()
        if not p.exists():
            raise FileNotFoundError(f"Input path does not exist: {p}")
        if p.is_file():
            if p.suffix.lower() in SUPPORTED_EXTS:
                found.append(p)
        elif p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            for child in it:
                if child.is_file() and child.suffix.lower() in SUPPORTED_EXTS:
                    found.append(child.resolve())
    return sorted(set(found), key=lambda x: natural_sort_key(x.name))


def deduplicate_files(files: list[Path]) -> tuple[list[Path], list[dict]]:
    seen: dict[str, Path] = {}
    unique: list[Path] = []
    skipped: list[dict] = []
    for path in files:
        digest = sha256_file(path)
        if digest in seen:
            skipped.append(
                {
                    "file": str(path),
                    "duplicate_of": str(seen[digest]),
                    "sha256": digest[:12],
                }
            )
        else:
            seen[digest] = path
            unique.append(path)
    return unique, skipped


def merge_pdfs(pdf_paths: list[tuple[str, Path]], out_pdf: Path) -> dict:
    out_pdf = Path(out_pdf).resolve()
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    merged = pymupdf.open()
    toc: list[list] = []
    current_page = 1
    decks_info: list[dict] = []

    for title, pdf_path in pdf_paths:
        with pymupdf.open(pdf_path) as doc:
            page_count = len(doc)
            merged.insert_pdf(doc)
            toc.append([1, title, current_page])
            decks_info.append(
                {
                    "title": title,
                    "source_pdf": str(pdf_path),
                    "start_page": current_page,
                    "end_page": current_page + page_count - 1,
                    "pages": page_count,
                }
            )
            current_page += page_count

    merged.set_toc(toc)
    merged.save(out_pdf, garbage=3, deflate=True)
    total_pages = len(merged)
    merged.close()
    return {
        "output": str(out_pdf),
        "pages": total_pages,
        "decks": decks_info,
        "toc_count": len(toc),
    }


def _extract_page_images(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    images_dir: Path,
    deck_idx: int,
    page_num: int,
    min_img_px: int,
    seen_hashes: dict[str, str],
) -> list[str]:
    saved_rels: list[str] = []
    for img_idx, img_info in enumerate(page.get_images(full=True), start=1):
        xref = img_info[0]
        base = doc.extract_image(xref)
        if not base:
            continue
        w = int(base.get("width", 0))
        h = int(base.get("height", 0))
        if w < min_img_px or h < min_img_px:
            continue
        data: bytes = base["image"]
        ext = base.get("ext", "png")
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen_hashes:
            saved_rels.append(seen_hashes[digest])
            continue
        fname = f"fig_d{deck_idx:02d}_p{page_num:03d}_{img_idx:02d}.{ext}"
        out_path = images_dir / fname
        out_path.write_bytes(data)
        rel = f"images/{fname}"
        seen_hashes[digest] = rel
        saved_rels.append(rel)
    return saved_rels


def ingest_sources(
    inputs: list[Path],
    out_dir: Path,
    merge_pdf: Path | None = None,
    dpi: int = 150,
    batch_size: int = 10,
    extract_images: bool = False,
    min_img_px: int = 80,
    recursive: bool = False,
    soffice_path: str | None = None,
) -> dict:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    converted_dir = out_dir / "converted"
    pages_dir = out_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    images_dir = out_dir / "images"
    if extract_images:
        images_dir.mkdir(parents=True, exist_ok=True)

    raw_files = collect_source_files(inputs, recursive=recursive)
    if not raw_files:
        raise FileNotFoundError(
            f"No supported files ({', '.join(sorted(SUPPORTED_EXTS))}) found."
        )

    unique_files, skipped_dups = deduplicate_files(raw_files)

    pdf_entries: list[tuple[str, Path]] = []
    for src in unique_files:
        if src.suffix.lower() in CONVERT_EXTS:
            pdf_path = convert_to_pdf(src, converted_dir, soffice_path=soffice_path)
        else:
            pdf_path = src
        pdf_entries.append((src.stem, pdf_path))

    merged_target = (
        Path(merge_pdf).resolve() if merge_pdf else out_dir / "original_merged.pdf"
    )
    merge_info = merge_pdfs(pdf_entries, merged_target)

    decks_manifest: list[dict] = []
    batches: list[dict] = []
    seen_img_hashes: dict[str, str] = {}
    total_pages = 0

    for d_idx, ((title, pdf_path), src_file) in enumerate(
        zip(pdf_entries, unique_files), start=1
    ):
        with pymupdf.open(pdf_path) as doc:
            deck_pages: list[dict] = []
            for p_idx in range(len(doc)):
                page_num = p_idx + 1
                page = doc[p_idx]
                png_name = f"d{d_idx:02d}_p{page_num:03d}.png"
                png_path = pages_dir / png_name
                page.get_pixmap(dpi=dpi).save(png_path)

                figs: list[str] = []
                if extract_images:
                    figs = _extract_page_images(
                        doc,
                        page,
                        images_dir,
                        d_idx,
                        page_num,
                        min_img_px,
                        seen_img_hashes,
                    )

                deck_pages.append(
                    {
                        "page_num": page_num,
                        "png": f"pages/{png_name}",
                        "png_abs": str(png_path),
                        "figs": figs,
                    }
                )
            total_pages += len(deck_pages)
            decks_manifest.append(
                {
                    "deck_index": d_idx,
                    "title": title,
                    "source_file": str(src_file),
                    "pdf_path": str(pdf_path),
                    "page_count": len(deck_pages),
                }
            )
            for b_num, start in enumerate(range(0, len(deck_pages), batch_size), start=1):
                chunk = deck_pages[start : start + batch_size]
                s_start = chunk[0]["page_num"]
                s_end = chunk[-1]["page_num"]
                batches.append(
                    {
                        "id": f"d{d_idx:02d}_b{b_num:02d}",
                        "deck_index": d_idx,
                        "title": title,
                        "page_range": f"{s_start}-{s_end}",
                        "pages": chunk,
                    }
                )

    manifest = {
        "summary": {
            "source_files": len(raw_files),
            "unique_decks": len(unique_files),
            "duplicates_skipped": len(skipped_dups),
            "total_pages": total_pages,
            "total_batches": len(batches),
            "extracted_images": len(seen_img_hashes),
            "dpi": dpi,
            "batch_size": batch_size,
            "merged_pdf": merge_info["output"],
            "toc_count": merge_info["toc_count"],
        },
        "duplicates_skipped": skipped_dups,
        "decks": decks_manifest,
        "batches": batches,
    }

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manifest["manifest_path"] = str(manifest_path)
    return manifest
