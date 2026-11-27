# 결제액과 원본을 크게 보는 검수 지면

**문서렌즈 v3.0.0 · 2026년 11월 27일**. 면접관이 할인 영수증을 열었을 때 처음 내릴 판단은 “왜 18,000원이 아니라 15,000원인가?”다. 결제액을 왼쪽 지면의 가장 큰 숫자로 두고, 오른쪽 원본 사진에는 선택한 행의 위치와 줄 번호를 붙였다. 그 줄에서 잘라낸 픽셀, 선택 이유, 소계·할인 후보를 왼쪽에서 이어 읽을 수 있다. [실제 할인 영수증 열기](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=discount-photo)

## 같은 문서, 같은 화면 크기

| 변경 전 · v2.3.1 | 변경 후 · v3.0.0 |
|---|---|
| [![875px 이전 검수 화면](screens/v3/before-875.png)](screens/v3/before-875.png) | [![875px 편집 지면](screens/v3/editorial-875.png)](screens/v3/editorial-875.png) |
| [모바일 이전 화면](screens/v3/before-390.png) | [모바일 새 화면](screens/v3/editorial-390.png) · [데스크톱 새 화면](screens/v3/editorial-1440.png) |

이전에는 같은 금액이 원본, 추출 표, 확대, 전사, 계산 카드에 걸쳐 반복됐다. 새 지면에서는 결제액과 확대 조각이 먼저 보이고, OCR 전사는 펼쳐서 읽는다. 문서 제목은 예제를 바꾸는 선택기다. 제목 옆의 실행 버튼으로 저장된 사례를 다시 분석할 수 있다. 원본, 크롭, 줄 번호는 같은 OCR 결과에서 가져온다.

## 실제 화면에서 가져온 판단

제품의 공식 작업 화면, 기관의 공개 웹 화면, PDF 안내 페이지, 인쇄 도판 등 **서로 다른 12개 출처**를 조사했다. 아래 관찰은 링크한 화면에 한정된다. 유료 제품의 사용 시간이나 사용자의 시선 이동은 측정하지 않았다. 타사 캡처는 원 출처에서 열리며 아래 시안과 구현에 보이는 영수증은 문서렌즈가 생성한 것이다.

