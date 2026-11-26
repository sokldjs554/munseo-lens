"use strict";

const el = (id) => document.getElementById(id);
const labels = {
  models: {
    baseline: "기준",
    improved: "개선 v1",
    int8: "INT8",
    forms_v2: "양식 모델 v2",
    v1: "기존 v1",
    v2: "사진 모델 v2",
  },
  groups: { showcase: "합성 검수 샘플", benchmark: "합성 평가 문서", transfer: "실물 영수증" },
  families: { receipt: "영수증", invoice: "청구서" },
  quality: {
    clean: "선명",
    skew: "기울임",
    small_print: "작은 글씨",
    blur: "흐림",
    occlusion: "가림",
    low_res: "저해상도",
    crease: "접힌 자국",
    skew_blur: "기울임·흐림",
  },
  fields: { issuer: "발행처", date: "발행일", amount: "총액" },
  roles: { title: "제목", field: "기본 정보", item: "품목", total: "합계", reference: "정답 위치" },
  status: { exact: "정답 일치", abstained: "추출 보류", wrong: "불일치" },
  views: { fields: "필드 비교", text: "인식 행", errors: "오류" },
};
const state = {
  groups: {},
  metrics: {},
  attribution: null,
  photoMetrics: null,
  group: "showcase",
  doc: null,
  model: "improved",
  view: "fields",
  field: null,
  region: null,
  filter: "all",
  zoom: 1,
};
const isPhoto = () => state.group === "transfer";
const run = () => state.doc.runs[state.model];
const fieldKeys = () => Object.keys(state.doc.fields);
const modelKeys = () => Object.keys(labels.models).filter((key) => state.doc.runs[key]);
const comparison = () =>
  isPhoto()
    ? ["v1", "v2"]
    : state.model === "forms_v2"
      ? ["improved", "forms_v2"]
      : ["baseline", state.model === "int8" ? "int8" : "improved"];
const fieldMatches = (key) =>
  isPhoto() ? run().fields[key] === "exact" : run().fields[key] === state.doc.fields[key];
const warningCodes = () => run().warnings || [];
const getName = (dict, key) => dict[key] ?? key ?? "미기록";
const fieldValue = (key, value) =>
  value == null || value === ""
    ? "미검출"
    : key === "amount" && /^\d+$/.test(value)
      ? new Intl.NumberFormat("ko-KR").format(Number(value)) + "원"
      : String(value);
const titleFor = (doc) =>
  doc.title || getName(labels.families, doc.family) + " " + doc.id.split("-").pop();
const qualityFor = (doc) => (isPhoto() ? "부분 공개" : getName(labels.quality, doc.quality));

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function button(label, className, action) {
  const node = element("button", className, label);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}
function icon(id) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  svg.classList.add("icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-" + id);
  svg.append(use);
  return svg;
}
function evidence(key) {
  const index = run().evidence?.[key];
  return Number.isInteger(index) && run().regions[index] ? index : null;
}
function chooseField(key) {
  state.field = key;
  state.region = evidence(key);
  updateSelection();
}
function selectRegion(index, fromCanvas = false) {
  state.region = index;
  state.field = fieldKeys().find((key) => evidence(key) === index) ?? null;
  if (fromCanvas) {
    state.view = state.field ? "fields" : "text";
    state.filter = "all";
    renderContent();
    const row = state.field
      ? el("inspection-content").querySelector('[data-field="' + state.field + '"]')
      : el("inspection-content").querySelector('[data-region="' + index + '"]');
    if (row)
      el("inspection-content").scrollTop +=
        row.getBoundingClientRect().top - el("inspection-content").getBoundingClientRect().top - 8;
  }
  updateSelection();
}

