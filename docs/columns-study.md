# 두 열 정산서를 읽는 순서가 필드 추출에 미친 영향

**연구 버전 1.0 · 2026-12-02 · 로컬 태그 columns-study-v1.0 · research/two-column-generalization.** 처음 보는 두 열 양식에서 가장 많은 필드를 맞힌 조건은 기존 모델에 열 단위 판독만 적용한 경우였다. 기준의 24/72개에서 46/72개로 늘었지만, 새로 오답을 채운 칸이 12개였다. 이 보고서의 연구 단위는 실제 고객사 문서가 아닌 직접 생성한 한국어 거래 양식이다. [미리보기 화면](../demo/columns/index.html) · [사전 규약](../experiments/columns/protocol.json) · [전체 원시 출력](../experiments/columns/runs/test.json)

## 46,315원이 찍혀 있는데 결과는 왜 빈칸인가

첫 사례는 v3.0.0에서 오답을 확인한 합성 협력사 정산서다. 전면 OCR은 공급자와 거래일자를 누락했지만 ‘소계 46,665원’과 ‘최종 결제금액 46,315원’은 모두 읽었다. 행 분류기는 둘 다 합계 역할을 줬고 기존 규칙은 금액 충돌을 기록했다. 학습형 보완도 명시적 충돌을 존중해 결제액을 비웠다. 열을 나눠 읽으면 거래일자 2027-02-16이 복구된다. 공급자 글자가 새로 검출돼도 발행처로 선택되지 않고 금액 충돌도 남는다. [발견 문서 네 출력](../experiments/columns/runs/discovery.json) · [기존 출력과 재실행 비교](../experiments/columns/runs/discovery-verify.json)

## 바꾼 조건

| 조건 | OCR 영역 | 학습형 필드 선택 |
|---|---|---|
| 기존 | v3.0.0 전면 판독 | 기존 가중치 |
| 학습 데이터 확대 | 전면 판독 | 같은 모델을 원래 자료와 새 학습 양식으로 재학습 |
| 열 분리 읽기 | 전면 판독 후 픽셀에서 찾은 열 구간만 다시 OCR | 기존 가중치 |
| 두 변경 결합 | 열 구간 재판독 | 확대 자료로 재학습한 가중치 |

열 판독기는 긴 괘선을 제거한 검출용 마스크에서 글자가 있는 수평 띠와 양쪽 텍스트 사이의 공백을 찾는다. 세로 분할을 페이지 전체에 적용하면 단을 가로지르는 제목·합계까지 잘릴 수 있어, 같은 공백을 지지하는 구간만 원본에서 잘라 읽었다. 양쪽 OCR 결과가 모두 있을 때 해당 높이의 기존 줄을 교체하고 상자를 원본 좌표로 되돌린다. 추론 입력은 이미지 한 장이다. 정답 상자와 양식 ID는 채점에서 사용한다. [판독기와 네 조건](../experiments/columns/infer.py)

PyTorch 후보 모델은 531개 입력 특성과 64·24차원 은닉층, 4개 출력 클래스를 쓴다. 기존 학습 자료로 모델을 다시 맞춰 이전 가중치와 임곗값이 정확히 재현되는지 먼저 검사했다. 데이터 확대 조건에는 4개 새 학습 양식, 48거래의 96장과 그 전사·전면 OCR 뷰를 추가했다. 시드 37, 200스텝, 배치 256, 학습률 0.002, AdamW, 모델 구조·후보 생성·레이아웃 CNN·충돌 규칙은 동일하다. 두 학습 모두 기존 검증 문서 24장으로 체크포인트와 임곗값을 정했다. 새 모델은 180번째 스텝이 선택됐다. [학습 코드](../experiments/columns/fit.py) · [학습 이력·가중치 해시](../experiments/columns/training.json)

## 데이터와 분리

