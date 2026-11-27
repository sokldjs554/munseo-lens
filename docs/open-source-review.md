# 문서렌즈 v2와 공개 문서 AI 도구의 구현 비교

2026-11-27 기준 공식 저장소의 **고정 커밋**, 해당 코드가 소비·생성하는 데이터, 평가 스크립트·수치, 제작자가 저장소에 넣은 실행 화면을 대조했다. docTR·Docling·PaddleOCR의 수치는 제작자 측 벤치마크 기록이다. Donut CORD v2의 공개 체크포인트는 이 검토에서 CPU로 직접 실행했다.

## 같은 문서를 열었을 때 어디까지 답하는가

| 검토 질문 | docTR의 Streamlit 데모 | Docling Serve | 문서렌즈 v2 |
| --- | --- | --- | --- |
| 입력에서 무엇을 판독했나? | 선택한 PDF 페이지나 사진의 원본, 탐지 열지도, OCR 상자, 재구성 결과를 나란히 본다. | 파일 또는 URL을 변환한다. 작업 상태를 받아 진행 상황과 오류를 표시한다. | 브라우저에서는 사용자가 고른 이미지와 행 위치를 보여준다. Python CLI는 PDF도 페이지 단위로 처리한다. |
| 잘못된 결과를 얼마나 좁혀 볼 수 있나? | 탐지 임곗값·방향 처리·인식기를 바꿔 같은 페이지를 다시 실행할 수 있다. | 렌더링 결과와 문서 객체·구조화된 출력을 비교한다. | 날짜·결제액 등 정해진 필드에서 원문 행과 선택 값을 연결한다. 규칙·학습형 보완·기권을 구분할 수 있다. 실제 사진에서 위치가 맞아도 숫자 한 자리가 틀린 사례를 따로 집계했다. |
| 사용자가 가져갈 수 있는 산출물은? | 데모에서 페이지 JSON을 펼쳐 보고, 표·수식 옵션 사용 시 표 그리드와 LaTeX를 확인한다. | Markdown·HTML·JSON 등 변환 포맷별 미리보기와 파일 다운로드, zip 전달이 있다. | 필드 값·근거가 포함된 JSON을 내려받는다. 문서 전체의 읽기 순서, 표의 셀 병합, Markdown 내보내기는 이 프로젝트의 평가 범위 밖이다. |

### docTR에서 확인한 구현

