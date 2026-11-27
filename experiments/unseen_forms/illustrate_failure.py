"""Draw a frozen OCR/selection error from the source pixels, GT boxes and saved predictions."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
PAGE = "new-service-01-clean"
INK, MUTED = "#17272f", "#4b5d61"
TEAL, RUST = "#066f61", "#a63f22"
FONTS = Path("/usr/share/fonts/opentype/noto")


def text(draw, xy, message, size, color=INK, bold=False):
    weight = "Bold" if bold else "Regular"
    font = ImageFont.truetype(str(FONTS / f"NotoSansCJK-{weight}.ttc"), size, index=1)
    draw.text(xy, message, font=font, fill=color, anchor="lt")


def record(file):
    return next(row for row in json.loads((HERE / file).read_text()) if row["id"] == PAGE)


def render():
    gold = record("manifest.json")
    models = record("predictions.json")["outputs"]
    result = models["current"]
    regions = result["regions"]
    truth = next(r for r in gold["regions"] if r["field"] == "issuer")
    true_index = next(i for i, r in enumerate(regions) if r["text"] == truth["text"])
    chosen_index = result["evidence"]["issuer"]
    assert regions[true_index]["role"] == truth["role"] == "field"
    assert regions[chosen_index]["text"] == result["fields"]["issuer"]
    assert models["rules"]["fields"]["issuer"] is None and result["field_sources"]["issuer"] == "neural"

    with Image.open(HERE / gold["image"]) as image:
        source = image.convert("RGB")
    image = Image.new("RGB", (1080, 746), "#f6f7f3")
    d = ImageDraw.Draw(image)
    text(d,(34,24),"발행처 오답이 생긴 위치",36,bold=True)
    text(d,(35,82),f"정비 명세서  ·  원본 화질  ·  {PAGE}",19,MUTED)
    scale = .69
    left, top = 34, 132
    mini = source.resize((round(source.width*scale),round(source.height*scale)),Image.Resampling.LANCZOS)
    image.paste(mini,(left,top))
    d.rectangle((left-1,top-1,left+mini.width,top+mini.height),outline="#bfc8c5",width=1)

    rows = (("A","정답 발행처",truth["box"],true_index,TEAL,"#e6f3ef",141),
            ("B","모델이 선택한 발행처",regions[chosen_index]["box"],chosen_index,RUST,"#f8eae3",385))
    for tag,title,box,index,color,tint,y in rows:
        x1,y1,x2,y2=box
        mark=(left+round(x1*scale)-3,top+round(y1*scale)-3,
              left+round(x2*scale)+3,top+round(y2*scale)+3)
        d.rectangle(mark,outline=color,width=3)
        d.rounded_rectangle((mark[2]+5,mark[1]-3,mark[2]+30,mark[1]+22),radius=4,fill=color)
        text(d,(mark[2]+12,mark[1]+1),tag,16,"white",True)

        d.rounded_rectangle((424,y,1046,y+218),radius=10,fill="white",outline="#c6cfcb",width=1)
        d.rounded_rectangle((442,y+16,476,y+49),radius=5,fill=color)
        text(d,(452,y+22),tag,18,"white",True)
        text(d,(488,y+20),title,24,color,True)
        # This inset contains actual rasterized source pixels. Only the frame is drawn.
        crop = source.crop((x1-3,y1-3,x2+3,y2+3))
        crop = crop.resize((round(crop.width*1.72),round(crop.height*1.72)),Image.Resampling.NEAREST)
        cx,cy=448,y+72
        image.paste(crop,(cx,cy))
        d.rectangle((cx-2,cy-2,cx+crop.width+1,cy+crop.height+1),outline=color,width=2)
        text(d,(448,y+149),f'OCR 원문   {regions[index]["text"]}',20,INK,True)
        text(d,(448,y+183),f'예측 역할   {regions[index]["role"]}     ·     OCR 영역 인덱스 {index}',17,MUTED)
    text(d,(428,644),"규칙 결과   기권",20,MUTED)
    text(d,(428,680),"학습형 보완   ‘청구금액’을 발행처로 반환",23,RUST,True)
    image.save(HERE/"issuer-selection-failure.png",compress_level=9)


if __name__ == "__main__":
    render()