새 자료는 학습 4계열·48거래·96장, 별도 검증 2계열·12거래·24장, 최종 시험 3계열·18거래·36장이다. 거래당 원본과 저해상도 파생본이 있다. 최종 양식은 인쇄·대여의 두 열 계열 2개와 세탁의 한 열 계열 1개다. 새 검증 24장은 내보내기·양자화 진단에 썼다. 첫 정산서는 발견용이며 기존 48장은 회귀 검사용이다. 평가 자료를 확인한 뒤 모델 설정을 바꾸지 않았다. 생성한 이미지·주석은 CC BY 4.0이며 글꼴·생성기·이미지·분할 해시와 기존 자료 중복 검사를 기록했다. [입력 고정과 이용 조건](../experiments/columns/corpus/input-lock.json) · [생성기](../experiments/columns/data.py)

## 결과와 실패

미학습 두 열 양식 2개, 12거래 × 화질 2개 × 필드 3개를 같은 조건에서 대응 비교했다. 기입한 값이 정답과 완전히 같은지, 다른 값을 기입했는지, 값을 보류했는지를 구분했다.

| 조건 | 정답 | 오답 | 보류 | 세 필드 전부 정답 | OCR CER | 역할·상자 F1 | PNG→필드 p50 / p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 기존 | 24 | 0 | 48 | 0/24장 | 5.31% | 0.080 | 195 / 233 ms |
| 학습 데이터 확대 | 14 | 0 | 58 | 0/24장 | 5.31% | 0.080 | 201 / 233 ms |
| 열 분리 읽기 | 46 | 12 | 14 | 2/24장 | 1.26% | 0.616 | 433 / 467 ms |
| 두 변경 결합 | 43 | 20 | 9 | 1/24장 | 1.26% | 0.616 | 434 / 505 ms |

열 분리 단독은 보류에서 정답으로 25칸을 복구했고 기존 정답 3칸을 잃었다. 학습 데이터 확대 단독보다 정답률이 44.4%p 높았다. 양식 안에서 거래 단위로 재표집한 대응 95% 구간은 +33.3~+54.2%p다. 이 구간은 두 계열을 고정한 추정치다. 원본과 축소본을 독립 거래 두 건으로 세지 않았다. CER는 기하학적으로 정렬한 문자열의 문자 편집 거리이며 줄 검출과 순서 영향도 받는다. 레이아웃 F1은 역할 일치와 IoU 0.5 이상을 함께 요구한다. [채점·전이·신뢰구간](../experiments/columns/results/summary.json) · [거래별 출력 판정](../experiments/columns/results/pages.json)

- **학습이 해친 사례**. 대여 거래 02의 깨끗한 이미지에서 열 분리만 적용하면 발행처 ‘자작대여점’을 맞혔다. 같은 OCR에 재학습한 모델을 쓰자 거래 상대인 ‘노을상사’를 선택했다. 인쇄 03에서는 두 변경을 결합한 모델이 ‘용지 모조지’에서 ‘지모조지’를 발행처로 골랐다. 인쇄 양식에서 세 필드를 전부 맞힌 페이지는 네 조건 모두 0장이었다. [모든 오답·보류](../experiments/columns/results/failures.json)
- **한 열 회귀**. 새로운 세탁 양식 36필드에서 네 조건은 각각 35·36·35·36개를 맞혔다. 기존 한 열 회귀 48장에서는 열 분리 전후 정답 수가 109/144로 같았으나 CER는 6.17%에서 7.30%로 악화됐고 레이아웃 F1도 0.952에서 0.934로 떨어졌다. [기존 회귀 결과](../experiments/columns/results/regression/summary.json)
- **반복 검증**. 발견 1장·최종 36장·회귀 48장의 네 조건, 총 340개 페이지 출력을 원본에서 다시 계산했다. 모두 저장된 출력과 일치했다. 기존 v3.0.0 원시 출력이 있는 발견·회귀 49장은 기준 경로의 전체 출력도 일치했다. [최종 재현 기록](../experiments/columns/runs/test-verify.json) · [기존 48장 재현](../experiments/columns/runs/regression-verify.json)

## 속도를 잰 세 경계