function updateSelection() {
  document.querySelectorAll("[data-region]").forEach((node) => {
    const chosen = Number(node.dataset.region) === state.region;
    node.classList.toggle("selected", chosen);
    node.setAttribute("aria-pressed", String(chosen));
  });
  document.querySelectorAll("[data-field]").forEach((node) => {
    const chosen = node.dataset.field === state.field;
    node.classList.toggle("selected", chosen);
    node.setAttribute("aria-pressed", String(chosen));
  });
  const region = run().regions[state.region];
  const top = element("div", "selection-top");
  const prefix = isPhoto() ? "정답 위치" : "선택 근거";
  const heading = state.field
    ? labels.fields[state.field]
    : region
      ? getName(labels.roles, region.role)
      : "영역";
  top.append(icon("target"), element("strong", "", prefix + " · " + heading));
  if (region) top.append(element("span", "coord", "[" + region.box.join(", ") + "] px"));
  const text = region
    ? region.text || "인식된 텍스트 없음"
    : "이 필드에 연결된 근거 영역이 없습니다.";
  el("selection").replaceChildren(top, element("span", "selection-text", text));
  const span = run().span_evidence?.[state.field]?.normalized_line_span;
  if (Array.isArray(span))
    el("selection").append(
      element(
        "span",
        "span-note",
        "학습 모델이 선택한 정규화 문자열 범위 [" + span.join(", ") + ")",
      ),
    );
  if (region) {
    const jump = button("원본 위치 보기", "jump", () => {
      el("boxes-toggle").checked = true;
      el("boxes").hidden = false;
      const box = el("boxes").querySelector(".selected");
      if (box) {
        box.focus({ preventScroll: true });
        box.scrollIntoView({ block: "center", inline: "nearest" });
      }
    });
    el("selection").append(jump);
  }
}

function renderBoxes() {
  const nodes = run().regions.map((region, index) => {
    const box = button("", "box", () => selectRegion(index, true));
    const [x1, y1, x2, y2] = region.box;
    box.dataset.region = index;
    box.setAttribute(
      "aria-label",
      (isPhoto() ? "정답 위치 " : "인식 영역 ") + (index + 1) + ", " + region.text,
    );
    box.title = region.text;
    Object.assign(box.style, {
      left: (100 * x1) / state.doc.width + "%",
      top: (100 * y1) / state.doc.height + "%",
      width: (100 * (x2 - x1)) / state.doc.width + "%",
      height: (100 * (y2 - y1)) / state.doc.height + "%",
    });
    return box;
  });
  el("boxes").replaceChildren(...nodes);
}
function resizePaper() {
  if (!state.doc || el("app").hidden) return;
  const stage = el("stage"),
    inside = el("stage-inner");
  const pad = parseFloat(getComputedStyle(inside).paddingTop) * 2;
  const scale = Math.min(
    (stage.clientWidth - pad) / state.doc.width,
    (stage.clientHeight - pad) / state.doc.height,
  );
  const width = Math.max(1, state.doc.width * scale * state.zoom);
  el("paper").style.width = width + "px";
  el("paper").style.height = (width * state.doc.height) / state.doc.width + "px";
  el("zoom-level").textContent = Math.round(state.zoom * 100) + "%";
  el("zoom-level").title = "화면 맞춤 기준 배율";
  el("zoom-in").disabled = state.zoom >= 3;
  el("zoom-out").disabled = state.zoom <= 0.75;
}
function changeZoom(zoom) {
  state.zoom = Math.min(3, Math.max(0.75, zoom));
  resizePaper();
  if (state.zoom === 1) el("stage").scrollTo(0, 0);
  else if (state.region != null) {
    const box = el("boxes").querySelector(".selected");
    if (box && !el("boxes").hidden) {
      const stage = el("stage"),
        rect = box.getBoundingClientRect(),
        viewport = stage.getBoundingClientRect();
      stage.scrollBy(
        rect.left - viewport.left + (rect.width - stage.clientWidth) / 2,
        rect.top - viewport.top + (rect.height - stage.clientHeight) / 2,
      );
    }
  }
}

