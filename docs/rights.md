# 출처와 이용 범위

- **합성 데이터**. 이 프로젝트가 생성한 `data/images/`, `data/manifest.json`, 데모에 복제한 합성 이미지는 CC BY 4.0으로 제공한다. 재사용 시 “Munseo Lens synthetic documents v1.0.0”, 출처 URL과 변경 여부를 표시한다. 직접 렌더링한 이미지에는 원본 글꼴 파일을 포함하지 않았다. [데이터 카드](data.md) · [CC BY 4.0 전문](https://creativecommons.org/licenses/by/4.0/legalcode)
- **한국어 OCR 가중치**. Tesseract tessdata_fast의 `kor.traineddata`를 고정 리비전에서 가져왔다. Apache License 2.0 전문과 체크섬 검증 코드를 포함했다. [라이선스 전문](../assets/tessdata/LICENSE) · [취득·검증 코드](../scripts/fetch_tessdata.py)
- **외부 영수증 사진**. HumynLabs의 CC BY 4.0 데이터에서 고정 표본을 사용했다. 사진과 상세 OCR 결과는 원본 사이트에서 분리해 관리하며 이 배포물에는 포함하지 않는다. 전사한 날짜·금액, 원본 식별자와 집계 판정의 출처를 남겼다. [외부 전이 실험과 출처](external.md)
- **코드·학습한 모델**. 프로젝트 코드와 CNN 가중치는 이번 작업에서 생성했다. 기존 계정의 저장소에서 소스나 가중치를 복사하지 않았다. 이 릴리스는 제3자 코드와 자료를 원저작물의 조건에 따라 사용하며, 합성 데이터에 대한 CC BY 4.0 표시는 별도로 받은 모델·의존성에 적용되지 않는다. [선행 작업 비교](prior-work.md)

## v2 추가 자산

직접 제작한 쇼케이스 문서 이미지, 정답 및 회전된 사진 예제에는 합성 데이터와 같은 CC BY 4.0 표시를 적용한다. HumynLabs 사진 2장에서는 검수를 위해 미리 지정한 날짜·금액 부분만 남기고 다른 픽셀과 메타데이터를 제거했다. 해당 파생 이미지는 원본의 CC BY 4.0 출처·변경사항을 함께 제공한다. [쇼케이스](showcase.md) · [외부 표본 및 저작자](transfer.md) · [마스킹 이미지 고지](../demo/transfer/NOTICE.md)

영어 OCR 언어 파일도 tessdata_fast의 Apache 2.0 자료다. 브라우저 엔진 Tesseract.js, Tesseract.js-core, ONNX Runtime Web의 버전·원본·패키지 해시와 라이선스를 따로 보관했다. 소스 압축본에서 엔진을 다시 받는 방법은 브라우저 문서에 있다. [브라우저 라이선스](../demo/live/about.html) · [고정 자산 취득 코드](../scripts/prepare_browser.py)

## 새 양식 평가 자료

출고 확인서, 정비 명세서, 협력사 정산서의 합성 이미지 72장과 직접 작성한 정답에는 CC BY 4.0을 적용한다. 재사용 시 “Munseo Lens v2.3.0 synthetic forms”, 출처 URL과 변경 여부를 표시한다. 공급자·거래·금액은 이 평가를 위해 생성했다. [생성기와 입력 고정 기록](unseen-forms.md)
