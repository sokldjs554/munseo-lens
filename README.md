# 문서렌즈 · Munseo Lens

한국어 문서 한 장에서 **어떤 값이 추출됐고 원문의 어느 줄이 그 근거인지** 확인하는 문서 이해 프로젝트다. 인쇄 양식에는 OCR·학습형 행 분류·필드 선택을 연결하고, 휴대전화 영수증에는 여러 OCR 판독에서 거래일과 최종 결제액을 고르는 경로를 제공한다.

[할인 영수증 검수 및 직접 실행](https://munseo-lens-lab.ykh13571.chatgpt.site/live/) · [브라우저 검수 전후 화면](docs/live-release.md) · [모델별 저장 결과 비교](https://munseo-lens-lab.ykh13571.chatgpt.site/compare.html) · [검수 화면 전후 비교](https://munseo-lens-lab.ykh13571.chatgpt.site/study/) · [공고 요건 대조표와 실험 보고서](REPORT.md)

| 보고 싶은 것 | 재현 자료 |
|---|---|
| 처음 보는 한국어 영수증에서 실제로 읽은 값 | [거래 중복을 점검한 사진 평가](docs/transfer.md), [각 사진의 결과](experiments/transfer/results.json) |
| 어떤 데이터를 학습했고 무엇이 달라졌는지 | [한국어 문서 252장 데이터 카드](docs/data.md), [행 역할 CNN·비교 ViT](docs/model.md), [학습형 KIE](docs/learned-kie.md) |
| 양자화·서빙의 크기, 정확도와 시간 | [ONNX와 Triton](docs/model.md), [HTTP 벤치마크](experiments/http_benchmark.json) |
| UI에 표시된 결과의 출처 | [브라우저 실추론 검증](docs/browser.md), [합성 예제 원본](docs/showcase.md), [제품·검수 도구 조사](docs/design.md) |
| 참고한 기존 구현·법적 이용 범위 | [기존 저장소 6개와 공고](docs/prior-work.md), [자산별 출처·이용 조건](docs/rights.md) |

## 실행

Python 3.12, Tesseract 5 실행 파일이 필요하다. CPython 3.12.14, Tesseract 5.5.0, Linux x86-64 CPU에서 검증했다. 한국어·영어 OCR 언어 파일과 학습된 ONNX 모델을 포함한다. 합성 데이터를 다시 렌더링할 때는 Noto Sans CJK KR Regular가 필요하다.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.6.0
python -m pip install -r requirements-dev.txt
python -m doclab.forms demo/showcase/studio-statement.png --output form.json
python -m doclab.pipeline demo/live/receipt-photo-example.jpg --variant receipt --output photo.json
python -m pytest -q
```

두 CLI 모두 PDF를 주면 페이지별로 읽는다. `doclab.forms`는 빈 필드를 신경망으로 보완하고, `--variant receipt`는 종이 영역 및 방향 추정, 한·영 OCR, 거래 의미와 여러 판독의 일치 여부를 사용한다. JSON에는 원본 좌표·행 역할·값·근거 인덱스·경고가 들어 있다. 로컬 HTTP는 `python -m doclab.service`로 시작하고 `POST /predict?variant=receipt`에 PNG/JPEG/WebP 바이트를 보낸다. [입출력 형식](docs/runtime.md) · [사진 판독 방식](docs/receipt.md)

## 재현

```bash
python train.py
python -m experiments.model_vit
python evaluate.py
python train_learned_kie.py --ocr-cache /tmp/munseo-kie-ocr.json
python experiments/forms/select.py
python experiments/forms/evaluate.py
python experiments/paired/run.py
python benchmark_service.py
python experiments/transfer/check.py
```

학습·평가 명령은 해당 모델과 결과 파일을 갱신한다. 외부 재현 스크립트는 공개 릴리스에서 고정한 모델과 자료의 해시를 검증하므로, 도구 버전이 다른 환경에서는 배포 모델을 보존한 별도 체크아웃에서 실행한다. 최초 학습 재현에는 `data/manifest.json` 및 252장 PNG가 이미 준비되어 있다. Triton의 별도 실행 환경과 가중치 보정 설정은 모델 문서에 있다.

## 로컬 웹 데모

```bash
python scripts/prepare_browser.py
python -m http.server 8080 --directory demo
```

`http://localhost:8080/`에서 저장된 영수증을 검수하고 예제를 다시 분석하거나 직접 이미지를 선택한다. 이전의 모델별 비교 화면은 `/compare.html`에서 열린다. 브라우저용 엔진은 버전과 해시를 고정해 같은 출처에서 제공한다. 방문자가 고른 이미지와 OCR 텍스트는 기기 안에서만 처리한다. 두 브라우저 모드는 네이티브 Python과 별도 구현이며 각각의 측정값을 사용한다.

공개 릴리스 전체를 재생성하려면 깨끗한 태그 체크아웃에서 브라우저 의존성을 준비하고 `python scripts/build_release.py /tmp/munseo-release --tag v2.2.0`을 실행한다. 이 명령은 실험 근거 페이지, 화면 비교, 데모, 전체 소스 ZIP과 Git 번들을 만든다. 전체 릴리스는 `python -m http.server 8080 --directory /tmp/munseo-release`로 열 수 있다. 커밋 이력이 필요한 경우 공개 사이트에서 내려받은 `munseo-lens.bundle`을 `git clone munseo-lens.bundle munseo-lens`로 연다.

**기여 범위.** 사용자는 지원 직무와 문제 정의, 선행 저장소, 평가·디자인 요구 및 재작업을 요청했다. 이 릴리스의 구현·데이터 주석·학습·검증·배포는 Codex가 수행했다.
