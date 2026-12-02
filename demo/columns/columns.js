"use strict";

(() => {
  const study = window.COLUMN_STUDY;
  const $ = (selector) => document.querySelector(selector);
  const asset = (path) => window.columnAsset?.(path) ?? path;
  const safe = (value) =>
    String(value ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const names = { issuer: "발행처", date: "거래일자", amount: "결제금액" };
  const fields = Object.keys(names);
  const methodNames = {
    baseline: "기존 모델",
    data: "학습 데이터 확대",
    columns: "열 분리 읽기",
    both: "두 변경 결합",
  };
  const methods = Object.keys(methodNames);
  const familyNames = {
    laundry: "세탁물 접수증",
    rental: "장비 대여 계약서",
    printing: "인쇄 작업 전표",
  };
  const qualityNames = { clean: "원본", low_res: "저해상도" };
  const stateNames = { held: "보류", wrong: "오답", exact: "정답" };
  const sections = {
    diagnosis: [
      "실패 분석 · 두 열 정산서",
      '<span class="amount-title">46,315</span>원은 왜 빈칸이 됐나',
      "문자 인식은 금액을 읽었습니다. 원문과 추출 기록을 대조해 세 필드가 어디서 빠졌는지 살펴봅니다.",
    ],
    comparison: [
      "같은 문서 · 네 조건",
      "무엇을 바꾸면 다시 읽힐까",
      "원본 정산서를 고정하고 학습 데이터와 읽기 방식을 하나씩 바꿨습니다. 조건을 선택해 실제로 읽힌 영역과 반환값을 비교하세요.",
    ],
    holdout: [
      "최종 시험 · 잠근 양식",
      "처음 보는 양식에서의 결과",
      "학습과 검증에 쓰지 않은 합성 양식으로 비교했습니다. 두 열 양식의 성적, 문서별 오답과 보류, 기존 한 열 문서의 변화를 확인하세요.",
    ],
  };
  let view = "diagnosis";
  let traced = false;
  let selectedField = "amount";
  let selectedMethod = "baseline";
  let scope = "columns/2";
  let requestSerial = 0;
  let pending = false;

  function value(field, raw) {
    if (raw === null || raw === undefined) return "빈값";
    return field === "amount" && /^\d+$/.test(raw)
      ? Number(raw).toLocaleString("ko-KR") + "원"
      : String(raw);
  }
  function percent(n) {
    return (n * 100).toFixed(1) + "%";
  }
  function points(n) {
    return (n > 0 ? "+" : "") + (n * 100).toFixed(1);
  }
  function fieldRegion(field) {
    return study.case.regions.find((region) => region.field === field);
  }
  function overlap(a, b) {
    const width = Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0]));
    const height = Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
    return (width * height) / ((a[2] - a[0]) * (a[3] - a[1]));
  }
  function reading(output, field) {
    const gold = fieldRegion(field);
    return output.regions.find((region) => overlap(gold.box, region.box) > 0.5);
  }
  function position(box) {
    const [x, y, right, bottom] = box;
    return `left:${(100 * x) / study.case.width}%;top:${(100 * y) / study.case.height}%;width:${(100 * (right - x)) / study.case.width}%;height:${(100 * (bottom - y)) / study.case.height}%`;
  }
  function fieldMarkers() {
    return fields
      .map(
        (f, i) =>
          `<button type="button" class="mark ${selectedField === f ? "selected" : ""}" data-source-field="${f}" aria-label="${names[f]} 원문 근거" aria-pressed="${f === selectedField}" style="${position(fieldRegion(f).box)}"><i>${i + 1}</i></button>`,
      )
      .join("");
  }
  function renderDiagnosis(focusSelector) {
    const result = study.history;
    const panel = $("#diagnosis-panel");
    let body =
      '<div class="panel-kicker"><span>기존 모델의 판독 기록</span><span class="saved">저장된 실험</span></div>';
    if (!traced) {
      const returned = fields.filter((f) => result.fields[f] != null).length;
      const ocrLine = reading(result, "amount");
      $("#markers").innerHTML =
        `<div class="mark initial" style="${position(ocrLine.box)}" aria-hidden="true"><i>OCR</i></div>`;
      body += `<div class="verdict"><span>최종 추출 결과</span><strong>세 필드 모두 빈칸</strong></div>
        <div class="field-list">${fields.map((f) => `<div class="field-row"><span>${names[f]}</span><small>${value(f, result.fields[f])}</small></div>`).join("")}</div>
        <p class="measured">문자 인식 영역 ${result.regions.length}개 · 반환한 필드 ${returned}/3개</p>
        <button id="trace" class="button primary">빈칸의 원문 근거 보기 <span aria-hidden="true">→</span></button>`;
    } else {
      const f = selectedField,
        gold = fieldRegion(f),
        detected = reading(result, f);
      const where = {
        issuer: "왼쪽 공급자 칸",
        date: "오른쪽 거래일자 칸",
        amount: "오른쪽 아래 결제금액 줄",
      }[f];
      const reason =
        f === "amount"
          ? "소계 46,665원과 최종 결제금액 46,315원에 모두 합계 역할이 붙었습니다. 추출기는 금액 후보가 모호하다는 경고를 남기고 값을 보류했습니다."
          : `${where}을 덮는 문자 인식 영역이 없습니다. 기존 모델은 이 줄을 추출기에 전달하지 못했고, ${names[f]}를 빈값으로 남겼습니다.`;
      $("#markers").innerHTML = fieldMarkers();
      body += `<div class="trace-head"><h2>빈칸의 근거</h2></div>
        <div class="trace-tabs" aria-label="근거 필드">${fields.map((key, i) => `<button data-field="${key}" aria-pressed="${key === f}">${i + 1} ${names[key]}</button>`).join("")}</div>
        <dl class="trace-facts"><div><dt>원문</dt><dd>${safe(gold.text)}</dd></div>
        <div><dt>문자 인식</dt><dd>${detected ? safe(detected.text) : "영역 미검출"}</dd></div>
        <div><dt>영역 역할</dt><dd>${detected ? safe(detected.role) + " · 합계" : "분류할 영역 없음"}</dd></div>
        <div><dt>최종 반환</dt><dd>${safe(value(f, result.fields[f]))}</dd></div></dl>
        <p class="explanation">${reason}</p><p class="trace-source">원문 좌표 (${gold.box.join(", ")}) px</p>
        <a href="#comparison" class="button primary">이 문서의 네 조건 비교 <span aria-hidden="true">→</span></a>`;
    }
    panel.innerHTML = body;
    if (focusSelector) $(focusSelector)?.focus({ preventScroll: true });
  }
  function table(headings, rows, cls = "") {
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="${safe(headings.join(" · "))} 표"><table class="${cls}"><thead><tr>${headings.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
  }
  function resetLive() {
    requestSerial++;
    $("#live-result").replaceChildren();
    $("#rerun").disabled = pending;
  }
  function renderComparison(focus = false) {
    const selected = study.discovery[selectedMethod];
    const boxes = selected.regions
      .map((region, index) => {
        const chosen = Object.values(selected.evidence).includes(index);
        return `<div aria-hidden="true" class="mark ${chosen ? "selected" : ""}" style="${position(region.box)};pointer-events:none">${chosen ? "<i>반환</i>" : ""}</div>`;
      })
      .join("");
    const rows = methods.map((method) => {
      const output = study.discovery[method];
      return `<tr><th scope="row">${methodNames[method]}</th>${fields.map((f) => `<td class="${output.fields[f] == null ? "state-held" : ""}">${safe(value(f, output.fields[f]))}</td>`).join("")}</tr>`;
    });
    const count = fields.filter(
      (f) => selected.fields[f] === study.case.fields[f],
    ).length;
    const retrieval = fields
      .filter((f) => selected.evidence[f] != null)
      .map((f) => names[f])
      .join("·");
    const observed = fields
      .map((f) => {
        const region = reading(selected, f);
        return `<div><dt>${names[f]}</dt><dd>${region ? safe(region.text) : "영역 미검출"}${region ? ` <small>(${safe(region.role)})</small>` : ""}</dd></div>`;
      })
      .join("");
    $("#comparison-record").innerHTML =
      `<div class="comparison-layout"><figure class="document">
      <div class="figure-head"><strong>문자 인식 영역</strong><span>${methodNames[selectedMethod]}</span></div>
      <div class="mat"><div class="paper"><img src="${safe(asset("../../experiments/unseen_forms/images/new-settlement-01-clean.png"))}" width="860" height="580" alt="같은 정산서에서 선택한 조건이 읽은 영역"><div class="markers">${boxes}</div></div></div>
      <figcaption><span>점선 · OCR 영역　실선 · 반환 근거</span><span class="mono">${selected.regions.length} regions</span></figcaption></figure>
      <section class="compare-fields"><div class="sheet-head"><h2>추출값 비교</h2><span class="saved">저장된 실험</span></div>
      ${table(["조건", ...Object.values(names)], rows)}
      <div class="method-picks" aria-label="문자 인식 영역을 볼 조건">${methods.map((m) => `<button data-method="${m}" aria-pressed="${m === selectedMethod}">${methodNames[m]}</button>`).join("")}</div>
      <div class="readout"><strong>${methodNames[selectedMethod]} · 정답 ${count}/3개</strong><p>${retrieval ? `${retrieval}의 근거를 최종 반환했습니다.` : "세 필드 모두 반환 근거를 선택하지 못했습니다."}</p></div>
      <dl class="trace-facts">${observed}</dl></section></div>`;
    $("#live-panel").hidden = !(
      window.COLUMN_LIVE === true && /^https?:$/.test(location.protocol)
    );
    if (focus)
      $(`[data-method="${selectedMethod}"]`).focus({ preventScroll: true });
  }
  async function rerun() {
    if (pending) return;
    const serial = ++requestSerial;
    const method = selectedMethod,
      output = $("#live-result");
    const start = performance.now();
    pending = true;
    $("#rerun").disabled = true;
    output.textContent = `${methodNames[method]} 조건으로 서버에서 문서를 읽고 있습니다…`;
    try {
      const response = await fetch("/api/columns/read", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ method }),
      });
      if (!response.ok) throw new Error();
      const record = await response.json();
      if (
        record.method !== method ||
        !record.fields ||
        !fields.every((f) => Object.hasOwn(record.fields, f)) ||
        !Number.isFinite(record.server_ms)
      )
        throw new Error();
      if (serial !== requestSerial) return;
      output.innerHTML = `<strong>방금 실행 · ${methodNames[method]}</strong><p>${fields.map((f) => names[f] + " " + safe(value(f, record.fields[f]))).join(" · ")}</p><p>서버 처리 ${record.server_ms.toFixed(1)} ms</p>`;
      await new Promise((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(resolve)),
      );
      if (serial === requestSerial)
        output.lastElementChild.append(
          ` · 클릭부터 결과 표시까지 ${Math.round(performance.now() - start).toLocaleString("ko-KR")} ms`,
        );
    } catch {
      if (serial === requestSerial)
        output.textContent =
          "서버에서 결과를 받지 못했습니다. 다시 추론할 수 있습니다.";
    } finally {
      pending = false;
      $("#rerun").disabled = false;
    }
  }
  function metricRows(group) {
    return methods.map((m) => {
      const r = group[m];
      const total = (state) =>
        fields.reduce((n, f) => n + r.states[f][state], 0);
      return `<tr><th scope="row">${methodNames[m]}</th><td><b class="rank">${total("exact")}/${r.n * 3}</b> <span class="ratio">${percent(r.kie_em)}</span></td><td>${total("wrong")}</td><td>${total("held")}</td><td>${r.counts.whole_document_exact}/${r.n}</td><td class="rank">${percent(r.cer)}</td><td class="rank">${r.layout_f1.toFixed(3)}</td></tr>`;
    });
  }
  function metricTable(group) {
    return table(
      [
        "조건",
        "정답 필드",
        "오답",
        "보류",
        "세 필드 정답",
        "문자 오류율",
        "영역 F1",
      ],
      metricRows(group),
      "metrics-table",
    );
  }
  function metricScope() {
    const group = study.test.groups[scope];
    $("#scope-table").innerHTML = metricTable(group);
    const timing = study.timing[scope];
    const timingRows = methods.map((m) => {
      const t = timing[m];
      return `<tr><th scope="row">${methodNames[m]}</th><td>${t.n}회</td><td class="rank">${t.p50_ms.toFixed(1)} ms</td><td class="rank">${t.p95_ms.toFixed(1)} ms</td></tr>`;
    });
    $("#timing-table").innerHTML = table(
      ["조건", "실행 횟수", "중앙값", "95백분위"],
      timingRows,
    );
    for (const button of document.querySelectorAll("[data-scope]"))
      button.setAttribute("aria-pressed", button.dataset.scope === scope);
  }
  function selectedOptions(map) {
    return Object.entries(map)
      .map(([v, name]) => `<option value="${safe(v)}">${safe(name)}</option>`)
      .join("");
  }
  function documentAudit() {
    const family = $("#family-filter").value,
      quality = $("#quality-filter").value;
    const method = $("#method-filter").value,
      state = $("#state-filter").value;
    const rows = study.test.pages.filter((p) => {
      if (
        (family && family !== p.template) ||
        (quality && quality !== p.quality)
      )
        return false;
      const states = Object.values(p.methods[method].states);
      return (
        state === "any" ||
        (state === "error" && states.some((s) => s !== "exact")) ||
        (state === "perfect" && states.every((s) => s === "exact")) ||
        states.includes(state)
      );
    });
    $("#audit-count").textContent =
      `${rows.length}페이지 · ${methodNames[method]}`;
    $("#audit-rows").innerHTML =
      rows
        .map((p) => {
          const result = p.methods[method],
            file = study.testFiles[p.id];
          const wrong = fields.filter(
              (f) => result.states[f] === "wrong",
            ).length,
            held = fields.filter((f) => result.states[f] === "held").length;
          const fieldRows = fields.map(
            (f) =>
              `<tr><th scope="row">${names[f]}</th><td>${safe(value(f, p.fields[f]))}</td><td>${safe(value(f, result.fields[f]))}</td><td class="state-${result.states[f]}">${stateNames[result.states[f]]}</td><td>${safe(result.lines[f] || "선택 없음")}</td></tr>`,
          );
          const number = p.document.split("-").at(-1);
          return `<details class="audit-row"><summary><strong>${safe(file.title)} ${safe(number)} · ${qualityNames[p.quality]}</strong><small>정답 ${result.correct} · 오답 ${wrong} · 보류 ${held}</small></summary><div class="audit-detail"><p class="id-line">${safe(p.id)}</p>
        ${table(["필드", "정답값", "반환값", "판정", "선택한 OCR 근거"], fieldRows)}<a class="text-link" href="${safe(asset("../../experiments/columns/corpus/" + file.image))}">이 페이지의 원본 이미지 ↗</a></div></details>`;
        })
        .join("") ||
      '<p class="empty">이 조건에 해당하는 페이지가 없습니다.</p>';
  }
  function regressionSection() {
    const r = study.regression,
      group = r.groups.overall;
    const losses = methods
      .slice(1)
      .map((m) => {
        const lost = r.pages.flatMap((p) =>
          fields
            .filter(
              (f) =>
                p.methods.baseline.states[f] === "exact" &&
                p.methods[m].states[f] !== "exact",
            )
            .map((f) => `${p.id} · ${names[f]}`),
        );
        return `<li>${methodNames[m]} · 기존 정답에서 오답·보류로 바뀐 필드 ${lost.length}개${lost.length ? " (" + safe(lost.join(", ")) + ")" : ""}</li>`;
      })
      .join("");
    return `<section class="study-section"><div class="section-intro"><div><h2 class="section-title">기존 한 열 문서의 회귀 점검</h2><p>잠가 둔 기존 영수증과 청구서 ${group.baseline.n}페이지에 같은 네 조건을 적용했습니다.</p></div></div>
      ${metricTable(group)}<details class="regression-list"><summary>기존 정답을 잃은 필드 확인</summary><ul>${losses}</ul></details></section>`;
  }
  function renderHoldout() {
    if ($("#scope-table")) return;
    const test = study.test,
      contrast = test.paired_by_columns["2"].columns_minus_data;
    const familyGroups = Object.keys(test.groups).filter((k) =>
      k.startsWith("family/"),
    );
    const familyRows = familyGroups.map((key) => {
      const g = test.groups[key],
        f = key.split("/")[1];
      return `<tr><th scope="row">${familyNames[f] || safe(f)}</th><td>${test.pages.find((p) => p.template === f).columns}열</td><td>${g.baseline.n}</td>${methods.map((m) => `<td class="rank">${percent(g[m].kie_em)}</td>`).join("")}</tr>`;
    });
    const ci = contrast.ci95;
    const observed =
      ci[0] > 0
        ? "두 열 양식에서 열 분리 읽기의 필드 정답률이 학습 데이터만 확대한 조건보다 높았습니다."
        : ci[1] < 0
          ? "두 열 양식에서 학습 데이터만 확대한 조건의 필드 정답률이 열 분리 읽기보다 높았습니다."
          : "두 조건의 필드 정답률 차이에 대한 구간은 0을 포함합니다.";
    const scopes = {
      "columns/2": `새 두 열 · ${test.groups["columns/2"].baseline.n}페이지`,
      "columns/1": `새 한 열 · ${test.groups["columns/1"].baseline.n}페이지`,
      overall: `시험 전체 · ${test.groups.overall.baseline.n}페이지`,
    };
    const clusterCount = new Set(
      test.pages.filter((p) => p.columns === 2).map((p) => p.document),
    ).size;
    $("#holdout-record").innerHTML =
      `<div class="finding"><div class="finding-number"><small>열 분리 − 데이터 확대</small><b>${points(contrast.delta)}<small> %p</small></b></div>
      <div class="finding-body"><strong>${observed}</strong><p>95% 구간 ${points(ci[0])} ~ ${points(ci[1])}%p · 거래 ${clusterCount}건</p><small>새 두 열 양식 안에서 거래 단위로 짝지어 재표집한 결과입니다.</small></div></div>
      <section class="study-section"><div class="section-intro"><div><h2 class="section-title">네 조건의 최종 성적</h2><p>한 페이지에 발행처·거래일자·결제금액 세 필드가 있습니다. 보류한 필드도 전체 필드 수에 포함합니다.</p></div><span class="saved">저장된 실험</span></div>
      <div class="scope-picks" aria-label="시험 집계 범위">${Object.entries(
        scopes,
      )
        .map(([s, n]) => `<button data-scope="${s}">${n}</button>`)
        .join("")}</div>
      <div id="scope-table"></div><p class="metrics-note">문자 오류율은 낮을수록, 역할을 포함한 영역 F1은 높을수록 좋습니다. 세 필드 정답은 한 장에서 세 값이 모두 일치한 페이지 수입니다.</p>
      <details class="timing-details"><summary>같은 시험 범위의 CPU 처리 시간</summary><p>모델을 메모리에 올린 뒤 한 번에 한 장씩 처리했습니다. 이미지 파일을 여는 시점부터 문자 인식, 영역 분류, 필드 추출까지 측정했습니다. 화면 표시와 통신 시간은 제외했습니다.</p><div id="timing-table"></div></details></section>
      <section class="study-section"><div class="section-intro"><div><h2 class="section-title">양식별 필드 정답률</h2><p>각 거래의 원본과 저해상도 사본을 함께 평가했습니다.</p></div></div>${table(["양식", "구조", "페이지", ...Object.values(methodNames)], familyRows, "metrics-table")}</section>
      <section class="study-section"><div class="section-intro"><div><h2 class="section-title">문서별 판정 열람</h2><p>페이지를 펼치면 정답과 반환값, 모델이 선택한 원문을 직접 대조할 수 있습니다.</p></div></div>
      <div class="filters"><label>양식<select id="family-filter">${selectedOptions({ "": "모든 양식", ...familyNames })}</select></label><label>화질<select id="quality-filter">${selectedOptions({ "": "모든 화질", ...qualityNames })}</select></label>
      <label>실험 조건<select id="method-filter">${selectedOptions(methodNames)}</select></label><label>페이지 판정<select id="state-filter">${selectedOptions({ error: "오답·보류 있음", wrong: "오답 있음", held: "보류 있음", perfect: "세 필드 모두 정답", any: "모든 페이지" })}</select></label></div>
      <p id="audit-count" class="audit-count" role="status"></p><div id="audit-rows"></div></section>
      ${regressionSection()}`;
    $("#method-filter").value = "both";
    metricScope();
    documentAudit();
  }
  function navigate(initial = false) {
    const id = location.hash.slice(1);
    if (id === "main") return;
    view = Object.hasOwn(sections, id) ? id : "diagnosis";
    const [chapter, title, deck] = sections[view];
    $("#chapter").textContent = chapter;
    $("#headline").innerHTML = title;
    $("#deck").textContent = deck;
    document.title = $("#headline").textContent + " · 문서렌즈";
    for (const key of Object.keys(sections)) {
      $("#" + key + "-view").hidden = key !== view;
      const link = document.querySelector(`nav a[href="#${key}"]`);
      if (key === view) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    resetLive();
    if (view === "diagnosis") renderDiagnosis();
    if (view === "comparison") renderComparison();
    if (view === "holdout") renderHoldout();
    if (!initial) {
      window.scrollTo(0, 0);
      $("#main").focus({ preventScroll: true });
    }
  }
  document.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.id === "enlarge") {
      $("#zoom-dialog").showModal();
    } else if (button.id === "trace") {
      traced = true;
      renderDiagnosis('[data-field="amount"]');
    } else if (button.dataset.field || button.dataset.sourceField) {
      selectedField = button.dataset.field || button.dataset.sourceField;
      renderDiagnosis(
        `[${button.dataset.field ? "data-field" : "data-source-field"}="${selectedField}"]`,
      );
    } else if (button.dataset.method) {
      selectedMethod = button.dataset.method;
      resetLive();
      renderComparison(true);
    } else if (button.dataset.scope) {
      scope = button.dataset.scope;
      metricScope();
    } else if (button.id === "rerun") rerun();
  });
  document.addEventListener("change", (event) => {
    if (event.target.matches(".filters select")) documentAudit();
  });
  window.addEventListener("hashchange", () => navigate());
  navigate(true);
})();
