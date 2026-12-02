# 선택적 재판독 실험 · 로컬 검토 브랜치

같은 문서의 전면 판독·항상 열 분리·선택적 재판독을 비교한다. 무엇을 반환하고 언제 보류했는지 원본 좌표와 함께 추적할 수 있다. 사람 먼저 검증하려면 첫 번째 안내를 연다.

- [정답 없이 내 판단을 먼저 기록하고 같은 이미지로 세 방식 실제 실행](docs/selective-blind.md)
- [잠근 새 양식에서의 비교 결과, 오기입 전이와 재현 방법](docs/selective-study.md)
- [시험 전 분석 규약](experiments/selective/protocol.md)

아래는 기준 버전 512ef31에서 보존한 이전 연구 기록이다.

---

# 두 열 거래 문서의 판독 실험 · 비공개 검토 브랜치

같은 두 열 문서를 기존 모델, 학습 데이터 확대, 열 단위 판독, 두 변경의 결합으로 읽었습니다. 잠근 두 열 양식에서 열 분리 단독은 72필드 중 46개를 맞혔고 12개를 틀리게 채웠습니다. [새 실험 보고서와 재현 명령](docs/columns-study.md) · [미리보기 화면 소스](demo/columns/index.html) · [원시 결과](experiments/columns/results/summary.json)

아래는 비교 기준으로 보존한 v3.0.0 기록입니다.

---

# 문서렌즈 · 한국어 결제 문서 검수

영수증에서 가장 큰 숫자는 결제액일까? 첫 예제의 소계는 18,000원이다. 원문에서 할인 3,000원과 최종 결제 15,000원이 각각 어디에 찍혔는지 확인하고, 필드를 눌러 결제액을 고른 근거 줄로 이동할 수 있다. 문서렌즈는 영수증·청구서에서 발행처, 날짜, 금액을 읽고 각 값에 원본 좌표를 연결한다.

