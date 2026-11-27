# 공고와 기존 포트폴리오 검토

한국딥러닝 AI 엔지니어 인턴 공고는 문서 인식 모델 개발과 함께 학습 데이터 관리, 성능 문제 분석, 추론 지연 최적화를 주요 업무로 둔다. 자격 요건은 컴퓨터 비전·딥러닝 실무 또는 연구 1년이나 그에 준하는 역량, PyTorch 기본 모델 구현·디버깅, CNN·ViT 구조 이해다. OCR/KIE/문서 파서 프로젝트 경험, TensorRT·ONNX 등 경량화, vLLM·Triton 등 서빙 도구, 클린 코드와 Git 협업을 우대한다. 2026년 11월 27일 재확인 시 6개월 전환형 인턴 공고가 상시 접수 중이었다. [채용 공고 원문](https://bs4s3r40.ninehire.site/job_posting/0MkCbtEh)

공개 계정의 문서 처리 및 경량화 관련 저장소 6개를 살펴봤다. 아래 수치는 해당 커밋에 보관된 실험 기록이다. 검토 범위는 소스, 결과 파일, 변경 이력의 대조까지이며 이전 모델의 재학습이나 장비 실측은 포함하지 않았다. [GitHub 공개 계정](https://github.com/sokldjs554)

## 문서 이미지에서 어디까지 검증했나

**KoDoc AI · 이미지에서 마크다운으로.** 파서는 페이지 이미지를 OpenAI 호환 VLM 엔드포인트로 보낸다. 비교 실험에는 4행 3열 한국어 표 이미지 한 장을 사용했고 두 모델을 각각 한 번 호출했다. 저장된 LoRA 평가 47건은 답변 인용·근거·거절 품질을 측정한다. T4에서 측정한 FP16·AWQ 서빙 결과 역시 Qwen 텍스트 생성 모델에 대한 기록이다. 문서 인식 학습의 근거로 쓸 수 있는 범위는 표 파싱 사례까지다. [파서](https://github.com/sokldjs554/kodoc-ai/blob/d7d332c16e8f3f6eb19d5a9074e0b76e2d7e07c8/src/kodoc/parsing/vlm_parser.py) · [입력 및 비교 조건](https://github.com/sokldjs554/kodoc-ai/blob/d7d332c16e8f3f6eb19d5a9074e0b76e2d7e07c8/docs/vlm-comparison.md) · [LoRA 지표](https://github.com/sokldjs554/kodoc-ai/blob/d7d332c16e8f3f6eb19d5a9074e0b76e2d7e07c8/finetune/results/lora.json) · [서빙 측정](https://github.com/sokldjs554/kodoc-ai/blob/d7d332c16e8f3f6eb19d5a9074e0b76e2d7e07c8/benchmarks/results/t4_awq.json) · [파서 변경 이력](https://github.com/sokldjs554/kodoc-ai/commit/b4008dfa83fa4ed00084ad97b17c343be6e19b93)

**TableTrace · 구조화된 표에서 근거 셀로.** 조회 도구는 표 ID와 행·열을 받아 값, 헤더, 단위를 반환한다. 저장된 EXAONE 실행 한 건에서는 699문항의 검증 후 정답 일치율이 85.55%, 근거 셀 집합의 정확 일치율이 84.28%였다. 입력은 표 구조를 담은 JSONL이다. 이 결과와 이미지에서 셀 경계를 복원하는 성능은 평가 단위가 다르다. 최종 커밋은 전체 데이터 학습 11회의 설정에 차이가 있었다고 정정했다. [셀 조회](https://github.com/sokldjs554/tabletrace/blob/3cffd2b14f83dfb94512dfd85343fc9789ae5184/src/tabletrace/tools/cells.py) · [입력과 지표](https://github.com/sokldjs554/tabletrace/blob/3cffd2b14f83dfb94512dfd85343fc9789ae5184/experiments/eval/exaone_full4_vllm_ko_test/metrics.json) · [학습 조건 정정](https://github.com/sokldjs554/tabletrace/commit/3cffd2b14f83dfb94512dfd85343fc9789ae5184)

**QuarterGuard · 공시 PDF에서 재무 숫자로.** 문서 해시·페이지·표 머리글·단위로 근거를 제한하는 코드가 있다. 현대차 2024년 3분기 보고서에서는 중단영업손실 행의 대시 때문에 첫 파서가 16개 셀을 모두 놓쳤다. 같은 문서를 본 뒤 수정하여 16개 모두 복원했지만 원시 질의 조건은 8개 중 7개를 충족했다. 정답 작성·점검은 AI가 수행했고 수정 후 수치는 공개된 사례의 회귀 결과다. 새 양식 일반화는 별도로 측정해야 한다. [근거 처리 코드](https://github.com/sokldjs554/quarterguard/blob/76672afdf76c8b2d2e81819c57523887d26c96a3/quarterguard/source_evidence.py) · [평가 설계·실패 원인](https://github.com/sokldjs554/quarterguard/blob/76672afdf76c8b2d2e81819c57523887d26c96a3/docs/hyundai-holdout-20261109.md) · [수정 후 기록](https://github.com/sokldjs554/quarterguard/blob/76672afdf76c8b2d2e81819c57523887d26c96a3/artifacts/hyundai-holdout-20261109/post-disclosure-regression.json) · [수정 커밋](https://github.com/sokldjs554/quarterguard/commit/a712a9e317dc7e0738ac750a2861b445755ce6dd)

**FitWitness · 스캔 보험 서류에서 값과 위치로.** 한국어·영어 Tesseract 토큰을 줄로 묶고 알려진 필드명, 좌표, 신뢰도를 이용해 값을 추출한다. 공개 한국어 문서 페이지 12장도 시험했다. 문자층을 참조할 수 있는 11장에서 원본 PSM 6의 페이지 평균 CER은 출력 순서 기준 53.43%, 기하 순서로 재정렬하면 43.49%였다. 표의 읽기 순서와 불완전한 문자층이 두 값 모두에 영향을 준다. 새 과제에서 서식 OCR, 신뢰도, 좌표 표시 자체를 신규 기여로 내세울 근거는 약하다. [서식 OCR](https://github.com/sokldjs554/fitwitness/blob/197c554412965b22cd69999cb317714bd07abb4b/src/fitwitness/claims/ocr.py) · [실문서별 수치와 참조 한계](https://github.com/sokldjs554/fitwitness/blob/197c554412965b22cd69999cb317714bd07abb4b/docs/evaluation/ocr-real-public-docs.json) · [합성 보험 서식 시험](https://github.com/sokldjs554/fitwitness/blob/197c554412965b22cd69999cb317714bd07abb4b/docs/evaluation/official-scan.json) · [실문서 측정 반영 커밋](https://github.com/sokldjs554/fitwitness/commit/d1db071dd34f68e7b17dc337899e181f8ab6c91b)

## 경량화 경험에서 가져온 질문

**On-device PCB inspection.** 학습용 패치 일부로 ONNX 정적 양자화 범위를 보정한다. MobileNetV2는 저장된 CPU 측정에서 8.69 MB에서 2.61 MB로 줄었지만 p95 지연은 1.67 ms에서 2.41 ms로 늘었다. 정확도는 96.04%에서 96.01%였다. 같은 아키텍처에서도 파일 크기와 지연의 방향이 다를 수 있다. [보정 코드](https://github.com/sokldjs554/ondevice-pcb-inspection/blob/648eeb8c455d97017aeae07605f090e169ecc4b8/src/quantize_onnx.py) · [FP32·INT8 결과](https://github.com/sokldjs554/ondevice-pcb-inspection/blob/648eeb8c455d97017aeae07605f090e169ecc4b8/results/benchmark.json) · [측정 환경 갱신 커밋](https://github.com/sokldjs554/ondevice-pcb-inspection/commit/f527f0db4492883ba832dd9e2582f1f569591fd3)

**RoadLens INT8.** 주행별로 분리한 62장, 단일 CPU 스레드, 배치 1에서 TFLite 추론 p50은 FP32 0.971 ms, INT8 0.427 ms였다. 원본 전체 IoU는 올랐지만 도로 면적이 작은 16장에서는 하락했다. 같은 계정의 PCB 결과와 함께 보면 런타임, 측정 구간, 샘플 구성까지 기록해야 양자화의 효과를 판단할 수 있다. [측정 코드](https://github.com/sokldjs554/roadlens-int8/blob/1c2c1d6c75934385d6dabc5fd11df780b799b141/src/bench.py) · [장비·조건·집계](https://github.com/sokldjs554/roadlens-int8/blob/1c2c1d6c75934385d6dabc5fd11df780b799b141/artifacts/benchmark.json) · [장면별 분석](https://github.com/sokldjs554/roadlens-int8/blob/1c2c1d6c75934385d6dabc5fd11df780b799b141/docs/evaluation.md) · [측정 반영 커밋](https://github.com/sokldjs554/roadlens-int8/commit/41b037f403e55cfbcfd6eaa4ecbe3bce42363cca)

## 이번 구현에서 따로 검증할 것

- 한국어 영수증·거래 문서의 이미지와 줄 단위 정답을 새로 생성한다. 기준 양식이 학습과 평가 양쪽에 들어가면 같은 위치를 외우는 것만으로도 높은 점수가 나올 수 있어 양식 단위로 분리한다.
- 이미지 조각과 위치 정보를 받는 PyTorch CNN으로 줄 역할을 분류한다. 역할 분류, 글자 인식, 최종 필드 값의 성공 여부를 각각 확인하면 어떤 단계에서 금액이나 날짜를 잃었는지 좁힐 수 있다.
- 같은 입력에서 모델의 정밀도별 지연과 출력 품질을 측정한다. 줄 분류의 추론 지연과 페이지 전체 OCR 처리 시간은 측정 단위가 다르다.
- 기존 저장소는 비교와 인용에 사용했다. 새 데이터·학습 코드·측정값은 이 프로젝트의 산출물로 추적한다. 합성 문서 성능을 실제 고객 스캔에서의 성능으로 해석하려면 별도의 외부 평가가 필요하다.
