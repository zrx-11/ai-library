"""回查训练、逐段排名、成对变化和线性分差。只用随包文本。"""
import math
from collections import Counter

import pytest

import provenance as p
import study


@pytest.fixture(scope="module")
def lesson():
    data, status = study.run_experiment()
    assert status == 200 and data["verified"] is True
    return data


def test_cases_rebuild_totals(lesson):
    records = lesson["record"]
    _, test, _, _ = p.prepare()
    for row in records["length_study"]:
        cases = [c for c in lesson["cases"] if c["size"] == row["characters"]]
        assert len(cases) == len(test) == row["samples"]
        assert sum(c["truth"] == c["top"][0] for c in cases) == row["top1"]
        assert sum(c["truth"] in c["top"] for c in cases) == row["top3"]
        assert sum(c["truth"] not in c["top"] and c["found"] for c in cases) == row["source_outside_top3"]
        for i, (c, (label, text)) in enumerate(zip(cases, test, strict=True), 1):
            assert (c["number"], c["truth"], c["query"]) == (i, p.BOOKS[label], text[:c["size"]])
            assert ("single" in c) == (c["size"] == p.WINDOW)


def test_ablated_model_uses_training_only(lesson):
    train, test, _, _ = p.prepare()
    df = Counter(char for _, passage in train for char in set(passage))
    assert lesson["unigram"]["features"] == sum(n >= 2 for n in df.values()) == 1989
    a = lesson["unigram"]["metrics"]
    b = lesson["record"]["metrics"]["logistic"]
    paired = lesson["paired"]
    assert paired == dict(gained=11, lost=3, both=149, neither=50)
    assert a["correct"] + paired["gained"] - paired["lost"] == b["correct"]
    assert sum(paired.values()) == len(test)
    missed = {e["text"]:e["predicted"] for e in a["errors"]}
    for c in lesson["cases"]:
        if c["size"] == p.WINDOW:
            assert c["single"] == missed.get(c["query"], c["truth"])


def test_raw_score_differences(lesson):
    _, idf, w = p._experiment()
    for c in lesson["cases"]:
        d = c["difference"]
        assert d["first"] == c["top"][0]
        assert d["other"] == (c["truth"] if c["truth"] != d["first"] else c["top"][1])
        x = p.vector(p.mask(c["query"]), idf)
        logits = p.logits(w, x)
        i, j = p.BOOKS.index(d["first"]), p.BOOKS.index(d["other"])
        assert d["gap"] >= 0 and math.isclose(d["gap"], logits[i]-logits[j], abs_tol=1e-8)
        assert math.isclose(sum(t["value"] for t in d["terms"])+d["rest"], d["gap"], abs_tol=1e-7)
        vector = dict(x)
        for term in d["terms"]:
            key = term["term"]
            assert math.isclose(term["value"], vector[key]*(w[key][i]-w[key][j]), abs_tol=1e-8)


def test_prediction_explains_only_available_candidates():
    assert p.predict("龘龘龘龘")["difference"] is None
    result = p.predict("温故而知新")
    d = result["difference"]
    assert [d["first"], d["other"]] == [c["book"] for c in result["candidates"][:2]]


def test_ablation_retry_after_missing_reference(lesson, tmp_path, monkeypatch):
    monkeypatch.setattr(p, "ROOT", tmp_path)
    monkeypatch.setattr(p, "classroom_experiment", lambda: {"record": lesson["record"]})
    with study.EXPERIMENT_LOCK:
        assert study.run_experiment()[1] == 409
    assert study.run_experiment()[0]["verified"] is None
    (tmp_path / "metrics.json").write_text("{}", encoding="utf8")
    assert study.run_experiment()[0]["verified"] is False
    (tmp_path / "metrics.json").write_text("bad", encoding="utf8")
    assert study.run_experiment()[0]["verified"] is None


def test_private_shelf_is_not_needed_for_experiment(monkeypatch):
    import app

    monkeypatch.delenv("AILIB_PASSWORD", raising=False)
    with app.app.test_client() as client:
        assert client.post("/api/study/experiment").status_code == 415
        with study.EXPERIMENT_LOCK:
            response = client.post("/api/study/experiment", json={})
            assert response.status_code == 409 and response.get_json()["error"]
