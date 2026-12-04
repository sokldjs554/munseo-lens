"""Generate the eight transactions of the enriched copy-routing challenge."""
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import PIL

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from experiments.reread_ablation.corpus import generate as drawing

POLICY = "f09d749eeec1fe051faea2b34d765fea9266835d"
CONDITIONS = ("routing_with_issuer", "routing_issuer_absent", "embedded_name_control", "similar_suffix_control")
FORMS = ("container_return", "tender_filing")
ISSUERS = [
    ("고운결순환용기", None, "다솜보관용기", "초승달용기보관소"),
    ("잔솔입찰사무소", None, "솔마루제출용역", "물빛서류제출지원소"),
]
POLICY_MARKERS = ("보관용", "제출용")


def write(name, data):
    (HERE/name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


class Slip:
    def __init__(self, family, i):
        self.i = i
        self.name = ISSUERS[family][i]
        self.marker = POLICY_MARKERS[(family+i) % 2] if i < 2 else None
        self.day = date(2033, 2, 10) + timedelta(days=71*family + 9*i)
        self.fee = [17400, 38000][family] + 680*i
        self.reference = self.fee + 8700

    def routing(self, p, x, y):
        if self.marker:
            p.text(x, y, "발행처 " + self.marker, 23, True, role="copy_route")
        else:
            p.text(x, y, "업무 확인표", 23, True)

    def issuer(self, p, x, y):
        if self.name:
            p.text(x, y, "발행 기관   " + self.name, 22, True, "issuer", self.name)
        else:
            p.text(x, y, "발행 기관   __________________", 22, True)


def container(s):
    p = drawing.Page((704, 566))
    s.routing(p, 33, 24)
    p.text(501, 31, f"반납표   C-{4458+s.i}", 19)
    p.rule(31, 70, 673, 70)
    p.text(33, 97, "다회용 식기 반납 정산표", 34, True, role="title")
    p.text(34, 166, "반납일   " + (s.day-timedelta(days=3)).strftime("%Y/%m/%d"), 20)
    p.rect(33, 211, 672, 347)
    p.rect(33, 211, 672, 267, fill=234)
    for x in (249, 431):
        p.rule(x, 211, x, 347)
    p.text(45, 229, "식기 구분", 19, True)
    p.text(264, 229, "반납 수량", 19, True)
    p.text(447, 229, "기탁 보증금", 19, True)
    p.text(46, 295, ["찬기", "국그릇", "도시락", "배식판"][s.i], 22)
    p.text(267, 295, f"{28 + 4*s.i}개", 22)
    p.text(448, 295, f"{s.reference:,}원", 22)
    p.text(35, 382, f"세척비 최종 청구액   {s.fee:,}원", 26, True, "amount", str(s.fee))
    p.rule(33, 442, 671, 442, width=2)
    s.issuer(p, 36, 472)
    p.text(36, 522, "발행일   " + s.day.strftime("%Y/%m/%d"), 21, field="date", value=s.day.isoformat())
    return p


def tender(s):
    p = drawing.Page((834, 463), serif=True)
    p.text(31, 24, "입찰 서류 제출 대행 확인서", 33, True, role="title")
    p.rule(30, 82, 804, 82, width=2)
    p.rect(31, 106, 293, 427)
    s.routing(p, 47, 131)
    p.rule(45, 183, 275, 183)
    p.text(46, 204, "접수 번호", 18)
    p.text(46, 245, f"B-{78154+13*s.i}", 23, True)
    p.text(46, 318, "전자 제출일", 18)
    p.text(46, 357, (s.day-timedelta(days=2)).strftime("%Y.%m.%d"), 21)
    p.text(318, 120, "이용 명세", 22, True)
    p.text(318, 178, f"표준 대행료     {s.reference:,}원", 20)
    p.text(318, 229, f"최종 결제액     {s.fee:,}원", 24, True, "amount", str(s.fee))
    p.rule(318, 286, 803, 286)
    p.text(318, 317, "발급일   " + s.day.strftime("%Y.%m.%d"), 21, field="date", value=s.day.isoformat())
    s.issuer(p, 318, 386)
    return p


def seal(rows):
    assert len(rows) == 16 and len({r["id"] for r in rows}) == 16
    assert Counter((r["family"], r["condition"]) for r in rows) == {
        (fam, condition):2 for fam in FORMS for condition in CONDITIONS}
    hashes = {r["image"]:drawing.sha(HERE/r["image"]) for r in rows}
    assert len(set(hashes.values())) == 16
    transactions = {drawing.signature(r["gold"]) for r in rows}
    assert len(transactions) == 8
    docs = {r["document"] for r in rows}
    assert len(docs) == 8
    for doc in docs:
        a, b = [r for r in rows if r["document"] == doc]
        assert {a["quality"], b["quality"]} == {"clean","degraded"}
        assert a["gold"] == b["gold"] and a["regions"] == b["regions"]
        assert {r["field"]:r["value"] for r in a["regions"] if r["field"]} == {
            k:v for k,v in a["gold"].items() if v is not None}
        assert (a["gold"]["issuer"] is None) == (a["condition"] == "routing_issuer_absent")
        assert all(a["gold"][k] for k in ("date","amount"))
        route = [r["text"] for r in a["regions"] if r["role"] == "copy_route"]
        assert route == (["발행처 " + a["routing_marker"]] if a["routing_marker"] else [])
        if a["condition"] == "embedded_name_control":
            assert any(k in a["gold"]["issuer"] and k != a["gold"]["issuer"] for k in POLICY_MARKERS)
    prior = {}
    for name in [*drawing.PRIOR, "experiments/reread_ablation/corpus/test.json"]:
        path = ROOT / name
        data = json.loads(path.read_text())
        assert docs.isdisjoint(r.get("document",r["id"]) for r in data)
        assert set(FORMS).isdisjoint(r.get("family") for r in data)
        assert transactions.isdisjoint(drawing.signature(r.get("fields",r.get("gold"))) for r in data)
        for r in data:
            image = path.parent / r["image"]
            if not image.exists():
                image = ROOT / r["image"]
            assert drawing.sha(image) not in hashes.values()
        prior[name] = drawing.sha(path)
    write("seal.json", dict(policy=POLICY,documents=8,images=16,manifest_sha256=drawing.sha(HERE/"test.json"),
                            design_sha256=drawing.sha(HERE/"README.md"), generator_sha256=drawing.sha(Path(__file__)),
                            shared_generator_sha256=drawing.sha(Path(drawing.__file__)),pillow=PIL.__version__,
                            fonts={drawing.font_file(b,s).name:drawing.sha(drawing.font_file(b,s)) for b in (True,False)
                            for s in (True,False)},prior_manifests=prior,image_sha256=hashes))


def main():
    (HERE/"images").mkdir(exist_ok=True)
    rows = []
    for f,(family,render) in enumerate(zip(FORMS,(container,tender))):
        for i,condition in enumerate(CONDITIONS):
            s = Slip(f,i)
            p = render(s)
            doc = f"cc-{family}-{i+1:02}"
            for quality in ("clean","degraded"):
                key = f"{doc}-{quality}"
                rel = f"images/{key}.png"
                image = p.image if quality == "clean" else drawing.photocopy(p.image,4*f+i)
                image.save(HERE/rel)
                rows.append(dict(id=key,document=doc,split="test",family=family,quality=quality,
                                 condition=condition,routing_marker=s.marker,image=rel,gold=p.gold,
                                 width=image.width,height=image.height,regions=p.regions))
    write("test.json", rows)
    seal(rows)


if __name__ == "__main__":
    main()
