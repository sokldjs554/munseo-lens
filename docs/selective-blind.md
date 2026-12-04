# 정답을 열기 전, 같은 한 장을 직접 판독하기

목표는 발행처, 거래일, 최종 결제액 각각에 대해 원문에서 실제로 찾은 근거와 보류 여부를 먼저 기록하고, 동일한 PNG로 세 방식의 실제 OCR과 비교하는 것이다. 이 연습용 문서의 양식과 거래는 본 평가에서 제외했다. 이 안내에는 연습 정답이 없다.

## 1. 실행 환경 준비

Codespaces에서는 열린 저장소 터미널에서 바로 다음을 실행한다. 다른 Linux PC에서는 먼저 `git clone https://github.com/sokldjs554/munseo-lens.git`을 실행하고 `cd munseo-lens`로 이동한다. Git 번들을 받았다면 안내된 브랜치로 복제한 저장소에서도 같은 명령을 쓸 수 있다. Python 3.12와 시스템 Tesseract 5가 필요하다.

```bash
cd "$(git rev-parse --show-toplevel)"
python3.12 -m venv .venv
PY="$PWD/.venv/bin/python"
"$PY" -m pip install -r experiments/selective/requirements.txt
tesseract --version
"$PY" -m experiments.selective.blind prepare
```

Ubuntu에서 Python 3.12의 ensurepip이 없다는 오류가 뜨면 `sudo apt-get update && sudo apt-get install -y python3.12-venv tesseract-ocr`를 실행한 뒤 위 명령을 다시 실행한다. 저장소 첫 화면에서 이미 이 예제의 답을 보았다면 이 절차는 수동 재현으로 기록한다.

## 2. 사진과 빈 워크시트만 열기

`experiments/selective/local/blind/document.png`를 이미지 뷰어에서 열고 옆에 있는 `worksheet.json`을 텍스트 편집기로 연다. Linux에서 기본 뷰어를 쓰려면 아래 명령을 실행한다.

```bash
xdg-open experiments/selective/local/blind/document.png
```

| 워크시트 항목 | 직접 적을 내용 |
|---|---|
| issuer · date · amount | 발행처, 거래일, 최종 결제액을 각각 독립적으로 판단한다. 거래 상대, 지급 기한, 중간 합계의 가능성을 살핀다. |
| expected_value · expected_hold | 기입할 수 있으면 문자열 값과 false를 쓴다. 날짜 문자열은 YYYY-MM-DD, 금액 문자열은 원 단위 정수다. 구분할 근거가 부족하면 값에는 null, 보류 여부에는 true를 쓴다. |
| evidence | 인쇄된 줄(line), 설명 가능한 위치(location), 원본 픽셀 상자(box) 중 하나 이상을 적는다. 근거가 인쇄돼 있지 않다면 absence에 찾아본 위치와 빠진 내용을 적는다. |
| reason | 위 근거가 왜 그 필드를 지지하는지 또는 왜 보류해야 하는지 짧게 적는다. |

## 3. 내 판단을 잠그고 실제 추론 실행

```bash
"$PY" -m experiments.selective.blind lock
"$PY" -m experiments.selective.blind compare
```

`locked.json`에는 작성한 세 판단과 입력 해시가, `comparison.json`에는 사용자 판단·별도 기준 정답·세 방식의 값·원문 근거·재판독 여부·보류 사유가 저장된다. 경로는 모두 `experiments/selective/local/blind/` 아래다. 이 폴더는 Git 기록에서 제외된다. 세 방식은 같은 document.png의 바이트를 각각 다시 디코딩해서 전면 OCR부터 시작한다. compare를 다시 실행해도 실제 추론을 수행한다. 이미 작성한 기록은 그대로 보존한다.

이 절차는 정답을 뒤늦게 맞춰 쓰는 것을 실수로 혼동하지 않도록 돕는다. 프로젝트 소스와 기준 정답은 제출 후 대조·재현을 위해 함께 제공되므로, 연습 중에는 prepare가 출력하는 두 파일만 사용한다.
