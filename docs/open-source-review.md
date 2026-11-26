# 문서렌즈 v2와 공개 문서 AI 도구의 구현 비교

2026-11-26 기준 공식 저장소의 **고정 커밋**, 해당 코드가 소비·생성하는 데이터, 평가 스크립트·수치, 제작자가 저장소에 넣은 실행 화면을 대조했다. 아래 숫자는 각 제작자가 자기 데이터와 과제로 측정한 값이다. 두 비교 도구를 동일한 한국어 영수증으로 직접 평가하지는 않았다.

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

## 문서렌즈에 적용할 판단

- **한국어 영수증을 입력하는 채용 담당자**에게는 결과 값 클릭 → 원문 행 확대 → 판정 근거 확인이 핵심 동작이다. 독립 거래 12건에서 Python은 날짜 10건·결제액 9건·둘 다 7건 정답, 브라우저는 각각 11·7·6건 정답이었다. 검수 페이지의 저장 예제와 직접 업로드에서 어떤 엔진이 실제로 실행됐는지를 결과 가까이에 두는 것이 중요하다. [문서렌즈 실추론](https://munseo-lens-lab.ykh13571.chatgpt.site/live/) · [공개 검수실](https://munseo-lens-lab.ykh13571.chatgpt.site/)
- **실패를 파악하는 개발자**에게는 같은 입력의 올바른 근거 행과 OCR 오독 글자를 함께 보여주는 예제가 좋다. 예를 들어 원문이 ‘발행처 구름서점’이고 OCR이 ‘날랭처 구름서점’일 때, 규칙이 비운 값을 학습형 모델이 어느 글자 범위에서 채웠는지 보여줄 수 있다. 현재 문서렌즈는 합성 48장 고정 OCR에서 규칙 103/144와 규칙 후 보완 109/144를 기록했다. 이 48장은 v2 선택에도 사용된 회귀 표본이다. 위 docTR의 모델 진단, Docling의 포맷별 실제 산출물처럼 사례별 원시 입력·출력이 열리는 구조가 이 주장을 뒷받침한다.
- **다중 페이지 표를 검색용 Markdown으로 얻으려는 사용자**에게는 Docling의 실제 산출물이 요청과 맞는다. 문서렌즈에서는 다중 PDF 처리 지원과 셀 단위 표 복원·읽기 순서·범용 문서 변환 성능을 분리해서 설명해야 한다. 지금 제시할 수 있는 강점은 한국어의 제한된 필드, 값과 출처를 연결하는 검수 및 공개된 오류 분석이다.
