# 문서렌즈 · Munseo Lens

한국어 영수증·청구서의 **원본 행 → 인식한 글자와 좌표 → 행 역할 → 발행처·발행일·합계**를 따라가며 오류를 검수하는 문서 이해 실험이다. 학습한 컴포넌트는 행 역할 분류기다. OCR은 Tesseract의 한국어 가중치를 재사용했고, 핵심 정보 추출은 근거 행을 반환하는 규칙으로 구현했다.

[공개 검수 데모](https://munseo-lens-lab.ykh13571.chatgpt.site/) · [실험 보고서 및 공고 대조표](REPORT.md) · [원본 판정](experiments/predictions.json) · [데이터 및 라이선스](docs/rights.md)

합성 최종 평가 48장에서 학습 데이터 보강 후 레이아웃 F1은 **0.673 → 0.952**, 필드 완전일치는 **96/144 → 103/144**였다. 필드 추출 규칙을 고정해 비교하면 레이아웃 개선만으로 맞힌 필드 수는 늘지 않았다. 외부 영수증 사진 5장의 INT8 평가에서는 날짜와 금액을 각각 **0/5** 추출했다. [교차 실험](experiments/ablation.json) · [외부 평가](docs/external.md)

## 이미지 한 장 실행

검증 환경은 Linux x86-64, Python 3.12, Tesseract 5.5.0 CPU다. Tesseract 5 실행 파일을 PATH에 둔다. Debian 계열의 패키지 이름은 `tesseract-ocr`이며 데이터 재생성에는 `fonts-noto-cjk`도 필요하다. 학습한 가중치, 한국어 언어 파일 및 샘플 이미지를 릴리스에 포함했다.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
python -m pip install -r requirements-dev.txt
python -m doclab.pipeline data/images/test-receipt-004.png --variant onnx --output result.json
```

`result.json`에는 페이지마다 OCR 글자·픽셀 좌표·인식 신뢰도, 모델이 붙인 행 역할, 세 필드의 값·근거 행 번호·경고가 들어 있다. 같은 명령에 PDF를 주면 각 페이지를 150 DPI로 렌더링한다. [CLI·HTTP 사용법과 스키마](docs/runtime.md)

## 재현 순서

저장된 결과를 검토하려면 공개 데모 또는 이 저장소의 `demo/`를 정적 HTTP로 열면 된다. 다음 명령은 저장소 루트에서 실행하며, 학습·평가 스크립트는 해당 모델과 실험 파일을 다시 쓴다.

```bash
python -m pytest -q
python -m doclab.data
python train.py
python -m experiments.model_vit
python evaluate.py
python ablate.py
python benchmark_service.py
python experiments/external/check.py
```

외부 평가는 배포 시 고정한 INT8 파일의 SHA-256을 검증한다. 다른 도구체인에서 재학습해 파일 해시가 달라졌다면 배포 원본 모델로 해당 평가를 재현한다. Triton은 전용 환경에서 실행한다. [모델·서빙 재현 방법](docs/model.md)

```bash
python -m playwright install chromium
python tests/browser_review.py --artifact demo
python -m http.server 8080 --directory demo
```

`--artifact` 검사는 실제 Chromium에서 디렉터리 파일을 요청에 응답시키며, 공개 URL을 인수로 주면 해당 배포도 검사한다. 로컬 HTTP 추론은 `python -m doclab.service`로 시작한다. 공개 데모에서는 48장에 대해 저장해 둔 결과를 전환한다.

## 리뷰 순서

1. [데이터 카드](docs/data.md)와 [분할·라벨 검사](tests/test_data.py)에서 누수와 정답 생성 조건을 확인한다.
2. [PyTorch 학습기](train.py), [CNN 구조](doclab/torch_layout.py), [ViT 실험](experiments/model_vit.py)에서 두 모델의 입력과 선택 기준을 대조한다.
3. [파이프라인](doclab/pipeline.py), [평가 구현](doclab/metrics.py), [품질별 결과](experiments/metrics.json)에서 검출 실패와 분류 오류가 점수에 포함되는 방식을 확인한다.
4. [오류 목록](experiments/failures.json)에서 문서 ID를 고른 뒤 데모에서 같은 원본과 추출값을 검토한다.
5. [기존 저장소 조사](docs/prior-work.md), [화면 레퍼런스](docs/design.md), [외부 검증](docs/external.md)에서 참고 범위와 실험의 한계를 확인한다.

**기여 기록**. 사용자는 지원 직무, 기존 저장소, 조사 및 검증 요구사항을 제시했다. 이번 릴리스의 코드 작성, 합성 데이터 구축, 공개 사진 전사, 학습, 평가, 테스트 및 배포는 Codex가 수행했다.