1. **모델 호출**. 새 검증 24장의 미리 계산한 후보 특성으로 재학습 KIE 순전파만 쟀다. ONNX FP32가 143,778바이트·중앙값 23.57µs, 동적 INT8이 40,323바이트·18.19µs였다. PyTorch와 FP32는 최종 72필드 값이 일치했다. INT8은 한 발행처 판정이 바뀌어 전체 35/72에서 36/72가 됐다. 네 조건의 최종 시험은 FP32로 통일했다. 기존 레이아웃 CNN에서는 반대로 정적 INT8이 FP32보다 느렸다(8줄 p50 0.204ms 대 0.161ms). [새 KIE 측정](../experiments/columns/training-benchmark.json) · [기존 CNN 측정](../experiments/model_benchmark.json)
2. **이미지 입력부터 필드 반환**. 같은 CPU에서 모델을 먼저 로딩하고, 매 호출 PNG를 열어 새 OCR·레이아웃·필드 선택을 거쳤다. 시험 36장 × 4조건 × 2회, 288회 모두 저장 예측과 일치했다. 위 표는 그중 두 열 페이지의 조건당 48회다. [호출별 실측](../experiments/columns/runs/timing.json) · [열 수별 집계](../experiments/columns/results/timing.json)
3. **버튼부터 화면 표시**. 사적 HTTP 서버의 첫 사례를 다시 읽고 Chrome이 결과를 그릴 때까지 잰다. 원본 PNG는 서버에 이미 있고, 클릭·왕복·PNG 디코딩·실제 추론·화면 갱신을 포함한다. 브라우저 설치·업로드·원격 네트워크 시간은 대상 밖이다. 기준/열 분리 조건에서 PC(1440px) 중앙값은 164/296ms, 모바일 뷰포트(390px)는 178/296ms였다. 같은 머신에서 뷰포트별·조건별 8회 측정한 단일 발견 문서의 수치다. [브라우저 호출별 측정](../experiments/columns/results/browser-timing.json) · [측정 코드](../experiments/columns/browser_timing.py)

## 채용 요건과 근거

| 직무 요건 | 이 브랜치에서 확인할 자료와 적용 범위 |
|---|---|
| 데이터 구축·관리·오류 분석 | [분할·그룹·해시 검사](../tests/test_columns_data.py), [필드별 실패 원장](../experiments/columns/results/failures.json). 생성 자료이므로 실거래 성능 추정에는 별도 외부 시험이 필요하다. |
| OCR·레이아웃·KIE 학습과 테스트 | 한국어 Tesseract·기존 PyTorch 행 분류 CNN에 열 OCR을 연결하고 후보 선택 MLP를 재학습했다. [추론](../experiments/columns/infer.py), [학습](../experiments/columns/fit.py), [독립 채점](../experiments/columns/score.py). 기존 OCR 미세조정과 작은 ViT 실험은 [기준 보고서](../REPORT.md)에 있다. |
| PyTorch 구현·디버깅, CNN·ViT 이해 | 기준 모델 재학습의 텐서·임곗값 일치와 가중치 변경 효과를 확인했다. [통제 실험](../experiments/columns/training.json), [기존 CNN](../doclab/torch_layout.py), [기존 ViT 비교](../experiments/model_vit.py). 이번 네 조건은 행 CNN을 고정했다. |
| ONNX·양자화·서빙 | 새 KIE ONNX FP32/INT8, 입력별 수치 일치 및 CPU 지연시간을 검증했다. [내보내기·측정](../experiments/columns/training_benchmark.py), [실제 추론 서버](../experiments/columns/preview.py). 기존 Triton은 CPU·레이아웃 CNN에 한정된 [별도 실험](../experiments/model_triton_smoke.json)이다. 이번 실험에는 TensorRT·vLLM·GPU 측정이 없다. |
| 클린 코드·Git 협업 우대, 경력 또는 이에 준하는 역량 | v3.0.0 기반 별도 브랜치, 사전 규약·작업별 로컬 커밋·테스트·원시 결과를 검토할 수 있다. 개인 프로젝트로서 회사 실무 경력, 지원자의 경력 기간, 사람 간 팀 협업을 입증하지 않는다. |

