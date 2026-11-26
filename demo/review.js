"use strict";

const el = id => document.getElementById(id);
const labels = {
  models: { baseline: "기준 모델", improved: "개선 모델", int8: "INT8" },
  families: { receipt: "영수증", invoice: "청구서" },
  qualities: { clean: "선명", skew: "기울임", small_print: "작은 글씨", blur: "흐림", occlusion: "가림", low_res: "저해상도" },
  fields: { issuer: "발행처", date: "발행일", amount: "총액" },
  roles: { title: "제목", field: "기본 정보", item: "품목", total: "합계" },
  views: { fields: "핵심 필드", text: "전체 텍스트", errors: "오류 검토" }
};
const definitions = [
  { key: "cer", label: "문자 오류율", icon: "text" },
  { key: "layout_f1", label: "레이아웃 F1", icon: "layout" },
  { key: "kie_em", label: "필드 일치율", icon: "fields" }
];
const state = {
  data: null, doc: null, model: "improved", view: "fields",
  field: null, region: null, filter: "all"
};
const fieldKeys = Object.keys(labels.fields);
const run = () => state.doc.runs[state.model];
const name = (dict, value) => dict[value] ?? value ?? "미기록";
const valueText = value => value == null || value === "" ? "미검출" : String(value);
const fieldMatches = key => run().fields[key] != null && String(run().fields[key]) === String(state.doc.fields[key]);
function fieldValue(key, value) {
  if (key === "amount" && /^\d+$/.test(value)) return new Intl.NumberFormat("ko-KR").format(Number(value)) + "원";
  return valueText(value);
}

