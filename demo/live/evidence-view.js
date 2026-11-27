// Display transforms never alter the raw OCR regions or the exported JSON.
const $ = (id) => document.getElementById(id);
const roleNames = {
  title: "제목",
  field: "기본 정보",
  item: "품목",
  total: "합계",
};
const fieldNames = { amount: "최종 결제액", issuer: "발행처", date: "거래일" };
const won = (value) => BigInt(value).toLocaleString("ko-KR") + "원";

function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}

export function uprightBox([l, t, r, b], w, h, angle) {
  if (angle === 90) return [t, w - r, b, w - l];
  if (angle === 180) return [w - r, h - b, w - l, h - t];
  if (angle === 270) return [h - b, l, h - t, r];
  return [l, t, r, b];
}

export function mountOriginal(width, height, angle = 0) {
  const sideways = angle % 180 !== 0,
    viewW = sideways ? height : width,
    viewH = sideways ? width : height;
  const figure = $("figure"),
    image = $("source-image");
  figure.style.aspectRatio = viewW + " / " + viewH;
  figure.style.setProperty("--source-width", viewW + "px");
  figure.style.setProperty(
    "--fit-width",
    Math.min(viewW, Math.round((565 * viewW) / viewH)) + "px",
  );
  figure.style.setProperty("--page-aspect", String(viewW / viewH));
  const transform = {
    0: "none",
    90: "rotate(-90deg) translateX(-100%)",
    180: "rotate(180deg) translate(-100%, -100%)",
    270: "rotate(90deg) translateY(-100%)",
  };
  Object.assign(image.style, {
    position: "absolute",
    left: "0",
    top: "0",
    width: (100 * width) / viewW + "%",
    height: (100 * height) / viewH + "%",
    maxWidth: "none",
    maxHeight: "none",
    transformOrigin: "0 0",
    transform: transform[angle],
  });
  return [viewW, viewH];
}

export function warningLabel(code) {
  if (code === "no_text_detected")
    return "글자를 읽지 못했습니다. 선명한 한 페이지를 선택하세요.";
  if (code === "amount_item_sum_mismatch")
    return "인식한 품목 금액의 합과 인쇄된 합계가 다릅니다.";
  for (const [key, label] of Object.entries(fieldNames)) {
    if (code === "competing_" + key)
      return label + " 후보가 여러 개여서 우선순위로 선택했습니다.";
    if (code === "missing_" + key)
      return label + "의 형식과 문맥에 맞는 값을 찾지 못했습니다.";
    if (code === "ambiguous_" + key)
      return label + " 후보가 같은 우선순위로 충돌해 값을 보류했습니다.";
    if (code === "role_fallback_" + key)
      return label + "은 줄 위치와 값 형식으로 추정했습니다.";
    if (code === "low_confidence_" + key)
      return label + " 근거 줄의 OCR 신뢰도가 낮습니다.";
  }
  return code;
}

function moneyIn(text) {
  const match = /(\d{1,3}(?:[,\.]\d{3})+|\d+)\s*원?\s*$/.exec(
    text.normalize("NFKC").trim(),
  );
  return match ? BigInt(match[1].replace(/[,.]/g, "")).toString() : null;
}

function discountBreakdown(result) {
  const chosen = result.evidence.amount;
  if (chosen == null || result.fields.amount == null) return null;
  const final = result.regions[chosen];
  if (
    !/(?:최종|실)결제/.test(final.text.replace(/\s/g, "")) ||
    moneyIn(final.text) !== result.fields.amount
  )
    return null;
  function unique(prefix) {
    const matches = result.regions
      .map((r, i) => ({
        i,
        value: moneyIn(r.text),
        text: r.text.replace(/\s/g, ""),
      }))
      .filter((r) => prefix.test(r.text) && r.value !== null);
    return matches.length && new Set(matches.map((r) => r.value)).size === 1
      ? matches[0]
      : null;
  }
  const sub = unique(/^소계/),
    off = unique(/^(?:행사)?할인/);
  if (
    !sub ||
    !off ||
    BigInt(sub.value) - BigInt(off.value) !== BigInt(result.fields.amount)
  )
    return null;
  return [
    { label: "소계", ...sub },
    { label: "할인", ...off },
    { label: "최종 결제", value: result.fields.amount, i: chosen },
  ];
}

