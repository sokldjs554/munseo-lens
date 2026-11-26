# 문서 한 줄의 역할을 분류하는 모델

OCR 엔진이 검출한 한 줄의 위치와 픽셀을 받아 제목·메타데이터·품목·합계 중 하나를 반환한다. 예를 들어 글자가 흐려져서 상호명을 잘못 읽더라도, 그 줄이 메타데이터라는 판단은 유지될 수 있다. 반대로 OCR이 두 줄을 합치면 분류기가 받을 입력 자체가 달라진다. 아래 실험은 **정답 줄 상자**를 전달해 이 분류 단계만 측정했다. 실제 이미지에서 시작한 결과는 [전체 파이프라인 실험](../experiments/metrics.json)에 있다.

## 입력과 학습

회색조 줄 이미지를 24×96으로 변환해 잉크가 많은 픽셀일수록 큰 값을 준다. 3개의 스트라이드 합성곱이 획의 분포를 압축한다. 별도 선형층은 페이지 대비 좌표·폭·높이, 위아래 줄 비율, 가장 가까운 줄까지의 거리 등 10개 기하 특성을 처리한다. 두 출력을 결합해 역할별 로짓 4개를 계산한다. 학습과 추론에 같은 전처리를 쓰며, 상자 순서가 바뀌어도 결과는 입력 상자에 대응한다. [전처리와 추론 코드](../doclab/model.py) · [CNN 정의](../doclab/torch_layout.py)

| 조건 | 학습 문서 | 학습에 제공한 줄 이미지 | 선택한 스텝 | 검증 macro F1 |
| --- | ---: | ---: | ---: | ---: |
| 깨끗한 원본만 학습 | 90 | 640 | 175 | 0.9434 |
| 손상을 포함해 학습 | 180 | 2,528 | 225 | 1.0000 |

두 조건 모두 시드 2026, 배치 64, AdamW, 학습률 0.003과 350회 업데이트를 사용했다. 25스텝마다 동일한 검증 문서 24장·171줄의 macro F1을 계산하고, 동점이면 교차 엔트로피가 낮은 체크포인트를 선택했다. 개선 모델은 깨끗한 원본과 열화 문서를 포함한 학습용 1,264줄을 원래 상자와 무작위로 경계를 옮긴 상자로 각각 보았다. 경계 이동 범위는 줄 높이의 약 14%다. 문서 수·열화·상자 변형을 함께 바꿨으므로 개선량은 이 조합 전체에 해당한다. [학습 재현 코드](../train.py) · [검증 이력](../experiments/model_training.json)

## 보류한 문서에서의 오류

학습·검증과 별개의 서식 4종, 합성 문서 48장에 331줄이 있었다. 기준 모델은 319줄을 맞혔다. 합계 48줄 중 5줄을 품목으로, 1줄을 메타데이터로 분류했다. 정확도를 열화별로 보면 기울어진 이미지에서 87.5%, 작은 글씨에서 94.5%, 저해상도에서 96.4%였다. 개선 모델은 이 평가 집합의 331줄을 모두 맞혔다. 반복되는 합성 문구와 제한된 레이아웃에서 얻은 값이므로 실제 촬영 문서에는 별도의 검증이 필요하다. [혼동 행렬과 조건별 결과](../experiments/model_benchmark.json)

## CPU 배포 형식

AMD EPYC 9V74에서 한 스레드로 미리 만든 8줄 텐서를 순환했다. 각 백엔드에서 30회 예열 후 240회 측정했다. 시간에는 모델 호출과 출력 수신이 들어간다. 이미지 디코딩·입력 전처리·OCR·HTTP는 별도 단계다. INT8은 학습용 줄 이미지 384개로 보정하고 합성곱 및 완전연결층에 per-channel 가중치 QDQ를 적용했다.

| 모델 | 정답 줄 정확도 | macro F1 | 파일 크기 | p50 | p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 기준 PyTorch | 96.37% | 0.9598 | 56,002 B | 0.427 ms | 0.646 ms |
| 개선 PyTorch | 100.00% | 1.0000 | 56,002 B | 0.439 ms | 0.705 ms |
| 개선 ONNX FP32 | 100.00% | 1.0000 | 54,995 B | 0.161 ms | 0.261 ms |
| 개선 ONNX INT8 | 100.00% | 1.0000 | 28,127 B | 0.204 ms | 0.340 ms |

이 CPU에서 FP32 ONNX의 중앙 지연시간이 가장 짧았다. INT8은 FP32 ONNX 파일보다 48.9% 작았고 331건의 예측이 일치했다. 최대 로짓 절대 오차는 FP32가 0.000008 미만, INT8이 0.4281이었다. 양자화 후에도 각 역할의 점수는 달라진다. [원시 측정값](../experiments/model_benchmark.json) · [내보낸 모델](../models)

## ViT와 CNN 비교

