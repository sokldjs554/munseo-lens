"""Render the preregistered transaction layouts and seal the images before inference."""
from datetime import date, timedelta
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FONT = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
BOLD = Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
TEMPLATES = ("dispatch", "service", "settlement")
QUALITIES = ("clean", "rotation", "low_res")
NAMES = ("정원지도", "유리나무", "기린창고", "은하도장", "별채조명", "돌담필름", "단풍기록", "오월공예")
SUFFIX = ("운송", "수리", "물류")
ITEMS = (("운반 용기", "배송 작업"), ("점검 수리", "부품 교체"), ("자재 준비", "현장 작업"))


def dump(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2) + "\n")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@lru_cache(maxsize=32)
def font(size, bold):
    return ImageFont.truetype(str(BOLD if bold else FONT),size,index=1)


class Sheet:
    def __init__(self, width, height):
        self.image = Image.new("RGB",(width,height),"#fffefb")
        self.draw = ImageDraw.Draw(self.image)
        self.regions = []

    def line(self, x, y, text, role, size=25, bold=False, right=False, field=None):
        f = font(size,bold)
        l,t,r,b = self.draw.textbbox((0,0),text,font=f)
        x0 = x-(r-l) if right else x
        self.draw.text((x0-l,y-t),text,fill="#191d20",font=f)
        box = [x0-1,y-1,x0+r-l+1,y+b-t+1]
        assert 0<=box[0]<box[2]<=self.image.width and 0<=box[1]<box[3]<=self.image.height
        self.regions.append({"box":box,"text":text,"role":role,"field":field})

    def rule(self, y, x1, x2):
        self.draw.line((x1,y,x2,y),fill="#96a19e",width=2)


def transaction(template, index):
    family = TEMPLATES.index(template)
    rng = random.Random(73121 + 100*family + index)
    first = rng.randint(15,48)*730+17
    second = rng.randint(11,41)*515+23
    discount = (index+1)*350 if family==2 else 0
    return {"issuer":NAMES[index]+SUFFIX[family],
            "date":(date(2027,1,1)+timedelta(days=23*family+index*4)).isoformat(),
            "amount":str(first+second-discount)}, [first,second], discount


def render(template, index):
    f, costs, discount = transaction(template,index)
    item = ITEMS[TEMPLATES.index(template)]
    serial = f"{index+1:03d}"
    if template == "dispatch":
        p = Sheet(720,565)
        p.line(40,33,"물품 출고 확인서","title",37,True)
        p.line(670,48,"전표 D-"+serial,"field",19,right=True)
        p.rule(96,40,675)
        p.line(42,127,"발행처 "+f["issuer"],"field",26,field="issuer")
        p.line(42,181,"발행일 "+f["date"],"field",26,field="date")
        p.rule(247,40,675)
        for j in (0,1):
            p.line(67,280+61*j,f"{item[j]}  1건    {costs[j]:,}원","item")
        p.draw.rounded_rectangle((45,428,674,522),radius=6,outline="#798a87",width=2)
        p.line(634,455,f"합계 {int(f['amount']):,}원","total",34,True,True,"amount")
    elif template == "service":
        p = Sheet(530,822)
        p.draw.rectangle((25,26,34,775),fill="#7c9190")
        p.line(63,40,"정비 작업 명세","title",36,True)
        p.line(64,110,"작업번호 S-"+serial,"field",19)
        p.line(64,172,"상호명","field",18)
        p.line(85,206,f["issuer"],"field",30,True,field="issuer")
        p.line(64,281,"작성일","field",18)
        p.line(85,316,f["date"].replace("-","."),"field",28,field="date")
        p.rule(389,62,485)
        for j in (0,1):
            p.line(65,424+51*j,f"{item[j]}   {costs[j]:,}원","item")
        p.rule(550,62,485)
        p.line(66,585,"청구금액","total",20)
        p.line(464,636,f"{int(f['amount']):,}원","total",37,True,True,"amount")
        p.line(66,741,"담당자 확인란","field",18)
    else:
        p = Sheet(860,580)
        p.line(45,30,"협력사 정산 내역","title",36,True)
        p.line(814,47,"정산번호 B-"+serial,"field",18,right=True)
        p.draw.rectangle((41,101,821,195),outline="#87938d",width=2)
        p.draw.line((432,101,432,195),fill="#87938d",width=2)
        p.line(55,137,"공급자 "+f["issuer"],"field",24,field="issuer")
        p.line(448,137,"거래일자 "+f["date"].replace("-","/"),"field",24,field="date")
        for j in (0,1):
            p.line(66,235+53*j,f"{item[j]}   {costs[j]:,}원","item")
        p.rule(348,43,821)
        p.line(65,375,f"소계   {sum(costs):,}원","item",24)
        p.line(65,421,f"약정 할인   {discount:,}원","item",24)
        p.line(805,502,f"최종 결제금액   {int(f['amount']):,}원","total",31,True,True,"amount")
    return p.image,p.regions,f