export function createReviewView() {
  let result = null,
    selectedLine = null,
    selectedField = null;
  const original = $("source-image"),
    regionBoxes = $("boxes");
  function setZoom(native) {
    const surface = $("surface");
    surface.classList.toggle("pixel", native);
    $("zoom-fit").setAttribute("aria-pressed", String(!native));
    $("zoom-pixel").setAttribute("aria-pressed", String(native));
    if (selectedLine !== null) reveal(selectedLine, false);
    else surface.scrollTo(0, 0);
  }
  function reveal(i, viewport) {
    const mark = regionBoxes.querySelector('[data-line="' + i + '"]');
    if (!mark) return;
    const surface = $("surface"),
      a = mark.getBoundingClientRect(),
      b = surface.getBoundingClientRect();
    if (
      a.left < b.left + 3 ||
      a.right > b.right - 3 ||
      a.top < b.top + 3 ||
      a.bottom > b.bottom - 3
    ) {
      surface.scrollBy({
        left: a.left - b.left + (a.width - surface.clientWidth) / 2,
        top: a.top - b.top + (a.height - surface.clientHeight) / 2,
        behavior: "instant",
      });
    }
    if (!viewport) return;
    const visibleMark = mark.getBoundingClientRect(),
      crop = $("crop-frame").getBoundingClientRect();
    const field = $("values").querySelector("button.selected")?.getBoundingClientRect();
    const top = Math.min(visibleMark.top, crop.top, field?.top ?? visibleMark.top) - 10,
      bottom = Math.max(visibleMark.bottom, crop.bottom, field?.bottom ?? visibleMark.bottom) + 10;
    if (bottom - top <= innerHeight && (bottom > innerHeight || top < 0)) {
      window.scrollBy({
        top: bottom > innerHeight ? bottom - innerHeight : top,
        behavior: "instant",
      });
    } else if (crop.top < 0 || crop.bottom > innerHeight)
      $("crop-frame").scrollIntoView({
        block: "nearest",
        behavior: "instant",
      });
  }
  function cropLine(i) {
    const r = result.regions[i];
    const [x, y, right, bottom] = r.box;
    const pad = Math.max(
      3,
      Math.min(12, Math.round(Math.min(right - x, bottom - y) * 0.12)),
    );
    const l = Math.max(0, x - pad),
      t = Math.max(0, y - pad);
    const w = Math.min(result.width, right + pad) - l,
      h = Math.min(result.height, bottom + pad) - t;
    const angle = result.photo?.rotation_ccw || 0,
      sideways = angle % 180 !== 0;
    const scale = Math.min(2, 1200 / Math.max(w, h));
    const crop = $("crop");
    crop.width = Math.max(1, Math.round((sideways ? h : w) * scale));
    crop.height = Math.max(1, Math.round((sideways ? w : h) * scale));
    const ctx = crop.getContext("2d");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, crop.width, crop.height);
    ctx.translate(crop.width / 2, crop.height / 2);
    ctx.rotate((-angle * Math.PI) / 180);
    ctx.drawImage(
      original,
      l,
      t,
      w,
      h,
      (-w * scale) / 2,
      (-h * scale) / 2,
      w * scale,
      h * scale,
    );
    $("crop-frame").hidden = false;
    $("evidence-number").textContent =
      i + 1 + " / " + result.regions.length + "줄";
    $("evidence-text").textContent = r.text;
    $("evidence-meta").textContent =
      roleNames[r.role] +
      " · OCR 신뢰도 " +
      Math.round(r.confidence * 100) +
      "% · 원본 " +
      (right - x) +
      " × " +
      (bottom - y) +
      " px";
  }
  function clearSource() {
    selectedLine = null;
    $("crop").width = $("crop").height = 1;
    $("crop-frame").hidden = true;
    ["evidence-text", "evidence-meta", "evidence-number"].forEach(
      (id) => ($(id).textContent = ""),
    );
  }
  function markSelection() {
    for (const button of document.querySelectorAll(
      "#values button[data-field]",
    )) {
      const active = button.dataset.field === selectedField;
      button.classList.toggle("selected", active);
      button.setAttribute("aria-pressed", String(active));
    }
    for (const button of document.querySelectorAll(
      "#boxes [data-line],#lines [data-line],#evidence-reason [data-line],#amount-explanation [data-line]",
    )) {
      const active =
        selectedLine !== null && Number(button.dataset.line) === selectedLine;
      button.classList.toggle("selected", active);
      button.setAttribute("aria-pressed", String(active));
    }
  }
  function inspect(i, field, fromUser, reason) {
    selectedField = field;
    selectedLine = i;
    $("evidence-panel").hidden = false;
    if (reason != null) $("evidence-reason").textContent = reason;
    cropLine(i);
    markSelection();
    reveal(i, fromUser);
  }
  function watchLine(i, text, cls, action) {
    const button = node("button", text, cls);
    button.type = "button";
    button.dataset.line = String(i);
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", action);
    return button;
  }
  function inspectAny(i) {
    const field = Object.keys(fieldNames).find(
      (key) => result.evidence[key] === i,
    );
    if (field) selectField(field, true);
    else {
      $("amount-explanation").hidden = true;
      inspect(i, null, true, "OCR이 인식한 줄입니다.");
    }
  }
  function showAmountBreakdown() {
    const panel = $("amount-explanation");
    panel.replaceChildren();
    panel.hidden = true;
    if (selectedField !== "amount") return;
    const parts = discountBreakdown(result);
    if (!parts) return;
    panel.append(node("h3", "금액 줄 비교"));
    const eq = node("div", null, "calculation");
    for (const part of parts) {
      const item = watchLine(part.i, null, "calculation-part", () =>
        inspect(
          part.i,
          "amount",
          true,
          part.i === result.evidence.amount
            ? "‘최종결제’ 뒤에 인쇄된 금액을 선택했습니다."
            : part.label +
                "은 최종 결제액 후보에서 제외한 줄입니다. 선택된 값은 " +
                won(result.fields.amount) +
                "입니다.",
        ),
      );
      const accepted = part.i === result.evidence.amount;
      item.setAttribute("aria-label", part.label + " " + won(part.value) + " 원문 보기");
      item.append(node("small", part.label), node("strong", accepted ? "채택한 줄 ↗" : won(part.value)));
      eq.append(item);
    }
    panel.append(eq);
    panel.hidden = false;
  }
  function selectField(field, fromUser = false) {
    selectedField = field;
    clearSource();
    const reason = $("evidence-reason");
    reason.replaceChildren();
    $("evidence-panel").hidden = false;
    showAmountBreakdown();
    const chosen = result.evidence[field];
    if (chosen != null) {
      const issue = result.warnings.find((code) => code.endsWith("_" + field));
      const rationale =
        field === "amount" && !$("amount-explanation").hidden
          ? "소계와 할인 줄을 제외하고 ‘최종결제’ 뒤에 인쇄된 금액을 선택했습니다."
          : "";
      inspect(
        chosen,
        field,
        fromUser,
        [rationale, issue ? warningLabel(issue) : ""].filter(Boolean).join(" "),
      );
      return;
    }
    const ambiguous = result.warnings.includes("ambiguous_" + field);
    reason.append(
      node(
        "p",
        ambiguous
          ? warningLabel("ambiguous_" + field)
          : warningLabel("missing_" + field),
      ),
    );
    if (ambiguous && field === "amount") {
      // Only expose directly labelled observed amounts; no candidate becomes the output.
      const options = result.regions
        .map((r, i) => ({
          i,
          value: moneyIn(r.text),
          text: r.text.replace(/\s/g, ""),
        }))
        .filter(
          (o) =>
            o.value !== null && /^(?:최종결제|결제금액|합계|총액)/.test(o.text),
        );
      if (new Set(options.map((o) => o.value)).size > 1) {
        const buttons = node("div", null, "candidate-options");
        for (const o of options)
          buttons.append(
            watchLine(
              o.i,
              won(o.value) + " · " + (o.i + 1) + "줄",
              "candidate",
              () => inspect(o.i, field, true, null),
            ),
          );
        reason.append(buttons);
      }
    }
    if (!ambiguous)
      reason.append(
        node(
          "p",
          "전체 OCR 줄을 열어 원본에 해당 값이 인쇄되어 있는지 확인하세요.",
        ),
      );
    markSelection();
    if (fromUser)
      reason.scrollIntoView({ block: "nearest", behavior: "instant" });
  }
  function clear() {
    result = null;
    selectedField = null;
    clearSource();
    setZoom(false);
    [
      "values",
      "lines",
      "boxes",
      "warnings",
      "evidence-reason",
      "amount-explanation",
    ].forEach((id) => $(id).replaceChildren());
    [
      "detail",
      "warnings",
      "resultfoot",
      "evidence-panel",
      "amount-explanation",
    ].forEach((id) => ($(id).hidden = true));
    $("detail").open = false;
  }
  function render(data, initialField = "amount") {
    clear();
    result = data;
    const angle = data.photo?.rotation_ccw || 0,
      [viewW, viewH] = mountOriginal(data.width, data.height, angle);
    for (const [field, label] of Object.entries(fieldNames)) {
      const val = data.fields[field],
        i = data.evidence[field],
        row = node("button", null, "row evidence");
      row.type = "button";
      row.dataset.field = field;
      if (i != null) row.dataset.line = String(i);
      const value = node("strong", val == null ? "확인 필요" : val, val == null ? "value empty" : "value");
      if (field === "amount" && val != null) {
        value.textContent = BigInt(val).toLocaleString("ko-KR");
        value.append(node("span", "원", "currency"));
      }
      row.append(
        node("small", label),
        value,
        node(
          "span",
          i != null
            ? "근거 " + (i + 1) + "줄"
            : data.warnings.includes("ambiguous_" + field)
              ? "후보 충돌"
              : "미검출",
          "row-state",
        ),
      );
      row.addEventListener("click", () => selectField(field, true));
      $("values").append(row);
    }
    for (const [i, r] of data.regions.entries()) {
      const item = node("li"),
        button = watchLine(i, r.text, "line", () => inspectAny(i));
      button.append(
        node(
          "small",
          roleNames[r.role] + " · OCR " + Math.round(r.confidence * 100) + "%",
        ),
      );
      item.append(button);
      $("lines").append(item);
      const box = watchLine(i, "", "source-box", () => inspectAny(i));
      box.title = r.text;
      box.dataset.position = String(i + 1).padStart(2, "0");
      box.setAttribute("aria-label", i + 1 + "줄 " + r.text);
      const [l, t, right, b] = uprightBox(
        r.box,
        data.width,
        data.height,
        angle,
      );
      Object.assign(box.style, {
        left: (100 * l) / viewW + "%",
        top: (100 * t) / viewH + "%",
        width: (100 * (right - l)) / viewW + "%",
        height: (100 * (b - t)) / viewH + "%",
      });
      regionBoxes.append(box);
    }
    $("detail").hidden = !data.regions.length;
    $("count").textContent = data.regions.length + "개";
    $("resultfoot").hidden = false;
    if (data.warnings.length) {
      const list = node("ul");
      for (const warning of data.warnings)
        list.append(node("li", warningLabel(warning)));
      $("warnings").append(list);
      $("warnings").hidden = false;
    }
    selectField(
      Object.hasOwn(fieldNames, initialField) ? initialField : "amount",
    );
  }
  return { clear, render, setZoom };
}
