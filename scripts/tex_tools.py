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
    r"(?!(?:\\\\|\\par\b|\\end\{|\\begin\{|\\column\b|\\vspace|"
    r"\\smallskip|\\medskip|\\bigskip|\\item\b|%|\}|\r?\n))"
)

BOX_ENVS = ("sdef", "sthm", "sex", "snote", "tdef", "tthm", "texample", "tnote")

CHECK_ENVS = (
    "frame",
    "columns",
    "itemize",
    "enumerate",
    "tabularx",
    "tabular",
    "align*",
    "align",
    "equation*",
    "equation",
    "center",
    "sdef",
    "sthm",
    "sex",
    "snote",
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
    mode: str = "beamer",
    expected_frames: int | None = None,
    assets_root: Path | None = None,
) -> dict:
    cleaned = strip_markdown_fences(tex)
    errors: list[str] = []

    frame_count = len(re.findall(r"\\begin\{frame\}", cleaned))
    if expected_frames is not None and frame_count != expected_frames:
        errors.append(
            f"Frame count mismatch: expected {expected_frames} \\begin{{frame}}, got {frame_count}."
        )

    forbidden = [
        "\\documentclass",
        "\\begin{document}",
        "\\end{document}",
        "\\verb|",
        "\\begin{lstlisting}",
        "TODO:",
    ]
    if mode == "beamer":
        forbidden.extend(["\\chapter", "\\section", "\\begin{figure}", "\\begin{table}"])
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
        "frames": frame_count,
        "words": len(cleaned.split()),
        "errors": errors,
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
    font: str = "Segoe UI",
    mode: str = "beamer",
) -> Path:
    template_text = Path(template_path).read_text(encoding="utf-8")
    out_tex = Path(out_tex).resolve()
    out_tex.parent.mkdir(parents=True, exist_ok=True)

    blocks: list[str] = []
    sec_cmd = "\\section" if mode == "beamer" else "\\chapter"
    for sec_title, chunk_files in chunks:
        lines = [f"{sec_cmd}{{{sec_title}}}"] if sec_title else []
        for cf in chunk_files:
            inc = _to_tex_include_path(Path(cf), out_tex.parent)
            lines.append(f"\\input{{{inc}}}")
        blocks.append("\n".join(lines))

    sections_content = "\n\n".join(blocks)
    replacements = {
        "%%TITLE%%": title,
        "%%SUBTITLE%%": subtitle,
        "%%AUTHOR%%": author,
        "%%MAIN_FONT%%": font,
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
        "warnings": warnings[:30],
        "errors": errors[:30],
    }
