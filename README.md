# 문서렌즈 · 한국어 문서에서 값의 근거를 찾는 실험

**OCR은 34,880원을 정확히 읽었다. 그런데 왜 결제액에 6,100원을 썼을까?** 문서렌즈는 발행처·거래일·최종액을 원문의 행과 연결한다. 같은 이미지에서 근거를 고르는 규칙과 다시 읽는 영역을 바꿔 어느 단계가 오기입을 만들거나 줄였는지 추적했다.

| 보증금과 결제액을 구분한 사례 | ‘보관용’을 발행처로 적은 사례 |
|---|---|
| [![결제금액이 인쇄된 원본 줄](docs/evidence/binding-final.png)](experiments/selective/corpus/blind/exercise.png) | [![운송사 보관용 표기와 실제 운송사명 원본 줄](docs/evidence/ferry-copy.png)](experiments/selective/corpus/images/sel-ferry_freight-01-photocopy.png) |
| 기존 방식은 **견본 보증금 6,100원**을 최종액으로 썼다. 선택 방식은 첫 OCR의 ‘최종 결제금액’ 줄에서 **34,880원**을 채택했다. 지원자가 직접 표시한 줄과 일치했다. [사람의 판독과 세 방식의 로그](docs/reviewer-case.md) | 열을 다시 읽은 뒤 첫 ‘운송사’ 뒤의 **보관용**을 상호로 채웠다. 바로 아래 실제 상호가 인쇄되어 있다. 용도 표기를 제외하는 수정은 독립 양식에서 최종 오기입을 줄이지 못했다. [원인과 수정](docs/reread-diagnosis.md) · [새 양식 검증](docs/reread-ablation.md) |

## 추가 OCR은 어느 문서에서 도움이 되었나

원문에서 근거를 고르는 규칙을 고정하고 **추가 OCR을 끈 경로와 허용한 경로**를 비교했다. 기존 64장에서는 보류한 칸에서 정답 **17칸**을 복구하고 오기입 **2칸**을 새로 만들었다. 독립 설계한 **새 양식 48장**에서는 날짜 **10칸**을 복구했지만, 금액은 40개의 인쇄된 정답 중 한 칸도 채우지 못했다. 세 값이 모두 인쇄된 24장 중 완전히 맞힌 이미지는 **0장**, 장별 짝비교 처리 시간은 중앙값 **+125 ms**였다. [조건별 결과·실행 명령·원시 기록](docs/reread-ablation.md)

## 코드와 검증 자료

- **입력부터 판정까지** · [OCR·레이아웃·KIE 경로](docs/model.md) · [학습형 후보 모델](docs/learned-kie.md) · [선택 조건과 근거 채택 코드](experiments/selective/policy.py) · [후속 비교 경로](experiments/reread_ablation/methods.py)
- **기존 평가** · [64장·192칸의 오기입과 보류](docs/selective-study.md) · [두 열 문서의 학습 데이터·판독 경로 실험](docs/columns-study.md) · [실물 영수증 전이 시험](docs/transfer.md)
- **실행과 최적화** · [Python ONNX FP32·INT8 및 서빙 실측](docs/model.md) · [브라우저에서 실행하는 모델과 규칙](docs/browser.md) · [지원자가 사용한 Codespaces 재현 절차](docs/selective-blind.md)
- **데모와 공고 대조** · [기존 브라우저 검수 데모](https://munseo-lens-lab.ykh13571.chatgpt.site/live/) · [공고 요건별 코드와 테스트](REPORT.md) · [데이터 출처·이용 조건](docs/rights.md) · [이전 버전 README](https://github.com/sokldjs554/munseo-lens/blob/d16a879e83f119cd066ff5a21491909ba786c779/README.md)

**수행 구분** · 지원자는 독립 문서의 값·보류·원문 좌표와 이유를 사전에 기록하고, Codespaces에서 세 방식의 OCR을 직접 실행해 결과를 제출했다. Codex는 데이터 생성, 정책 구현, 반복 실험, 결과 분석과 이 문서를 작성했다. 이 저장소의 후속 실험은 Python CPU 경로에서 실행했다.
