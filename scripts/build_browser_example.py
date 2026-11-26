"""Create the fictitious, privacy-safe receipt photograph used in the browser demo."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'


def build():
    source = Image.new('RGB', (770, 1040), '#515556')
    draw = ImageDraw.Draw(source)
    draw.rounded_rectangle((92, 43, 694, 995), radius=7, fill='#454749')
    draw.rounded_rectangle((78, 31, 682, 975), radius=3, fill='#faf7ee')
    for y in (159, 363, 553, 794):
        draw.line((118, y, 642, y), fill='#85857d', width=2)

    def line(x, y, text, size):
        draw.text((x, y), text, font=ImageFont.truetype(FONT, size, index=1), fill='#242622')

    line(213, 62, '구매 영수증', 53)
    line(120, 188, '상호명: 가상문방', 33)
    line(120, 248, '거래일: 2025-03-19', 33)
    line(120, 381, '문서 파일', 31)
    line(457, 381, '12,000원', 31)
    line(120, 463, '노트 세트', 31)
    line(471, 463, '6,000원', 31)
    line(120, 584, '소계  18,000원', 32)
    line(120, 649, '할인  3,000원', 32)
    line(120, 715, '최종결제 15,000원', 39)
    line(123, 852, '문서렌즈 합성 예제', 27)
    # As on a landscape phone capture, its upright receipt is rotated clockwise.
    source.transpose(Image.Transpose.ROTATE_270).save(ROOT/'demo/live/receipt-photo-example.jpg', quality=92)


if __name__ == '__main__':
    build()
