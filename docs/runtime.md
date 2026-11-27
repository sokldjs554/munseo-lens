# 로컬 문서 추론

Python 환경에 저장소의 의존성을 설치하고 `tesseract --version`으로 Tesseract 5 실행 파일을 확인한다. Debian/Ubuntu에서는 `sudo apt-get install tesseract-ocr`로 설치할 수 있다. 한국어 언어 파일은 저장소에 포함되어 있다. 모델, 언어 파일, 의존성을 설치한 뒤 추론은 로컬 CPU에서 실행된다.

## 이미지와 PDF

```bash
python -m doclab.pipeline data/images/train-receipt-000.png --variant onnx --output result.json
python -m doclab.pipeline document.pdf --variant onnx --dpi 150 --output pages.json
```

CLI의 `pages`에는 페이지 번호(`page`, 1부터 시작), 너비와 높이, 모델 이름, OCR 행, 추출값, 근거 행 번호, 경고가 들어간다. PDF는 모든 페이지를 지정 해상도에서 래스터화한다. 기본 해상도는 150 DPI이고 지원 범위는 72–300 DPI다. 스캔 이미지와 텍스트 PDF 모두 같은 경로로 처리한다. 페이지마다 독립적으로 필드를 추출한다. PDF의 `box`는 렌더링된 페이지의 픽셀 좌표다. 비트맵은 EXIF의 회전을 먼저 적용하며 투명한 부분은 흰색으로 합성한다. 한 페이지는 최대 1,600만 픽셀까지 처리한다.

```json
{
  "fields": {"issuer": "누리서점", "date": "2023-03-27", "amount": "127100"},
  "evidence": {"issuer": 1, "date": 2, "amount": 7},
  "warnings": []
}
```

위 예는 첫 번째 명령 결과의 일부다. `regions[7]`에서 합계의 전사, 근거 상자, 역할, OCR 신뢰도를 확인할 수 있다. 상자는 `[왼쪽, 위쪽, 오른쪽, 아래쪽]` 순서이며 끝 좌표는 범위에서 제외한다. 근거 행 번호는 0부터 시작한다. `confidence`는 Tesseract 단어 신뢰도를 글자 수로 가중 평균한 0–1 값이다. 신뢰도가 실제 필드 정답 확률로 보정되어 있지는 않다.

## HTTP 추론

```bash
OMP_NUM_THREADS=1 python -m doclab.service --port 8765
```

다른 터미널에서 다음과 같이 호출한다.

```bash
curl -sS http://127.0.0.1:8765/health
curl -sS 'http://127.0.0.1:8765/predict?variant=onnx' \
  -H 'Content-Type: image/png' --data-binary @data/images/train-receipt-000.png
```

서버는 `127.0.0.1`에 바인딩된다. `/health`는 프로세스의 응답과 지원 모델 목록을 반환한다. 모델은 첫 추론 요청에서 로드되어 재사용된다. `/predict`는 PNG, JPEG, WebP 이미지 한 장을 최대 8 MiB까지 받는다. `Content-Type`에 맞는 원본 바이트를 전송한다. 응답은 CLI의 페이지 객체와 같은 정보를 바로 반환한다. `page`와 `pages`는 CLI에서만 붙인다. 쿼리 생략 시 기본 모델은 `improved`다. 지원하지 않는 모델은 400, 잘못된 미디어 타입은 415, 용량이나 픽셀 제한을 넘으면 413을 반환한다. 이 단일 요청 처리 서버는 로컬 시연 및 CPU 측정용이다.

### 카메라 JPEG와 연속 요청 검증

일부 휴대전화는 밝기나 깊이 보조 프레임을 JPEG에 함께 저장한다. Pillow는 이 파일을 `MPO`로 식별한다. 같은 파일을 `image/jpeg`로 보냈을 때 이전 서버는 `receipt`만 허용했고 `onnx`는 HTTP 415를 반환했다. 이제 모든 프로필이 기본 JPEG 프레임 한 장을 처리한다. 실험에서는 첫 프레임에 정상 영수증을, 두 번째에 빈 이미지를 넣었다. `onnx`가 HTTP 200으로 모래서점·2024-04-30·53,600원을 읽었고, 같은 서버에 이어서 보낸 빈 PNG에서는 값과 근거가 모두 `null`이었다. 같은 MPO를 `image/png`라고 보내면 415, 손상된 JPEG 바이트는 400이었다. [HTTP 회귀 테스트](../tests/test_service.py)

`doclab.forms`와 `doclab.pipeline --variant onnx`의 실제 CLI로 4쪽 스캔 PDF도 확인했다. 순서대로 정상 영수증(53,600원), 빈 페이지(세 필드 보류), 거래일 누락(날짜만 보류), 합계 충돌(금액만 보류)이었다. 손상된 PNG와 PDF에는 두 명령 모두 종료 코드 1을 반환했다. 종료 코드를 확인한 뒤 출력 파일을 읽으면 실패한 호출과 빈 페이지의 정상 응답을 구별할 수 있다. [다중 페이지 CLI 회귀 테스트](../tests/test_forms.py)

