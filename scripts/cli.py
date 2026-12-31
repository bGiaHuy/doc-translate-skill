"""Command-line interface for doc-translate-skill (doctranslate)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.pdf_verify import compare_pdfs, render_pdf_pages, verify_pdf
from scripts.pipeline import (
    crop_pdf_region,
    detect_system_fonts,
    find_soffice,
    ingest_sources,
    inspect_pdf_style,
)
from scripts.tex_tools import (
    assemble_master_tex,
    compile_tex,
    find_tex_engine,
    generate_style_template,
    sanitize_tex,
    validate_tex_chunk,
)


def _print_json(data: dict) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _resolve_tex_files(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in inputs:
        p = Path(raw).resolve()
        if p.is_dir():
            files.extend(sorted(p.glob("*.tex")))
        elif p.exists():
            files.append(p)
        else:
            raise FileNotFoundError(f"TeX path not found: {p}")
    if not files:
        raise FileNotFoundError("No .tex files found in the provided inputs.")
    return files


def _cmd_doctor(args: argparse.Namespace) -> int:
    soffice = find_soffice()
    tectonic = find_tex_engine("tectonic", tectonic_path=args.tectonic_path)
    xelatex = find_tex_engine("xelatex")
    lualatex = find_tex_engine("lualatex")
    fonts = detect_system_fonts()
    report = {
        "python": sys.version.split()[0],
        "pymupdf": pymupdf.__version__,
        "libreoffice": soffice,
        "tectonic": tectonic[1] if tectonic else None,
        "xelatex": xelatex[1] if xelatex else None,
        "lualatex": lualatex[1] if lualatex else None,
        "installed_fonts": fonts,
        "ready": {
            "ingest_pdf": True,
            "ingest_office": soffice is not None,
            "compile_latex": any((tectonic, xelatex, lualatex)),
        },
    }
    _print_json(report)
    return 0


def _cmd_ingest(args: argparse.Namespace) -> int:
    inputs = [Path(p) for p in args.inputs]
    manifest = ingest_sources(
        inputs=inputs,
        out_dir=Path(args.out_dir),
        merge_pdf=Path(args.merge_pdf) if args.merge_pdf else None,
        dpi=args.dpi,
        batch_size=args.batch_size,
        extract_images=args.extract_images,
        min_img_px=args.min_img_px,
        recursive=args.recursive,
        soffice_path=args.soffice_path,
    )
    _print_json(
        {
            "ok": True,
            "manifest_path": manifest["manifest_path"],
            **manifest["summary"],
            "style_profile": manifest.get("style_profile"),
            "duplicates_skipped": manifest["duplicates_skipped"],
        }
    )
    return 0


def _cmd_inspect_style(args: argparse.Namespace) -> int:
    profile = inspect_pdf_style(Path(args.pdf), sample_pages=args.sample_pages)
    _print_json(profile)
    return 0 if profile.get("ok") else 1


def _cmd_init_template(args: argparse.Namespace) -> int:
    src = Path(args.source).resolve()
    if src.suffix.lower() == ".json":
        data = json.loads(src.read_text(encoding="utf-8"))
        profile = data.get("style_profile", data)
    else:
        profile = inspect_pdf_style(src)
    res = generate_style_template(
        style_profile=profile,
        out_path=Path(args.out),
        doc_class=args.doc_class,
    )
    _print_json(res)
    return 0 if res.get("ok") else 1


def _cmd_crop_figure(args: argparse.Namespace) -> int:
    parts = [float(x.strip()) for x in args.bbox.split(",")]
    if len(parts) != 4:
        raise ValueError("--bbox must have 4 comma-separated numbers: x0,y0,x1,y1")
    res = crop_pdf_region(
        pdf_path=Path(args.pdf),
        page_num=args.page,
        bbox=(parts[0], parts[1], parts[2], parts[3]),
        out_path=Path(args.out),
        dpi=args.dpi,
        normalized=True if args.normalized else (False if args.points else None),
    )
    _print_json(res)
    return 0


def _cmd_sanitize(args: argparse.Namespace) -> int:
    files = _resolve_tex_files(args.inputs)
    assets_root = Path(args.assets_root) if args.assets_root else None
    results: list[dict] = []
    all_ok = True

    if len(files) == 1 and not args.in_place and not args.out:
        raw = files[0].read_text(encoding="utf-8")
        cleaned, issues = sanitize_tex(raw, assets_root=assets_root, check_images=bool(assets_root))
        print(cleaned, end="")
        return 0 if not issues else 1

    for fpath in files:
        raw = fpath.read_text(encoding="utf-8")
        cleaned, issues = sanitize_tex(raw, assets_root=assets_root, check_images=bool(assets_root))
        out_path = fpath if args.in_place or len(files) > 1 else Path(args.out).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(cleaned, encoding="utf-8")
        if issues:
            all_ok = False
        results.append({"file": str(out_path), "ok": len(issues) == 0, "issues": issues})

    if len(results) == 1:
        _print_json({"ok": all_ok, "output": results[0]["file"], "issues": results[0]["issues"]})
    else:
        _print_json({"ok": all_ok, "count": len(results), "results": results})
    return 0 if all_ok else 1


def _cmd_validate_tex(args: argparse.Namespace) -> int:
    files = _resolve_tex_files(args.inputs)
    assets_root = Path(args.assets_root) if args.assets_root else None
    results: list[dict] = []
    all_ok = True
    for fpath in files:
        raw = fpath.read_text(encoding="utf-8")
        res = validate_tex_chunk(raw, mode=args.mode, assets_root=assets_root)
        res["file"] = str(fpath)
        if not res["ok"]:
            all_ok = False
        results.append(res)

    if len(results) == 1:
        _print_json(results[0])
    else:
        _print_json({"ok": all_ok, "count": len(results), "results": results})
    return 0 if all_ok else 1


def _collect_chunk_groups(
    chunks_dir: Path | None,
    chunk_files_arg: list[str] | None,
    manifest_path: Path | None,
    section_title: str = "",
) -> list[tuple[str, list[Path]]]:
    if chunk_files_arg:
        files = _resolve_tex_files(chunk_files_arg)
        return [(section_title, files)]

    if chunks_dir is None:
        raise ValueError("Provide either --chunks-dir or --chunks.")
    cdir = chunks_dir.resolve()
    chunk_files = sorted(cdir.glob("*.tex"))
    if not chunk_files:
        raise FileNotFoundError(f"No .tex chunk files found in {cdir}")

    if manifest_path:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        deck_titles = {d["deck_index"]: d["title"] for d in data.get("decks", [])}
        grouped: dict[int, list[Path]] = {}
        for batch in data.get("batches", []):
            cf = cdir / f"{batch['id']}.tex"
            if cf.exists():
                grouped.setdefault(batch["deck_index"], []).append(cf)
        if grouped:
            return [
                (deck_titles.get(d_idx, f"Section {d_idx}"), paths)
                for d_idx, paths in sorted(grouped.items())
            ]
    return [(section_title, chunk_files)]


def _cmd_assemble(args: argparse.Namespace) -> int:
    template = Path(args.template).resolve()
    if not template.exists():
        raise FileNotFoundError(
            f"Template not found: {template}. Run 'init-template' first to generate a style-matched template."
        )
    chunk_groups = _collect_chunk_groups(
        chunks_dir=Path(args.chunks_dir) if args.chunks_dir else None,
        chunk_files_arg=args.chunks,
        manifest_path=Path(args.manifest) if args.manifest else None,
        section_title=args.section_title or "",
    )
    out_tex = assemble_master_tex(
        template_path=template,
        chunks=chunk_groups,
        out_tex=Path(args.out),
        title=args.title,
        subtitle=args.subtitle,
        author=args.author,
        font=args.font,
        mode=args.mode,
    )
    _print_json({"ok": True, "output": str(out_tex), "sections": len(chunk_groups)})
    return 0


def _cmd_compile(args: argparse.Namespace) -> int:
    res = compile_tex(
        tex_path=Path(args.tex),
        engine=args.engine,
        tectonic_path=args.tectonic_path,
        timeout=args.timeout,
    )
    _print_json(res)
    return 0 if res["ok"] else 1


def _cmd_verify(args: argparse.Namespace) -> int:
    res = verify_pdf(
        pdf_path=Path(args.pdf),
        expected_pages=args.expected_pages,
        aspect_ratio=args.aspect_ratio,
        min_toc=args.min_toc,
        check_layout=not args.no_layout_check,
        check_untranslated=not args.no_lang_check,
    )
    if args.source:
        cmp_res = compare_pdfs(
            source_pdf=Path(args.source),
            translated_pdf=Path(args.pdf),
            out_dir=Path(args.compare_out_dir) if args.compare_out_dir else None,
            page_spec=args.compare_pages,
            dpi=args.compare_dpi,
            source_page_range=args.source_pages,
            check_layout=not args.no_layout_check,
            check_untranslated=not args.no_lang_check,
        )
        res["compare"] = cmp_res
        if not cmp_res["ok"]:
            res["ok"] = False
            res["failures"].extend(cmp_res["failures"])
    _print_json(res)
    return 0 if res["ok"] else 1


def _cmd_compare(args: argparse.Namespace) -> int:
    res = compare_pdfs(
        source_pdf=Path(args.source_pdf),
        translated_pdf=Path(args.translated_pdf),
        out_dir=Path(args.out_dir) if args.out_dir else None,
        page_spec=args.pages,
        dpi=args.dpi,
        min_char_ratio=args.min_char_ratio,
        max_char_ratio=args.max_char_ratio,
        source_page_range=args.source_pages,
        check_layout=not args.no_layout_check,
        check_untranslated=not args.no_lang_check,
    )
    _print_json(res)
    return 0 if res["ok"] else 1


def _cmd_build(args: argparse.Namespace) -> int:
    """Atomic build: sanitize -> validate -> assemble -> compile -> verify -> compare (1-1)."""
    template = Path(args.template).resolve()
    if not template.exists():
        raise FileNotFoundError(
            f"Template not found: {template}. Run 'init-template' first."
        )
    chunk_groups = _collect_chunk_groups(
        chunks_dir=Path(args.chunks_dir) if args.chunks_dir else None,
        chunk_files_arg=args.chunks,
        manifest_path=Path(args.manifest) if args.manifest else None,
        section_title=args.section_title or "",
    )
    all_chunk_files = [p for _, paths in chunk_groups for p in paths]
    out_tex = Path(args.out).resolve()
    assets_root = Path(args.assets_root).resolve() if args.assets_root else out_tex.parent

    # 1. Sanitize + Validate all chunks
    sanitize_issues: list[str] = []
    validate_errors: list[str] = []
    for cf in all_chunk_files:
        raw = cf.read_text(encoding="utf-8")
        cleaned, s_issues = sanitize_tex(raw, assets_root=assets_root, check_images=True)
        cf.write_text(cleaned, encoding="utf-8")
        sanitize_issues.extend(f"{cf.name}: {i}" for i in s_issues)
        val = validate_tex_chunk(cleaned, mode=args.mode, assets_root=assets_root)
        if not val["ok"]:
            validate_errors.extend(f"{cf.name}: {e}" for e in val["errors"])

    if validate_errors:
        _print_json(
            {
                "ok": False,
                "stage": "validate",
                "sanitize_issues": sanitize_issues,
                "validate_errors": validate_errors,
            }
        )
        return 1

    # 2. Assemble
    assemble_master_tex(
        template_path=template,
        chunks=chunk_groups,
        out_tex=out_tex,
        title=args.title,
        subtitle=args.subtitle,
        author=args.author,
        font=args.font,
        mode=args.mode,
    )

    # 3. Compile
    cmp_tex = compile_tex(
        tex_path=out_tex,
        engine=args.engine,
        tectonic_path=args.tectonic_path,
        timeout=args.timeout,
    )
    if not cmp_tex["ok"] or not cmp_tex.get("pdf_path"):
        _print_json(
            {
                "ok": False,
                "stage": "compile",
                "sanitize_issues": sanitize_issues,
                "compile": cmp_tex,
            }
        )
        return 1

    pdf_path = Path(cmp_tex["pdf_path"])

    # 4. Verify
    ver_res = verify_pdf(
        pdf_path=pdf_path,
        expected_pages=args.expected_pages,
        aspect_ratio=args.aspect_ratio,
        min_toc=args.min_toc,
        check_layout=not args.no_layout_check,
        check_untranslated=not args.no_lang_check,
    )

    # 5. Compare 1-1 against source PDF immediately
    cmp_pdf_res: dict | None = None
    if args.source:
        cmp_out = Path(args.compare_out_dir) if args.compare_out_dir else (out_tex.parent / "compare")
        cmp_pdf_res = compare_pdfs(
            source_pdf=Path(args.source),
            translated_pdf=pdf_path,
            out_dir=cmp_out,
            page_spec=args.compare_pages,
            dpi=args.compare_dpi,
            source_page_range=args.source_pages,
            check_layout=not args.no_layout_check,
            check_untranslated=not args.no_lang_check,
        )

    overall_ok = (
        cmp_tex["ok"]
        and ver_res["ok"]
        and (cmp_pdf_res["ok"] if cmp_pdf_res is not None else True)
    )
    _print_json(
        {
            "ok": overall_ok,
            "stage": "done",
            "pdf_path": str(pdf_path),
            "sanitize_issues": sanitize_issues,
            "compile": cmp_tex,
            "verify": ver_res,
            "compare": cmp_pdf_res,
        }
    )
    return 0 if overall_ok else 1


def _cmd_render(args: argparse.Namespace) -> int:
    saved = render_pdf_pages(
        pdf_path=Path(args.pdf),
        out_dir=Path(args.out_dir),
        page_spec=args.pages,
        dpi=args.dpi,
        prefix=args.prefix,
    )
    _print_json({"ok": True, "rendered": [str(p) for p in saved], "count": len(saved)})
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doctranslate",
        description="CLI helpers for style-matched LaTeX PDF document translation with 1-1 page verification.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check installed Python, LibreOffice, TeX engines, and system fonts.")
    p_doc.add_argument("--tectonic-path", default=None)
    p_doc.set_defaults(func=_cmd_doctor)

    p_ing = sub.add_parser(
        "ingest", help="Deduplicate, convert, merge, inspect style, group/snapshot figures, and render PNGs."
    )
    p_ing.add_argument("inputs", nargs="+", help="Input file(s) or folder(s).")
    p_ing.add_argument("--out-dir", required=True, help="Output work directory.")
    p_ing.add_argument("--merge-pdf", default=None, help="Path for merged original PDF.")
    p_ing.add_argument("--dpi", type=int, default=150)
    p_ing.add_argument("--batch-size", type=int, default=8)
    p_ing.add_argument("--extract-images", action="store_true")
    p_ing.add_argument("--min-img-px", type=int, default=80)
    p_ing.add_argument("--recursive", action="store_true")
    p_ing.add_argument("--soffice-path", default=None)
    p_ing.set_defaults(func=_cmd_ingest)

    p_sty = sub.add_parser(
        "inspect-style",
        help="Extract original PDF geometry, margins, columnsep, leading, fonts, palette, and scan status.",
    )
    p_sty.add_argument("pdf", help="Source PDF path.")
    p_sty.add_argument("--sample-pages", type=int, default=8)
    p_sty.set_defaults(func=_cmd_inspect_style)

    p_tpl = sub.add_parser(
        "init-template",
        help="Generate a style-matched LaTeX template dynamically from manifest.json or a source PDF.",
    )
    p_tpl.add_argument("source", help="Path to manifest.json or source PDF.")
    p_tpl.add_argument("--out", required=True, help="Output template .tex path.")
    p_tpl.add_argument("--doc-class", choices=("auto", "article", "book"), default="auto")
    p_tpl.set_defaults(func=_cmd_init_template)

    p_crop = sub.add_parser(
        "crop-figure",
        help="Snapshot a figure, vector plot, or composite subfigure region directly from a PDF page.",
    )
    p_crop.add_argument("pdf", help="Source PDF path.")
    p_crop.add_argument("--page", type=int, required=True, help="1-indexed page number.")
    p_crop.add_argument("--bbox", required=True, help="Crop box 'x0,y0,x1,y1' (normalized 0..1 or points).")
    p_crop.add_argument("--out", required=True, help="Output PNG path.")
    p_crop.add_argument("--dpi", type=int, default=250)
    p_crop.add_argument("--normalized", action="store_true", help="Force normalized 0..1 coordinates.")
    p_crop.add_argument("--points", action="store_true", help="Force raw PDF point coordinates.")
    p_crop.set_defaults(func=_cmd_crop_figure)

    p_san = sub.add_parser("sanitize", help="Sanitize one or more LaTeX chunk files or a directory.")
    p_san.add_argument("inputs", nargs="+", help="Input .tex file(s) or directory.")
    p_san.add_argument("--out", default=None, help="Output .tex path (single-file mode).")
    p_san.add_argument("--in-place", action="store_true", help="Overwrite input file(s).")
    p_san.add_argument("--assets-root", default=None, help="Root folder for checking image paths.")
    p_san.set_defaults(func=_cmd_sanitize)

    p_val = sub.add_parser("validate-tex", help="Validate LaTeX chunk syntax, environments, and image paths.")
    p_val.add_argument("inputs", nargs="+", help="Input .tex file(s) or directory.")
    p_val.add_argument("--mode", choices=("article", "book", "textbook"), default="article")
    p_val.add_argument("--assets-root", default=None)
    p_val.set_defaults(func=_cmd_validate_tex)

    p_asm = sub.add_parser("assemble", help="Assemble chunk .tex files into a master LaTeX file.")
    p_asm.add_argument("--chunks-dir", default=None, help="Directory of chunk .tex files.")
    p_asm.add_argument("--chunks", nargs="+", default=None, help="Explicit chunk .tex file(s).")
    p_asm.add_argument("--out", required=True, help="Output master .tex path.")
    p_asm.add_argument("--mode", choices=("article", "book", "textbook"), default="article")
    p_asm.add_argument("--template", required=True, help="Style-matched template .tex path.")
    p_asm.add_argument("--manifest", default=None, help="Optional manifest.json from ingest.")
    p_asm.add_argument("--title", default="Translated Document")
    p_asm.add_argument("--subtitle", default="")
    p_asm.add_argument("--author", default="")
    p_asm.add_argument("--font", default=None, help="Main font (defaults to auto-detected OS font).")
    p_asm.add_argument("--section-title", default="")
    p_asm.set_defaults(func=_cmd_assemble)

    p_cmp = sub.add_parser("compile", help="Compile master .tex file via tectonic/xelatex/lualatex.")
    p_cmp.add_argument("tex", help="Master .tex path.")
    p_cmp.add_argument("--engine", choices=("auto", "tectonic", "xelatex", "lualatex"), default="auto")
    p_cmp.add_argument("--tectonic-path", default=None)
    p_cmp.add_argument("--timeout", type=int, default=300)
    p_cmp.set_defaults(func=_cmd_compile)

    p_ver = sub.add_parser("verify", help="Verify PDF pages, ratio, TOC, blank pages, overflow, overlap, and PUA.")
    p_ver.add_argument("pdf", help="PDF path to verify.")
    p_ver.add_argument("--expected-pages", type=int, default=None)
    p_ver.add_argument("--aspect-ratio", choices=("any", "16:9", "4:3", "a4", "letter"), default="any")
    p_ver.add_argument("--min-toc", type=int, default=0)
    p_ver.add_argument("--source", default=None, help="Optional original PDF for page-by-page parity verification.")
    p_ver.add_argument("--source-pages", default=None, help="Optional source page range (e.g. '1-8') for partial builds.")
    p_ver.add_argument("--compare-out-dir", default=None, help="Optional directory for side-by-side comparison PNGs.")
    p_ver.add_argument("--compare-pages", default="flagged", help="'flagged', 'all', 'sample', or e.g. '1-5'.")
    p_ver.add_argument("--compare-dpi", type=int, default=120)
    p_ver.add_argument("--no-layout-check", action="store_true")
    p_ver.add_argument("--no-lang-check", action="store_true")
    p_ver.set_defaults(func=_cmd_verify)

    p_cmp_pdf = sub.add_parser(
        "compare",
        help="Compare original and translated PDFs page-by-page and render side-by-side PNGs.",
    )
    p_cmp_pdf.add_argument("source_pdf", help="Original (source) PDF path.")
    p_cmp_pdf.add_argument("translated_pdf", help="Translated PDF path.")
    p_cmp_pdf.add_argument("--out-dir", default=None, help="Directory to save side-by-side [Original | Translated] PNGs.")
    p_cmp_pdf.add_argument("--pages", default="flagged", help="'flagged', 'all', 'sample', or e.g. '1,3,5-7,-1'.")
    p_cmp_pdf.add_argument("--source-pages", default=None, help="Optional source page range (e.g. '1-8') for batch builds.")
    p_cmp_pdf.add_argument("--dpi", type=int, default=120)
    p_cmp_pdf.add_argument("--min-char-ratio", type=float, default=0.55)
    p_cmp_pdf.add_argument("--max-char-ratio", type=float, default=1.85)
    p_cmp_pdf.add_argument("--no-layout-check", action="store_true")
    p_cmp_pdf.add_argument("--no-lang-check", action="store_true")
    p_cmp_pdf.set_defaults(func=_cmd_compare)

    p_bld = sub.add_parser(
        "build",
        help="Atomic pipeline: sanitize -> validate -> assemble -> compile -> verify -> compare 1-1.",
    )
    p_bld.add_argument("--chunks-dir", default=None, help="Directory of chunk .tex files.")
    p_bld.add_argument("--chunks", nargs="+", default=None, help="Explicit chunk .tex file(s) (e.g. Batch 1 calibration).")
    p_bld.add_argument("--template", required=True, help="Style-matched template .tex path.")
    p_bld.add_argument("--out", required=True, help="Output master .tex path.")
    p_bld.add_argument("--mode", choices=("article", "book", "textbook"), default="article")
    p_bld.add_argument("--manifest", default=None, help="Optional manifest.json from ingest.")
    p_bld.add_argument("--assets-root", default=None, help="Root folder for checking image paths (defaults to out dir).")
    p_bld.add_argument("--title", default="Translated Document")
    p_bld.add_argument("--subtitle", default="")
    p_bld.add_argument("--author", default="")
    p_bld.add_argument("--font", default=None, help="Main font (defaults to auto-detected OS font).")
    p_bld.add_argument("--section-title", default="")
    p_bld.add_argument("--engine", choices=("auto", "tectonic", "xelatex", "lualatex"), default="auto")
    p_bld.add_argument("--tectonic-path", default=None)
    p_bld.add_argument("--timeout", type=int, default=300)
    p_bld.add_argument("--expected-pages", type=int, default=None)
    p_bld.add_argument("--aspect-ratio", choices=("any", "16:9", "4:3", "a4", "letter"), default="any")
    p_bld.add_argument("--min-toc", type=int, default=0)
    p_bld.add_argument("--source", default=None, help="Original PDF for immediate 1-1 comparison.")
    p_bld.add_argument("--source-pages", default=None, help="Source page slice (e.g. '1-8') for Batch 1 calibration.")
    p_bld.add_argument("--compare-out-dir", default=None, help="Directory for side-by-side comparison PNGs.")
    p_bld.add_argument("--compare-pages", default="flagged", help="'flagged', 'all', 'sample', or page spec.")
    p_bld.add_argument("--compare-dpi", type=int, default=120)
    p_bld.add_argument("--no-layout-check", action="store_true")
    p_bld.add_argument("--no-lang-check", action="store_true")
    p_bld.set_defaults(func=_cmd_build)

    p_ren = sub.add_parser("render", help="Render selected PDF pages to PNG for visual inspection.")
    p_ren.add_argument("pdf", help="PDF path.")
    p_ren.add_argument("--out-dir", required=True)
    p_ren.add_argument("--pages", default="sample", help="'sample', 'all', or e.g. '1,2,5-7,-1'.")
    p_ren.add_argument("--dpi", type=int, default=150)
    p_ren.add_argument("--prefix", default="page")
    p_ren.set_defaults(func=_cmd_render)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
