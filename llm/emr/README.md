# VM510 진료기록 조회

VM510의 녹음 웹 UI와 Open WebUI에서 생성한 STT TXT를 읽어, 로컬 Ollama의 Qwen3 8B로 외래 진료기록 초안을 정리합니다. 진료 항목은 STT 원문에서 발췌하며, 진료 내용이 확인되지 않은 입력도 상태와 원문을 조회할 수 있습니다.

## 실행 환경

- 조회 주소는 VM510 내부의 http://127.0.0.1:8091 입니다.
- 입력은 `~/VM510_Dictation/*/transcript.txt`와 `~/VM510_Recordings/날짜/*.txt`입니다.
- SQLite DB는 `~/VM510_EMR/clinical_notes.sqlite3`에 있습니다.
- Ollama 주소는 `127.0.0.1:11434`이며 모델은 `qwen3:8b`입니다.
- DB에 저장되는 구조화 결과는 초안 상태입니다. 동일한 원본과 내용은 중복 등록되지 않습니다.
- 병원 운영 EMR에 연동하는 경우 해당 EMR의 API와 환자 식별, 권한, 필드 규격을 확인해 별도 연동이 필요합니다.

## VM510에 재설치

압축을 `~/.local/share/vm510-emr-app`에 풉니다. `../systemd/vm510-emr.service`를 `~/.config/systemd/user/`로 복사한 뒤 아래를 실행합니다.

```bash
systemctl --user daemon-reload
systemctl --user enable --now vm510-emr.service
```

이 서비스 파일은 VM510의 Open WebUI 가상환경에 있는 FastAPI와 Uvicorn을 사용합니다. 다른 PC에서 조회할 때는 SSH로 로컬 8091 포트를 VM510의 루프백 8091 포트로 포워딩합니다.
