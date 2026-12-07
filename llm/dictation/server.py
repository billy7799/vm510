import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

os.umask(0o077)
DATA = Path(os.environ.get("DICTATION_DATA", Path.home() / "VM510_Dictation"))
CACHE = Path.home() / ".local/share/open-webui/cache/whisper/models"
WEB = Path(__file__).parent
FORMATS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}
UPLOAD_LIMIT = 32 * 1024 * 1024
MODEL = None


def atomic_text(path, text):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def write_record(folder, record):
    atomic_text(folder / "record.json", json.dumps(record, ensure_ascii=False))


def read_record(folder):
    return json.loads((folder / "record.json").read_text(encoding="utf-8"))


def records():
    entries = []
    for folder in DATA.iterdir():
        if not folder.name.startswith(".") and folder.is_dir() and (folder / "record.json").is_file():
            entries.append(read_record(folder))
    return sorted(entries, key=lambda item: item["created"], reverse=True)


def transcribe(audio):
    global MODEL
    if MODEL is None:
        from faster_whisper import WhisperModel
        MODEL = WhisperModel(
            "large-v3-turbo", device="cpu", compute_type="int8", cpu_threads=4,
            download_root=str(CACHE), local_files_only=True,
        )
    segments, _ = MODEL.transcribe(str(audio), language="ko", beam_size=5)
    return " ".join(segment.text.strip() for segment in segments).strip()


async def run_transcriptions():
    while True:
        for record in reversed(records()):
            if record["status"] not in {"pending", "processing"}:
                continue
            folder = DATA / record["id"]
            record["status"] = "processing"
            write_record(folder, record)
            try:
                text = await asyncio.to_thread(transcribe, folder / record["audio"])
                atomic_text(folder / "transcript.txt", text + ("\n" if text else ""))
                record["status"] = "ready"
            except Exception:
                record["status"] = "failed"
            write_record(folder, record)
        await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(_app):
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    worker = asyncio.create_task(run_transcriptions())
    try:
        yield
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def protect_recordings(request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        expected = f"{request.url.scheme}://{request.headers['host']}"
        if origin is not None and origin != expected:
            return JSONResponse({"detail": "허용되지 않은 요청입니다."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    return response


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/app.css")
def stylesheet():
    return FileResponse(WEB / "app.css", media_type="text/css")


@app.get("/app.js")
def javascript():
    return FileResponse(WEB / "app.js", media_type="application/javascript")


@app.get("/api/recordings")
def list_recordings():
    return records()


def get_record(identifier):
    folder = DATA / str(identifier)
    try:
        return folder, read_record(folder)
    except FileNotFoundError:
        raise HTTPException(404, "녹음 파일을 찾을 수 없습니다.") from None


@app.post("/api/recordings", status_code=201)
async def create_recording(request: Request):
    media = request.headers.get("content-type", "").split(";", 1)[0].lower()
    extension = FORMATS.get(media)
    if extension is None:
        raise HTTPException(415, "지원하지 않는 녹음 형식입니다.")
    identifier = uuid4()
    staging = DATA / (".incoming-" + str(identifier))
    staging.mkdir()
    record = {
        "id": str(identifier),
        "created": datetime.now().astimezone().isoformat(timespec="milliseconds"),
        "audio": "audio." + extension,
        "media": media,
        "status": "pending",
    }
    try:
        size = 0
        with (staging / record["audio"]).open("wb") as output:
            async for chunk in request.stream():
                size += len(chunk)
                if size > UPLOAD_LIMIT:
                    raise HTTPException(413, "녹음 파일이 32 MB를 초과합니다.")
                output.write(chunk)
        if not size:
            raise HTTPException(400, "녹음 데이터가 비어 있습니다.")
        write_record(staging, record)
        staging.rename(DATA / str(identifier))
        return record
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def download_name(record, suffix):
    timestamp = datetime.fromisoformat(record["created"]).strftime("%Y%m%d-%H%M%S")
    return f"{timestamp}-{record['id'][:8]}.{suffix}"


@app.get("/api/recordings/{identifier}/audio")
def audio_file(identifier: UUID, download: bool = False):
    folder, record = get_record(identifier)
    filename = download_name(record, Path(record["audio"]).suffix[1:]) if download else None
    return FileResponse(folder / record["audio"], media_type=record["media"], filename=filename)


@app.get("/api/recordings/{identifier}/transcript")
def transcript_file(identifier: UUID, download: bool = False):
    folder, record = get_record(identifier)
    path = folder / "transcript.txt"
    if record["status"] != "ready" or not path.is_file():
        raise HTTPException(409, "전사 파일을 아직 사용할 수 없습니다.")
    filename = download_name(record, "txt") if download else None
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename=filename)


@app.post("/api/recordings/{identifier}/retry")
async def retry(identifier: UUID):
    folder, record = get_record(identifier)
    if record["status"] != "failed":
        raise HTTPException(409, "전사에 실패한 녹음만 다시 시도할 수 있습니다.")
    record["status"] = "pending"
    write_record(folder, record)
    return record
