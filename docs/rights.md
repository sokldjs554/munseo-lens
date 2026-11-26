# 출처와 이용 범위

- **합성 데이터**. 이 프로젝트가 생성한 `data/images/`, `data/manifest.json`, 데모에 복제한 합성 이미지는 CC BY 4.0으로 제공한다. 재사용 시 “Munseo Lens synthetic documents v1.0.0”, 출처 URL과 변경 여부를 표시한다. 직접 렌더링한 이미지에는 원본 글꼴 파일을 포함하지 않았다. [데이터 카드](data.md) · [CC BY 4.0 전문](https://creativecommons.org/licenses/by/4.0/legalcode)
- **한국어 OCR 가중치**. Tesseract tessdata_fast의 `kor.traineddata`를 고정 리비전에서 가져왔다. Apache License 2.0 전문과 체크섬 검증 코드를 포함했다. [라이선스 전문](../assets/tessdata/LICENSE) · [취득·검증 코드](../scripts/fetch_tessdata.py)
- **외부 영수증 사진**. HumynLabs의 CC BY 4.0 데이터에서 고정 표본을 사용했다. 사진과 상세 OCR 결과는 원본 사이트에서 분리해 관리하며 이 배포물에는 포함하지 않는다. 전사한 날짜·금액, 원본 식별자와 집계 판정의 출처를 남겼다. [외부 전이 실험과 출처](external.md)
- **코드·학습한 모델**. 프로젝트 코드와 CNN 가중치는 이번 작업에서 생성했다. 기존 계정의 저장소에서 소스나 가중치를 복사하지 않았다. 이 릴리스는 제3자 코드와 자료를 원저작물의 조건에 따라 사용하며, 합성 데이터에 대한 CC BY 4.0 표시는 별도로 받은 모델·의존성에 적용되지 않는다. [선행 작업 비교](prior-work.md)
