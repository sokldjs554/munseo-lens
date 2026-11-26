# 할인 영수증의 최종 결제액을 검수하는 화면

**문서렌즈 v2.2.0** · [공개 검수실](https://munseo-lens-lab.ykh13571.chatgpt.site/live/) · [같은 문서의 저장된 추론 JSON](../demo/live/cases/discount-photo.json)

첫 화면에는 가상문방의 합성 영수증과 브라우저에서 실제로 계산해 둔 결과가 함께 열린다. 소계 18,000원, 할인 3,000원, 최종결제 15,000원은 각각 다른 원문 줄이다. 금액 필드의 근거는 ‘최종결제 15,000원’이다. 소계와 할인도 CNN에서는 합계 역할로 분류됐다. 사진 모드의 필드 선택 규칙이 표기와 숫자를 읽어 최종결제 줄을 선택했다. ‘예제 직접 분석’을 누르면 같은 이미지로 OCR과 FP32 ONNX 모델을 다시 실행한다.

## 화면 전후

표의 링크는 각각 Chromium 첫 화면 전체를 연다. PC는 1440 × 900, 모바일은 390 × 844 CSS 픽셀에서 비교했다.

| 상황 | v2.1.0 | v2.2.0 |
|---|---|---|
| PC에서 처음 열기 | [업로드 대기 화면](screens/live-v22/before-desktop.png) | [원본·세 필드·선택한 결제 줄](screens/live-v22/after-desktop.png) |
| 모바일에서 처음 열기 | [업로드 대기 화면](screens/live-v22/before-mobile.png) | [저장된 할인 영수증](screens/live-v22/after-mobile.png) |
| 모바일에서 할인 영수증의 결제액 선택 | [기존 원문 링크를 누른 직후](screens/live-v22/before-photo-mobile.png) | [새 화면에서 금액을 누른 직후](screens/live-v22/after-photo-mobile.png) |

같은 할인 영수증에서 금액을 누른 직후의 모바일 화면이다. 왼쪽은 v2.1.0, 오른쪽은 v2.2.0이다. 이미지를 누르면 원래 크기로 열린다.

<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;max-width:720px">
<figure style="margin:0"><figcaption>수정 전 · 확대 조각만 보임</figcaption><a href="screens/live-v22/before-photo-mobile.png"><img src="screens/live-v22/before-photo-mobile.png" alt="기존 화면. 합계 값과 확대 조각이 보이지만 영수증의 합계 줄은 화면 위로 사라졌다." width="390" height="844" style="width:100%;height:auto" loading="lazy"></a></figure>
<figure style="margin:0"><figcaption>수정 후 · 원본 줄과 값 함께 표시</figcaption><a href="screens/live-v22/after-photo-mobile.png"><img src="screens/live-v22/after-photo-mobile.png" alt="개편 화면. 원본 영수증의 합계 줄과 선택된 15,000원, 아래의 확대 근거가 함께 보인다." width="390" height="844" style="width:100%;height:auto" loading="lazy"></a></figure>
</div>

## 어떤 자료로 검증했나

| 직접 열 수 있는 문서 | 기대 동작 | 저장한 실행 결과 |
|---|---|---|
| [할인 영수증](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=discount-photo) | 2025-03-19, 15,000원. 사진을 읽기 방향으로 돌리고 선택 필드의 원래 좌표를 대응시킨다. | [사진 OCR·근거 JSON](../demo/live/cases/discount-photo.json) |
| [일반 영수증](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=normal-form) | 모래서점, 2024-04-30, 53,600원의 세 필드를 선택해 서로 다른 줄을 확인한다. | [서식 결과](../demo/live/cases/normal-form.json) |
| [날짜 누락](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=missing-date) | 날짜가 인쇄되지 않은 문서다. 날짜와 근거는 비어 있고, 금액 15,000원의 근거는 남아 있다. | [누락 결과](../demo/live/cases/missing-date.json) |
| [금액 충돌](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=conflicting-amounts) | 같은 우선순위의 합계 두 줄이 각각 15,000원과 18,000원이다. 최종 금액을 보류한다. | [충돌 결과](../demo/live/cases/conflicting-amounts.json) |

네 건은 검수 동작과 실패 처리를 반복하기 위한 합성 예제다. 모델 성능 평가에는 별도의 거래 표본을 사용했다. [예제 생성·캡처 코드](../scripts/capture_live_cases.py) · [외부 영수증 평가](transfer.md)

## 브라우저 검증 기록

기존 공개 버전에서는 모바일에서 할인 영수증의 금액 링크를 눌렀을 때 원본 강조 줄의 가시 면적이 0%였다. 새 화면의 로컬 배포 검사에서는 원본 강조 줄·선택 필드·확대 조각이 각각 100% 표시됐다. 같은 390 × 844 화면에서 클릭 직후 측정했고, 중간에 스크롤을 추가하지 않았다. DOM 요소가 있다고 판정하는 데 그치지 않고 화면 위에서 실제로 보이는 사각형과 가려짐을 검사했다. [기존 공개 페이지의 클릭 측정](screens/live-v22/before-host-interaction.json) · [로컬 배포 전 반복 검사 원본](screens/live-v22/local.json)

Chromium에서 네 예제를 PC에서 각각 두 번, 모바일에서 각각 한 번 저장 결과로 열고 실제 엔진으로 다시 실행했다. 필드 값, 경고, 근거 인덱스와 원본 상자, 확대 조각의 픽셀을 비교했다. 360 × 640에서도 세 필드를 눌러 가시성을 확인했다. 첫 화면에서 엔진을 내려받지 않는지, 첫 직접 실행에 준비 진행 상태가 뜨는지, 예제를 빠르게 바꾸거나 실패 응답이 뒤늦게 와도 이전 결과와 좌표가 남지 않는지도 검사했다. [검사 코드](../tests/live_workbench.py) · [금액 충돌의 모바일 화면](screens/live-v22/after-conflict-mobile.png)

공개 주소에서도 같은 네 건을 저장 결과로 12회, 직접 추론으로 12회 검사했다. 네 문서의 값, 경고, 근거 인덱스와 원본 상자가 저장 결과와 일치했고, 모바일에서 결제액을 누른 뒤 강조 줄과 필드 값, 확대 조각이 모두 화면 안에 남았다. 첫 다운로드 진행 표시, 파일 교체, 빈 파일·손상 이미지 처리, 지연된 이전 응답과 네트워크 오류 후 복구도 확인했다. PC와 모바일 크기는 Chromium의 실제 브라우저 창 및 터치 에뮬레이션으로 검사했다. [공개 주소에서 얻은 반복 검사 JSON](screens/live-v22/hosted.json)

공개 검사는 Sites 배포 5에서 수행해 이 기록과 화면 비교를 v2.2.0 최종 보고에 포함했다. 두 빌드의 검수기 HTML·스타일·스크립트·예제 및 런타임 목록 8개가 같은 SHA-256이라는 점을 확인했다. 동결된 예제는 브라우저 UI에서 내려받은 원본 JSON이다. 새 추론의 시간은 기기와 캐시 상태에 따라 달라진다.

## 사용한 모델과 실험

브라우저는 Tesseract.js로 한국어 행을 인식하고 FP32 ONNX CNN으로 행 역할을 붙인다. 서식·사진 모드의 필드 규칙은 서로 다르다. Python의 학습형 KIE는 별도 실험이다. CPU 단일 스레드, 사전 준비된 8줄 입력의 ONNX 추론 중앙값은 FP32가 0.161ms, INT8이 0.204ms였다. INT8 가중치는 54,995바이트에서 28,127바이트로 작아졌고 이 조건에서 추론은 느려졌다. [Python KIE](learned-kie.md) · [ONNX 비교 조건과 원본](model.md) · [제품별 원문 대조 방식과 설계 이유](live-inspection.md)

요구사항과 문제를 지정한 사람은 사용자다. Codex가 재현용 자료 작성, 구현, 브라우저 테스트와 배포를 수행했다.