def transform(img, regions, quality):
    if quality=="low_res":
        size = tuple(round(v*.38) for v in img.size)
        return img.resize(size,Image.Resampling.BOX).resize(img.size,Image.Resampling.BILINEAR), regions
    if quality=="clean":
        return img,regions
    theta=math.radians(4)
    c,s=math.cos(theta),math.sin(theta)
    cx,cy=img.width/2,img.height/2
    rotated=[]
    for r in regions:
        x1,y1,x2,y2=r["box"]
        points=[(cx+c*(x-cx)+s*(y-cy),cy-s*(x-cx)+c*(y-cy)) for x in (x1,x2) for y in (y1,y2)]
        xs,ys=zip(*points)
        bounds=[max(0,math.floor(min(xs))),max(0,math.floor(min(ys))),
                min(img.width,math.ceil(max(xs))),min(img.height,math.ceil(max(ys)))]
        rotated.append({**r,"box":bounds})
    return img.rotate(4,resample=Image.Resampling.BICUBIC,fillcolor="#fffefb"),rotated


def main():
    folder=HERE/"images"
    folder.mkdir(exist_ok=True)
    records=[]
    digests={}
    for t in TEMPLATES:
        for i in range(8):
            image,regions,fields=render(t,i)
            logical=f"new-{t}-{i+1:02d}"
            for q in QUALITIES:
                out, annotated=transform(image,regions,q)
                doc=f"{logical}-{q}"
                path=folder/(doc+".png")
                out.save(path,compress_level=6)
                digests[path.name]=sha(path)
                records.append({"id":doc,"document":logical,"template":t,"quality":q,
                                "image":"images/"+path.name,"width":out.width,"height":out.height,
                                "regions":annotated,"fields":fields})
    prior=json.loads((ROOT/"data/manifest.json").read_text())
    def values(items, key):
        return {d["fields"][key] for d in items}
    overlaps={key:len(values(prior,key) & values(records,key)) for key in ("issuer","date","amount")}
    old_hashes={sha(ROOT/d["image"]) for d in prior}
    audit={"old_pages":len(prior),"old_template_ids":sorted({d["template"] for d in prior}),
           "new_template_ids":list(TEMPLATES),"logical_transactions":24,"rendered_pages":len(records),
           "shared_old_page_ids":len({d["id"] for d in prior}&{d["id"] for d in records}),
           "shared_old_image_hashes":len(old_hashes&set(digests.values())),
           "shared_old_field_values":overlaps,
           "distinct_new_field_triples":len({tuple(d["fields"].values()) for d in records})}
    assert audit["shared_old_page_ids"]==audit["shared_old_image_hashes"]==0
    assert audit["distinct_new_field_triples"]==24 and all(v==0 for v in overlaps.values())
    dump(HERE/"manifest.json",records)
    dump(HERE/"input-lock.json",{"protocol_sha256":sha(HERE/"protocol.json"),"generator_sha256":sha(Path(__file__)),
         "manifest_sha256":sha(HERE/"manifest.json"),"pillow_version":pillow_version,
         "fonts_sha256":{p.name:sha(p) for p in (FONT,BOLD)},"overlap_audit":audit,"image_sha256":digests})
    print(json.dumps(audit))


if __name__=="__main__":
    main()
