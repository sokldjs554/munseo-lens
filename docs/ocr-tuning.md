# 한국어 활자 한 줄을 읽는 Tesseract LSTM 미세조정

기존 합성 학습 페이지에서 잘라낸 **줄 이미지와 해당 줄의 전사**로 사전학습 한국어 인식기를 추가 학습했다. 정답 상자를 이미 아는 조건에서 글자 인식이 얼마나 달라지는지 측정한다. 줄 검출, 읽기 순서, 전표의 최종 결제액 선택은 별도의 과제다. [사전 실험 조건](../experiments/ocr_tuning/protocol.json) · [네이티브 학습·평가 코드](../experiments/ocr_tuning/run.py)

## 학습 및 비교 조건

- **시작점**은 Tesseract의 `tessdata_best` 한국어 부동소수점 모델이다. 업스트림 리비전 `e12c65a915945e4c28e237a9b52bc4a8f39a0cec`의 `kor.traineddata`(12,528,128 B)를 SHA-256으로 검증하고 `combine_tessdata -e`로 LSTM을 꺼냈다. 원본 라이선스는 Apache 2.0이다. 배포 중인 브라우저·Python OCR은 별도의 `tessdata_fast` 가중치를 계속 사용한다. [원본 가중치](https://github.com/tesseract-ocr/tessdata_best/blob/e12c65a915945e4c28e237a9b52bc4a8f39a0cec/kor.traineddata) · [원본 라이선스](https://github.com/tesseract-ocr/tessdata_best/blob/e12c65a915945e4c28e237a9b52bc4a8f39a0cec/LICENSE) · [네이티브 훈련 도구](https://github.com/tesseract-ocr/tesseract/blob/5.5.0/src/training/lstmtraining.cpp)
- **훈련 입력**은 기존 180장 학습 분할 안에서 제목·기본 정보·품목·합계 40줄씩 시드 1729로 중복 없이 선택했다. 회색조 정답 상자의 네 변에 흰 여백 6픽셀을 붙였다. PNG와 줄 정답을 WordStr 상자로 기록한 뒤 네이티브 LSTMF로 바꿨다. 초기 포장 시 PSM 7은 일부 줄에 학습 파일을 내지 않아, 미리 자른 줄을 그대로 쓰는 PSM 13으로 다시 만들었다.
- **검증 선택**은 같은 부모 모델·학습 목록·학습률 0.0001에서 따로 시작한 48·120 iteration 예산 후보를 대상으로 한다. 원본 검증 분할 24장의 171줄 전체에서 CER가 낮은 미세조정 후보를 정하고, 동률이면 작은 예산을 택한다. 원본 테스트 분할 48장의 331줄에서는 부모 모델과 선택한 후보만 비교한다. 두 모델 모두 같은 PSM 7, LSTM 전용 OEM 1, 300 DPI 설정이다. 줄 인식 때는 정답 텍스트를 전달하지 않는다.
- **채점**은 각 줄에 NFC 정규화를 적용하고 공백을 제거한 뒤 삽입·삭제·대체 횟수를 합산한다. 이 합을 정답 문자 수로 나눈 값이 CER다. 금액의 쉼표·숫자·날짜 구분자는 점수에 포함된다. 새로운 3종 양식의 72장, 실제 영수증 사진, 사용자 업로드는 이 실험에 사용하지 않았다. [기존 분할 원본](../data/manifest.json)

## 결과

| 정답 상자로 자른 줄 | 부모 모델 | 미세조정 48 iteration 예산 | 미세조정 120 iteration 예산 |
|---|---:|---:|---:|
| 검증 CER · 24장, 171줄, 1,788자 | 31오류 · 1.73% | **30오류 · 1.68%** | 32오류 · 1.79% |
| 테스트 CER · 48장, 331줄, 3,452자 | 135오류 · 3.91% | **118오류 · 3.42%** | 검증에서 미선정 |
| 테스트 줄 완전 일치 | 271/331 | **281/331** | 검증에서 미선정 |

160개 학습 줄은 113개 학습 문서에서 뽑혔다. 검증 CER로 고른 48 예산 모델이 테스트의 글자 오류를 17개 줄였다(−0.49%p). 줄 단위로는 19줄의 오류가 줄고 5줄은 늘었다. 작은 글씨에서 날짜 뒤 잘못 붙은 마침표를 없앴지만, 저해상도 품목 행에서는 이전에 읽었던 ‘36,000’이 ‘36,009’로 바뀌었다. 가림 조건에서 총 편집 오류는 두 모델 모두 25개였다. 기본·선택 모델 크기는 각각 12,528,128바이트이며 가중치 해시는 다르다. [검증 및 조건별 집계·원본 해시](../experiments/ocr_tuning/results.json) · [331줄의 전사와 두 예측](../experiments/ocr_tuning/test-lines.json) · [실제 네이티브 학습 로그](../experiments/ocr_tuning/training-log.txt)

학습과 테스트가 같은 렌더러·글꼴·업무 어휘를 공유한다. 이 수치의 분모는 올바른 줄 상자를 제공한 합성 문자다. 페이지 전체 OCR, 날짜·금액의 최종 정확도, 실사진 전이는 이 실험으로 측정하지 않았다. 미세조정 모델은 공개 서비스나 기존 페이지 단위 지표에 적용하지 않았다.

## 재현

저장소의 Python 의존성과 네이티브 Tesseract 5.5.0, `lstmtraining`, `combine_tessdata`, 설치한 버전의 `configs/lstm.train` 파일이 필요하다. 네트워크는 최초 업스트림 가중치와 라이선스를 받을 때만 사용한다. 아래 명령은 생성한 PNG, LSTMF, 중간 체크포인트, `kor.traineddata`를 작업 폴더에 남긴다. 같은 이름의 이전 체크포인트에서 자동으로 재개하지 않도록 새 폴더를 지정한다. 시드 1729는 Python의 학습 줄 선택·배열 순서에 사용되며, 네이티브 학습기는 기본 목록 순회 설정과 단일 OpenMP 스레드를 사용한다.

```sh
python experiments/ocr_tuning/run.py --work /tmp/munseo-kor-tuning-01 --output /tmp/munseo-kor-results-01
python experiments/ocr_tuning/verify.py --compare-run /tmp/munseo-kor-results-01
```

다른 네이티브 설치 경로를 쓴다면 `--config /경로/tessdata/configs/lstm.train`으로 지정한다. 원본·모델 SHA-256과 파일 크기, 실제 훈련에 선택한 줄 ID, 평가 집계와 테스트 줄별 인식값을 결과 JSON에 보관한다. 원본 및 미세조정 가중치와 최적화 상태 파일은 릴리스에 넣지 않는다.

Tesseract·lstmtraining·combine_tessdata 5.5.0에서 별도의 작업 디렉터리와 프로세스로 데이터 포장부터 다시 실행했다. 두 후보 모델의 SHA-256, 331줄의 예측, 검증·테스트 집계, 경로를 정규화한 학습 로그가 각각 바이트 단위로 일치했다. [독립 재실행 체크섬](../experiments/ocr_tuning/replay.json) · [분할·선택·원본 예측 재검산](../experiments/ocr_tuning/verify.py)