Streamlit 버튼이 실제 탐지기 전방 계산으로 분할 맵을 생성하고 같은 페이지에 OCR 파이프라인을 실행한다. 모델 선택과 임곗값이 실제 인자로 전달된다. 공식 화면에는 영문 현금 영수증 한 장의 네 가지 보기가 보인다. 한국어 사진에서 숫자가 빠졌을 때 문서렌즈가 근거 행을 보여주는 것은 유용하지만, 위치를 애초에 잘못 검출했는지와 잘라낸 글자를 잘못 읽었는지를 분리해서 보기는 docTR 쪽이 더 쉽다. docTR 라이브러리 자체에는 다중 클래스 KIE predictor도 있다. 기본 Streamlit 화면이 한국 영수증에서 여러 금액 중 최종 결제액을 고르는 별도 업무 규칙을 제공한다는 근거는 확인하지 못했다. [데모 코드](https://github.com/mindee/doctr/blob/1434fdedfba0be92de8ff4a8c3e3942efcc7345f/demo/app.py#L42-L149) · [공식 실행 화면](https://github.com/mindee/doctr/blob/1434fdedfba0be92de8ff4a8c3e3942efcc7345f/docs/images/demo_update.png) · [라이브러리의 KIE 인터페이스](https://github.com/mindee/doctr/blob/1434fdedfba0be92de8ff4a8c3e3942efcc7345f/README.md#use-the-kie-predictor)

docTR의 CRNN-VGG16은 제작자 표에서 FUNSD **단어 크롭** exact 88.21%, CORD 단어 크롭 exact 95.47%다. 해당 스크립트는 예측 문자열과 정답 문자열을 TextMatch에 전달한다. 이 값에는 전체 페이지에서 거래일·합계를 찾아 정규화하는 단계가 없다. 공식 모델 문서에 따르면 기본 인식기는 서유럽 라틴 문자 어휘로 학습됐다. 추후 한국어 비교를 하려면 한글을 출력할 수 있는 체크포인트를 먼저 고정하고 같은 사진의 같은 필드로 평가해야 한다. [수치·어휘 범위](https://github.com/mindee/doctr/blob/1434fdedfba0be92de8ff4a8c3e3942efcc7345f/docs/source/models/recognition.md#benchmark) · [실제 평가 코드](https://github.com/mindee/doctr/blob/1434fdedfba0be92de8ff4a8c3e3942efcc7345f/references/recognition/evaluate.py#L34-L66)

### Docling에서 확인한 구현

클라이언트가 변환 요청을 제출해 작업 ID를 받고, 상태 변경을 기다린 뒤 전달 방식에 맞춰 결과를 가져온다. 결과 뷰의 탭과 다운로드 버튼은 실제 반환 파일에서 생성된다. 기술 문서나 표가 많은 PDF를 다음 검색·분석 단계에 넘길 경우 이 구조가 곧바로 쓰인다. 문서렌즈에는 이런 범용 변환 흐름이 없다. 반대로 할인·소계·최종 결제액이 공존하는 영수증에 대해 한 필드를 선택하고 그 정답·오답·기권을 검증한 것이 문서렌즈의 직접적인 증거다. Docling의 저장소 README에서 확인한 실행 화면은 자체 표기 버전 2.14.0이며, 현재 고정 커밋의 React 구현과 역사적 화면을 구분했다. [작업 상태 처리](https://github.com/docling-project/docling-serve/blob/5c101b6c67cd57e662e9abfebee7d2a6fc2b0cb4/ui/src/components/ConvertView.tsx#L75-L125) · [포맷별 결과·다운로드](https://github.com/docling-project/docling-serve/blob/5c101b6c67cd57e662e9abfebee7d2a6fc2b0cb4/ui/src/components/ResultView.tsx#L98-L125) · [공식 입력 화면](https://github.com/docling-project/docling-serve/blob/5c101b6c67cd57e662e9abfebee7d2a6fc2b0cb4/img/ui-input.png) · [공식 출력 화면](https://github.com/docling-project/docling-serve/blob/5c101b6c67cd57e662e9abfebee7d2a6fc2b0cb4/img/ui-output.png)

Docling Eval은 ground truth 생성, 예측 저장, 지표 계산과 시각화를 나눴다. 저장소에 실제 결과 텍스트가 있다. DocLayNetV1 레이아웃 mAP(0.5~0.95) 보고 파일에는 평균 0.69, FinTabNet의 TableFormer 표 구조 전용 TEDS 파일에는 평균 0.90이 기록돼 있다. 전자는 탐지 위치·분류, 후자는 셀의 표 구조를 평가한다. 문서렌즈의 세 필드 정확 일치 및 거래일·결제액 정확 일치와 직접 순위를 매길 수 없다. [실행 순서](https://github.com/docling-project/docling-eval/blob/f998acba3d33fe381edf597de602f7a1d3174c1a/docs/DocLayNetv1_benchmarks.md) · [레이아웃 결과 파일](https://github.com/docling-project/docling-eval/blob/f998acba3d33fe381edf597de602f7a1d3174c1a/docs/evaluations/DocLayNetV1/evaluation_DocLayNetV1_layout_mAP_0.5_0.95.txt) · [표 구조 결과 파일](https://github.com/docling-project/docling-eval/blob/f998acba3d33fe381edf597de602f7a1d3174c1a/docs/evaluations/FinTabNet/evaluation_FinTabNet_tableformer_TEDS_struct-only.txt)

## 한국 영수증에서 CORD와 Donut은 무엇을 비교할 수 있나

NAVER CLOVA가 공개한 **CORD v2의 영수증은 인도네시아에서 수집됐다.** 공개 분할은 학습 800장, 검증 100장, 테스트 100장이다. 데이터에는 단어의 네 꼭짓점·문자열, 행·그룹 번호, 의미 라벨, 계층형 정답 `gt_parse`가 있다. 합계 외에도 소계·할인·세금·현금·거스름돈·카드 결제액이 별도 항목이다. 따라서 `total.total_price`는 최종 거래액과 비교할 수 있지만, 공개 과제의 필드 목록에는 거래일이 없다. 데이터 라이선스는 CC BY 4.0이다. [고정 데이터 명세와 제외 필드](https://github.com/clovaai/cord/blob/327310ce58c1623255821d062b3a759ff3789e3c/README.md#data-specification-for-the-whole-dataset) · [버전별 분할](https://github.com/clovaai/cord/blob/327310ce58c1623255821d062b3a759ff3789e3c/README.md#download-link) · [데이터 릴리스](https://huggingface.co/datasets/naver-clova-ix/cord-v2/tree/7f0115a4b758a71d6473b8d085751692da2fef98)

**Donut**은 영수증 이미지와 과제 토큰을 받아 Swin 인코더와 텍스트 디코더로 구조화된 출력을 만든다. 공식 Gradio 코드는 CORD에서 이미지 한 장을 받아 예측 JSON을 내보낸다. 저장소의 데모 화면에는 메뉴 배열, 소계·할인, 최종가·받은 현금·거스름돈이 나뉘어 있다. 기본 JSON에는 필드 값이 어떤 원본 상자에서 나왔는지 나타내는 좌표가 없다. 문서렌즈는 앞단의 OCR 행에서 필드를 선택하므로 동일한 금액이 두 번 인쇄됐을 때 어느 행을 사용했는지 추적할 수 있다. Donut 코드와 아래에서 실행한 변환 체크포인트는 MIT 라이선스다. [공식 데모 코드](https://github.com/clovaai/donut/blob/4cfcf972560e1a0f26eb3e294c8fc88a0d336626/app.py#L23-L64) · [공식 데모 화면](https://github.com/clovaai/donut/blob/4cfcf972560e1a0f26eb3e294c8fc88a0d336626/misc/screenshot_gradio_demos.png) · [모델 라이선스와 설명](https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2/blob/8003d433113256b4ce3a0f5bf604b29ff78a7451/README.md) · [코드 라이선스](https://github.com/clovaai/donut/blob/4cfcf972560e1a0f26eb3e294c8fc88a0d336626/LICENSE)

공식 README에 실린 CORD v2 테스트 실행 예시는 100장의 **트리 편집거리 기반 정확도 0.9130, 필드 단위 micro-F1 0.8406**이다. 전자는 예측 트리를 정답 트리로 바꾸는 비용을 정규화하고, 후자는 중첩 구조를 펼쳐 필드 경로·값의 일치를 센다. 한 문서의 거래일과 금액이 모두 맞아야 성공인 문서렌즈의 `both_exact`와 분모 및 오류 비용이 다르다. 이 두 수치는 제작자가 게시한 실험 기록이다. [제작자 실행 결과](https://github.com/clovaai/donut/blob/4cfcf972560e1a0f26eb3e294c8fc88a0d336626/README.md#test) · [평가 코드](https://github.com/clovaai/donut/blob/4cfcf972560e1a0f26eb3e294c8fc88a0d336626/donut/util.py#L242-L325)

### 같은 한국 영수증 사진으로 직접 실행한 범위

CORD v2로 미세조정된 Donut의 Transformers 형식 체크포인트를 내려받아 CPU에서 실행했다. 먼저 제작자의 공개 CORD 예제 한 장에서 생성된 JSON을 확인했다. `total_price`는 `174.600`, 현금은 `200,000`, 거스름돈은 `25,400`이었다. 천 단위 구분자를 정규화하면 인쇄된 최종가 174,600과 일치한다. 아래 한국어 비교에는 이 예제를 넣지 않았다. [예제 원본](https://github.com/clovaai/donut/blob/4cfcf972560e1a0f26eb3e294c8fc88a0d336626/misc/sample_image_cord_test_receipt_00004.png) · [실행한 체크포인트](https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2/tree/8003d433113256b4ce3a0f5bf604b29ff78a7451)

문서렌즈의 외부 평가에 썼던 15장 전체를 같은 순서로 추론했다. 같은 거래의 중복 가능성을 제외한 독립 거래 12건에서는 **1건 정답, 0건 오답, 11건 판정용 값 없음**이었다. 비교를 위해 한 개의 출력 경로 `total.total_price`만 미리 정했다. 이 경로의 단일 문자열에서 숫자 또는 세 자리씩 끊은 쉼표·점 표기와 선택적인 원화 기호를 허용했다. 소계, 품목 금액, 여러 하위 트리 중 일부를 사후 선택하지 않았다. 경로가 없거나 형식이 맞지 않으면 ‘판정용 값 없음’으로 기록했다. 이는 Donut에 명시적 신뢰도 기반 기권 기능이 있다는 뜻이 아니다. [고정 원본·필드 의미](../experiments/transfer/protocol.json) · [거래 중복 제외 기준·전사 정답](../experiments/transfer/references.json)

| 같은 입력에서 비교한 최종 결제액 | 독립 거래 12건 정답 / 오답 / 값 없음 | 사진 15장 전체 정답 / 오답 / 값 없음 |
| --- | ---: | ---: |
| Donut CORD v2, 무조정 전이 | 1 / 0 / 11 | 1 / 0 / 14 |
| 문서렌즈 Python 영수증 모드 | 9 / 1 / 2 | 11 / 1 / 3 |
| 문서렌즈 브라우저 영수증 모드 | 7 / 1 / 4 | 9 / 1 / 5 |

문서렌즈의 두 행은 같은 사진과 같은 거래 그룹을 사용한 기존 기록이다. 문서렌즈의 영수증 모드는 별도 한국어 개발 사진 5장을 보고 설계됐고, Donut에는 한국어·공급자별 추가 학습이나 규칙 보강을 적용하지 않았다. 따라서 위 수치는 이 두 배포 설정에서 최종 결제액을 가져오려는 경우의 전이 결과다. [Python 원시 판정](../experiments/transfer/results.json) · [브라우저 원시 판정](../experiments/transfer/browser_results.json)

<details>
<summary>Donut의 문서별 판정과 재현 설정</summary>

전체 15장의 원본 파일번호 기준으로 정답은 **3**, 오답은 **없음**, 판정용 값 없음은 **14, 15, 16, 17, 18, 19, 2, 20, 4, 5, 6, 7, 8, 9**이었다. 독립 거래 집계에서는 기존 규약대로 4·5·9번을 제외했다.

PyTorch 2.6.0+cpu, Transformers 4.46.3, CPU 4스레드, 배치 1에서 실행했다. 모델 리비전은 `8003d433113256b4ce3a0f5bf604b29ff78a7451`, 가중치 `pytorch_model.bin`의 SHA-256은 `31b78e3d3891072de8e2bf3553b71782242a1f3b589b914ec2b03feff7b14c54`이다. 각 원본 JPEG의 SHA-256을 확인하고 EXIF 방향을 보정한 RGB 이미지 전체를 동일 리비전의 `DonutProcessor`에 넣었다. 시작 토큰은 `<s_cord-v2>`, 디코딩은 빔 1개·샘플링 없음·캐시 사용·최대 길이 768, 모델 토크나이저의 EOS/PAD와 UNK 제외 설정을 썼다. 첫 과제 토큰과 EOS/PAD를 제거한 문자열을 `processor.token2json`에 넘겼다. 15장 중 11장의 출력 시퀀스가 최대 길이 768에 도달했다. 이 한계에 도달한 사진도 모두 분모에 포함했다. 원본 이미지·OCR 전문·잘못 추출한 임의 숫자는 이 문서에 싣지 않았다. [원본 해시](../experiments/transfer/image_hashes.json) · [체크포인트 설정](https://huggingface.co/naver-clova-ix/donut-base-finetuned-cord-v2/blob/8003d433113256b4ce3a0f5bf604b29ff78a7451/config.json)


저장소 루트에서 프로젝트 CPU 환경에 선택 의존성을 설치한 뒤 실행한다. 첫 실행은 806 MB 가중치와 설정을 받아 해시를 검증한다. 원본 영수증은 임시 폴더에서만 처리하며 결과 파일에는 샘플별 정규화된 결제액(또는 null), 판정, 생성 토큰 수, 반환 구조를 남긴다. [실제 재생 스크립트](../experiments/donut_transfer/run.py) · [15장 개별 판정](../experiments/donut_transfer/results.json) · [가중치·설정 파일 해시](../experiments/donut_transfer/weights.json)

```sh
python -m pip install -r experiments/donut_transfer/requirements.txt
python experiments/donut_transfer/run.py --model-dir /tmp/munseo-donut --output /tmp/munseo-donut-results.json
```

</details>


## PaddleOCR PP-StructureV3는 어느 단위를 복원하나

PP-StructureV3는 이미지·PDF 입력을 레이아웃 검출, OCR, 표·수식 인식 등에 넘긴다. Python 래퍼의 `predict_iter`는 켜 둔 모듈과 임곗값을 PaddleX에 전달한다. 문서화된 `parsing_res_list`는 읽기 순서대로 영역의 좌표·유형·내용을 제공하며 페이지별 결과를 JSON이나 Markdown으로 저장할 수 있다. 영수증의 어느 영역이 표인지 복원하는 기능과, 그 안에서 할인 후 결제액 하나를 선택하는 기능은 출력 계약이 다르다. 문서렌즈의 필드 선택을 PP-StructureV3 위에서 비교하려면 반환된 텍스트·영역에 별도 필드 추출기를 연결하고 그 버전을 고정해야 한다. [Python 진입점](https://github.com/PaddlePaddle/PaddleOCR/blob/dab3fe35379033fdcb2d0e9572fac0b36c9a9ebf/paddleocr/_pipelines/pp_structurev3.py#L148-L219) · [실제 사용 예시와 출력 명세](https://github.com/PaddlePaddle/PaddleOCR/blob/dab3fe35379033fdcb2d0e9572fac0b36c9a9ebf/docs/version3.x/pipeline_usage/PP-StructureV3.en.md#L2889-L2909)

제작자 문서가 인용하는 OmniDocBench 표에서 PP-StructureV3의 종합 편집거리는 영어 **0.145**, 중국어 **0.206**이다. 낮을수록 좋으며 본문·수식·표·읽기 순서를 나눠 평가한다. 고정 커밋의 코드, 결과 예시와 벤치마크 표를 검토했다. Paddle 모델의 한국 영수증 추론은 실행하지 않았다. PaddleOCR 코드의 라이선스는 Apache 2.0이다. [지표 표](https://github.com/PaddlePaddle/PaddleOCR/blob/dab3fe35379033fdcb2d0e9572fac0b36c9a9ebf/docs/version3.x/algorithm/PP-StructureV3/PP-StructureV3.en.md#key-metrics) · [코드 라이선스](https://github.com/PaddlePaddle/PaddleOCR/blob/dab3fe35379033fdcb2d0e9572fac0b36c9a9ebf/LICENSE)

## 문서렌즈에 적용할 판단

- **한국어 영수증을 입력하는 채용 담당자**에게는 결과 값 클릭 → 원문 행 확대 → 판정 근거 확인이 핵심 동작이다. 독립 거래 12건에서 Python은 날짜 10건·결제액 9건·둘 다 7건 정답, 브라우저는 각각 11·7·6건 정답이었다. 검수 페이지의 저장 예제와 직접 업로드에서 어떤 엔진이 실제로 실행됐는지를 결과 가까이에 두는 것이 중요하다. [문서렌즈 실추론](https://munseo-lens-lab.ykh13571.chatgpt.site/live/) · [공개 검수실](https://munseo-lens-lab.ykh13571.chatgpt.site/)
- **실패를 파악하는 개발자**에게는 같은 입력의 올바른 근거 행과 OCR 오독 글자를 함께 보여주는 예제가 좋다. 예를 들어 원문이 ‘발행처 구름서점’이고 OCR이 ‘날랭처 구름서점’일 때, 규칙이 비운 값을 학습형 모델이 어느 글자 범위에서 채웠는지 보여줄 수 있다. 현재 문서렌즈는 합성 48장 고정 OCR에서 규칙 103/144와 규칙 후 보완 109/144를 기록했다. 이 48장은 v2 선택에도 사용된 회귀 표본이다. 위 docTR의 모델 진단, Docling의 포맷별 실제 산출물처럼 사례별 원시 입력·출력이 열리는 구조가 이 주장을 뒷받침한다.
- **다중 페이지 표를 검색용 Markdown으로 얻으려는 사용자**에게는 Docling의 실제 산출물이 요청과 맞는다. 문서렌즈에서는 다중 PDF 처리 지원과 셀 단위 표 복원·읽기 순서·범용 문서 변환 성능을 분리해서 설명해야 한다. 지금 제시할 수 있는 강점은 한국어의 제한된 필드, 값과 출처를 연결하는 검수 및 공개된 오류 분석이다.