const warnings = () => Array.isArray(run().warnings) ? run().warnings : [];

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  svg.classList.add("icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}

function button(label, className, action) {
  const node = element("button", className, label);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function evidence(key) {
  const index = run().evidence?.[key];
  return Number.isInteger(index) && run().regions[index] ? index : null;
}

function defaultSelection() {
  state.field = fieldKeys.find(key => evidence(key) !== null) ?? fieldKeys[0];
  state.region = evidence(state.field);
}

function metricPanel() {
  const model = labels.models[state.model];
  el("metrics-model").textContent = model;
  el("current-model").textContent = model;
  const values = state.data.metrics[state.model] ?? {};
  const base = state.data.metrics.baseline ?? {};
  el("sample-count").textContent = Number.isInteger(values.n) ? "합성 문서 " + values.n + "건" : "";
  const cards = definitions.map(({ key, label, icon: symbol }) => {
    const card = element("div", "metric");
    const title = element("div", "metric-label");
    title.append(icon(symbol), label);
    const row = element("div", "metric-value");
    const value = values[key];
    const percent = Number.isFinite(value) ? (100 * value).toFixed(1) + "%" : "미측정";
    row.append(element("strong", "", percent));
    if (state.model !== "baseline" && Number.isFinite(value) && Number.isFinite(base[key])) {
      const diff = Number(((value - base[key]) * 100).toFixed(1));
      const note = diff === 0 ? "기준과 동일" : "기준 대비 " + (diff > 0 ? "+" : "−") + Math.abs(diff).toFixed(1) + "%p";
      row.append(element("small", "", note));
    }
    card.append(title, row);
    return card;
  });
  el("metrics").replaceChildren(...cards);
}

function modelButtons() {
  const choices = Object.keys(labels.models).filter(key => state.doc.runs[key]).map(key => {
    const choice = button(labels.models[key], "", () => {
      if (key === state.model) return;
      state.model = key;
      state.filter = "all";
      defaultSelection();
      renderRun();
    });
    choice.dataset.model = key;
    return choice;
  });
  el("models").replaceChildren(...choices);
}

function fixSelection() {
  for (const node of document.querySelectorAll("[data-region]")) {
    const picked = Number(node.dataset.region) === state.region;
    node.classList.toggle("selected", picked);
    node.setAttribute("aria-pressed", String(picked));
  }
  for (const node of document.querySelectorAll("[data-field]")) {
    const picked = node.dataset.field === state.field;
    node.classList.toggle("selected", picked);
    node.setAttribute("aria-pressed", String(picked));
  }
  const region = run().regions[state.region];
  const detail = element("div");
  if (region) {
    const connected = fieldKeys.filter(key => evidence(key) === state.region);
    const fieldText = connected.length ? " · " + connected.map(key => labels.fields[key]).join(", ") : "";
    detail.append(element("strong", "", "선택 영역 " + (state.region + 1) + " · " + name(labels.roles, region.role) + fieldText));
    detail.append(element("span", "", region.text || "인식된 텍스트 없음"));
  } else {
    const key = state.field;
    detail.append(element("strong", "", key ? labels.fields[key] + " 근거" : "선택 영역"));
    detail.append(element("span", "", key ? "이 필드에 연결된 원본 영역이 없습니다." : "원본 또는 텍스트 목록에서 영역을 선택하세요."));
  }
  el("selection").replaceChildren(icon("target"), detail);
}

function selectRegion(index, fromImage) {
  state.region = index;
  state.field = fieldKeys.find(key => evidence(key) === index) ?? null;
  if (fromImage) {
    const wantView = state.field ? "fields" : "text";
    if (state.view !== wantView || state.filter !== "all") {
      state.view = wantView;
      state.filter = "all";
      renderView();
    }
    const row = state.field ? document.querySelector('[data-field="' + state.field + '"]') :
      document.querySelector('.region-row[data-region="' + index + '"]');
    const pane = document.querySelector(".inspector-body");
    if (row && pane.scrollHeight > pane.clientHeight) {
      pane.scrollTop += row.getBoundingClientRect().top - pane.getBoundingClientRect().top - 10;
    }
  }
  fixSelection();
}

function boxes() {
  const {width, height} = state.doc;
  const nodes = [];
  run().regions.forEach((region, index) => {
    if (!Array.isArray(region.box) || region.box.length !== 4) return;
    const [x1, y1, x2, y2] = region.box;
    const box = button("", "box", () => selectRegion(index, true));
    box.dataset.region = String(index);
    box.setAttribute("aria-label", "영역 " + (index + 1) + ", " + (region.text || "빈 텍스트"));
    box.title = "영역 " + (index + 1) + " · " + region.text;
    box.style.left = (100 * x1 / width) + "%";
    box.style.top = (100 * y1 / height) + "%";
    box.style.width = (100 * (x2 - x1) / width) + "%";
    box.style.height = (100 * (y2 - y1) / height) + "%";
    nodes.push(box);
  });
  el("boxes").replaceChildren(...nodes);
}

function fieldCard(key) {
  const match = fieldMatches(key);
  const card = button("", "field-card", () => {
    state.field = key;
    state.region = evidence(key);
    fixSelection();
  });
  card.dataset.field = key;
  const top = element("span", "field-top");
  top.append(element("span", "field-name", labels.fields[key]), element("span", "pill" + (match ? "" : " warn"), match ? "정답 일치" : "불일치"));
  card.append(top, element("span", "field-value", fieldValue(key, run().fields[key])));
  if (!match) card.append(element("span", "truth", "정답 " + fieldValue(key, state.doc.fields[key])));
  return card;
}

function viewButtons() {
  const nodes = Object.entries(labels.views).map(([key, label]) => {
    const view = button(label, "", () => {
      state.view = key;
      renderView();
      fixSelection();
    });
    view.dataset.view = key;
    view.append(element("span", "count"));
    return view;
  });
  el("views").replaceChildren(...nodes);
}

function confidence(value) {
  if (!Number.isFinite(value)) return null;
  return value <= 1 ? value * 100 : value;
}

function textContent(body) {
  const filter = element("label", "filter", "영역 유형");
  const select = element("select");
  select.id = "role-filter";
  const options = ["all", ...new Set(run().regions.map(region => region.role).filter(Boolean))];
  for (const role of options) select.add(new Option(role === "all" ? "전체 영역" : name(labels.roles, role), role));
  select.value = state.filter;
  filter.append(select);
  body.append(filter);
  const rows = element("div", "region-list");
  function showRows() {
    const regionRows = [];
    run().regions.forEach((region, index) => {
      if (state.filter !== "all" && region.role !== state.filter) return;
      const row = button("", "region-row", () => selectRegion(index, false));
      row.dataset.region = String(index);
      const top = element("span", "region-top");
      const score = confidence(region.confidence);
      top.append(element("span", "", "영역 " + (index + 1) + " · " + name(labels.roles, region.role)));
      if (score !== null) top.append(element("span", "", "신뢰도 " + score.toFixed(0) + "%"));
      row.append(top, element("span", "region-text", region.text || "인식된 텍스트 없음"));
      regionRows.push(row);
    });
    rows.replaceChildren(...regionRows);
    if (!regionRows.length) rows.append(element("p", "empty", "이 조건에 해당하는 인식 영역이 없습니다."));
  }
  select.addEventListener("change", () => {
    state.filter = select.value;
    showRows();
    fixSelection();
  });
  showRows();
  body.append(rows);
}

function warningItem(code) {
  const item = element("div", "warning");
  const key = fieldKeys.find(field => code.endsWith("_" + field));
  const prefix = key ? code.slice(0, -key.length - 1) : "";
  const messages = {
    missing: "검출 실패",
    ambiguous: "같은 우선순위의 후보 값이 달라 추출 보류",
    low_confidence: "낮은 인식 신뢰도",
    role_fallback: "보조 규칙으로 추출"
  };
  const documentWarnings = {
    amount_item_sum_mismatch: "인식된 품목 금액의 합과 추출된 총액이 다릅니다.",
    no_text_detected: "문서에서 텍스트를 검출하지 못했습니다."
  };
  const message = key && messages[prefix] ? labels.fields[key] + " · " + messages[prefix] : (documentWarnings[code] ?? code);
  if (key) {
    const choice = button(message, "warning-link", () => {
      state.field = key;
      state.region = evidence(key);
      fixSelection();
    });
    choice.dataset.field = key;
    item.append(choice);
  } else item.textContent = message;
  return item;
}

function renderView() {
  const mismatches = fieldKeys.filter(key => !fieldMatches(key));
  const issues = mismatches.length + warnings().length;
  const counts = { fields: fieldKeys.length, text: run().regions.length, errors: issues };
  for (const node of el("views").children) {
    node.setAttribute("aria-pressed", String(node.dataset.view === state.view));
    node.querySelector(".count").textContent = counts[node.dataset.view];
  }
  const content = el("inspection-content");
  content.replaceChildren();
  if (state.view === "text") {
    textContent(content);
  } else if (state.view === "errors" && !issues) {
    content.append(element("p", "empty", "모든 핵심 필드가 정답과 일치하며, 기록된 경고가 없습니다."));
  } else {
    const isErrors = state.view === "errors";
    const keys = isErrors ? mismatches : fieldKeys;
    const list = element("div", "field-list");
    list.append(...keys.map(fieldCard));
    content.append(element("p", "hint", isErrors ? "정답과 다른 필드 및 추론 중 기록된 경고입니다." : "필드를 선택해 원본에서 근거를 확인하세요."), list);
    if (isErrors) {
      for (const warning of warnings()) content.append(warningItem(warning));
    }
  }
  document.querySelector(".inspector-body").scrollTop = 0;
}

function renderRun() {
  metricPanel();
  for (const node of el("models").children) node.setAttribute("aria-pressed", String(node.dataset.model === state.model));
  boxes();
  renderView();
  fixSelection();
}

function sampleTitle(doc) {
  return name(labels.families, doc.family) + " · " + name(labels.qualities, doc.quality) + " · " + doc.id;
}

function selectDocument(doc) {
  state.doc = doc;
  if (!doc.runs[state.model]) state.model = doc.runs.improved ? "improved" : Object.keys(doc.runs)[0];
  state.filter = "all";
  defaultSelection();
  const image = el("document-image");
  image.width = doc.width;
  image.height = doc.height;
  image.alt = sampleTitle(doc) + " 원본";
  image.src = doc.image;
  el("paper").style.setProperty("--aspect", String(doc.width / doc.height));
  el("paper").style.setProperty("--document-width", (doc.width / doc.height * 450) + "px");
  el("file-name").textContent = doc.image.split("/").pop();
  el("page-size").textContent = doc.width + " × " + doc.height + " px";
  el("quality").textContent = "원본 품질 · " + name(labels.qualities, doc.quality);
  modelButtons();
  renderRun();
}

async function addProofLinks() {
  const resources = [["report.html", "실험 보고서", "text/html"], ["munseo-lens.zip", "소스 ZIP", "application/"]];
  await Promise.all(resources.map(async ([url, label, type]) => {
    try {
      const response = await fetch(url, { method: "HEAD" });
      if (!response.ok || !response.headers.get("content-type")?.includes(type)) return;
      const link = element("a", "", label);
      link.href = url;
      if (url.endsWith(".zip")) link.download = "";
      el("proof-links").append(link);
    } catch { /* The local review directory can be served on its own. */ }
  }));
}

async function init() {
  const response = await fetch("results.json");
  if (!response.ok) throw Error("결과 파일 응답 " + response.status);
  const data = await response.json();
  if (!data.documents?.length || !data.metrics) throw Error("평가 문서가 없습니다.");
  state.data = data;
  const select = el("document-select");
  select.replaceChildren(...data.documents.map(doc => new Option(sampleTitle(doc), doc.id)));
  select.disabled = false;
  select.addEventListener("change", () => selectDocument(data.documents[select.selectedIndex]));
  el("boxes-toggle").addEventListener("change", event => { el("boxes").hidden = !event.target.checked; });
  viewButtons();
  selectDocument(data.documents[0]);
  el("app").hidden = false;
  el("loading").hidden = true;
  addProofLinks();
}

init().catch(error => {
  const status = el("loading");
  status.replaceChildren(element("p", "", "평가 결과를 열 수 없습니다. " + error.message), button("다시 불러오기", "retry", () => location.reload()));
});
