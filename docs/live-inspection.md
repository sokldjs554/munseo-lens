# 내 문서 분석에서 추출 근거 읽기

[내 문서 분석](https://munseo-lens-lab.ykh13571.chatgpt.site/live/)에서 할인 영수증의 **합계 15,000원**을 선택한다. 원본에서 강조한 줄과 확대 조각에 ‘최종결제 15,000원’이 보이면 추출값이 가리키는 위치를 확인한 것이다. 예제의 저장 결과에는 이 줄이 0부터 세는 8번, 원래 1040×770 사진의 상자가 `[272, 122, 311, 423]`으로 기록돼 있다. 내 PNG·JPEG를 선택하면 브라우저가 그 파일로 OCR과 추론을 실행한다. 결과 JSON에서 `evidence.amount`가 가리키는 `regions` 항목을 같은 방식으로 대조할 수 있다. [예제 목록](../demo/live/cases/manifest.json) · [할인 영수증 실행 기록](../demo/live/cases/discount-photo.json)

| 같은 영수증에서 읽은 줄 | CNN 줄 역할 | 사진 모드의 금액 처리 |
| --- | --- | --- |
| 소계 18,000원 | `total` | ‘소계’가 있는 줄을 결제액 후보에서 제외 |
| 할인 3,000원 | `total` | ‘할인’이 있는 이 줄을 결제액 후보에서 제외 |
| 최종결제 15,000원 | `total` | ‘최종결제’ 뒤에 적힌 금액을 채택 |

사진 모드는 방향과 밝기, OCR 설정을 바꿔 여러 번 읽는다. 금액의 의미를 판정하는 규칙은 표기의 우선순위와 같은 값을 읽은 OCR 회차 수를 본다. 이 예제는 최종결제 줄에서 15,000원을 직접 읽었다. 그 뒤 학습한 FP32 CNN이 선택된 근거를 포함한 줄에 역할을 붙였다. 서식 모드는 순서가 다르다. 먼저 CNN으로 역할을 구하고, 필드명과 값 형식에 역할 정보를 더해 후보의 우선순위를 정한다. [사진 모드](../demo/live/photo.js) · [서식 모드](../demo/live/pipeline.js) · [브라우저 실행 순서](../demo/live/app.js)

**값이 없을 때도 JSON을 확인할 수 있다.** 날짜 누락 예제는 `missing_date`, 금액 충돌 예제는 `ambiguous_amount`를 반환한다. 하나는 읽은 날짜가 없고, 다른 하나는 두 합계 중 하나를 결정할 수 없는 상태다. 두 경우 모두 해당 값과 채택 근거가 `null`이다. 검수자는 인식한 줄 전체를 열어 원문을 읽을 수 있다. [날짜 누락](../demo/live/cases/missing-date.json) · [금액 충돌](../demo/live/cases/conflicting-amounts.json)

## 원본과 결과를 한 화면에 두는 이유

NAVER Cloud CLOVA OCR Template 가이드의 테스트 결과 화면(`clovaocr-template_10_ko.png`, 1688×1074)은 사업자등록증의 등록번호·법인명 영역과 오른쪽 결과 표를 나란히 보여준다. UiPath Compact Validation Station의 Figure 1(1920×1020)은 왼쪽에서 선택한 송장 번호 `INV-3337`을 오른쪽 원본의 같은 문자열 위에 표시한다. 두 사례에서 가져온 원리는 **값을 읽은 자리에서 출처까지 확인하는 것**이다. 문서렌즈의 근거 확대는 작은 휴대전화 사진에서도 이 대조를 돕는다. 누락·충돌 때 근거를 비워 두는 동작은 문서렌즈의 추출 규칙에서 직접 나온다. [NAVER 공식 가이드](https://guide.ncloud-docs.com/docs/clovaocr-template) · [UiPath Figure 1 설명](https://docs.uipath.com/activities/other/latest/document-understanding/compact-validation-station) · [UiPath 원본 화면](https://dev-assets.cms.uipath.com/assets/images/activities/document-understanding-overview-of-the-compact-validation-station-529074-e50cb0b8-d6578076.webp)

## 줄 분류기의 크기와 지연

브라우저는 54,995바이트 FP32 ONNX를 사용한다. 별도의 단일 스레드 CPU 실험에서 미리 만든 8줄을 한 번에 분류한 p50은 FP32 0.161 ms, INT8 0.204 ms였다. INT8 파일은 28,127바이트였고 두 모델의 역할 예측은 합성 평가 331줄에서 모두 일치했다. 이 시간의 측정 구간은 줄 분류 모델 호출과 출력 수신까지다. 사진의 전처리·OCR을 포함한 시간은 각 실행 JSON의 `timing`에서 별도로 확인한다. [모델 벤치마크](../experiments/model_benchmark.json) · [브라우저 측정 범위](browser.md) · [전체 실험 보고서](../REPORT.md)
