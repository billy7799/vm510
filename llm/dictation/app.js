"use strict";

const byId = (id) => document.getElementById(id);
const recordButton = byId("recordButton");
const statusLine = byId("micStatus");
const player = byId("player");
const labels = {
  pending: "전사 대기",
  processing: "한국어 변환 중",
  ready: "완료",
  failed: "전사 실패",
};
const format = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeStyle: "medium" });

let recorder;
let stream;
let timer;
let startTime;
let selected;
let list = [];
let listVersion = "";
let activeAudio;
let activeText;
let fetching = false;
let listMutation = 0;

async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw new Error(typeof result.detail === "string" ? result.detail : "서버 요청에 실패했습니다.");
  }
  return response;
}

function updateClock() {
  const elapsed = Math.floor((Date.now() - startTime) / 1000);
  const minutes = String(Math.floor(elapsed / 60)).padStart(2, "0");
  const seconds = String(elapsed % 60).padStart(2, "0");
  byId("clock").textContent = minutes + ":" + seconds;
  if (elapsed >= 600 && recorder?.state === "recording") recorder.stop();
}

function releaseMic() {
  clearInterval(timer);
  stream?.getTracks().forEach((track) => track.stop());
  stream = undefined;
}

async function saveRecording(chunks, mime) {
  releaseMic();
  recordButton.disabled = true;
  recordButton.classList.remove("recording");
  recordButton.textContent = "저장 중";
  statusLine.textContent = "녹음 파일을 저장하고 있습니다.";
  try {
    const audio = new Blob(chunks, { type: mime });
    if (!audio.size) throw new Error("녹음된 음성이 없습니다.");
    const response = await request("/api/recordings", {
      method: "POST",
      headers: { "Content-Type": audio.type },
      body: audio,
    });
    const recording = await response.json();
    listMutation++;
    list = [recording, ...list.filter((item) => item.id !== recording.id)];
    selected = recording.id;
    renderList();
    showSelection();
    statusLine.textContent = "원본 음성을 저장했습니다.";
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    recorder = undefined;
    recordButton.disabled = false;
    recordButton.textContent = "녹음 시작";
  }
}

recordButton.addEventListener("click", async () => {
  if (recorder?.state === "recording") {
    recorder.stop();
    return;
  }

  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    statusLine.textContent = "VM510의 localhost에서 열거나 SSH 터널로 접속하세요.";
    return;
  }

  recordButton.disabled = true;
  try {
    statusLine.textContent = "마이크 연결을 기다리는 중입니다.";
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const type = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"]
      .find((value) => MediaRecorder.isTypeSupported(value));
    recorder = new MediaRecorder(stream, type ? { mimeType: type } : {});
    const chunks = [];
    let captureError = false;
    recorder.addEventListener("dataavailable", (event) => {
      if (event.data.size) chunks.push(event.data);
    });
    recorder.addEventListener("error", () => {
      captureError = true;
      releaseMic();
      statusLine.textContent = "녹음 중 마이크 오류가 발생했습니다.";
      recordButton.classList.remove("recording");
      recordButton.textContent = "녹음 시작";
      recorder = undefined;
    });
    const capture = recorder;
    recorder.addEventListener("stop", () => {
      if (!captureError) saveRecording(chunks, capture.mimeType || chunks[0]?.type);
    });
    recorder.start(1000);
    startTime = Date.now();
    updateClock();
    timer = setInterval(updateClock, 200);
    recordButton.textContent = "녹음 종료";
    recordButton.classList.add("recording");
    statusLine.textContent = "녹음 중 · 최대 10분";
  } catch (error) {
    releaseMic();
    recorder = undefined;
    statusLine.textContent = error.name === "NotAllowedError"
      ? "브라우저에서 마이크 권한을 허용해 주세요."
      : "마이크를 시작할 수 없습니다. 연결 상태를 확인하세요.";
  } finally {
    recordButton.disabled = false;
  }
});

function renderList() {
  const container = byId("recordings");
  const fragment = document.createDocumentFragment();
  for (const item of list) {
    const row = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.id = item.id;
    button.setAttribute("aria-pressed", String(item.id === selected));
    const date = document.createElement("span");
    date.textContent = format.format(new Date(item.created));
    const state = document.createElement("small");
    state.textContent = labels[item.status];
    button.append(date, state);
    row.append(button);
    fragment.append(row);
  }
  container.replaceChildren(fragment);
  const message = byId("listStatus");
  message.hidden = Boolean(list.length);
  message.textContent = "아직 저장된 녹음이 없습니다.";
}

byId("recordings").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  selected = button.dataset.id;
  for (const row of byId("recordings").querySelectorAll("button")) {
    row.setAttribute("aria-pressed", String(row === button));
  }
  showSelection();
});

async function showSelection() {
  const recording = list.find((item) => item.id === selected);
  byId("details").hidden = !recording;
  byId("selectionHint").hidden = Boolean(recording);
  if (!recording) return;
  const routes = "/api/recordings/" + recording.id;
  if (activeAudio !== recording.id) {
    activeAudio = recording.id;
    player.src = routes + "/audio";
    byId("audioDownload").href = routes + "/audio?download=true";
  }
  const retry = byId("retryButton");
  retry.hidden = recording.status !== "failed";
  const textLink = byId("textDownload");
  textLink.hidden = recording.status !== "ready";
  byId("recordStatus").textContent = labels[recording.status];

  const textKey = recording.id + ":" + recording.status;
  if (activeText === textKey) return;
  activeText = textKey;
  const transcript = byId("transcript");
  if (recording.status !== "ready") {
    transcript.textContent = recording.status === "failed"
      ? "음성을 변환하지 못했습니다. 원본을 재생하거나 전사를 다시 시도하세요."
      : "전사를 기다리는 중입니다.";
    return;
  }
  textLink.href = routes + "/transcript?download=true";
  transcript.textContent = "전사 불러오는 중";
  try {
    const response = await request(routes + "/transcript");
    const text = await response.text();
    if (activeText === textKey) transcript.textContent = text.trim() || "인식된 음성이 없습니다.";
  } catch (error) {
    if (activeText === textKey) {
      transcript.textContent = error.message;
      activeText = undefined;
    }
  }
}

async function refresh() {
  if (fetching) return;
  fetching = true;
  try {
    const generation = listMutation;
    const incoming = await (await request("/api/recordings")).json();
    if (generation !== listMutation) return;
    const version = incoming.map((item) => item.id + ":" + item.status).join(",");
    if (version !== listVersion || !incoming.length) {
      listVersion = version;
      list = incoming;
      if (selected && !list.some((item) => item.id === selected)) selected = undefined;
      selected ||= list[0]?.id;
      renderList();
    }
    showSelection();
  } catch {
    const message = byId("listStatus");
    message.hidden = false;
    message.textContent = "녹음 목록을 불러오지 못했습니다.";
  } finally {
    fetching = false;
  }
}

byId("retryButton").addEventListener("click", async () => {
  const button = byId("retryButton");
  button.disabled = true;
  try {
    await request("/api/recordings/" + selected + "/retry", { method: "POST" });
    await refresh();
  } catch (error) {
    byId("recordStatus").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

refresh();
setInterval(refresh, 2000);