## OCR과 정보 추출

네 가지 모델 모두 Tesseract 한국어 LSTM 엔진(OEM 1)과 단일 텍스트 블록 모드(PSM 6)를 사용한다. TSV의 행 상자와 단어 신뢰도를 읽고, 공백을 뺀 문자열이 일치하면 TXT 출력의 한글 띄어쓰기를 보존한다. `title`, `field`, `item`, `total` 역할은 검출된 행 이미지와 배치로 예측한다. 추론 경로는 정답 상자나 거래처명 사전을 읽지 않는다.

| 모델 | 필드 추출 규칙 |
|---|---|
| `baseline` | 발행처·발행일·합계 라벨이 행 시작에 있어야 한다. 콜론은 선택 사항이다. 표준 형식 `YYYY-MM-DD`의 유효한 날짜와 숫자·천 단위 쉼표·원 표시를 포함한 금액을 읽는다. |
| `improved`, `onnx`, `int8` | 유니코드 NFKC와 라벨 사이 공백을 정규화한다. 합성 데이터 스키마에 맞춰 한글만 있는 상호의 내부 공백을 제거한다. 날짜에서 `/`, `.`, 한 자리 월·일도 처리한다. 라벨이 일치한 후보 중 예측 역할이 맞는 행을 우선한다. 라벨이 손상되었어도 `field` 행의 유효 날짜, `total` 행의 원 단위 금액은 별도 경고와 함께 채택할 수 있다. |

세 모델의 후처리는 동일하다. PyTorch, ONNX FP32, ONNX INT8가 서로 다른 역할을 예측하면 필드 선택 결과도 달라질 수 있다. 한글 상호의 원래 띄어쓰기, 다단 표, 페이지에 여러 건이 있는 문서는 이 간단한 스키마의 한계다.

| 경고 | 조건과 의미 |
|---|---|
| `no_text_detected` | 페이지에서 OCR 행을 얻지 못했다. |
| `missing_<field>` | 해당 필드의 형식 검사를 통과한 후보가 없다. 값과 근거는 `null`이다. |
| `ambiguous_<field>` | 가장 높은 우선순위에서 서로 다른 값이 둘 이상이다. 값과 근거는 `null`이다. |
| `role_fallback_<field>` | 라벨 직접 일치에 실패했고 예측 역할과 값 형식을 사용했다. |
| `low_confidence_<field>` | 선택한 근거 행의 OCR 신뢰도가 0.70 미만이다. |
| `amount_item_sum_mismatch` | 합계와 검출된 모든 `item` 행의 OCR 신뢰도가 0.70 이상이고, 품목 행이 한 개 이상이며 각 행에서 `수량개 행금액원`을 읽을 수 있을 때 행금액을 더한다. 추출 합계와 다르면 재검토 표시를 추가한다. 값과 근거는 그대로 둔다. 누락된 품목, 세금, 배송비, 할인으로도 이 경고가 발생할 수 있다. |

달력상 유효한 날짜나 구문상 올바른 숫자로 오독하면 형식 검사를 통과할 수 있다. 품목과 합계가 동시에 오독되거나 일부 행이 검출되지 않으면 금액 합산 검사도 오류를 놓칠 수 있다. 반환된 근거 행과 이미지 좌표로 원본을 대조할 수 있다.

## 언어 모델 출처와 재현

한국어 가중치 `kor.traineddata`는 Tesseract OCR의 `tessdata_fast` 커밋 `87416418657359cb625c412a48b6e1d6d41c29bd`에서 가져왔다. Apache License 2.0 원문을 함께 배포한다. [가중치 출처](https://github.com/tesseract-ocr/tessdata_fast/blob/87416418657359cb625c412a48b6e1d6d41c29bd/kor.traineddata) · [라이선스](../assets/tessdata/LICENSE)

```bash
python scripts/fetch_tessdata.py
python -m pytest -q tests/test_pipeline.py
```

복원 스크립트는 가중치와 라이선스의 SHA-256을 고정해 검증하고, 파일이 없거나 체크섬이 다를 때만 내려받는다. 가중치 SHA-256은 `6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2`다. 동일 가중치를 따로 설치한 경우 `MUNSEO_TESSDATA`로 해당 디렉터리를 지정할 수 있다. 런타임 테스트는 실제 한국어 OCR·HTTP 추론, 다중 페이지 PDF 렌더링, 잘못된 날짜와 중복 금액의 보류, 역할 기반 추출, 합산 경고를 검사한다.