**[공개 검수실](https://munseo-lens-lab.ykh13571.chatgpt.site/live/)** · [날짜 누락](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=missing-date) · [금액 충돌](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=conflicting-amounts) · [실물 영수증의 연도 오독](https://munseo-lens-lab.ykh13571.chatgpt.site/compare.html?doc=receipt-02&model=v2&field=date)

첫 화면은 저장된 브라우저 출력이다. **예제 직접 분석**을 누르면 같은 이미지에서 OCR과 행 분류를 다시 실행한다. **내 문서 분석**은 기기 안에서 처리한다. 값이 없는 필드는 확인이 필요한 이유를 보여준다. 같은 우선순위의 합계가 충돌할 때는 두 원문 후보를 검수할 수 있다. [편집 지면형 디자인 조사·수정 전후·검증](docs/editorial-design.md) · [직무별 기능·코드·테스트 대조표](REPORT.md)

## 무엇이 일반화됐나

| 검증 자료 | 같은 입력에서 얻은 결과 | 해석 |
|---|---|---|
| 기존 합성 평가 48장, 144필드 | 초기 CNN·규칙 96개 → 개선 CNN·규칙 103개 → 학습형 보완 포함 109개 정답 | 학습 180장, 검증 24장과 서식이 분리돼 있다. 출시 뒤에도 반복 사용한 회귀 평가다. [데이터 카드](docs/data.md) · [평가 원본](experiments/forms/metrics.json) |
| **새 합성 서식 3종, 거래 24건 × 화질 3조건** | 같은 216필드에서 초기 56개, 개선 규칙 108개, 학습형 보완 포함 109개 정답. 마지막 경로의 OCR CER 16.47%, 행 역할·상자 F1 0.5934 | 학습형 보완은 날짜 1개를 복구하고 비어 있던 발행처 24개를 오답으로 채웠다. 세 필드를 모두 맞힌 이미지는 두 개선 경로 모두 12/72장이다. [사전 규약·양식별 실패 분석](docs/unseen-forms.md) · [행·좌표·필드별 출력](experiments/unseen_forms/predictions.json) |
| HumynLabs 공개 한국어 영수증 사진 15장, 중복 고려 후 독립 거래 12건 | 최종액과 거래일을 모두 맞힌 건수는 기준 Python 0/12, 개선 Python 7/12, 브라우저 6/12 | 한 출처의 소표본이다. 원문 전체 전사와 영역 정답이 없어 이 집단의 전체 OCR·레이아웃 점수는 측정하지 않았다. [사진 선정 및 CC BY 4.0 출처](docs/transfer.md) · [Python 원본](experiments/transfer/results.json) · [브라우저 원본](experiments/transfer/browser_results.json) |

같은 독립 실물 거래 12건에 공개 Donut CORD-v2를 적용해 최종액을 1건 맞혔고, 11건에서는 해당 필드가 비었다. 같은 금액 기준으로 Python 사진 경로는 9건, 브라우저는 7건을 맞혔다. [외부 모델 전이 실험](docs/open-source-review.md)

한국어 OCR도 별도로 미세조정했다. 정답 상자로 자른 테스트 331줄에서 Tesseract LSTM의 문자 오류는 135개에서 118개로 줄었다(3,452자). ‘36,000’을 ‘36,009’로 오독하는 등 5줄에서는 결과가 나빠졌다. 배포 경로의 페이지 단위 OCR과 분리한 줄 인식 실험이다. [학습 조건·검증·줄별 예측](docs/ocr-tuning.md)

## 한 장을 읽는 경로

| 단계 | 구현과 검증 근거 |
|---|---|
| 입력·OCR | Python은 이미지·다쪽 PDF를 받고 브라우저는 이미지를 받는다. Tesseract로 글자와 상자를 얻는다. 휴대전화 사진 경로에서는 용지·방향을 먼저 추정하고 여러 판독 결과에서 날짜와 금액 후보를 수집한다. [사진 전처리·단계 제거 실험](docs/receipt.md) · [CLI 및 HTTP 오류 처리](docs/runtime.md) |
| 레이아웃 | PyTorch CNN이 행 이미지와 위치를 받아 제목·항목·필드·합계를 분류한다. 같은 검증 기준으로 작은 ViT와 비교했다. 정답 상자 331개에서 개선 CNN은 331개, ViT는 323개의 역할을 맞혔다. 검출까지 포함한 별도 지표는 위 표의 F1이다. [구조·학습·평가](docs/model.md) |
| 필드와 근거 | Python 양식은 규칙이 비운 필드에 학습된 후보 순위 모델을 적용하고 명시적 충돌은 보류한다. 브라우저는 Tesseract.js·ONNX Runtime Web FP32 행 분류·모드별 JavaScript 선택 규칙을 실행한다. 사진의 결제액 선정은 거래 의미와 판독 간 일치 여부를 사용한다. [Python KIE](docs/learned-kie.md) · [브라우저 구현 범위](docs/browser.md) |
| 경량화·서빙 | 행 8개 배치의 ONNX FP32 → INT8에서 54,995 → 28,127바이트, CPU p50은 0.161 → 0.204ms였다. Triton V2 HTTP는 CPU에서 검증 문서 24장 × 3회를 요청해 직접 ORT와 로짓을 대조했다. GPU TensorRT·vLLM 실행 측정은 없다. [측정 조건과 원본](docs/model.md) |

[국내외 오픈소스의 구현·평가·데모 비교](docs/open-source-review.md) · [CLOVA OCR 등 실제 검수 제품 화면과 설계 결정](docs/design.md) · [참고한 사용자 저장소와 재사용 범위](docs/prior-work.md) · [데이터·모델 이용 조건](docs/rights.md)

## 릴리스와 실행

v3.0.0의 Git 커밋과 배포된 각 파일의 SHA-256은 릴리스 명세에 있다. Git 번들은 태그와 이력을 포함하며, ZIP은 같은 커밋의 파일을 제공한다. [릴리스 명세](https://munseo-lens-lab.ykh13571.chatgpt.site/release.json) · [Git 번들](https://munseo-lens-lab.ykh13571.chatgpt.site/munseo-lens.bundle) · [소스 ZIP](https://munseo-lens-lab.ykh13571.chatgpt.site/munseo-lens.zip)

Linux x86-64 CPU, Python 3.12, Tesseract 5 실행 파일을 사용한다. 한국어·영어 인식 가중치, 학습된 CNN·KIE, 예제와 정답은 소스에 포함돼 있다.

```bash
curl -fLO https://munseo-lens-lab.ykh13571.chatgpt.site/munseo-lens.bundle
git clone munseo-lens.bundle munseo-lens
cd munseo-lens
git checkout --detach v3.0.0
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
python -m pip install -r requirements-dev.txt
python -m doclab.pipeline demo/live/receipt-photo-example.jpg --variant receipt --output photo.json
python -m doclab.forms demo/showcase/studio-statement.png --output form.json
python -m pytest -q
```

사진 예제는 가상문방·2025-03-19·15,000원을 반환한다. 청구서 예제는 온결제작소·349,800원을 반환하고 날짜를 비운다. JSON의 페이지별 `fields`, `evidence`, `regions`로 값에서 실제 행까지 추적할 수 있다. `python -m doclab.service`로 로컬 이미지 HTTP 서비스를 실행할 수 있다. [요청 형식과 다쪽 PDF 예시](docs/runtime.md)

### 동결한 모델 재평가

```bash
python -m experiments.unseen_forms.evaluate verify
python -m experiments.unseen_forms.score
python experiments/transfer/check.py
```

첫 명령은 72개 PNG에서 OCR을 새로 실행해 저장된 예측과 비교한다. 마지막 명령은 고정 리비전의 실제 사진을 다시 내려받아 무결성을 확인하고 결과를 재계산한다. 외부 사진을 받으려면 네트워크가 필요하다. 과거 기준선은 함께 제공한 패치로 복원하고 결과 해시를 점검한다.

### 학습 재현

학습 명령은 체크포인트와 결과를 기록하므로, 동결한 평가와 별개 작업 디렉터리에서 실행한다. 각 모델의 검증 기준과 학습 조건은 [레이아웃](docs/model.md), [KIE](docs/learned-kie.md), [입력 조건 실험](docs/forms.md)에 있다.

```bash
git worktree add --detach ../munseo-training v3.0.0
cd ../munseo-training
python train.py
python -m experiments.model_vit
python train_learned_kie.py --ocr-cache /tmp/munseo-training-ocr.json
python evaluate.py
```

### 검수실·보고서·소스가 함께 있는 로컬 사이트

아래 명령은 릴리스 체크아웃의 루트에서 실행한다. 브라우저 엔진을 고정 버전으로 내려받고 해시를 검사한다.

```bash
python scripts/prepare_browser.py
python scripts/build_release.py /tmp/munseo-v300 --tag v3.0.0
python -m http.server 8080 --directory /tmp/munseo-v300
```

`http://localhost:8080/live/`에서 직접 분석한다. 별도 터미널에서 아래 명령을 실행하면 로컬 빌드의 명세와 서버가 보낸 모든 파일의 크기·해시를 대조할 수 있다. [검증 코드](scripts/verify_delivery.py)

```bash
python scripts/verify_delivery.py http://localhost:8080 /tmp/munseo-v300/release.json
```

**기여 구분.** 사용자는 지원 직무와 핵심 문제, 참고 저장소, 화면·평가 요구사항을 정하고 결과에 피드백을 제공했다. Codex가 이번 릴리스의 코드, 합성 자료, 전사·실험·테스트, 공개 데모와 문서를 제작했다.
