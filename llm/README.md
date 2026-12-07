# VM510 한국어 음성 진료 데모

ONYX ACCEL-VM510의 Ubuntu 24.04에서 동작하는 로컬 데모입니다. Ollama의 Qwen3 8B가 채팅과 진료기록 초안 생성에 사용됩니다. Whisper large-v3-turbo는 두 녹음 화면에서 음성을 전사하고, Supertonic 3 F1은 Open WebUI 답변을 한국어로 읽습니다.

| 화면 | VM510에서 열 주소 | 기능 |
|---|---|---|
| Open WebUI | http://127.0.0.1:8080 | 음성 채팅, 한국어 답변 읽기 |
| 진료 녹음 | http://127.0.0.1:8090 | 녹음, 원본 재생·다운로드, UTF-8 전사 TXT |
| 진료기록 조회 | http://127.0.0.1:8091 | 구조화 초안 목록·검색, 세부 항목, 전사 원문 |

진료기록 앱은 두 녹음 경로의 STT TXT를 읽고 원문에서 주호소, 증상, 검사, 평가, 계획 등을 발췌해 SQLite에 저장합니다. 운영 EMR에 연결하려면 대상 제품의 API와 환자 식별 규격이 필요합니다.

## 소스 구성

- [dictation](dictation/) — 녹음 웹 UI와 STT 백엔드
- [emr](emr/) — 진료기록 SQLite 입력과 조회 UI
- [tts](tts/) — OpenAI 호환 한국어 음성 합성 API
- [archive](archive/) — Open WebUI 녹음 원본과 전사 파일의 로컬 보관
- [systemd](systemd/) — Ubuntu 사용자 서비스와 선택적인 사내망 프록시 설정

## VM510에 설치

기존 VM510 구성의 Ollama 실행 파일은 `~/.local/opt/ollama/bin/ollama`입니다. Open WebUI는 uv 도구 환경에 설치되어 있으며 아래 명령은 새 환경에서 같은 버전을 준비합니다. Ollama와 NVIDIA 드라이버는 장비에 맞게 먼저 설치합니다.

```bash
uv tool install 'open-webui==0.13.5' --with 'faster-whisper==1.2.1'
mkdir -p ~/.local/share/open-webui ~/.local/bin ~/.config/systemd/user
mkdir -p ~/.local/share/{vm510-dictation-app,vm510-emr-app,vm510-korean-tts}
cp dictation/{server.py,index.html,app.css,app.js} ~/.local/share/vm510-dictation-app/
cp emr/{server.py,index.html,app.css,app.js} ~/.local/share/vm510-emr-app/
cp tts/server.py ~/.local/share/vm510-korean-tts/
install -m 700 archive/open-webui-recording-archive ~/.local/bin/
mkdir -p -m 700 ~/VM510_Recordings
[ -f ~/VM510_Recordings/.archive-start ] || (umask 077; touch ~/VM510_Recordings/.archive-start)
install -m 600 systemd/{ollama,open-webui,vm510-dictation,vm510-emr,vm510-korean-tts,open-webui-recording-archive}.service ~/.config/systemd/user/

uv venv ~/.local/share/vm510-korean-tts/venv
uv pip install --python ~/.local/share/vm510-korean-tts/venv/bin/python -r tts/requirements.txt
~/.local/share/vm510-korean-tts/venv/bin/python -c 'from supertonic import TTS; TTS(auto_download=True)'
HF_HUB_OFFLINE=0 HF_HUB_DISABLE_XET=1 ~/.local/share/uv/tools/open-webui/bin/python -c 'from pathlib import Path; from faster_whisper.utils import download_model; download_model("large-v3-turbo", cache_dir=str(Path.home()/".local/share/open-webui/cache/whisper/models"))'

systemctl --user daemon-reload
systemctl --user enable --now ollama.service
~/.local/opt/ollama/bin/ollama pull qwen3:8b
systemctl --user enable --now open-webui.service vm510-korean-tts.service \
  vm510-dictation.service vm510-emr.service open-webui-recording-archive.service
```

Open WebUI 관리자의 오디오 설정에서 STT 엔진은 **로컬 Whisper**, 모델은 `large-v3-turbo`로 지정합니다. TTS는 **OpenAI 호환**, 기본 URL은 `http://127.0.0.1:17881/v1`, 모델은 `supertonic-3-ko`, 음성은 `F1`을 선택합니다. 음성 대화는 Standard 모드를 사용합니다.

## 데이터와 접속 범위

- Open WebUI 보관본은 `~/VM510_Recordings/날짜/`에 저장됩니다.
- 별도 녹음 UI는 `~/VM510_Dictation/녹음ID/`에 원본과 `transcript.txt`를 저장합니다.
- 진료기록 DB는 `~/VM510_EMR/clinical_notes.sqlite3`입니다.
- 녹음과 EMR 조회는 VM510의 루프백으로만 수신합니다. 다른 PC는 SSH 포트 포워딩을 사용합니다.
- 기존 VM510의 선택적인 Open WebUI 사내망 접속은 Caddy로 구성합니다. `systemd/Caddyfile.example`의 IP 및 CIDR 값을 바꿔 `~/.config/open-webui-lan/Caddyfile`에 저장하고 `open-webui-lan.service`를 설치합니다. 브라우저 마이크 사용 시 localhost 또는 신뢰할 수 있는 HTTPS로 접속합니다.
