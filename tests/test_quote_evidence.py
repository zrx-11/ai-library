"""对照 TXT 文件及已知错例，防止把候选、相似行或拼接片段当作引文。"""
import json
from pathlib import Path
import subprocess
import sys

import pytest
import provenance as p
import study


def test_ambiguous_quote_keeps_book_outside_top_three():
    result, code = study.identify({"text": "温故而知新"})
    assert code == 200
    assert set(result["exact_books"]) == {"论语", "中庸"}
    assert "论语" not in [v["book"] for v in result["candidates"]]
    for book, line, following in [("中庸", 59, "敦厚以崇礼"), ("论语", 65, "可以为师矣")]:
        hit, = result["matches"][book]
        assert hit["line"] == hit["end_line"] == line
        assert hit["quote"] == "温故而知新" and following in hit["after"]


def test_cross_line_quote_reproduces_original_punctuation():
    result = p.predict("关关雎鸠在河之洲窈窕淑女君子好逑")
    hit, = result["matches"]["诗经"]
    assert (hit["line"], hit["end_line"]) == (11, 12)
    assert hit["quote"] == "关关雎鸠，在河之洲。\n窈窕淑女，君子好逑"
    assert result["candidates"][0]["excerpt"] == hit["quote"]


def test_all_occurrences_have_real_line_numbers():
    quotes = p.lookup("窈窕淑女")["诗经"]
    assert [h["line"] for h in quotes] == [12, 15, 21, 24]
    lines = (p.ROOT / "books/诗经.txt").read_text(encoding="utf-8-sig").splitlines()
    for h in quotes:
        assert h["before"] + h["quote"] + h["after"] in lines[h["line"]-1]


def test_overlap_and_extended_han_offsets():
    text = p.TextIndex("#说明\n\n甲，甲甲甲甲\n𬨎玄黄。")
    assert len(list(text.locate("甲甲甲甲"))) == 2
    hit, = text.locate("甲𬨎玄黄")
    assert hit["quote"] == "甲\n𬨎玄黄" and hit["end_line"] == 4


@pytest.mark.parametrize("separator", ["\n#新章\n", "（原注）", "\n○ 第一章\n", "\n〔一〕\n"])
def test_no_artificial_quote_across_removed_annotations(separator):
    index = p.TextIndex("天地" + separator + "玄黄")
    assert not list(index.locate("天地玄黄"))


def test_long_quote_not_truncated_to_preview():
    raw = p.corpus()["三国演义"].raw
    line = next(line for line in raw.splitlines() if len(p.normalize(line)) > 270 and "（" not in line)
    q = p.normalize(line)[:260]
    hit = p.predict(q)["matches"]["三国演义"][0]
    assert p.normalize(hit["quote"]) == q


def test_absent_quote_does_not_convert_prediction_to_evidence():
    out = p.predict("机器学习用训练数据来预测新的结果")
    assert out["candidates"] and not out["matches"] and not out["exact_books"]
    for row in out["candidates"]:
        assert not row["exact"]
        if row["excerpt"]:
            lines = (p.ROOT / "books" / (row["book"]+".txt")).read_text("utf-8-sig").splitlines()
            assert row["excerpt"] in lines[row["line"]-1]


def test_fixed_model_prefix_counts_consistent_with_full_evaluation():
    record = p.experiment()
    measured = record["length_study"]
    assert [row["characters"] for row in measured] == [8, 16, 24, 48]
    for row in measured:
        assert 0 <= row["source_outside_top3"] <= min(row["source_found"], row["samples"]-row["top3"])
        assert 0 <= row["top1"] <= row["top3"] <= row["samples"] == record["test_size"]
    assert measured[-1]["top1"] == record["metrics"]["logistic"]["correct"]
    assert measured[-1]["top3"] == record["metrics"]["logistic"]["top3_correct"]
    assert measured == json.loads((p.ROOT/"metrics.json").read_text("utf8"))["length_study"]


def test_cli_protects_reference_record(tmp_path):
    # 在一次性副本内验证误选目标，不向真实基准文件尝试写入。
    import shutil
    shutil.copy(Path(p.__file__), tmp_path)
    shutil.copytree(p.ROOT, tmp_path / "classics")
    f = tmp_path / "classics/metrics.json"
    before = f.read_bytes()
    result = subprocess.run([sys.executable,"-B","-S","-X","utf8","provenance.py",
                             "--output","classics/metrics.json"], cwd=tmp_path, capture_output=True)
    assert result.returncode == 2 and f.read_bytes() == before
