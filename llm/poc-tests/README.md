# VM510 PoC 테스트 기록

## VM510 서비스 확인 · 2026-12-23

| 서비스 | VM510 로컬 포트 | HTTP 응답 |
| --- | --- | --- |
| Open WebUI | 8080 | 200 |
| 진료 녹음 | 8090 | 200 |
| 진료기록 조회 | 8091 | 200 |
| Ollama | 11434 | 200 |

HTTP 응답은 서비스 접속 확인 결과입니다. 마이크 녹음·전사·음성 합성 전체 경로는 이 점검에서 다시 측정하지 않았습니다.

## Qwen2.5-1.5B 진료 전사 추출 실험 · 2026-12-11

시험에는 가상 진료 구술 스크립트 20개를 사용했습니다. 학습용은 15개 사례의 변형 60개, 평가용은 별도 5개 사례의 변형 15개였습니다. 이 저장소에는 재현용 코드와 집계 결과를 제공합니다. 아래 명령을 실행하려면 적절한 가상 입력을 `data/train.jsonl`과 `data/evaluation.jsonl`에 준비합니다. 각 JSONL 예제에는 `case_id`, `variant`, `expected`, `messages`가 필요합니다. 사례 번호 5, 11, 16, 17, 18은 학습에서 제외합니다. 평가 파일에는 정답이 있지만, 비교 프로그램은 서버에 system 및 user 메시지만 전송합니다.

일부 변형은 원래 구술에 제목을 붙이거나, 본문에 근거한 확인 문장을 추가합니다. 반복 변형은 두 번째 확인 항목을 넣어 이전 내용만 추출하는지 시험합니다. 제목 표시가 없는 예제의 정답은 null입니다. 이 실험의 지시문은 명시된 제목을 추출하는 작업이며, 실제 서비스의 주호소 기반 제목 대체 동작과 구분합니다.

## VM510 학습

Python 3.11 또는 3.12의 가상 환경에서 CUDA 12.8 호환 NVIDIA 드라이버와 BF16을 지원하는 GPU를 확인합니다.

```bash
uv venv .venv
uv pip install --python .venv/bin/python torch==2.8.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install --python .venv/bin/python transformers==4.53.3 peft==0.16.0 accelerate==1.9.0
.venv/bin/python train_vm510.py --data data/train.jsonl --output runs/qwen25-emr
```

저장물은 adapter, merged, training.json입니다. 설치 시점의 패키지 또는 다운로드 상태에 따라 환경 구축이 추가로 필요할 수 있습니다. 학습 프로그램은 평가 파일을 읽지 않습니다. JSON 정답 토큰에만 손실을 계산합니다.

## GGUF 변환 및 BOXER 비교

변환과 양자화에는 같은 llama.cpp 체크아웃을 사용합니다. 경로는 설치 위치에 맞춥니다.

```bash
python /path/to/llama.cpp/convert_hf_to_gguf.py runs/qwen25-emr/merged \
  --outtype bf16 --outfile runs/qwen25-emr/qwen25-emr-bf16.gguf
/path/to/llama-quantize runs/qwen25-emr/qwen25-emr-bf16.gguf \
  runs/qwen25-emr/qwen25-emr-q4_k_m.gguf Q4_K_M
```

변환한 GGUF를 BOXER로 옮긴 뒤 학습 전·후 모델을 같은 llama.cpp 빌드와 추론 설정에서 순차 실행합니다. 이번 시험에서는 두 모델이 동시에 올라가자 BOXER가 메모리 부족으로 기본 모델을 종료했습니다. 시험 후 기본 서버를 복구했습니다. 같은 장비에서 두 모델을 동시에 실행할 수 있다고 가정하지 말고, 순차 평가가 필요하면 운영 중단 시간을 조율합니다.

```bash
python evaluate_boxer.py --data data/evaluation.jsonl --run runs/before --api http://127.0.0.1:8080/v1
python evaluate_boxer.py --data data/evaluation.jsonl --run runs/after --api http://127.0.0.1:18080/v1
```

평가기는 새 디렉터리의 SQLite와 전사 JSON만 사용합니다. 정답과의 일치와 DB/JSON의 상호 일치는 서로 다른 지표입니다. 모델 비교에 포함하는 필드는 제목, 처방전 발행 여부, 확인 항목입니다. 기존 EMR 서비스의 세 필드는 주로 파싱 규칙에서 채워집니다. 비교 모델의 JSON을 운영 DB에 연결하려면 별도 통합이 필요합니다.

## 평가 결과

| 지표 | 기본 모델 | LoRA 모델 |
| --- | --- | --- |
| 제목 | 7/15 | 15/15 |
| 처방전 발행 여부 | 12/15 | 15/15 |
| 확인 항목 | 4/15 | 12/15 |
| 평가 DB·JSON 일치 | 15/15 | 15/15 |
| 평가 총 응답 시간 | 60.56초 | 42.73초 |

VM510의 RTX PRO 4000 Blackwell에서 학습 자체는 약 12.5초, 모델 로딩과 병합을 포함한 실행은 약 16.4초였습니다. 모델 비교는 BOXER-8652AI에서 가상 구술의 텍스트를 입력해 수행했습니다. 위 표는 음성 인식 정확도나 임상 성능을 측정한 결과가 아닙니다.

[학습 상세](results/training.json) · [기본 모델 집계](results/before/summary.json) · [LoRA 모델 집계](results/after/summary.json) · [VM510 데모 설치](../README.md)
