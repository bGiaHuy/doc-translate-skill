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

from scripts.pdf_verify import render_pdf_pages, verify_pdf
from scripts.pipeline import find_soffice, ingest_sources
from scripts.semantic_qa import check_translation, load_text_or_blocks
from scripts.tex_tools import (
    assemble_master_tex,
    compile_tex,
    find_tex_engine,
    sanitize_tex,
    validate_tex_chunk,
)


def _print_json(data: dict) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _default_template(mode: str) -> Path:
    if mode == "beamer":
        return REPO_ROOT / "templates" / "beamer-16x9.tex"
    return REPO_ROOT / "templates" / "textbook-book.tex"


def _cmd_doctor(args: argparse.Namespace) -> int:
    soffice = find_soffice()
    tectonic = find_tex_engine("tectonic", tectonic_path=args.tectonic_path)
    xelatex = find_tex_engine("xelatex")
    lualatex = find_tex_engine("lualatex")
    report = {
        "python": sys.version.split()[0],
        "pymupdf": pymupdf.__version__,
        "libreoffice": soffice,
        "tectonic": tectonic[1] if tectonic else None,
        "xelatex": xelatex[1] if xelatex else None,
        "lualatex": lualatex[1] if lualatex else None,
        "templates_present": {
            "beamer": _default_template("beamer").exists(),
            "textbook": _default_template("textbook").exists(),
        },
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
            "duplicates_skipped": manifest["duplicates_skipped"],
        }
    )
    return 0


def _cmd_sanitize(args: argparse.Namespace) -> int:
    in_path = Path(args.input).resolve()
    raw = in_path.read_text(encoding="utf-8")
    cleaned, issues = sanitize_tex(
        raw,
        assets_root=Path(args.assets_root) if args.assets_root else None,
        check_images=bool(args.assets_root),
    )
    out_path = in_path if args.in_place else (Path(args.out).resolve() if args.out else in_path)
    if args.in_place or args.out:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(cleaned, encoding="utf-8")
    else:
        print(cleaned, end="")
        return 0 if not issues else 1

    _print_json({"ok": len(issues) == 0, "output": str(out_path), "issues": issues})
    return 0 if not issues else 1


def _cmd_validate_tex(args: argparse.Namespace) -> int:
    path = Path(args.input).resolve()
    raw = path.read_text(encoding="utf-8")
    res = validate_tex_chunk(
        raw,
        mode=args.mode,
        expected_frames=args.expected_frames,
        assets_root=Path(args.assets_root) if args.assets_root else None,
    )
    res["file"] = str(path)
    _print_json(res)
    return 0 if res["ok"] else 1


def _cmd_assemble(args: argparse.Namespace) -> int:
    template = Path(args.template).resolve() if args.template else _default_template(args.mode)
    chunks_dir = Path(args.chunks_dir).resolve()
    chunk_files = sorted(chunks_dir.glob("*.tex"))
    if not chunk_files:
        raise FileNotFoundError(f"No .tex chunk files found in {chunks_dir}")

    if args.manifest:
        data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        deck_titles = {d["deck_index"]: d["title"] for d in data.get("decks", [])}
        grouped: dict[int, list[Path]] = {}
        for batch in data.get("batches", []):
            cf = chunks_dir / f"{batch['id']}.tex"
            if cf.exists():
                grouped.setdefault(batch["deck_index"], []).append(cf)
        chunk_groups = [
            (deck_titles.get(d_idx, f"Section {d_idx}"), paths)
            for d_idx, paths in sorted(grouped.items())
        ]
    else:
        chunk_groups = [(args.section_title or "", chunk_files)]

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
    )
    _print_json(res)
    return 0 if res["ok"] else 1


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