요건 해석은 회사 공고를 기준으로 했다. 원티드는 11월 30일 마감, 회사 페이지는 12월 2일 확인 시 상시 모집으로 표시됐다. 실무 경험을 요구하는 우대사항은 공식 본문과 직행의 하단 공고 원문에 있다. [회사 공고](https://bs4s3r40.ninehire.site/job_posting/0MkCbtEh) · [원티드](https://recruit.wanted.co.kr/wd/397062) · [직행](https://zighang.com/recruitment/02ad4948-2005-4135-8365-e7aaa00392fb)

## 재현과 검수

Linux x86-64, Python 3.12, 시스템 Tesseract 5, 한국어·영어 모델은 저장소 동봉. 브라우저 측정에는 Chromium 실행 파일이 필요하다(검증 경로 /usr/bin/chromium). 문서를 다시 그릴 때만 생성기에 지정한 Noto CJK 글꼴과 같은 Pillow 버전이 필요하다. 시작은 저장된 고정 PNG로 하는 것이 가장 간단하다.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
python -m pip install -r requirements-dev.txt
python -m experiments.columns.capture verify
python -m experiments.columns.score
python -m pytest -q
python -m experiments.columns.preview --port 3000
```

마지막 명령을 실행한 컴퓨터에서 http://127.0.0.1:3000/demo/columns/ 를 연다. 세 화면은 저장된 실험을 재생하고 ‘이 문서 다시 추론’은 고정 예제의 원본을 Python 서버에서 실제 분석한다. 임의 문서 업로드는 기존 공개 데모의 기능이다. 단일 HTML에는 원본·결과·글꼴·스크립트가 내장돼 있다. 관리형 Chromium에서 로컬 파일 직접 탐색은 정책상 제한돼, 한 HTML 응답만 제공하고 이후 네트워크를 끊은 상태로 탐색·원시 결과를 검사했다. 로컬 파일 표시를 제한하는 브라우저에서는 HTML을 둔 폴더에서 `python -m http.server 3001 --bind 127.0.0.1` 후 해당 파일을 열어 같은 저장 결과를 볼 수 있다.

```sh
# 원래 자료와 새 학습 자료로부터 두 후보 모델을 다시 맞춘다.
python -m experiments.columns.fit
python -m experiments.columns.training_benchmark
python -m experiments.columns.capture capture
python -m experiments.columns.capture benchmark
python -m experiments.columns.score
python demo/columns/build_data.py
python -m experiments.columns.browser_timing --output experiments/columns/results/browser-timing.json
python scripts/pack_columns_preview.py /tmp/munseo-columns.html
python tests/browser_columns.py --output /tmp/columns-browser-checks
```

[PC 첫 화면](columns-checks/discovery-1440.png) · [모바일 첫 화면](columns-checks/discovery-390.png) · [오답 근거 화면](columns-checks/heldout-field-evidence.png) · [PC·모바일 실측](columns-checks/browser.json)

최종 검수에서 pytest 45개와 하위 검사 414개가 통과했다. Chromium 1440×900, 390×844, 360×640으로 첫 사례→네 조건→미학습 결과를 따라갔다. 원본 상자 위치, 확대, 보류·오답, 조건 변경 뒤 늦은 응답, 실제 서버 응답과 저장값 일치, 오프라인 원시 결과 열기를 확인했다. 제공하는 Git 번들은 `git clone -b research/two-column-generalization munseo-columns-review.bundle munseo-review`로 복원할 수 있다.

**수행 주체.** 사용자가 지원 직무, 두 열 양식 일반화라는 연구 주제, 첫 화면을 오답 진단으로 시작하는 방향, 비공개 검토 조건을 정했다. Codex가 데이터 생성·주석, 실험 설계, 학습·추론·채점, 구현, 문서화와 브라우저 검증을 수행했다. 실물 라벨러의 독립 검수와 실제 모바일 기기 시험은 이번 범위에 포함되지 않았다.