| 조사한 화면 | 보이는 방식 | 문서렌즈에 적용한 판단 |
|---|---|---|
| 이폼사인 · 작성과 양식 설계 | 작성 화면은 종이 위 첫 입력칸을 안내한다. 설계 화면은 양쪽에 도구와 속성 목록을 펼친다. | 첫 화면의 도구를 문서 선택·실행·배율로 줄였다. [작성 화면](https://manual-kr.eformsign.com/_images/startfromtemplate-create1.png) · [설계 화면](https://manual-kr.eformsign.com/_images/newfrommyfile-formdesign.png) |
| 모두싸인 · 모바일 서명 | 아래쪽에 입력 방식을 열어도 그 위에 서류의 도장 위치가 보인다. | 모바일에서 값과 문서를 상단에 함께 두고 근거를 바로 아래 읽게 했다. [공식 서명 가이드](https://support.modusign.co.kr/ko/articles/서명하는-방법-f5065227) · [모바일 화면](https://cf.channel.io/document/spaces/5846/usermedia/69b126ddee8b6fa22fe2) |
| Acrobat · PDF 비교 | 변경 목록은 바뀐 문자열 두 개를 같은 시작점에 붙이고, 원본 비교판에서는 대응 위치를 강조한다. | 원문 줄과 선택 이유를 같은 왼쪽 기준선에 배치하고 원본 위치에 줄 번호를 달았다. [공식 화면](https://helpx.adobe.com/acrobat/using/compare-documents.html) |
| CVAT · 수동 품질 검수 | 큰 사진 위의 표시와 오른쪽의 개별 이슈가 대응한다. | 원본에는 검수 중인 줄만 진하게 표시한다. 숫자 본문 위에 긴 설명을 올리지 않는다. [검수 화면](https://docs.cvat.ai/images/image196_detrac.jpg) |
| Google Document AI · 행 라벨링 | 원본 표에서 선택한 행과 계층형 필드가 이어진다. | 숫자 주변의 ‘소계’, ‘할인’, ‘최종결제’ 글자까지 포함한 줄을 보여 준다. [선택 행 화면](https://docs.cloud.google.com/static/document-ai/docs/images/manage/label-process-3.png) |
| FiftyOne · 샘플 상세 | 원본 옆에서 정답·예측 레이어를 구분한다. 상자를 여럿 켜면 작은 태그끼리 겹친다. | 기본 상태는 선택한 근거 한 곳이다. 판독 전체는 별도로 펼친다. [공식 예시 GIF](https://docs.voxel51.com/_images/app-expanded.gif) |
| 클리블랜드 미술관 · 소장품 레코드 | 큰 작품 사진 옆에서 작품명과 짧은 기록을 읽고, 보기 도구는 사진 근처에 있다. | 원본을 독립된 큰 사진으로 두고 금액·발행처·거래일은 활자 크기와 여백으로 구분했다. [작품 레코드](https://www.clevelandart.org/art/1917.42) |
| Digital Maryland · 장부 전사 | 안내서 2쪽에서 원래 장부와 대응하는 입력 행이 위아래로 이어진다. | OCR 결과 옆에 행 전체의 원본 크롭을 두었다. [전사 안내 2쪽](https://www.digitalmaryland.org/wp-content/uploads/2023/06/FromthePage-handout.pdf#page=2) |
| 미국 국립문서기록관리청 · 시민 전사 | 전사 패널 크기를 바꾸는 예에서는 기록물 일부가 패널에 가려진다. | 좁은 화면에서도 원문을 가리는 고정 사이드바를 두지 않았다. [공식 화면](https://www.archives.gov/files/citizen-archivist/images/resize-panel.png) |
| IIIF Mirador · 자료 비교 | 서로 다른 비율의 두 자료가 각자의 창과 보기 도구를 가진다. | 문서 전체는 원본 종횡비를 유지하고, 확대 보기는 별도 영역임을 명시했다. [뷰어 소개와 예시](https://iiif.io/get-started/iiif-viewers/) |
| Magnum Photos · 콘택트 프린트 | 촬영 순서대로 놓인 여러 프레임 중 일부에만 손으로 선과 표시를 남겼다. | 다른 사례는 작은 원본 이미지로 탐색하고, 현재 사례와 현재 줄만 강조한다. [도판](https://store.magnumphotos.com/products/contact-sheet-print-audrey-hepburn-1954) |
| Our World in Data · 편집형 지도 | 그래픽 바로 아래의 범례에서 자료 없음과 실제 0을 별도로 표기한다. | 미검출은 ‘확인 필요’와 이유를 표시한다. 금액 0원은 관측된 값으로 취급한다. [공개 그래픽](https://ourworldindata.org/grapher/total-population-in-extreme-poverty) |

사진 검수 도구의 공식 안내도 참고했다. Capture One의 Loupe는 원래 구도를 유지하며 특정 부위를 확대한다. Lightroom Classic의 Compare는 선택본과 후보의 역할을 구분한다. 영수증에서는 확대 도구를 직접 움직이는 작업을 생략하고, 사용자가 선택한 필드의 픽셀을 자동으로 잘라 보여 주는 쪽을 택했다. [Capture One](https://support.captureone.com/hc/en-us/articles/360002472897-The-Loupe-tool) · [Lightroom Classic](https://helpx.adobe.com/lightroom-classic/desktop/viewing-photos/browse-compare-photos.html) · [이전 조사에서 본 국내외 문서 AI 제품](design.md)

## 세 방향의 차이

[![같은 할인 영수증으로 그린 편집 지면형·라이트테이블형·교정지형의 개념도](screens/v3/concepts.png)](screens/v3/concepts.png)

사용자가 선택한 **편집 지면형**은 금액·문서·증거를 한눈에 읽는 데 적합하다. 사진 판독에 집중하는 라이트테이블형은 확대경이 다른 필드를 가릴 수 있다. 교정지형은 소계와 할인까지 설명하기 좋지만 작은 화면에서는 원문 여백에 주석을 붙일 공간이 부족하다. 위 도판은 세 방식의 스케치이며 맨 위의 비교 사진이 실제 구현이다.

새 지면은 붉은 잉크색을 선택 표시에 쓰고, 따뜻한 살구색 바탕 위에 원본 픽셀을 얹는다. 발행처와 날짜는 본문 크기, 최종 결제액은 고정 폭 숫자, 문서 제목은 한글 명조체로 구분했다. 글꼴 2개는 사이트에 자체 호스팅하며 임의 업로드의 글꼴 미포함 글자는 시스템 글꼴로 표시한다. [글꼴 출처·서브셋·이용 조건](../demo/live/type/NOTICE.txt)

## 확인한 검수 동작

- 최초 진입에서 **결제액, 원본 전체, 원본의 선택 상자, 확대 조각**이 스크롤 없이 화면 안에 들어오는지 1440×900, 875×660, 390×844, 360×640 Chromium에서 측정했다. 글꼴 두 개의 로딩, 제목 선택기의 키보드 조작, 금액 충돌과 업로드 창의 열기·닫기도 검사했다. 모바일은 터치 에뮬레이션이다. [화면별 위치 측정](screens/v3/editorial.json) · [검사 코드](../tests/browser_editorial.py)
- 네 사례를 PC와 모바일에서 **저장 12회·브라우저 실제 추론 12회** 반복했다. 발행처·날짜·결제액의 원본 상자 위치와 확대 캔버스의 픽셀을 비교했다. 금액 충돌의 두 번째 근거를 선택했을 때 결제액 머리 부분이 잘리던 문제는 필드·근거 상자·크롭의 위치를 함께 계산해 고쳤다. [반복 실행 원본](screens/v3/workbench.json) · [검사 코드](../tests/live_workbench.py)
- 저장 예제 전환 중 늦게 도착한 응답, 저장 결과 다운로드 실패, 엔진 첫 다운로드 실패 후 재시도를 검사했다. 입력 교체 뒤 이전 근거가 남지 않는지 확인했다. 날짜가 없을 때는 근거 픽셀을 표시하지 않고, 합계가 충돌하면 두 후보를 직접 볼 수 있다. [날짜 누락](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=missing-date) · [합계 충돌](https://munseo-lens-lab.ykh13571.chatgpt.site/live/?case=conflicting-amounts)

이 검사는 화면의 가시성·기능을 확인한다. 면접관의 선호나 검수 시간 단축은 실사용자로 측정하지 않았다.
