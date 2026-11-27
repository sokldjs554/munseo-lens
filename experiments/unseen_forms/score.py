"""Score verified predictions with the original metrics and paired transaction bootstrap."""
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from doclab.metrics import FIELDS, counts, summarize

HERE=Path(__file__).resolve().parent
METHODS=("baseline","rules","current")


def dump(name, report):
    (HERE/name).write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n")


def main():
    refs=json.loads((HERE/"manifest.json").read_text())
    preds=json.loads((HERE/"predictions.json").read_text())
    assert [r["id"] for r in refs]==[p["id"] for p in preds]
    totals=defaultdict(lambda:defaultdict(Counter))
    error_states=defaultdict(lambda:defaultdict(lambda:defaultdict(Counter)))
    doc_scores=defaultdict(lambda:defaultdict(list))
    transitions=defaultdict(Counter)
    failures=[]
    for ref,pred in zip(refs,preds):
        groups=("overall",ref["template"],ref["quality"],ref["template"]+"/"+ref["quality"])
        for method in METHODS:
            result=pred["outputs"][method]
            scored=counts(ref,result)
            for group in groups:
                totals[group][method].update(scored)
            for field in FIELDS:
                actual=ref["fields"][field]
                value=result["fields"][field]
                category="correct" if value==actual else "null" if value is None else "wrong"
                for group in groups:
                    error_states[group][method][field][category]+=1
                if method=="current":
                    old=pred["outputs"]["rules"]["fields"][field]
                    old_state="correct" if old==actual else "null" if old is None else "wrong"
                    transitions[field][old_state+"->"+category]+=1
                    if category!="correct":
                        ix=result["evidence"][field]
                        failures.append({"id":ref["id"],"field":field,"state":category,"expected":actual,
                                         "returned":value,"field_source":result["field_sources"][field],
                                         "chosen_text":result["regions"][ix]["text"] if ix is not None else None})
            doc_scores[ref["document"]][method].append(sum(scored[k] for k in FIELDS)/3)
    report={group:{m:summarize(totals[group][m]) for m in METHODS} for group in totals}
    intervals={}
    rng=np.random.default_rng(73121)
    templates=sorted({p["template"] for p in refs})
    keys={t:sorted({p["document"] for p in refs if p["template"]==t}) for t in templates}
    draws={t:rng.integers(0,len(keys[t]),(10000,len(keys[t]))) for t in templates}
    for other in ("baseline","rules"):
        within=[]
        for template in templates:
            delta=np.array([np.mean(doc_scores[k]["current"])-np.mean(doc_scores[k][other]) for k in keys[template]])
            within.append(delta[draws[template]].mean(axis=1))
        sampled=np.mean(within,axis=0)
        intervals["current_minus_"+other]={"delta":report["overall"]["current"]["kie_em"]-report["overall"][other]["kie_em"],
                                           "ci95_percentile":np.percentile(sampled,[2.5,97.5]).tolist()}
    dump("results.json",{"summary":report,"field_states":error_states,"rules_to_current":transitions,
                         "paired_kie":intervals,"bootstrap_unit":"transaction within each layout; 10000 draws; seed 73121"})
    dump("failures.json",failures)
    for group in ("overall",*templates,"clean","rotation","low_res"):
        print(group, {m: tuple(round(report[group][m][k],4) for k in ("cer","layout_f1","kie_em","all_fields_em"))
                      for m in METHODS})
    print("intervals",intervals,"transitions",dict(transitions))


if __name__=="__main__":
    main()
