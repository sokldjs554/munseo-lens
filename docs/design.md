# 문서 한 장에서 오독을 찾는 과정

[이전·현재 화면과 제작사 화면을 나란히 열기](https://munseo-lens-lab.ykh13571.chatgpt.site/study/) · [실제 날짜 오독 열기](https://munseo-lens-lab.ykh13571.chatgpt.site/?doc=receipt-02&model=v2&field=date)

기존 검수실은 왼쪽에 예제 목록, 가운데에 청구서, 오른쪽에 모델별 카드를 놓았다. 1440 × 900 첫 화면에서 청구서 자체의 너비는 363.7 CSS 픽셀이었다. 선택한 발행처와 나머지 인식 행에 상자 14개가 한꺼번에 떠 있었다. 날짜를 인식하지 못한 이유를 살피려면 작은 글씨와 검수 카드, 하단 근거를 오가야 했다. [이전 화면 원본](screens/before.png)

## 어떤 화면을 열어 보았나

공급자가 공개한 실제 작업 화면 또는 앱 등록 이미지를 열어 요소의 위치와 표시 상태를 확인했다. 패널 비율은 원본 이미지에서 본 근삿값이다.

| 화면 | 이미지에서 확인한 점 | 문서렌즈에서 내린 결정 |
|---|---|---|
| NAVER Cloud CLOVA OCR, 템플릿 편집 1801 × 801 및 테스트 결과 1688 × 1074 | 편집 예시는 왼쪽 약 2/3가 확대된 보험 청구서다. 테스트 예시에는 원본의 세 짧은 영역과 필드 식별자·이름·내용 표가 대응한다. | 컬렉션을 필요할 때 열고 작업 폭을 원본에 돌려줬다. 모델 이름은 필드마다 되풀이하지 않고 비교 열의 머리에 둔다. [공식 가이드의 ‘필드 설정’과 ‘템플릿 테스트’ 화면](https://guide.ncloud-docs.com/docs/clovaocr-template) |
| Upstage EduStage, Document Parse Playground 2880 × 1436 | 2025년 3월 교육용 캡처에는 원본 재무제표 위에 확대·회전·페이지 제어가 있고, 오른쪽에는 파일명과 실제 HTML이 있다. | 확대와 맞춤은 문서 근처에, 실행 결과와 평가 자료는 각기 쓰이는 곳에 둔다. [제작사 실습 가이드와 콘솔 캡처](https://upstage-ai-education.gitbook.io/upstage-edustage/basics/editor/introduction-to-document-parse) |
| 한국딥러닝 DEEP Agent, 모바일 결과 1284 × 2778 | 휴대전화 안쪽에 페이지 번호, 파일명, 원본 썸네일, 키·값 표가 이어진다. 화면 아래에 재인식과 웹 검수가 있다. 데스크톱 서비스의 내부 검수 화면은 로그인 경계 밖에서 확인할 수 없었다. | 모바일에서는 원본과 선택 필드로 돌아갈 수 있게 한다. 앱스토어 소개 이미지 안의 모바일 UI를 비교 대상으로 삼았다. [앱 등록 페이지](https://apps.apple.com/kr/app/id6808116713) · [제작사 제공 화면 원본](https://is1-ssl.mzstatic.com/image/thumb/PurpleSource211/v4/70/69/6c/70696c5a-a528-09c9-d591-fbc9cb7c272b/deepagent-06-1284x2778.jpg/1284x2778bb.jpg) |
| UiPath Compact Validation Station, 1920 × 1020 | 오른쪽 약 59%가 문서 뷰다. 왼쪽에서 송장 번호 INV-3337을 선택한 상태라 오른쪽 원본의 해당 숫자가 강조된다. | 선택 필드의 원문을 우선 표시하고 전체 OCR 행은 필요할 때 켠다. [공식 설명](https://docs.uipath.com/activities/other/latest/document-understanding/compact-validation-station) · [화면 원본](https://dev-assets.cms.uipath.com/assets/images/activities/document-understanding-overview-of-the-compact-validation-station-529074-e50cb0b8-d6578076.webp) |
| Rossum, 날짜 오류 확대 예시 2000 × 1058 | 10/5/2023 바로 아래에 기대하는 날짜 형식과 해당 입력값을 놓았다. 전체 화면의 패널 크기는 이 확대 컷에서 알 수 없다. | 오독을 확인할 수 있도록 선택한 값과 실제 이미지 조각을 가까이 둔다. 추출이 비었을 때는 모델 좌표를 만들지 않는다. [공식 변경 안내와 날짜 화면](https://updates.rossum.ai/en/a-new-validation-screen-for-a-more-intuitive-experience) |
| Azure Document Intelligence Studio, 호텔 영수증 1613 × 700 | 왼쪽 약 54%에 원본, 오른쪽에 필드명·값·신뢰도가 있고 품목 여섯 개를 접을 수 있다. | 필드 결과는 같은 열에서 비교하고 상세 좌표와 전체 인식 행은 별도로 본다. 검증하지 않은 필드 신뢰도 백분율은 표시하지 않는다. [공식 화면 원본](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/media/overview/analyze-receipt.png?view=doc-intel-3.1.0) |

## 날짜 한 자리를 검수하는 방법

실물 영수증 02에서 Python 사진 모델이 읽은 값은 **2026-10-05**, 인쇄된 날짜는 **2025-10-05**다. 검수실에서 이 사례를 열면 보존된 날짜 픽셀을 확대해 연도 마지막 자리를 확인할 수 있다. 모델이 선택한 행은 원본 사진의 [364, 1390, 799, 1425] 영역이고 실제 거래일의 중심을 포함한다. 위치 선택에는 성공했고 연도 인식에서 실패했다. 같은 문서에서 브라우저 엔진은 날짜를 맞히고 금액은 비워 뒀다. [공개 값·좌표](../demo/transfer/examples.json) · [고정 모델로 두 예제 다시 만들기](../experiments/transfer/build_examples.py)

실물 예제 이미지는 수동 검수한 거래일과 금액 부분만 남긴 공개용 크롭이다. 모델은 원본 전체에서 추론했다. 같은 값이 여러 줄에 인쇄된 경우 모델이 선택한 원본 좌표와 공개 크롭 안의 정답 위치가 다를 수 있다. 합성 예제에는 OCR 행의 위치를 직접 표시한다. [이미지 출처와 가공 방식](../demo/transfer/NOTICE.md)

## 화면 밖에서 본 기술 차이

docTR의 데모는 검출기에서 열지도를 직접 계산한다. Docling Serve는 실제 변환 작업의 상태와 다운로드 가능한 결과 파일을 연결한다. 문서렌즈의 데모로 확인할 수 있는 범위는 한국어 문서의 행 역할, 한정된 필드, 그 값의 원문 근거까지다. docTR의 단어 인식률이나 Docling의 표 구조 점수를 문서렌즈의 배포 성능으로 환산할 수 없다. [화면·소스 코드·평가 원본 대조](open-source-review.md)

## 브라우저 측정

1440 × 900에서 원본의 가시 폭은 363.7px에서 610px로 늘었다. 첫 화면에서 실제 종이가 차지한 면적은 12.4%에서 30.9%로 늘었고, 표시한 상자는 14개에서 선택한 1개로 줄었다. 문서를 크게 연 만큼 첫 화면에는 종이의 약 88.5%가 보인다. 아래쪽은 문서 안에서 스크롤하거나 맞춤 버튼으로 확인한다. 390 × 844에서는 문서 상단이 화면 위에서 368px 떨어진 위치에서 127px 위치로 올라왔다. 업로드 모드도 원본 픽셀에서 선택한 행을 확대한다. [실제 업로드 결과 화면](screens/upload.png) · [검수 동작 검증 결과](screens/review-verification.json)

측정은 같은 청구서, 최초 배율, 기기 배율 1, 터치 전 상태에서 진행한다. 페이지와 겹치거나 뷰포트 밖으로 나간 종이는 가시 면적에서 제외한다. 화면에 처음 뜨는 상자 수와 실제 원본 너비는 UI 측정값이다. 사용자의 검수 소요 시간이나 오독 발견율은 별도로 측정하지 않았다. [측정 원본](screens/viewport-measurements.json) · [PC 캡처](screens/desktop.png) · [모바일 캡처](screens/mobile.png)

```bash
python tests/browser_review.py --artifact demo --chromium /usr/bin/chromium --require-transfer
python tests/visual_review.py --before /path/to/v2.0.0-release --after demo --chromium /usr/bin/chromium --output /tmp/munseo-viewport
```

사용자는 직무, 참고 저장소와 검증 기준을 지정하고 기존 결과의 품질 문제를 지적했다. 이 비교 조사의 화면 수집·코드 확인·재구현·측정은 Codex가 수행했다.