function fieldCard(key) {
  const card = button("", "field-card", () => chooseField(key));
  card.dataset.field = key;
  const head = element("span", "field-head");
  const match = fieldMatches(key);
  const status = element("span", "result-status" + (match ? "" : " warn"));
  if (match) status.append(icon("check"));
  status.append(match ? "정답 일치" : "확인 필요");
  head.append(element("span", "field-name", labels.fields[key]), status);
  const values = element("span", "compare");
  const pair = comparison();
  for (const variant of pair) {
    const val = state.doc.runs[variant]?.fields[key];
    const col = element("span", variant === state.model ? "active-comp" : "");
    col.dataset.column = variant;
    const value = isPhoto() ? getName(labels.status, val) : fieldValue(key, val);
    col.append(
      element("span", "comp-name", labels.models[variant]),
      element("span", "comp-val", value),
    );
    values.append(col);
  }
  card.append(head, values);
  if (
    isPhoto() ||
    pair.some((variant) => state.doc.runs[variant]?.fields[key] !== state.doc.fields[key])
  )
    card.append(element("span", "truth", "정답  " + fieldValue(key, state.doc.fields[key])));
  return card;
}
function warningItem(code) {
  const item = element("div", "warning");
  const key = Object.keys(labels.fields).find((field) => code.endsWith("_" + field));
  const prefix = key ? code.slice(0, -key.length - 1) : "";
  const messages = {
    missing: "검출 실패",
    ambiguous: "후보 값이 달라 추출 보류",
    low_confidence: "낮은 인식 신뢰도",
    role_fallback: "보조 규칙으로 추출",
  };
  const other = {
    amount_item_sum_mismatch: "품목 합계와 추출 총액이 다릅니다.",
    no_text_detected: "문서에서 텍스트를 검출하지 못했습니다.",
  };
  const message =
    key && messages[prefix] ? labels.fields[key] + " · " + messages[prefix] : (other[code] ?? code);
  if (key) {
    const action = button(message, "warning-link", () => chooseField(key));
    action.dataset.field = key;
    item.append(action);
  } else item.textContent = message;
  return item;
}
function showText(content) {
  const filter = element("label", "filter", "영역 역할"),
    select = element("select");
  select.id = "role-filter";
  const roles = ["all", ...new Set(run().regions.map((region) => region.role))];
  for (const role of roles)
    select.add(new Option(role === "all" ? "전체" : getName(labels.roles, role), role));
  select.value = state.filter;
  filter.append(select);
  const rows = element("div", "region-list");
  content.append(filter, rows);
  function updateRows() {
    rows.replaceChildren();
    run().regions.forEach((region, index) => {
      if (state.filter !== "all" && region.role !== state.filter) return;
      const row = button("", "region-row", () => selectRegion(index));
      row.dataset.region = index;
      const top = element("span", "region-top");
      top.append(
        element("span", "", "영역 " + (index + 1) + " · " + getName(labels.roles, region.role)),
      );
      if (Number.isFinite(region.confidence))
        top.append(element("span", "", "신뢰도 " + (region.confidence * 100).toFixed(0) + "%"));
      row.append(top, element("span", "region-text", region.text || "빈 텍스트"));
      rows.append(row);
    });
    if (!rows.children.length) rows.append(element("p", "empty", "표시할 인식 행이 없습니다."));
  }
  select.addEventListener("change", () => {
    state.filter = select.value;
    updateRows();
    updateSelection();
  });
  updateRows();
}
function renderContent() {
  const mismatch = fieldKeys().filter((key) => !fieldMatches(key));
  const counts = {
    fields: fieldKeys().length,
    text: run().regions.length,
    errors: mismatch.length + warningCodes().length,
  };
  const views = el("views");
  views.querySelectorAll("button").forEach((node) => {
    node.hidden = isPhoto() && node.dataset.view === "text";
    node.setAttribute("aria-pressed", String(node.dataset.view === state.view));
    node.querySelector(".count").textContent = counts[node.dataset.view];
  });
  const content = el("inspection-content");
  content.replaceChildren();
  if (state.view === "text") showText(content);
  else {
    const fields = state.view === "errors" ? mismatch : fieldKeys();
    const list = element("div", "field-list");
    list.append(...fields.map(fieldCard));
    content.append(list);
    if (state.view === "errors") {
      warningCodes().forEach((code) => content.append(warningItem(code)));
      if (!counts.errors)
        content.append(
          element("p", "empty", "모든 필드가 정답과 일치하고 기록된 경고가 없습니다."),
        );
    }
  }
  content.scrollTop = 0;
}
function renderPhotoMetrics() {
  const stats = state.photoMetrics?.[state.model];
  el("benchmark").hidden = !stats;
  if (!stats) return;
  el("metric-source").textContent =
    "독립 영수증 " + stats.both_exact.denominator + "장 · " + labels.models[state.model];
  const cards = [
    ["발행일 일치", stats.date.exact, stats.date.denominator],
    ["총액 일치", stats.amount.exact, stats.amount.denominator],
    ["두 필드 일치", stats.both_exact.correct, stats.both_exact.denominator],
  ].map(([label, correct, total]) => {
    const card = element("div", "metric");
    const values = element("div", "metric-read");
    values.append(
      element("strong", "", correct + "/" + total),
      element("small", "", ((correct / total) * 100).toFixed(1) + "%"),
    );
    card.append(element("div", "metric-label", label), values);
    return card;
  });
  el("metrics").replaceChildren(...cards);
}
function renderMetrics() {
  const photo = isPhoto();
  el("bench-heading").textContent = photo ? "실물 전이 평가" : "테스트셋 평가";
  el("synthetic-method").hidden = photo;
  el("photo-method").hidden = !photo;
  el("raw-metrics").href = photo
    ? "transfer/metrics.json"
    : state.model === "forms_v2"
      ? "forms-v2.json"
      : "results.json";
  if (photo) {
    renderPhotoMetrics();
    return;
  }
  el("benchmark").hidden = false;
  const key = state.model;
  const metrics = state.metrics[key];
  const compareKey = key === "forms_v2" ? "improved" : "baseline";
  const base = state.metrics[compareKey];
  el("metric-source").textContent = "합성 " + metrics.n + "장 · " + labels.models[key];
  const nodes = [
    ["cer", "문자 오류율"],
    ["layout_f1", "레이아웃 F1"],
    ["kie_em", "필드 일치율"],
  ].map(([metric, label]) => {
    const card = element("div", "metric"),
      row = element("div", "metric-read");
    const val = metrics[metric];
    row.append(
      element("strong", "", Number.isFinite(val) ? (val * 100).toFixed(1) + "%" : "미측정"),
    );
    if (compareKey !== key && Number.isFinite(val) && Number.isFinite(base[metric])) {
      const delta = Number(((val - base[metric]) * 100).toFixed(1));
      row.append(
        element(
          "small",
          "",
          delta === 0
            ? labels.models[compareKey] + "과 동일"
            : labels.models[compareKey] +
                " 대비 " +
                (delta > 0 ? "+" : "−") +
                Math.abs(delta).toFixed(1) +
                "%p",
        ),
      );
    }
    card.append(element("div", "metric-label", label), row);
    return card;
  });
  el("metrics").replaceChildren(...nodes);
}
function renderRun(preferredField) {
  const keys = fieldKeys();
  state.field = keys.includes(preferredField)
    ? preferredField
    : (keys.find((key) => evidence(key) !== null) ?? keys[0]);
  state.region = evidence(state.field);
  state.filter = "all";
  for (const node of el("models").children)
    node.setAttribute("aria-pressed", String(node.dataset.model === state.model));
  renderBoxes();
  renderContent();
  updateSelection();
  renderMetrics();
}
function renderModels() {
  el("models").replaceChildren(
    ...modelKeys().map((key) => {
      const choice = button(labels.models[key], "", () => {
        const previous = state.field;
        state.model = key;
        renderRun(previous);
      });
      choice.dataset.model = key;
      choice.title = "원본 근거를 " + labels.models[key] + " 기준으로 표시";
      return choice;
    }),
  );
}
function setDocument(doc) {
  const groupChanged = !state.doc || !doc.runs[state.model];
  state.doc = doc;
  if (groupChanged)
    state.model = doc.runs.v2
      ? "v2"
      : doc.runs.forms_v2
        ? "forms_v2"
        : doc.runs.improved
          ? "improved"
          : modelKeys()[0];
  state.view = "fields";
  state.zoom = 1;
  el("document-select").value = doc.id;
  for (const node of el("quick-cases").children)
    node.setAttribute("aria-pressed", String(node.dataset.case === doc.id));
  el("canvas-title").textContent = titleFor(doc);
  el("doc-family").textContent = isPhoto() ? "실물 영수증" : getName(labels.families, doc.family);
  el("doc-quality").textContent = qualityFor(doc);
  const img = el("document-image");
  img.width = doc.width;
  img.height = doc.height;
  img.alt = titleFor(doc) + (isPhoto() ? "의 공개된 정답 위치" : " 원본");
  img.src = doc.image;
  el("page-size").textContent = doc.width + " × " + doc.height + " px";
  const note = el("source-note");
  const prefix = isPhoto()
    ? "원본 사진에서 추론 · 좌표는 날짜와 총액만 남긴 공개 이미지 기준"
    : state.group === "showcase"
      ? "합성 검수 샘플 · 평가 48장 집계에서 제외"
      : "합성 테스트셋 · 보류한 문서 " + doc.id;
  note.replaceChildren(element("span", "", prefix));
  if (isPhoto() && doc.source_url) {
    const link = element("a", "", state.attribution?.attribution ?? "원본 출처");
    link.href = doc.source_url;
    note.append(link);
    if (state.attribution?.license_url) {
      const license = element("a", "", state.attribution.license);
      license.href = state.attribution.license_url;
      note.append(license);
    }
  }
  renderModels();
  renderRun();
  resizePaper();
  el("stage").scrollTo(0, 0);
}

