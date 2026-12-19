"""Rebuild the small model and compare it to the recorded experiment."""
from pathlib import Path
import json
import math
from provenance import classroom_experiment, predict


def equivalent(a,b):
    if isinstance(a,dict) and isinstance(b,dict):
        return a.keys()==b.keys() and all(equivalent(v,b[k]) for k,v in a.items())
    if isinstance(a,(tuple,list)) and isinstance(b,(tuple,list)):
        return len(a)==len(b) and all(equivalent(x,y) for x,y in zip(a,b))
    if isinstance(a,float) and isinstance(b,(int,float)):
        return math.isclose(a,b,abs_tol=1e-8)
    return a==b


def main():
    record=json.loads((Path(__file__).parent/"classics/metrics.json").read_text("utf-8"))
    lesson=classroom_experiment()
    current=lesson["record"]
    print("Training:",current["train_size"],"Test:",current["test_size"],"Features:",current["features"])
    for name,r in current["metrics"].items():
        print(name,"Top-1 %.2f%%  Top-3 %.2f%%  Macro-F1 %.4f"%(100*r["accuracy"],100*r["top3"],r["macro_f1"]))
    for row in current["length_study"]:
        print("{characters} 字 / {samples} 窗　首选 {top1}　前三 {top3}　"
              "来源书有原句 {source_found}　其中来源书在前三外 {source_outside_top3}".format(**row))
    if not equivalent(current,record):
        raise SystemExit("FAIL: model data or evaluation differs from classics/metrics.json")
    single=lesson["unigram"]
    paired=lesson["paired"]
    print("Unigrams:",single["features"],"features,",single["metrics"]["correct"],
          "correct. Paired changes:",paired)
    if (single["features"] != 1989 or single["metrics"]["correct"] != 152
            or single["metrics"]["top3_correct"] != 196
            or paired != {"both":149,"gained":11,"lost":3,"neither":50}):
        raise SystemExit("FAIL: unigram ablation or paired changes")
    for case in lesson["cases"]:
        diff=case["difference"]
        if diff and not math.isclose(sum(t["value"] for t in diff["terms"])+diff["rest"],
                                     diff["gap"],abs_tol=1e-7):
            raise SystemExit("FAIL: term contributions in case "+str(case["number"]))
    example=predict("学而时习之，不亦说乎？有朋自远方来，不亦乐乎？")
    if "论语" not in example["exact_books"]:
        raise SystemExit("FAIL: text lookup")
    shared = predict("温故而知新")
    if {b: rows[0]["line"] for b, rows in shared["matches"].items()} != {"中庸":59, "论语":65}:
        raise SystemExit("FAIL: shared quote")
    cross = predict("关关雎鸠在河之洲窈窕淑女君子好逑")["matches"]["诗经"][0]
    if (cross["line"], cross["end_line"]) != (11, 12):
        raise SystemExit("FAIL: cross-line quote")
    print("PASS: data, training, baselines, metrics, confusion matrices, lengths, ablation, explanations and text lookup")


if __name__=="__main__":
    main()
