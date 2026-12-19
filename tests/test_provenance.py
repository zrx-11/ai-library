"""用快照检查独立复跑，另核对模型训练、匹配证据和数据边界。"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

import provenance as p


def test_disjoint_splits():
    train,test,_,hashes = p.prepare()
    assert len(set(hashes.values())) == len(p.BOOKS) == 13
    assert {i for i,_ in train} == {i for i,_ in test} == set(range(13))
    assert not {x for _,x in train}.intersection(x for _,x in test)
    assert all(len(x)==48 for _,x in train+test)


def test_cli_only_standard_library(tmp_path):
    path = tmp_path / "out.json"
    subprocess.run([sys.executable,"-B","-S","-X","utf8",str(Path(p.__file__).resolve()),
                    "--output",str(path)],cwd=tmp_path,check=True)
    actual = json.loads(path.read_text("utf8"))
    baseline = json.loads((p.ROOT/"metrics.json").read_text("utf8"))
    assert actual["sha256"] == baseline["sha256"]
    assert actual["metrics"] == baseline["metrics"]
    assert actual["online_loss"][-1] < actual["online_loss"][0]
    for result in actual["metrics"].values():
        m = result["confusion_matrix"]
        assert sum(map(sum,m)) == actual["test_size"]
        assert sum(row[i] for i,row in enumerate(m)) == result["correct"]


def test_evidence_uses_text_not_classifier():
    quote = "学而时习之，不亦说乎？有朋自远方来，不亦乐乎？人不知而不愠，不亦君子乎？"
    result = p.predict(quote)
    assert "论语" in result["exact_books"]
    best = result["candidates"][0]
    assert best["book"] == "论语" and best["exact"]
    assert p.normalize(quote) in p.normalize(best["excerpt"])
    assert len(result["candidates"]) == 3
    scores = [v["score"] for v in result["candidates"]]
    assert scores == sorted(scores,reverse=True)
    assert all(0 <= x <= 1 for x in scores)
    altered = p.predict(quote.replace("学","学学学学"))
    assert not altered["exact_books"]


def test_missing_features_and_short_input():
    assert p.predict("龘龘龘龘")["candidates"] == []
    for inp in ("",None,"学而","甲"*2001):
        with pytest.raises(ValueError):
            p.predict(inp)


def test_no_metadata_leaks():
    sample = "#《三国演义》\n○ 第一章\n学而时习之。(附注)\n〔全文完〕"
    assert p.mask(p.body(sample)) == "学而时习之"
    assert p.mask("《孟子》与《论语》") == "与"
