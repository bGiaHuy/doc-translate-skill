"""LaTeX sanitization, chunk validation, master assembly, and compilation."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

UNICODE_OUTSIDE_MATH = {
    "✅": "[OK]",
    "⚠️": "[!]",
    "⚠": "[!]",
    "❌": "[X]",
    "✓": "$\\checkmark$",
    "✗": "$\\times$",
    "→": "$\\rightarrow$",
    "←": "$\\leftarrow$",
    "↔": "$\\leftrightarrow$",
    "⇒": "$\\Rightarrow$",
    "⇔": "$\\Leftrightarrow$",
    "≤": "$\\le$",
    "≥": "$\\ge$",
    "≠": "$\\neq$",
    "≈": "$\\approx$",
    "±": "$\\pm$",
    "∞": "$\\infty$",
}

MATH_SPLIT_RE = re.compile(
    r"(\$\$[\s\S]*?\$\$|\$[^$\n]+?\$|\\\[[\s\S]*?\\\]|"
    r"\\begin\{align\*?\}[\s\S]*?\\end\{align\*?\}|"
    r"\\begin\{equation\*?\}[\s\S]*?\\end\{equation\*?\})"
)

CAPTION_BREAK_RE = re.compile(
    r"(\\includegraphics(?:\[[^\]]*\])?\{[^}]+\})[ \t]*\r?\n[ \t]*"
    r"(?!(?:\\\\|\\par\b|\\caption(?:of)?\b|\\label\b|\\end\{|\\begin\{|\\column\b|\\vspace|"
    r"\\smallskip|\\medskip|\\bigskip|\\item\b|%|\}|\r?\n))"
)

BOX_ENVS = ("sdef", "sthm", "sex", "snote", "tdef", "tthm", "texample", "tnote")

CHECK_ENVS = (
    "figure",
    "figure*",
    "table",
    "table*",
    "minipage",
    "itemize",
    "enumerate",
    "tabularx",
    "tabular",
    "align*",
    "align",
    "equation*",
    "equation",
    "center",
    "quote",
    "proof",
    "tdef",
    "tthm",
    "texample",
    "tnote",
    "tikzpicture",
    "cases",
)


def strip_markdown_fences(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*[ \t]*\r?\n", "", s)
        s = re.sub(r"\r?\n```\s*$", "", s)
    return s.strip()


def _replace_outside_math(tex: str) -> str:
    tokens = MATH_SPLIT_RE.split(tex)
    for idx in range(0, len(tokens), 2):
        seg = tokens[idx]
        for k, v in UNICODE_OUTSIDE_MATH.items():
            seg = seg.replace(k, v)
        tokens[idx] = seg
    return "".join(tokens)


def _protect_box_brackets(match: re.Match[str]) -> str:
    box_name = match.group(1)
    title_str = match.group(2)
    if "[" in title_str or "]" in title_str:
        # Wrap inline math spans containing brackets in braces so optional arg parsing stops cleanly.
        title_str = re.sub(r"(?<!\{)(\$[^$]*?[\[\]][^$]*?\$)(?!\})", r"{\1}", title_str)
    return f"\\begin{{{box_name}}}[{title_str}]"


def sanitize_tex(
    tex: str,
    assets_root: Path | None = None,
    check_images: bool = False,
) -> tuple[str, list[str]]:
    tex = strip_markdown_fences(tex)
    tex = "".join(ch for ch in tex if not (0xF000 <= ord(ch) <= 0xF0FF))
    tex = tex.replace("\u200b", "").replace("\u00a0", " ")
    tex = _replace_outside_math(tex)
    tex = CAPTION_BREAK_RE.sub(r"\1\\par\\vspace{3pt}\n", tex)

    for bx in BOX_ENVS:
        tex = re.sub(rf"\\begin\{{({bx})\}}\[([^\n]+)\]", _protect_box_brackets, tex)

    issues: list[str] = []
    if check_images and assets_root is not None:
        root = Path(assets_root).resolve()
        for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", tex):
            rel = m.group(1)
            candidate = root / Path(rel.replace("/", os.sep))
            if not candidate.exists():
                issues.append(f"Missing image: {rel}")

    return tex.strip() + "\n", issues


def validate_tex_chunk(
    tex: str,
    mode: str = "article",
    assets_root: Path | None = None,
) -> dict:
    cleaned = strip_markdown_fences(tex)
    errors: list[str] = []

    forbidden = [
        "\\documentclass",
        "\\begin{document}",
        "\\end{document}",
        "\\verb|",
        "\\begin{lstlisting}",
        "TODO:",
    ]
    if mode == "article":
        forbidden.append("\\chapter")
    for token in forbidden:
        if token in cleaned:
            errors.append(f"Forbidden token in {mode} chunk: {token}")

    for env in CHECK_ENVS:
        b_cnt = len(re.findall(r"\\begin\{" + re.escape(env) + r"\}", cleaned))
        e_cnt = len(re.findall(r"\\end\{" + re.escape(env) + r"\}", cleaned))
        if b_cnt != e_cnt:
            errors.append(
                f"Unbalanced environment '{env}': {b_cnt} \\begin vs {e_cnt} \\end."
            )

    if assets_root is not None:
        root = Path(assets_root).resolve()
        for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", cleaned):
            rel = m.group(1)
            if not (root / Path(rel.replace("/", os.sep))).exists():
                errors.append(f"Missing image path: {rel}")

    return {
        "ok": len(errors) == 0,
        "mode": mode,
        "words": len(cleaned.split()),
        "errors": errors,
    }


def generate_style_template(
    style_profile: dict,
    out_path: Path,
    doc_class: str = "auto",
) -> dict:
    """Dynamically generate a style-matched LaTeX template from inspect_pdf_style output."""
    from scripts.pipeline import detect_system_fonts

    geom = style_profile.get("geometry", {})
    typo = style_profile.get("typography", {})
    pal = style_profile.get("palette", {})

    width_pt = float(geom.get("width_pt", 595.3))
    height_pt = float(geom.get("height_pt", 841.9))
    size_guess = str(geom.get("page_size_guess", "a4"))
    cols = int(geom.get("layout_columns", 1))
    m_left = float(geom.get("margin_left_pt", 54.0))
    m_right = float(geom.get("margin_right_pt", 54.0))
    m_top = float(geom.get("margin_top_pt", 54.0))
    m_bottom = float(geom.get("margin_bottom_pt", 54.0))
    colsep = float(geom.get("columnsep_pt", 24.0 if cols == 2 else 0.0))

    body_size = float(typo.get("body_font_size_pt", 10.0))
    if body_size <= 10.4:
        cls_pt = "10pt"
    elif body_size <= 11.4:
        cls_pt = "11pt"
    else:
        cls_pt = "12pt"

    leading_ratio = float(typo.get("leading_ratio", 1.2))
    linespread_val = round(max(0.92, min(1.35, leading_ratio / 1.2)), 2)

    installed = typo.get("installed_fonts") or detect_system_fonts()
    main_font = typo.get("vietnamese_font_suggestion") or installed.get("serif", "Liberation Serif")
    sans_font = installed.get("sans-serif", "Liberation Sans")
    mono_font = installed.get("monospace", "DejaVu Sans Mono")

    bg_hex = str(pal.get("background", "#FFFFFF")).lstrip("#") or "FFFFFF"
    ink_hex = str(pal.get("body_text", "#000000")).lstrip("#") or "000000"
    accent_list = pal.get("accent_text") or pal.get("accent_fills") or []
    accent_hex = str(accent_list[0]).lstrip("#") if accent_list else ink_hex

    if doc_class == "auto":
        resolved_class = "article" if cols == 2 else "article"
    else:
        resolved_class = doc_class

    if size_guess == "a4":
        paper_opt = "a4paper"
        geom_paper = "a4paper"
    elif size_guess == "letter":
        paper_opt = "letterpaper"
        geom_paper = "letterpaper"
    else:
        paper_opt = ""
        geom_paper = f"paperwidth={width_pt:.1f}pt,paperheight={height_pt:.1f}pt"

    cls_opts = [opt for opt in (paper_opt, cls_pt) if opt]
    if cols == 2 and resolved_class == "article":
        cls_opts.append("twocolumn")
    if resolved_class == "book":
        cls_opts.extend(["oneside", "openany"])

    geom_opts = [
        geom_paper,
        f"left={m_left:.1f}pt",
        f"right={m_right:.1f}pt",
        f"top={m_top:.1f}pt",
        f"bottom={m_bottom:.1f}pt",
    ]
    if cols == 2 and colsep > 0:
        geom_opts.append(f"columnsep={colsep:.1f}pt")

    page_color_line = (
        f"\\pagecolor{{pagebg}}\n" if bg_hex.upper() != "FFFFFF" else ""
    )
    linespread_line = (
        f"\\linespread{{{linespread_val}}}\n" if abs(linespread_val - 1.0) >= 0.04 else ""
    )

    template = f"""\\documentclass[{",".join(cls_opts)}]{{{resolved_class}}}

