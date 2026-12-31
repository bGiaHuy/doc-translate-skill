"""Tests for semantic/readability QA checks and the check-translation CLI command."""

from __future__ import annotations

import json
from pathlib import Path

from scripts import cli
from scripts.semantic_qa import check_translation, load_text_or_blocks


def test_numeric_preservation_accepts_vietnamese_comma_decimals() -> None:
    src = "EfficientNet-B4 achieved 99.26% accuracy with a loss of 0.042."
    tgt = "EfficientNet-B4 đạt độ chính xác 99,26% với loss bằng 0,042."
    res = check_translation(src, tgt, strict_numbers=True)
    assert res["ok"] is True
    assert res["missing_numbers"] == []


def test_numeric_preservation_flags_missing_number_when_strict() -> None:
    src = "Results reached 99.26% while baseline stayed at 96.08%."
    tgt = "Kết quả đạt 99,26%."
    res_warn = check_translation(src, tgt, strict_numbers=False)
    assert res_warn["ok"] is True
    assert "96.08%" in res_warn["missing_numbers"]

    res_strict = check_translation(src, tgt, strict_numbers=True)
    assert res_strict["ok"] is False
    assert any("Missing source numbers" in f for f in res_strict["failures"])


def test_glossary_enforcement_and_custom_calques() -> None:
    src = "We combine Transfer Learning with data augmentation to reduce overfitting."
    tgt = "Chúng tôi kết hợp học chuyển giao với tăng cường dữ liệu để cải thiện một cách đáng kể."
    glossary = {
        "keep_english": ["Transfer Learning", "overfitting"],
        "canonical_map": {"data augmentation": "tăng cường dữ liệu"},
        "forbidden_calques": ["học chuyển giao"],
    }
    res = check_translation(src, tgt, glossary=glossary, strict_calques=True)
    assert res["ok"] is False
    assert res["missing_keep_english"] == ["Transfer Learning", "overfitting"]
    assert res["missing_canonical_terms"] == []
    phrases = {h["phrase"] for h in res["calque_hits"]}
    assert "một cách đáng kể" in phrases
    assert "học chuyển giao" in phrases


def test_long_sentence_detection() -> None:
    long_sent = " ".join(["từ"] * 60) + "."
    res = check_translation("Short source.", long_sent, max_sentence_words=55)
    assert len(res["long_sentences"]) == 1
    assert res["long_sentences"][0]["word_count"] == 60


def test_mqm_review_log_gate() -> None:
    src = "Simple source."
    tgt = "Bản dịch đơn giản."

    unresolved = {
        "issues": [
            {"severity": "major", "category": "fluency", "resolved": False},
            {"severity": "minor", "category": "style", "resolved": False},
        ]
    }
    res_fail = check_translation(src, tgt, review_log=unresolved)
    assert res_fail["ok"] is False
    assert len(res_fail["unresolved_mqm"]) == 1

    resolved = {
        "issues": [
            {"severity": "critical", "category": "accuracy", "resolved": True},
            {"severity": "major", "category": "fluency", "resolved": True},
            {"severity": "minor", "category": "style", "resolved": False},
        ]
    }
    res_ok = check_translation(src, tgt, review_log=resolved)
    assert res_ok["ok"] is True
    assert res_ok["unresolved_mqm"] == []


def test_load_latex_and_json_blocks(tmp_path: Path) -> None:
    tex = tmp_path / "chunk.tex"
    tex.write_text(
        "% comment 12.34%\n\\begin{frame}{Title}\nKết quả đạt \\textbf{99.26\\%}.\n\\end{frame}\n",
        encoding="utf-8",
    )
    loaded_tex = load_text_or_blocks(tex)
    assert "99.26%" in loaded_tex
    assert "12.34%" not in loaded_tex

    js = tmp_path / "blocks.json"
    js.write_text(json.dumps({"p01_b01": "Transfer Learning achieved 99.06%."}), encoding="utf-8")
    loaded_js = load_text_or_blocks(js)
    assert "99.06%" in loaded_js


def test_cli_check_translation_command(tmp_path: Path, capsys) -> None:
    src = tmp_path / "src.txt"
    tgt = tmp_path / "tgt.md"
    glo = tmp_path / "glossary.json"
    rev = tmp_path / "mqm.json"

    src.write_text("Transfer Learning reaches 99.26% on DeepWeeds.", encoding="utf-8")
    tgt.write_text("Transfer Learning đạt 99,26% trên DeepWeeds.", encoding="utf-8")
    glo.write_text(json.dumps({"keep_english": ["Transfer Learning", "DeepWeeds"]}), encoding="utf-8")
    rev.write_text(
        json.dumps({"issues": [{"severity": "major", "category": "fluency", "resolved": True}]}),
        encoding="utf-8",
    )

    code = cli.main(
        [
            "check-translation",
            "--source",
            str(src),
            "--target",
            str(tgt),
            "--glossary",
            str(glo),
            "--review-log",
            str(rev),
            "--strict-numbers",
            "--strict-calques",
        ]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 0
    assert out["ok"] is True