def _cmd_check_translation(args: argparse.Namespace) -> int:
    source_text = load_text_or_blocks(Path(args.source).resolve())
    target_text = load_text_or_blocks(Path(args.target).resolve())
    glossary = (
        json.loads(Path(args.glossary).resolve().read_text(encoding="utf-8"))
        if args.glossary
        else None
    )
    review_log = (
        json.loads(Path(args.review_log).resolve().read_text(encoding="utf-8"))
        if args.review_log
        else None
    )
    res = check_translation(
        source_text=source_text,
        target_text=target_text,
        glossary=glossary,
        review_log=review_log,
        max_sentence_words=args.max_sentence_words,
        strict_calques=args.strict_calques,
        strict_numbers=args.strict_numbers,
    )
    _print_json(res)
    return 0 if res["ok"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doctranslate",
        description="CLI helpers for translating slides and documents into LaTeX PDFs.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="Check installed Python, LibreOffice, and TeX tools.")
    p_doc.add_argument("--tectonic-path", default=None)
    p_doc.set_defaults(func=_cmd_doctor)

    p_ing = sub.add_parser(
        "ingest", help="Deduplicate, convert, merge, and render source slides/PDFs to PNG."
    )
    p_ing.add_argument("inputs", nargs="+", help="Input file(s) or folder(s).")
    p_ing.add_argument("--out-dir", required=True, help="Output work directory.")
    p_ing.add_argument("--merge-pdf", default=None, help="Path for merged original PDF.")
    p_ing.add_argument("--dpi", type=int, default=150)
    p_ing.add_argument("--batch-size", type=int, default=10)
    p_ing.add_argument("--extract-images", action="store_true")
    p_ing.add_argument("--min-img-px", type=int, default=80)
    p_ing.add_argument("--recursive", action="store_true")
    p_ing.add_argument("--soffice-path", default=None)
    p_ing.set_defaults(func=_cmd_ingest)

    p_san = sub.add_parser("sanitize", help="Sanitize LaTeX chunk (PUA, Unicode, captions, boxes).")
    p_san.add_argument("input", help="Input .tex chunk file.")
    p_san.add_argument("--out", default=None, help="Output .tex path.")
    p_san.add_argument("--in-place", action="store_true", help="Overwrite input file.")
    p_san.add_argument("--assets-root", default=None, help="Root folder for checking image paths.")
    p_san.set_defaults(func=_cmd_sanitize)

    p_val = sub.add_parser("validate-tex", help="Validate LaTeX chunk syntax and 1-1 frame count.")
    p_val.add_argument("input", help="Input .tex chunk file.")
    p_val.add_argument("--mode", choices=("beamer", "textbook"), default="beamer")
    p_val.add_argument("--expected-frames", type=int, default=None)
    p_val.add_argument("--assets-root", default=None)
    p_val.set_defaults(func=_cmd_validate_tex)

    p_asm = sub.add_parser("assemble", help="Assemble chunk .tex files into a master LaTeX file.")
    p_asm.add_argument("--chunks-dir", required=True)
    p_asm.add_argument("--out", required=True, help="Output master .tex path.")
    p_asm.add_argument("--mode", choices=("beamer", "textbook"), default="beamer")
    p_asm.add_argument("--template", default=None)
    p_asm.add_argument("--manifest", default=None, help="Optional manifest.json from ingest.")
    p_asm.add_argument("--title", default="Translated Document")
    p_asm.add_argument("--subtitle", default="")
    p_asm.add_argument("--author", default="")
    p_asm.add_argument("--font", default="Segoe UI")
    p_asm.add_argument("--section-title", default="")
    p_asm.set_defaults(func=_cmd_assemble)

    p_cmp = sub.add_parser("compile", help="Compile master .tex file via tectonic/xelatex/lualatex.")
    p_cmp.add_argument("tex", help="Master .tex path.")
    p_cmp.add_argument("--engine", choices=("auto", "tectonic", "xelatex", "lualatex"), default="auto")
    p_cmp.add_argument("--tectonic-path", default=None)
    p_cmp.add_argument("--timeout", type=int, default=300)
    p_cmp.set_defaults(func=_cmd_compile)

    p_ver = sub.add_parser("verify", help="Verify PDF pages, ratio, TOC, blank pages, and PUA chars.")
    p_ver.add_argument("pdf", help="PDF path to verify.")
    p_ver.add_argument("--expected-pages", type=int, default=None)
    p_ver.add_argument("--aspect-ratio", choices=("any", "16:9", "4:3", "a4"), default="any")
    p_ver.add_argument("--min-toc", type=int, default=0)
    p_ver.set_defaults(func=_cmd_verify)

    p_ren = sub.add_parser("render", help="Render selected PDF pages to PNG for visual inspection.")
    p_ren.add_argument("pdf", help="PDF path.")
    p_ren.add_argument("--out-dir", required=True)
    p_ren.add_argument("--pages", default="sample", help="'sample', 'all', or e.g. '1,2,5-7,-1'.")
    p_ren.add_argument("--dpi", type=int, default=150)
    p_ren.add_argument("--prefix", default="page")
    p_ren.set_defaults(func=_cmd_render)

    p_chk = sub.add_parser(
        "check-translation",
        help="Check numeric preservation, glossary adherence, calques, long sentences, and MQM review status.",
    )
    p_chk.add_argument("--source", required=True, help="Source EN file (.txt/.md/.tex/.json).")
    p_chk.add_argument("--target", required=True, help="Translated VI file (.txt/.md/.tex/.json).")
    p_chk.add_argument("--glossary", default=None, help="Optional glossary.json path.")
    p_chk.add_argument("--review-log", default=None, help="Optional MQM reflection JSON log.")
    p_chk.add_argument("--max-sentence-words", type=int, default=55)
    p_chk.add_argument("--strict-calques", action="store_true")
    p_chk.add_argument("--strict-numbers", action="store_true")
    p_chk.set_defaults(func=_cmd_check_translation)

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