\\usepackage[{",".join(geom_opts)}]{{geometry}}
\\usepackage{{fontspec}}
\\setmainfont{{%%MAIN_FONT%%}}
\\setsansfont{{{sans_font}}}
\\setmonofont{{{mono_font}}}[Scale=0.88]

\\usepackage[vietnamese]{{babel}}
\\usepackage{{amsmath,amssymb,mathtools,bm}}
\\usepackage{{graphicx}}
\\usepackage{{booktabs}}
\\usepackage{{tabularx}}
\\usepackage{{array}}
\\usepackage{{multirow}}
\\usepackage{{enumitem}}
\\usepackage{{xcolor}}
\\usepackage{{titlesec}}
\\usepackage{{caption}}
\\usepackage{{placeins}}
\\usepackage{{float}}
\\usepackage{{microtype}}
\\usepackage{{hyperref}}

\\definecolor{{pagebg}}{{HTML}}{{{bg_hex}}}
\\definecolor{{bodyink}}{{HTML}}{{{ink_hex}}}
\\definecolor{{accentcolor}}{{HTML}}{{{accent_hex}}}

\\hypersetup{{
  colorlinks=true,
  linkcolor=accentcolor,
  urlcolor=accentcolor,
  citecolor=accentcolor,
  bookmarksopen=true,
  pdftitle={{%%TITLE%%}},
  pdfauthor={{%%AUTHOR%%}}
}}