function featured(docs) {
  if (state.group !== "benchmark") return docs.slice(0, 4);
  const keys = ["test-receipt-005", "test-invoice-008", "test-receipt-004", "test-invoice-003"];
  return keys.map((id) => docs.find((doc) => doc.id === id)).filter(Boolean);
}
function caseCaption(doc) {
  if (isPhoto()) {
    const issue = Object.keys(doc.fields).find((key) => doc.runs.v2.fields[key] !== "exact");
    return issue
      ? labels.fields[issue] + " " + getName(labels.status, doc.runs.v2.fields[issue])
      : "두 필드 일치";
  }
  if (state.group === "showcase") {
    const types = {
      "studio-statement": "표·금액 열",
      "market-slip": "감열지 인쇄",
      "print-invoice": "접힌 자국",
      "cafe-slip": "기울임·흐림",
    };
    return types[doc.id] || qualityFor(doc);
  }
  const newer = doc.runs.forms_v2;
  if (newer) {
    const recovered = Object.keys(doc.fields).find(
      (key) =>
        newer.fields[key] === doc.fields[key] && doc.runs.improved.fields[key] !== doc.fields[key],
    );
    if (recovered) return "v2 " + labels.fields[recovered] + " 복원";
  }
  return qualityFor(doc);
}
function setGroup(key) {
  state.group = key;
  const docs = state.groups[key],
    picker = el("document-select");
  el("collection-select").value = key;
  el("collection-count").textContent = String(docs.length).padStart(2, "0");
  picker.replaceChildren(
    ...docs.map((doc) => new Option(titleFor(doc) + " · " + qualityFor(doc), doc.id)),
  );
  const cases = featured(docs);
  el("quick-cases").replaceChildren(
    ...cases.map((doc) => {
      const card = button("", "case", () => setDocument(doc));
      card.dataset.case = doc.id;
      const thumb = element("span", "thumb");
      const img = element("img");
      img.src = doc.image;
      img.alt = "";
      thumb.append(img);
      const copy = element("span", "case-copy");
      copy.append(element("strong", "", titleFor(doc)), element("small", "", caseCaption(doc)));
      card.append(thumb, copy);
      return card;
    }),
  );
  setDocument(cases[0] ?? docs[0]);
}

