import { classify, fieldsFrom, LABELS, readTsv } from "./pipeline.js";

const $ = (s) => document.querySelector(s);
const roleName = {
  title: "제목",
  field: "기본 정보",
  item: "품목",
  total: "합계",
};
const VENDOR = new URL("./vendor/", import.meta.url).href;
const canvas = $("#canvas"),
  ctx = canvas.getContext("2d", { willReadFrequently: true });
let busy = false,
  current = null,
  modelPromise = null;
const scriptLoads = new Map();

function deadline(promise, ms, message) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(message)), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

function element(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function loadScript(name) {
  if (!scriptLoads.has(name)) {
    scriptLoads.set(
      name,
      new Promise((resolve, reject) => {
        const tag = document.createElement("script");
        tag.src = VENDOR + name;
        tag.onload = resolve;
        tag.onerror = () => {
          scriptLoads.delete(name);
          tag.remove();
          reject(
            new Error(
              "분석 엔진을 불러오지 못했습니다. 연결을 확인하고 다시 시도하세요.",
            ),
          );
        };
        document.head.append(tag);
      }),
    );
  }
  return scriptLoads.get(name);
}
async function loadModel() {
  await loadScript("ort.wasm.min.js");
  const response = await fetch(VENDOR + "ort-wasm-simd.wasm.gz");
  if (!response.ok) throw new Error("줄 분류 엔진을 읽을 수 없습니다.");
  const bytes = new Uint8Array(await response.arrayBuffer());
  const raw =
    bytes[0] === 31 && bytes[1] === 139
      ? await new Response(
          new Blob([bytes])
            .stream()
            .pipeThrough(new DecompressionStream("gzip")),
        ).arrayBuffer()
      : bytes;
  const wasmUrl = URL.createObjectURL(
    new Blob([raw], { type: "application/wasm" }),
  );
  try {
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.simd = true;
    ort.env.wasm.wasmPaths = { "ort-wasm-simd.wasm": wasmUrl };
    return await ort.InferenceSession.create(VENDOR + "layout.onnx", {
      executionProviders: ["wasm"],
    });
  } finally {
    URL.revokeObjectURL(wasmUrl);
  }
}
function model() {
  if (!modelPromise)
    modelPromise = loadModel().catch((e) => {
      modelPromise = null;
      throw e;
    });
  return modelPromise;
}

function imageSize(data) {
  const v = new DataView(data),
    n = v.byteLength;
  if (
    n >= 24 &&
    v.getUint32(0) === 0x89504e47 &&
    v.getUint32(4) === 0x0d0a1a0a &&
    v.getUint32(12) === 0x49484452
  )
    return [v.getUint32(16), v.getUint32(20)];
  if (n >= 4 && v.getUint16(0) === 0xffd8) {
    let i = 2;
    while (i + 4 < n && v.getUint8(i) === 255) {
      while (i < n && v.getUint8(i) === 255) i++;
      if (i + 2 > n) break;
      const marker = v.getUint8(i++);
      if (marker === 0xda || marker === 0xd9) break;
      if (marker === 1 || (marker >= 0xd0 && marker <= 0xd7)) continue;
      if (i + 2 > n) break;
      const len = v.getUint16(i);
      if (len < 2 || i + len > n) break;
      if (
        [
          0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd,
          0xce, 0xcf,
        ].includes(marker) &&
        len >= 7
      )
        return [v.getUint16(i + 5), v.getUint16(i + 3)];
      i += len;
    }
  }
  throw new Error("PNG나 JPEG 원본을 선택하세요. 파일을 읽을 수 없습니다.");
}
function validateSize(width, height, photo) {
  if (photo) {
    if (
      !width ||
      !height ||
      width * height > 24000000 ||
      Math.max(width, height) > 8192
    )
      throw new Error("사진은 2,400만 화소, 긴 변 8,192px 이하로 선택하세요.");
    return;
  }
  if (
    !width ||
    !height ||
    width * height > 6000000 ||
    Math.max(width, height) > 6000
  )
    throw new Error(
      "600만 화소 이하, 긴 변 6,000px 이하 이미지로 다시 선택하세요.",
    );
}

const original = $("#source-image");
let imageUrl = null;
let selectedLine = null;

function setZoom(native) {
  const surface = $("#surface");
  surface.classList.toggle("pixel", native);
  $("#zoom-fit").setAttribute("aria-pressed", String(!native));
  $("#zoom-pixel").setAttribute("aria-pressed", String(native));
  if (native && selectedLine !== null) centerLine(selectedLine);
  else surface.scrollTo(0, 0);
}

function centerLine(i) {
  const surface = $("#surface");
  const box = $("#boxes").querySelector('[data-line="' + i + '"]');
  if (!box) return;
  const mark = box.getBoundingClientRect(),
    pane = surface.getBoundingClientRect();
  surface.scrollBy({
    left: mark.left - pane.left + (mark.width - surface.clientWidth) / 2,
    top: mark.top - pane.top + (mark.height - surface.clientHeight) / 2,
    behavior: "instant",
  });
}

function renderEvidence(i) {
  const region = current.regions[i];
  const [x, y, right, bottom] = region.box;
  const pad = Math.max(
    3,
    Math.min(12, Math.round(Math.min(right - x, bottom - y) * 0.12)),
  );
  const left = Math.max(0, x - pad),
    top = Math.max(0, y - pad);
  const width = Math.min(current.width, right + pad) - left;
  const height = Math.min(current.height, bottom + pad) - top;
  const rotation = current.photo?.rotation_ccw || 0;
  const sideways = rotation % 180 !== 0;
  const scale = Math.min(2, 1200 / Math.max(width, height));
  const view = $("#crop");
  view.width = Math.max(1, Math.round((sideways ? height : width) * scale));
  view.height = Math.max(1, Math.round((sideways ? width : height) * scale));
  const cropContext = view.getContext("2d");
  cropContext.fillStyle = "white";
  cropContext.fillRect(0, 0, view.width, view.height);
  cropContext.translate(view.width / 2, view.height / 2);
  cropContext.rotate((-rotation * Math.PI) / 180);
  cropContext.drawImage(
    original,
    left,
    top,
    width,
    height,
    (-width * scale) / 2,
    (-height * scale) / 2,
    width * scale,
    height * scale,
  );
  $("#evidence-panel").hidden = false;
  $("#evidence-number").textContent =
    i + 1 + " / " + current.regions.length + "줄";
  $("#evidence-text").textContent = region.text;
  $("#evidence-meta").textContent =
    roleName[region.role] +
    " · OCR 신뢰도 " +
    Math.round(region.confidence * 100) +
    "% · 원본 " +
    (right - x) +
    " × " +
    (bottom - y) +
    " px";
}

function focusLine(i, fromClick = false) {
  if (!current?.regions[i]) return;
  selectedLine = i;
  for (const button of document.querySelectorAll("[data-line]")) {
    const selected = Number(button.dataset.line) === i;
    button.classList.toggle("selected", selected);
    button.setAttribute("aria-pressed", String(selected));
  }
  renderEvidence(i);
  if ($("#surface").classList.contains("pixel")) centerLine(i);
  if (fromClick && window.matchMedia("(max-width:720px)").matches) {
    $("#evidence-panel").scrollIntoView({
      block: "nearest",
      behavior: "instant",
    });
  }
}
function lineButton(i, text, cls) {
  const button = element("button", text, cls);
  button.type = "button";
  button.dataset.line = i;
  button.setAttribute("aria-pressed", "false");
  button.addEventListener("click", () => focusLine(i, true));
  return button;
}
function warningLabel(code) {
  if (code === "no_text_detected")
    return "읽을 수 있는 글자가 없습니다. 문서를 밝고 선명하게 다시 촬영해 주세요.";
  if (code === "amount_item_sum_mismatch")
    return "인식한 품목 금액의 합이 합계와 다릅니다.";
  for (const [key, label] of Object.entries(LABELS)) {
    if (code === "competing_" + key)
      return label + " 후보가 여러 개입니다. 원문의 숫자와 비교하세요.";
    if (code === "missing_" + key) return label + " 값을 찾지 못했습니다.";
    if (code === "ambiguous_" + key)
      return label + " 후보가 둘 이상이라 값을 보류했습니다.";
    if (code === "role_fallback_" + key)
      return label + " 위치와 값의 형식으로 추정했습니다. 원문을 확인하세요.";
    if (code === "low_confidence_" + key)
      return label + " 줄의 OCR 신뢰도가 낮습니다.";
  }
  return code;
}
function results(result) {
  $("#values").replaceChildren();
  for (const [field, label] of Object.entries(LABELS)) {
    const row = element("div", null, "row"),
      value = result?.fields[field];
    row.append(element("small", label));
    let shown = value ?? (result ? "확인 필요" : "—");
    if (field === "amount" && value != null)
      shown = BigInt(value).toLocaleString("ko-KR") + "원";
    const strong = element(
      "strong",
      shown,
      value == null ? "value empty" : "value",
    );
    strong.dataset.field = field;
    row.append(strong);
    const i = result?.evidence[field];
    if (i != null) {
      const button = lineButton(
        i,
        "원본 " + (i + 1) + "줄 보기 ↗",
        "evidence",
      );
      button.setAttribute(
        "aria-label",
        label + " 근거 보기 · " + result.regions[i].text,
      );
      row.append(button);
    }
    $("#values").append(row);
  }
  $("#lines").replaceChildren();
  $("#boxes").replaceChildren();
  $("#warnings").replaceChildren();
  $("#detail").hidden = !result?.regions.length;
  $("#detail").open = false;
  $("#resultfoot").hidden = !result;
  $("#warnings").hidden = !result?.warnings.length;
  $("#evidence-panel").hidden = true;
  if (!result) return;
  $("#count").textContent = result.regions.length + "개";
  for (const [i, r] of result.regions.entries()) {
    const item = element("li"),
      button = lineButton(i, r.text);
    button.append(
      element(
        "small",
        roleName[r.role] +
          " · OCR 신뢰도 " +
          Math.round(r.confidence * 100) +
          "%",
      ),
    );
    item.append(button);
    $("#lines").append(item);
    const box = lineButton(i, "");
    box.setAttribute("aria-label", i + 1 + "줄 " + r.text);
    box.title = r.text;
    const [l, t, rr, b] = r.box;
    Object.assign(box.style, {
      left: (l / result.width) * 100 + "%",
      top: (t / result.height) * 100 + "%",
      width: ((rr - l) / result.width) * 100 + "%",
      height: ((b - t) / result.height) * 100 + "%",
    });
    $("#boxes").append(box);
  }
  if (result.warnings.length) {
    const list = element("ul");
    for (const warning of result.warnings)
      list.append(element("li", warningLabel(warning)));
    $("#warnings").append(element("b", "원문 확인"), list);
  }
  const first =
    result.evidence.amount ??
    result.evidence.date ??
    result.evidence.issuer ??
    (result.regions.length ? 0 : null);
  if (first !== null) focusLine(first);
}
function status(text, badge, percent) {
  document.body.dataset.phase =
    badge === "실행 오류"
      ? "error"
      : badge === "분석 완료"
        ? "ready"
        : percent == null
          ? "idle"
          : "working";
  $("#status").textContent = text;
  $("#badge").textContent = badge;
  $("#progress").hidden = percent == null;
  if (percent != null) $("#progress").value = percent;
}
function clear() {
  current = null;
  selectedLine = null;
  results(null);
  canvas.width = canvas.height = 1;
  $("#preview").hidden = true;
  original.removeAttribute("src");
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageUrl = null;
  $("#crop").width = $("#crop").height = 1;
  $("#evidence-text").textContent =
    $("#evidence-meta").textContent =
    $("#evidence-number").textContent =
      "";
  setZoom(false);
  $("#filename").textContent = "";
  $("#file").value = "";
  $("#status").className = "";
  status("파일을 선택하면 분석을 시작합니다.", "입력 대기");
}
async function run(getFile) {
  if (busy) return;
  clear();
  busy = true;
  $("#example").disabled = $("#file").disabled = true;
  const photo = $('input[name="mode"]:checked').value === "photo";
  $("#mode").disabled = true;
  let worker,
    active = true,
    photoStep = "",
    photoPercent = 10,
    originalWidth,
    originalHeight;
  try {
    status("이미지 형식과 크기를 확인하고 있습니다.", "준비 중", 1);
    const file = await getFile();
    if (file.size > 8000000)
      throw new Error("8 MB 이하의 이미지를 선택하세요.");
    validateSize(...imageSize(await file.arrayBuffer()), photo);
    const bitmap = await createImageBitmap(file, {
      imageOrientation: "from-image",
    });
    try {
      validateSize(bitmap.width, bitmap.height, photo);
      originalWidth = bitmap.width;
      originalHeight = bitmap.height;
      const scale = photo
        ? Math.min(1, Math.sqrt(6000000 / (bitmap.width * bitmap.height)))
        : 1;
      canvas.width = Math.round(bitmap.width * scale);
      canvas.height = Math.round(bitmap.height * scale);
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    } finally {
      bitmap.close();
    }
    imageUrl = URL.createObjectURL(file);
    original.src = imageUrl;
    await original.decode();
    $("#figure").style.setProperty("--source-width", originalWidth + "px");
    $("#figure").style.setProperty(
      "--fit-width",
      Math.max(
        1,
        Math.min(
          originalWidth,
          Math.round((565 * originalWidth) / originalHeight),
        ),
      ) + "px",
    );
    $("#dimensions").textContent =
      originalWidth + " × " + originalHeight + " px";
    $("#filename").textContent = file.name;
    $("#preview").hidden = false;
    if (!window.WebAssembly || !window.DecompressionStream)
      throw new Error(
        "최신 Chrome, Edge, Safari 또는 Firefox에서 열어 주세요.",
      );
    status("한국어 OCR 엔진을 준비하고 있습니다.", "모델 준비", 8);
    await loadScript("tesseract.min.js");
    const initializing = Tesseract.createWorker("kor", 1, {
      workerPath: VENDOR + "worker.min.js",
      workerBlobURL: false,
      corePath: VENDOR + "tesseract-core-simd-lstm.wasm.js",
      langPath: VENDOR,
      cacheMethod: "none",
      errorHandler: () => {},
      logger: (m) => {
        if (active && m.status === "recognizing text") {
          if (photo)
            status(
              photoStep,
              "사진 OCR",
              photoPercent + Math.round(m.progress * 7),
            );
          else
            status(
              "한국어 글자와 줄 위치를 읽고 있습니다.",
              "문자 인식",
              20 + Math.round(m.progress * 55),
            );
        }
      },
    }).then((created) => {
      if (!active) {
        created.terminate();
        throw new Error("이미지 분석을 중단했습니다.");
      }
      return created;
    });
    worker = await deadline(
      initializing,
      90000,
      "OCR 엔진 준비가 지연됐습니다. 다시 시도하세요.",
    );
    const start = performance.now();
    let regions, extracted, layout;
    if (photo) {
      const { readPhoto } = await import("./photo.js");
      extracted = await deadline(
        readPhoto(canvas, worker, (label, p) => {
          photoStep = label;
          photoPercent = p;
          status(label, "사진 OCR", p);
        }),
        240000,
        "사진 분석이 4분을 초과했습니다. 필요한 부분을 잘라 다시 시도하세요.",
      );
      layout = extracted.layout;
      delete extracted.layout;
      regions = extracted.regions;
    } else {
      await worker.setParameters({ tessedit_pageseg_mode: "6" });
      const { data } = await deadline(
        worker.recognize(canvas, {}, { text: true, tsv: true }),
        90000,
        "OCR이 90초를 초과했습니다. 필요한 부분을 잘라 다시 선택하세요.",
      );
      regions = readTsv(data.tsv, data.text, canvas.width, canvas.height);
    }
    const ocrMs = performance.now() - start;
    await worker.terminate();
    worker = null;
    if (regions.length > 320)
      throw new Error(
        "읽힌 줄이 320개를 넘습니다. 한 페이지의 필요한 부분을 잘라 다시 선택하세요.",
      );
    status("줄 역할과 필드별 근거를 확인하고 있습니다.", "줄 분류", 82);
    let modelMs = 0;
    if (regions.length) {
      const session = await model(),
        src = layout?.canvas || canvas,
        inputRegions = layout?.regions || regions;
      const pixels = src
          .getContext("2d")
          .getImageData(0, 0, src.width, src.height),
        t = performance.now();
      await classify(session, pixels, inputRegions);
      if (layout)
        regions.forEach((r, i) => {
          r.role = inputRegions[i].role;
        });
      modelMs = performance.now() - t;
    }
    const sourceBox = ([x, y, r, b]) => [
      Math.floor((x * originalWidth) / canvas.width),
      Math.floor((y * originalHeight) / canvas.height),
      Math.min(originalWidth, Math.ceil((r * originalWidth) / canvas.width)),
      Math.min(originalHeight, Math.ceil((b * originalHeight) / canvas.height)),
    ];
    if (photo) {
      for (const region of regions) region.box = sourceBox(region.box);
      extracted.photo.paper_box = sourceBox(extracted.photo.paper_box);
    }
    current = {
      source: "browser_local_image",
      variant: photo ? "receipt_photo_onnx_fp32" : "onnx_fp32",
      width: originalWidth,
      height: originalHeight,
      ...(photo ? extracted : fieldsFrom(regions)),
      regions,
      timing: {
        ocr_ms: Math.round(ocrMs),
        layout_with_preprocessing_ms: Math.round(modelMs),
      },
    };
    results(current);
    const found = Object.values(current.fields).filter(
      (x) => x !== null,
    ).length;
    status(
      "인식한 줄 " + regions.length + "개 · 확인한 필드 " + found + "/3개",
      "분석 완료",
    );
  } catch (error) {
    current = null;
    results(null);
    $("#resultfoot").hidden = $("#preview").hidden;
    $("#save").disabled = true;
    $("#status").className = "error";
    status(
      /[가-힣]/.test(error.message)
        ? error.message
        : "이미지를 분석할 수 없습니다. 브라우저를 업데이트하거나 다른 PNG·JPEG로 다시 시도하세요.",
      "실행 오류",
    );
    console.warn("Local analysis failed", error.name);
  } finally {
    active = false;
    if (worker) await worker.terminate();
    busy = false;
    $("#mode").disabled = false;
    $("#example").disabled = $("#file").disabled = false;
    $("#save").disabled = !current;
  }
}
$("#file").addEventListener("change", () => {
  const f = $("#file").files[0];
  if (f) run(() => f);
});
$("#example").addEventListener("click", () =>
  run(async () => {
    const photo = $('input[name="mode"]:checked').value === "photo";
    const response = await fetch(
      new URL(
        photo
          ? "./receipt-photo-example.jpg"
          : "../samples/test-receipt-006.png",
        import.meta.url,
      ),
    );
    if (!response.ok) throw new Error("예제 이미지를 읽을 수 없습니다.");
    return new File(
      [await response.blob()],
      photo ? "예제 영수증 사진.jpg" : "예제 영수증.png",
      { type: photo ? "image/jpeg" : "image/png" },
    );
  }),
);
$("#mode").addEventListener("change", () => {
  clear();
  const photo = $('input[name="mode"]:checked').value === "photo";
  $("#modehint").textContent = photo
    ? "종이 위치와 방향을 추정하고 여러 번 읽어 거래일과 최종 결제액을 찾습니다."
    : "한글 필드명이 인쇄된 영수증·청구서에 적합합니다.";
  $("#limit").textContent = photo
    ? "최대 8 MB · 2,400만 화소"
    : "최대 8 MB · 600만 화소";
  $("#sizeinfo").textContent = photo
    ? "처음 실행하면 한국어·영어를 포함한 엔진과 모델 약 10.3 MB를 받습니다."
    : "처음 실행하면 분석 엔진과 모델 약 8.3 MB를 받습니다.";
});
const drop = $("#drop");
drop.addEventListener("dragover", (e) => {
  e.preventDefault();
  if (!busy) drop.classList.add("drag");
});
drop.addEventListener("dragleave", () => drop.classList.remove("drag"));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("drag");
  const file = e.dataTransfer.files[0];
  if (file) run(() => file);
});
$("#clear").addEventListener("click", clear);
$("#zoom-fit").addEventListener("click", () => setZoom(false));
$("#zoom-pixel").addEventListener("click", () => setZoom(true));
$("#save").addEventListener("click", () => {
  if (!current) return;
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(current, null, 2)], { type: "application/json" }),
  );
  const a = element("a");
  a.href = url;
  a.download = "munseo-local-result.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
clear();