\\newcolumntype{{C}}{{>{{\\centering\\arraybackslash}}X}}
\\newcolumntype{{L}}{{>{{\\raggedright\\arraybackslash}}X}}
\\newcolumntype{{R}}{{>{{\\raggedleft\\arraybackslash}}X}}

\\captionsetup{{
  font=small,
  labelfont=normalfont,
  labelsep=colon,
  justification=justified,
  singlelinecheck=true
}}

\\addto\\captionsvietnamese{{%
  \\renewcommand{{\\figurename}}{{Hình}}%
  \\renewcommand{{\\tablename}}{{Bảng}}%
}}

\\setlength{{\\parindent}}{{1em}}
\\setlength{{\\parskip}}{{0pt}}
{linespread_line}\\setlist{{leftmargin=*, itemsep=2pt, topsep=3pt, parsep=0pt}}
\\renewcommand{{\\arraystretch}}{{1.12}}

% Relax float placement so figures and tables stay on their original pages
\\renewcommand{{\\topfraction}}{{0.95}}
\\renewcommand{{\\bottomfraction}}{{0.95}}
\\renewcommand{{\\textfraction}}{{0.05}}
\\renewcommand{{\\floatpagefraction}}{{0.85}}
\\renewcommand{{\\dbltopfraction}}{{0.95}}
\\renewcommand{{\\dblfloatpagefraction}}{{0.85}}
\\setcounter{{topnumber}}{{4}}
\\setcounter{{bottomnumber}}{{4}}
\\setcounter{{totalnumber}}{{6}}
\\setcounter{{dbltopnumber}}{{3}}

\\begin{{document}}
{page_color_line}\\color{{bodyink}}

%%SECTIONS_CONTENT%%

