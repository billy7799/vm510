"use strict";

const $ = (id) => document.getElementById(id);
const date = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeStyle: "short" });
const labels = { draft: "구조화 초안", pending: "처리 대기", skipped: "진료 정보 없음", failed: "구조화 실패" };
const fields = ["patient", "complaint", "subjective", "objective", "medications", "assessment", "plan"];
let selected = null;
let currentVersion = "";
let detailVersion = "";
let requestIndex = 0;

async function get(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error("기록을 불러오지 못했습니다.");
  return response.json();
}

function dateText(value) {
  return date.format(new Date(value));
}

function renderList(visits) {
  const fragment = document.createDocumentFragment();
  for (const visit of visits) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "visit";
    button.dataset.id = visit.id;
    button.setAttribute("aria-pressed", String(visit.id === selected));
    const title = document.createElement("strong");
    title.textContent = visit.complaint?.split("\n")[0] || labels[visit.status];
    const meta = document.createElement("small");
    meta.textContent = [dateText(visit.recorded), visit.source, labels[visit.status]].join(" · ");
    button.append(title, meta);
    item.append(button);
    fragment.append(item);
  }
  $("visitList").replaceChildren(fragment);
  $("listMessage").hidden = visits.length > 0;
  $("listMessage").textContent = "표시할 기록이 없습니다.";
}

async function select(id) {
  selected = id;
  for (const button of $("visitList").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.id) === id));
  }
  if (id === null) {
    $("visitData").hidden = true;
    $("visitStatus").hidden = true;
    $("visitMeta").textContent = "";
    $("hint").hidden = false;
    detailVersion = "";
    return;
  }

  const latest = await get("/api/visits/" + id);
  if (id !== selected) return;
  const version = [id, latest.status, latest.checked_at, latest.attempts].join(":");
  if (version === detailVersion) return;
  if (!detailVersion.startsWith(id + ":")) $("originalPanel").open = false;
  detailVersion = version;
  $("hint").hidden = true;
  $("visitData").hidden = false;
  $("visitStatus").hidden = false;
  $("visitStatus").textContent = labels[latest.status];
  $("visitMeta").textContent = dateText(latest.recorded) + " · " + latest.source;
  $("clinical").hidden = latest.status !== "draft";
  for (const key of fields) $("field-" + key).textContent = latest[key] || "미기재";
  $("original").textContent = latest.original;
  const message = $("visitMessage");
  message.hidden = latest.status === "draft";
  message.textContent = {
    skipped: "이 전사에서는 진료 내용이 확인되지 않았습니다.",
    pending: latest.attempts ? "구조화를 다시 시도할 예정입니다." : "로컬 AI가 기록을 정리할 예정입니다.",
    failed: "자동 구조화를 완료하지 못했습니다. 아래에서 원문을 확인할 수 있습니다.",
  }[latest.status] || "";
}

async function refresh() {
  const query = $("search").value.trim();
  const index = ++requestIndex;
  try {
    const result = await get("/api/visits?q=" + encodeURIComponent(query));
    if (index !== requestIndex) return;
    $("draftCount").textContent = result.counts.draft || 0;
    $("queueCount").textContent = result.counts.pending || 0;
    const visits = result.visits;
    if (!visits.some((visit) => visit.id === selected)) selected = visits[0]?.id ?? null;
    const version = [selected, ...visits.map((visit) => [visit.id, visit.status, visit.complaint].join(":"))].join(",");
    if (version !== currentVersion || !$("listMessage").hidden) {
      currentVersion = version;
      renderList(visits);
    }
    await select(selected);
  } catch (error) {
    if (index !== requestIndex) return;
    $("listMessage").hidden = false;
    $("listMessage").textContent = error.message;
  }
}

$("visitList").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-id]");
  if (button) select(Number(button.dataset.id)).catch(refresh);
});
let delay;
$("search").addEventListener("input", () => {
  clearTimeout(delay);
  delay = setTimeout(refresh, 200);
});
refresh();
setInterval(refresh, 3500);