동일한 개선 학습 데이터, 전처리, 검증 기준으로 작은 패치 트랜스포머를 처음부터 학습했다. 8×16 픽셀 패치 18개에 학습 가능한 위치 임베딩을 더하고, 헤드 3개인 self-attention 블록 1개를 통과시켰다. 이 출력과 기하 특성을 결합하는 방식은 CNN과 같다.

| 모델 | 파라미터 | 검증 macro F1 | 테스트 macro F1 | 테스트 정답 수 | PyTorch p50 / p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 줄 단위 ViT | 11,212 | 0.9835 | 0.9706 | 323 / 331 | 0.371 / 0.614 ms |
| 줄 단위 CNN | 12,912 | 1.0000 | 1.0000 | 331 / 331 | 0.383 / 0.583 ms |

이 비교에서는 작은 두 모델의 지연시간이 비슷했고, CNN이 합계와 메타데이터를 더 잘 구별했다. 대규모 사전학습 후 전이한 ViT나 페이지 전체의 관계를 모델링하는 구조는 이 실험의 범위 밖이다. [비교 코드](../experiments/model_vit.py) · [원시 결과](../experiments/model_vit.json) · [ViT 논문](https://arxiv.org/abs/2010.11929)

## Triton에서 실제 HTTP 추론

NVIDIA Triton Inference Server 2.51.0의 Python 백엔드에 ONNX Runtime 1.21.0 CPU 세션을 연결했다. 검증 문서 24장의 입력 텐서를 미리 만들어 같은 페이지를 로컬 HTTP와 프로세스 내부 두 경로에 전달했다. 페이지당 6~8줄이며, 각 경로에서 12회 예열하고 24장을 세 번 순회해 72회·513줄을 측정했다. 동시 요청 수는 1, ORT의 intra-op과 inter-op 스레드 수는 각각 1이다. 호출 순서는 요청마다 바꿨다.

| 호출 경로 | p50 / 요청 | p95 / 요청 | 시간에 포함된 범위 |
| --- | ---: | ---: | --- |
| 프로세스 내부 ONNX Runtime | 0.183 ms | 0.233 ms | 입력 텐서 전달, 모델 추론, 로짓 반환 |
| Triton V2 HTTP | 2.166 ms | 3.329 ms | 클라이언트 직렬화, 루프백 통신, 서버 스케줄링, Python 백엔드 추론, 응답 수신·해석 |

모든 요청에서 직접 호출과 Triton의 로짓이 절대·상대 허용 오차 0.00001 이내로 일치했다. 두 경로 모두 페이지 디코딩·OCR·줄 자르기를 마친 시점부터 측정한다. 다른 호스트 간 네트워크나 동시 요청 부하에서의 지연시간은 추가 실험이 필요하다. [서빙 코드](../doclab/triton_serving.py) · [72쌍의 원시 지연시간과 입력 크기](../experiments/model_triton_smoke.json) · [NVIDIA PyTriton](https://github.com/triton-inference-server/pytriton)

저장소 루트에서 다음 명령으로 재현할 수 있다. PyTriton 0.7.0과 NumPy 1.x 의존성은 별도 가상환경에 둔다. Linux x86-64, glibc 2.41, CPython 3.12에서 확인했다.

```bash
python train.py
python -m experiments.model_vit
python -m venv .venv-triton
.venv-triton/bin/python -m pip install nvidia-pytriton==0.7.0 onnxruntime==1.21.0 pillow
.venv-triton/bin/python -m doclab.triton_serving --benchmark --output experiments/model_triton_smoke.json
```

공유 라이브러리 검색 경로에 CPython의 libpython3.12.so가 없는 환경은 해당 설치의 lib 디렉터리를 LD_LIBRARY_PATH에 추가한다. 페이지 한 장으로 통신만 확인하려면 `--smoke`를 사용한다. 서버를 계속 실행하려면 옵션 없이 `python -m doclab.triton_serving`을 실행한다. 기본 HTTP 주소는 `127.0.0.1:8900`이며 `--port`로 바꿀 수 있다.

TensorRT는 타깃 NVIDIA GPU와 정밀도별 엔진을 사용하므로 이 CPU 실험에는 실측값이 없다. GPU에서 재현할 때는 ONNX의 동적 줄 배치에 최소·최적·최대 shape을 지정하고 입력별 로짓 오차와 지연시간을 다시 측정해야 한다. vLLM은 지원되는 생성·풀링 모델을 서빙하는 선택지다. 여기서 배포한 맞춤형 CNN은 ONNX 그래프 입력 두 개를 받으므로 실행 경로로 Triton과 ONNX Runtime을 사용했다. [TensorRT 공식 예제](https://docs.nvidia.com/deeplearning/tensorrt/latest/getting-started/quick-start-guide.html) · [vLLM 지원 모델](https://docs.vllm.ai/en/latest/models/supported_models/)