\\end{{document}}
"""
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(template, encoding="utf-8")
    return {
        "ok": True,
        "output": str(out_path),
        "doc_class": resolved_class,
        "columns": cols,
        "font": main_font,
        "sans_font": sans_font,
        "mono_font": mono_font,
        "geometry": geom_opts,
    }


def _to_tex_include_path(chunk_path: Path, base_dir: Path) -> str:
    try:
        rel = chunk_path.resolve().relative_to(base_dir.resolve())
        p_str = rel.as_posix()
    except ValueError:
        p_str = chunk_path.resolve().as_posix()
    if p_str.endswith(".tex"):
        p_str = p_str[:-4]
    return p_str


def assemble_master_tex(
    template_path: Path,
    chunks: list[tuple[str, list[Path]]],
    out_tex: Path,
    title: str,
    subtitle: str = "",
    author: str = "",
    font: str | None = None,
    mode: str = "article",
) -> Path:
    from scripts.pipeline import detect_system_fonts

    template_text = Path(template_path).read_text(encoding="utf-8")
    out_tex = Path(out_tex).resolve()
    out_tex.parent.mkdir(parents=True, exist_ok=True)

    resolved_font = font or detect_system_fonts()["serif"]
    blocks: list[str] = []
    for sec_title, chunk_files in chunks:
        lines: list[str] = []
        if sec_title and mode in ("book", "textbook"):
            lines.append(f"\\chapter{{{sec_title}}}")
        for cf in chunk_files:
            inc = _to_tex_include_path(Path(cf), out_tex.parent)
            lines.append(f"\\input{{{inc}}}")
        blocks.append("\n".join(lines))

    sections_content = "\n\n".join(blocks)
    replacements = {
        "%%TITLE%%": title,
        "%%SUBTITLE%%": subtitle,
        "%%AUTHOR%%": author,
        "%%MAIN_FONT%%": resolved_font,
        "%%SECTIONS_CONTENT%%": sections_content,
    }
    rendered = template_text
    for key, val in replacements.items():
        rendered = rendered.replace(key, val)

    out_tex.write_text(rendered, encoding="utf-8")
    return out_tex


def find_tex_engine(
    preferred: str = "auto",
    tectonic_path: str | None = None,
) -> tuple[str, str] | None:
    def _find_tectonic() -> str | None:
        if tectonic_path and os.path.exists(tectonic_path):
            return str(Path(tectonic_path).resolve())
        env_path = os.environ.get("TECTONIC_PATH")
        if env_path and os.path.exists(env_path):
            return str(Path(env_path).resolve())
        return shutil.which("tectonic")

    if preferred == "tectonic":
        t = _find_tectonic()
        return ("tectonic", t) if t else None
    if preferred in ("xelatex", "lualatex"):
        found = shutil.which(preferred)
        return (preferred, found) if found else None

    t = _find_tectonic()
    if t:
        return ("tectonic", t)
    for eng in ("xelatex", "lualatex"):
        found = shutil.which(eng)
        if found:
            return (eng, found)
    return None


def compile_tex(
    tex_path: Path,
    engine: str = "auto",
    tectonic_path: str | None = None,
    timeout: int = 300,
) -> dict:
    tex_path = Path(tex_path).resolve()
    if not tex_path.exists():
        raise FileNotFoundError(f"TeX file not found: {tex_path}")

    resolved = find_tex_engine(preferred=engine, tectonic_path=tectonic_path)
    if not resolved:
        raise RuntimeError(
            "No TeX engine found. Install tectonic, xelatex, or lualatex, "
            "or pass --tectonic-path / set TECTONIC_PATH."
        )

    eng_name, eng_bin = resolved
    if eng_name == "tectonic":
        cmd = [eng_bin, tex_path.name]
        runs = 1
    else:
        cmd = [eng_bin, "-interaction=nonstopmode", "-halt-on-error", tex_path.name]
        runs = 2

    combined_output = ""
    exit_code = 0
    for _ in range(runs):
        res = subprocess.run(
            cmd,
            cwd=str(tex_path.parent),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        combined_output += (res.stdout or "") + "\n" + (res.stderr or "")
        exit_code = res.returncode
        if exit_code != 0:
            break

    pdf_path = tex_path.with_suffix(".pdf")
    overfull_hbox = len(re.findall(r"Overfull \\hbox", combined_output))
    overfull_vbox = len(re.findall(r"Overfull \\vbox", combined_output))
    undefined_refs = [
        line.strip()
        for line in combined_output.splitlines()
        if ("Reference `" in line or "Citation `" in line) and "undefined" in line
    ]
    warnings = [
        line.strip()
        for line in combined_output.splitlines()
        if "Overfull \\" in line or "Missing character" in line
    ]
    errors = [
        line.strip()
        for line in combined_output.splitlines()
        if line.startswith("! ") or line.startswith("error:")
    ]
    ok = exit_code == 0 and pdf_path.exists()
    return {
        "ok": ok,
        "engine": eng_name,
        "engine_path": eng_bin,
        "exit_code": exit_code,
        "pdf_path": str(pdf_path) if pdf_path.exists() else None,
        "pdf_size_bytes": pdf_path.stat().st_size if pdf_path.exists() else 0,
        "overfull_hbox": overfull_hbox,
        "overfull_vbox": overfull_vbox,
        "undefined_refs": undefined_refs[:30],
        "warnings": warnings[:30],
        "errors": errors[:30],
    }
