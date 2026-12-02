"""원본 한 장에서 사람의 판단을 먼저 잠근 뒤 세 CPU 판독 결과와 대조한다."""
import argparse
import hashlib
import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile
from uuid import uuid4

from PIL import Image


HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus"
DEFAULT_SESSION = HERE / "local/blind"
IMAGE = "blind/exercise.png"
FIELDS = ("issuer", "date", "amount")
METHODS = ("baseline", "always", "selective")
INSTRUCTIONS = (
    "document.png만 열어 세 필드를 직접 판독하세요. issuer는 발행처, date는 날짜, amount는 최종 금액입니다. "
    "기입할 때 expected_value에 문자열을 쓰세요. 날짜는 YYYY-MM-DD, 원화 금액은 쉼표 없는 정수로 씁니다. "
    "보류할 때는 expected_value를 null로 두세요. expected_hold에는 보류 여부를 true 또는 false로 명시하세요. "
    "evidence에는 원문 한 줄(line), 이미지 위치(location), 또는 원본 픽셀 좌표(box: [왼쪽, 위, 오른쪽, 아래])를 쓰세요. "
    "근거가 없으면 absence에 조사한 부분과 무엇이 없는지 적으세요. reason에는 기입 또는 보류 이유를 적으세요. "
    "작성 후 lock을 실행하고, 이어서 compare를 실행하세요."
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def create_once(path, data, *, readonly=False):
    """Publish a complete file exclusively, including when two CLI calls race."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.flush()
            if readonly:
                os.chmod(temporary, 0o400)
            os.link(temporary, path)
        finally:
            temporary.unlink()


def sealed_bytes(path, expected_digest):
    data = path.read_bytes()
    if digest(data) != expected_digest:
        raise ValueError(f"파일 해시 불일치 · {path}")
    return data


def prepare(session, seal):
    source = sealed_bytes(CORPUS / IMAGE, seal["image_sha256"][IMAGE])
    # Refuse a poorly located or previously used directory before touching user files.
    session.mkdir(mode=0o700, parents=True, exist_ok=False)
    create_once(session / ".gitignore", b"*\n")
    create_once(session / "document.png", source)
    fields = {key: {"expected_value": None, "expected_hold": None, "reason": None,
                    "evidence": {"line": None, "location": None, "box": None, "absence": None}}
              for key in FIELDS}
    sheet = {"instructions": INSTRUCTIONS, "image_sha256": digest(source), "fields": fields}
    create_once(session / "worksheet.json", encode(sheet))
    print(f"원본 이미지 · {session / 'document.png'}\n작성할 파일 · {session / 'worksheet.json'}")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_sheet(sheet, checksum, size):
    if sheet["image_sha256"] != checksum or set(sheet["fields"]) != set(FIELDS):
        raise ValueError("워크시트의 이미지 또는 필드 목록이 일치하지 않습니다.")
    width, height = size
    for key, row in sheet["fields"].items():
        hold, value = row["expected_hold"], row["expected_value"]
        if type(hold) is not bool or (hold and value is not None) or (not hold and not nonempty(value)):
            raise ValueError(f"{key} · 예상 값과 명시적인 보류 여부를 확인하세요.")
        if not nonempty(row["reason"]):
            raise ValueError(f"{key} · 기입 또는 보류 판단의 이유를 입력하세요.")
        evidence = row["evidence"]
        box = evidence.get("box")
        if box is not None:
            if not (isinstance(box, list) and len(box) == 4 and all(type(v) is int for v in box)
                    and 0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
                raise ValueError(f"{key} · 원본 범위 안의 픽셀 좌표를 입력하세요.")
        location = nonempty(evidence.get("line")) or nonempty(evidence.get("location")) or box is not None
        absence = nonempty(evidence.get("absence"))
        if (absence and not hold) or not (location or absence):
            raise ValueError(f"{key} · 원문, 위치, 또는 보류의 근거가 되는 부재를 기록하세요.")


def submission(session, seal):
    image_bytes = sealed_bytes(session / "document.png", seal["image_sha256"][IMAGE])
    worksheet_bytes = (session / "worksheet.json").read_bytes()
    sheet = json.loads(worksheet_bytes)
    with Image.open(io.BytesIO(image_bytes)) as image:
        validate_sheet(sheet, digest(image_bytes), image.size)
    return image_bytes, {"worksheet": sheet, "worksheet_sha256": digest(worksheet_bytes)}


def check_lock(session, submitted):
    record = json.loads((session / "locked.json").read_bytes())
    if any(record[key] != value for key, value in submitted.items()) or not record.get("locked_at"):
        raise ValueError("잠근 기록과 현재 워크시트가 다릅니다. 원본 워크시트를 복원하세요.")
    return record


def lock(session, seal):
    _, submitted = submission(session, seal)
    record = dict(submitted, locked_at=datetime.now(timezone.utc).isoformat())
    try:
        create_once(session / "locked.json", encode(record), readonly=True)
    except FileExistsError:
        check_lock(session, submitted)
    print(f"세 판단을 잠갔습니다 · {session / 'locked.json'}")


def predict(method, image):
    from experiments.selective.policy import Reader

    return Reader(method).predict(image)


def gold_record(seal):
    data = sealed_bytes(CORPUS / "blind.json", seal["manifest_sha256"]["blind.json"])
    rows = json.loads(data)
    if len(rows) != 1 or rows[0]["image"] != IMAGE or set(rows[0]["fields"]) != set(FIELDS):
        raise ValueError("독립 정답의 이미지 또는 필드 목록이 일치하지 않습니다.")
    return rows[0]


def comparison(fields, gold, outputs):
    rows = {}
    for key in FIELDS:
        human = fields[key]
        expected = gold["fields"][key]
        row = {
            "human": human,
            "gold": {"value": expected, "hold": expected is None,
                     "regions": [r for r in gold["regions"] if r.get("field") == key],
                     "absence_reason": gold["null_reasons"].get(key)},
            "human_matches_gold_value": human["expected_value"] == expected,
            "methods": {},
        }
        for method, output in outputs.items():
            value = output["fields"][key]
            index = output["evidence"][key]
            regions = output["regions"]
            if index is not None and (type(index) is not int or not 0 <= index < len(regions)):
                raise ValueError(f"{method}/{key} · 판독 근거 위치가 잘못되었습니다.")
            row["methods"][method] = {
                "value": value, "hold": value is None,
                "evidence": regions[index] if index is not None else None,
                "reason": output["audit"]["fields"][key]["reason"],
                "matches_human_value": value == human["expected_value"],
                "matches_human_hold": (value is None) == human["expected_hold"],
                "matches_gold_value": value == expected,
                "matches_gold_hold": (value is None) == (expected is None),
            }
        rows[key] = row
    return rows


def compare(session, seal):
    # This must precede opening the reference, importing a reader or showing an old result.
    source, submitted = submission(session, seal)
    record = check_lock(session, submitted)
    gold = gold_record(seal)
    identity = {"image_sha256": digest(source), "lock_sha256": digest(encode(record)),
                "reference_sha256": seal["manifest_sha256"]["blind.json"]}
    target = session / "comparison.json"
    previous_checksum = None
    if target.exists():
        previous = json.loads(target.read_bytes())
        previous_checksum = previous.pop("report_sha256")
        if previous["inputs"] != identity or digest(encode(previous)) != previous_checksum:
            raise ValueError("저장한 비교 결과와 잠긴 입력이 일치하지 않습니다.")

    outputs = {}
    for method in METHODS:
        with Image.open(io.BytesIO(source)) as image:
            outputs[method] = predict(method, image)
    report = {"inputs": identity, "locked_at": record["locked_at"],
              "comparison": comparison(record["worksheet"]["fields"], gold, outputs),
              "outputs": outputs}
    checksum = digest(encode(report))
    report["report_sha256"] = checksum
    if previous_checksum is None:
        create_once(target, encode(report))
    elif previous_checksum == checksum:
        print("세 CPU 판독을 다시 실행하여 첫 실행의 값, 근거, 결정 기록과 일치함을 확인했습니다.")
    else:
        replay = session / f"replay-{uuid4().hex}.json"
        create_once(replay, encode(report))
        raise ValueError(f"새 CPU 판독이 첫 실행과 다릅니다. 이번 결과 · {replay}")
    print("필드\t사용자\t독립 정답\tbaseline\talways\tselective")
    for key, row in report["comparison"].items():
        values = [row["human"]["expected_value"], row["gold"]["value"]]
        values.extend(row["methods"][method]["value"] for method in METHODS)
        print("\t".join([key] + [str(v) if v is not None else "보류" for v in values]))
    print(f"원문 근거, 보류 이유 및 전체 판독 기록 · {target}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "lock", "compare"))
    parser.add_argument("--session", type=Path, default=DEFAULT_SESSION,
                        help="워크시트와 결과를 저장할 개인 디렉터리")
    args = parser.parse_args(argv)
    session = args.session.resolve()
    try:
        seal = json.loads((CORPUS / "input-lock.json").read_bytes())
        {"prepare": prepare, "lock": lock, "compare": compare}[args.stage](session, seal)
    except FileExistsError as exc:
        print(f"기존 파일을 보존했습니다 · {exc.filename or session}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RuntimeError, ImportError) as exc:
        print(f"실행을 마치지 못했습니다 · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
