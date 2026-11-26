# 문서렌즈 검수 화면

채용 검토자가 같은 영수증 또는 청구서에서 기준 모델과 개선 모델의 차이를 확인하도록 만든 화면이다. 원본을 고른 뒤 추론 모델만 전환하면 글자, 영역 역할, 핵심 필드와 경고를 함께 검토할 수 있다. 공개 페이지는 합성 테스트 문서의 실제 추론 출력을 재생한다.

## 국내외 제품에서 살펴본 화면

| 제품과 화면 | 관찰한 동작 | 문서렌즈에 적용한 결정 |
| --- | --- | --- |
| 네이버클라우드 CLOVA OCR의 템플릿 빌더 | 판독 필드를 이미지에 지정하고 템플릿 테스트에서 인식 결과를 확인한다. [공식 템플릿 가이드](https://guide.ncloud-docs.com/docs/clovaocr-template) | 원본 위에 실측 좌표의 영역 상자를 놓고, 영역 표시를 끄면 글자만 읽을 수 있게 했다. |
| 업스테이지 Studio의 실행 결과 화면 | Parse 단계에서 미리보기·텍스트·JSON으로 파싱 결과를 확인하고, Extract 단계에서는 필드 목록과 신뢰도 경고를 읽는다. [공식 실행 및 검토 가이드](https://console.upstage.ai/docs/studio/feedback-loop) | 한 문서의 인식 행과 최종 추출 필드를 각각 확인할 수 있게 했다. 원시 출력이 필요할 때는 같은 화면에서 결과 JSON을 내려받는다. |
| UiPath Document Understanding의 Validation Station | 필드를 선택하면 해당 문서 위치에 초점이 맞춰진다. 원본 문서에서도 단어나 구역을 선택해 검수할 수 있다. [필드와 원본의 연결](https://docs.uipath.com/document-understanding/standalone/2021.10/user-guide/validation-station) · [현행 Compact Validation Station](https://docs.uipath.com/activities/other/latest/document-understanding/compact-validation-station) | 필드 및 경고에서 원본 근거를 찾고, 원본 영역에서 필드나 OCR 텍스트로 돌아가도록 양방향 선택을 구현했다. 누락된 필드에는 근거가 없음을 표시한다. |
| Google Cloud Document AI의 Evaluate & test | 학습한 프로세서 버전과 테스트셋의 정답을 기준으로 평가 결과를 살펴본다. 필드 값과 검출 영역의 평가는 서로 다른 일치 조건을 가질 수 있다. [커스텀 추출기 평가](https://docs.cloud.google.com/document-ai/docs/ce-with-genai) · [성능 평가와 일치 기준](https://docs.cloud.google.com/document-ai/docs/evaluate) | 모델을 바꿀 때 문서는 고정하고, 전체 테스트셋의 CER·레이아웃 F1·필드 일치율과 선택한 문서의 필드별 정답을 각각 표시한다. |
| Label Studio의 OCR 주석 화면 | 원본 위에서 사각형 영역을 선택하면 Outliner에서 해당 영역에 연결된 전사를 입력할 수 있다. [OCR 템플릿과 Outliner 사용법](https://labelstud.io/templates/optical_character_recognition.html) | 작은 글씨의 상자를 직접 누르기 어려운 경우를 고려해 전체 텍스트 목록에서도 각 행을 선택하도록 했다. 번호·역할·전사를 함께 표시해 원본과 대조할 수 있다. |

## 검수 동선

1. 샘플 선택기에서 문서 종류, 열화 조건, 고유 ID를 확인한다. 모델을 전환해도 같은 원본을 유지한다.
2. 핵심 필드를 선택하면 대응하는 OCR 영역이 주황색으로 바뀐다. 파란색은 나머지 인식 영역이다. 영역 번호와 텍스트도 함께 제공한다.
3. 전체 텍스트에서는 제목·기본 정보·품목·합계 역할별로 목록을 좁힐 수 있다. 오류 검토에는 필드 불일치와 모델 경고가 각각 표시된다. 동일 필드에서 두 현상이 함께 발생할 수 있다.
4. 전체 테스트셋 지표와 기준 모델 대비 퍼센트포인트 차이를 비교한다. 원시 값과 영역 좌표는 결과 JSON에서 확인할 수 있다.

짙은 남색을 탐색·텍스트에, 파란색을 인식 영역에, 주황색을 활성 근거에 사용했다. 작은 화면에서는 원본과 추출 결과를 세로로 배치한다. 좁은 영역 상자도 전체 텍스트 목록의 버튼으로 선택할 수 있다. 필드 일치 여부는 색과 함께 글로 표시한다.

## 브라우저 검증

Playwright와 Chromium이 설치된 환경에서 HTTP로 제공 중인 데모 URL을 인수로 전달한다. 배포된 페이지에 대해서도 같은 명령을 쓸 수 있다.

```bash
python tests/browser_review.py http://localhost:8000/
```

별도 Chromium 실행 파일이 있으면 `--chromium 경로`를 추가한다. 스크립트는 실제 결과 JSON을 기대값으로 읽어 모델·문서 전환, 양방향 근거 연결, 영역 필터, 오류 개수, 모바일 가로 넘침을 확인한다.

배포용 정적 파일로 Chromium 156.0.8078.79 회귀 검사를 실행했다. 48장 × 3개 모델의 영역 수·지표·오류 개수를 확인했고, 360/390/768/1440px 너비에서 수평 넘침을 확인했다. 390px 터치 에뮬레이션에서는 오류 금액을 눌러 원문 근거까지 이동했다. 실물 스마트폰 기종별 호환성은 측정하지 않았다. [PC 화면](screens/desktop.png) · [모바일 에뮬레이션 화면](screens/mobile.png)