function photoDocument(raw, index) {
  const fields = {},
    evidence = {},
    regionRows = [],
    before = {},
    after = {};
  Object.entries(raw.fields).forEach(([key, item], i) => {
    fields[key] = item.reference;
    before[key] = item.v1;
    after[key] = item.v2;
    evidence[key] = i;
    regionRows.push({ box: item.box, text: fieldValue(key, item.reference), role: "reference" });
  });
  const runFor = (values) => ({ regions: regionRows, fields: values, evidence, warnings: [] });
  return {
    ...raw,
    title: raw.title ?? "실물 영수증 " + (raw.id?.split("-").pop() ?? index + 1),
    family: "receipt",
    image: new URL(raw.image, new URL("transfer/", location.href)).href,
    fields,
    runs: { v1: runFor(before), v2: runFor(after) },
  };
}
async function readJson(path, required = false) {
  try {
    const response = await fetch(path);
    if (!response.ok) throw Error("HTTP " + response.status);
    return await response.json();
  } catch (error) {
    if (required) throw error;
    return null;
  }
}
async function init() {
  const [base, show, external, forms, photoMetrics] = await Promise.all([
    readJson("results.json", true),
    readJson("showcase.json"),
    readJson("transfer/examples.json"),
    readJson("forms-v2.json"),
    readJson("transfer/metrics.json"),
  ]);
  state.metrics = { ...base.metrics };
  state.photoMetrics = photoMetrics?.independent;
  if (show?.documents?.length) state.groups.showcase = show.documents;
  state.groups.benchmark = base.documents;
  if (forms?.metrics && forms?.runs) {
    state.metrics.forms_v2 = forms.metrics;
    Object.values(state.groups)
      .flat()
      .forEach((doc) => {
        if (forms.runs[doc.id]) doc.runs.forms_v2 = forms.runs[doc.id];
      });
  }
  if (external?.examples?.length) {
    state.groups.transfer = external.examples.map(photoDocument);
    state.attribution = external;
  }
  const selector = el("collection-select");
  selector.replaceChildren(
    ...Object.entries(state.groups).map(
      ([key, docs]) => new Option(labels.groups[key] + " · " + docs.length, key),
    ),
  );
  selector.addEventListener("change", () => setGroup(selector.value));
  el("document-select").addEventListener("change", (e) =>
    setDocument(state.groups[state.group].find((doc) => doc.id === e.target.value)),
  );
  el("boxes-toggle").addEventListener("change", (e) => {
    el("boxes").hidden = !e.target.checked;
  });
  for (const [key, label] of Object.entries(labels.views)) {
    const tab = button(label, "", () => {
      state.view = key;
      renderContent();
      updateSelection();
    });
    tab.dataset.view = key;
    tab.append(element("span", "count"));
    el("views").append(tab);
  }
  el("zoom-out").addEventListener("click", () => changeZoom(state.zoom - 0.25));
  el("zoom-in").addEventListener("click", () => changeZoom(state.zoom + 0.25));
  el("zoom-fit").addEventListener("click", () => changeZoom(1));
  new ResizeObserver(resizePaper).observe(el("stage"));
  el("loading").hidden = true;
  el("app").hidden = false;
  setGroup(Object.keys(state.groups)[0]);
}
init().catch((error) => {
  el("app").hidden = true;
  el("loading").hidden = false;
  el("loading").replaceChildren(
    "평가 결과를 열 수 없습니다. " + error.message + " ",
    button("다시 불러오기", "", () => location.reload()),
  );
});
