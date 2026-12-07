# VM510 진료 녹음

브라우저 마이크로 받은 음성을 로컬에 저장하고 Whisper로 한국어 전사를 생성합니다. Open WebUI와 별도 서비스로 동작합니다.

## 사용

VM510 브라우저에서 http://127.0.0.1:8090 을 열고 녹음 시작을 누릅니다. 마이크 선택이 나오면 reSpeaker XVF3800을 선택합니다. 녹음 종료 후 원본 음성을 즉시 재생하거나 다운로드할 수 있습니다. 전사가 완료되면 화면에서 읽거나 UTF-8 TXT로 다운로드할 수 있습니다.

파일은 VM510 계정의 `~/VM510_Dictation` 아래에 녹음별로 저장합니다. 접속 포트는 기본적으로 VM510의 루프백에만 열립니다. 다른 PC에서는 SSH 로컬 포트 포워딩으로 연결할 수 있습니다.

## VM510 재설치

이 구성은 VM510의 기존 Open WebUI 가상환경과 로컬 faster-whisper Whisper large-v3-turbo 모델을 사용합니다. 모델 기본 경로는 `~/.local/share/open-webui/cache/whisper/models`입니다.

신규 설치 시 오프라인 실행 전에 모델을 한 번 캐시에 내려받습니다.

```bash
HF_HUB_OFFLINE=0 HF_HUB_DISABLE_XET=1 ~/.local/share/uv/tools/open-webui/bin/python -c 'from pathlib import Path; from faster_whisper.utils import download_model; print(download_model("large-v3-turbo", cache_dir=str(Path.home()/".local/share/open-webui/cache/whisper/models")))'
```

1. 압축을 `~/.local/share/vm510-dictation-app`에 풉니다.
2. `../systemd/vm510-dictation.service`를 `~/.config/systemd/user/`에 복사합니다.
3. `systemctl --user daemon-reload`를 실행합니다.
4. `systemctl --user enable --now vm510-dictation.service`를 실행합니다.
