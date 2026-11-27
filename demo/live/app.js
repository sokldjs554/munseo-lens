import { classify, fieldsFrom, readTsv } from "./pipeline.js";
import { createReviewView, mountOriginal } from "./evidence-view.js";

const $ = (s) => document.querySelector(s);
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
const view = createReviewView();
let imageUrl = null,
  savedExport = null,
  entry = null,
  loadEpoch = 0;
let cases = [];
const dialog = $("#upload-dialog");
function caseAddress(id) {
  const url = new URL(location.href);
  if (id) url.searchParams.set("case", id);
  else url.searchParams.delete("case");
  history.replaceState(null, "", url);
}
function chooseEntry(next) {
  entry = next;
  for (const link of document.querySelectorAll(".case-links a")) {
    const active = new URL(link.href).searchParams.get("case") === next?.id;
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  $("#case-select").value = next?.id || "";
  $("#run-case").disabled = busy || !next;
}
function resetResult() {
  current = null;
  savedExport = null;
  view.clear();
  canvas.width = canvas.height = 1;
  $("#preview").hidden = true;
  original.removeAttribute("src");
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageUrl = null;
  $("#filename").textContent =
    $("#dimensions").textContent =
    $("#result-origin").textContent =
      "";
  $("#file").value = "";
  $("#status").className = "";
  $("#save").disabled = true;
}
function clear() {
  if (busy) return;
  ++loadEpoch;
  resetResult();
  chooseEntry(null);
  caseAddress(null);
  $("#case-name").textContent = "문서 검수";
  $("#upload-open span").textContent = "내 문서 분석";
  status("파일을 선택하면 분석을 시작합니다.", "입력 대기");
}
function lockInference(locked) {
  busy = locked;
  for (const id of ["case-select", "upload-open", "file", "mode", "clear"])
    $("#" + id).disabled = locked;
  $("#run-case").disabled = locked || !entry;
}
function displayError(error) {
  current = null;
  savedExport = null;
  view.clear();
  $("#save").disabled = true;
  $("#result-origin").textContent = "";
  $("#resultfoot").hidden = $("#preview").hidden;
  $("#status").className = "error";
  status(
    /[가-힣]/.test(error.message)
      ? error.message
      : "이미지를 분석하지 못했습니다. 파일을 확인하고 다시 시도하세요.",
    "실행 오류",
  );
}
async function asset(path, hash) {
  const response = await fetch(new URL(path, import.meta.url));
  if (!response.ok)
    throw new Error(
      "예제 파일을 불러오지 못했습니다. 같은 예제를 다시 선택하세요.",
    );
  const blob = await response.blob();
  if (hash && crypto.subtle) {
    const digest = await crypto.subtle.digest(
      "SHA-256",
      await blob.arrayBuffer(),
    );
    const actual = Array.from(new Uint8Array(digest), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
    if (actual !== hash)
      throw new Error(
        "예제 파일이 기록된 버전과 일치하지 않습니다. 새로 고침하세요.",
      );
  }
  return blob;
}
async function loadSaved(next) {
  if (busy) return;
  const epoch = ++loadEpoch;
  resetResult();
  chooseEntry(next);
  caseAddress(next.id);
  $("#case-name").textContent = next.title;
  $("#upload-open span").textContent = "내 문서 분석";
  status("저장된 원본과 분석 결과를 불러오는 중입니다.", "불러오는 중");
  try {
    const [picture, raw] = await Promise.all([
      asset(next.image, next.imageSha256),
      asset(next.result, next.resultSha256),
    ]);
    if (epoch !== loadEpoch) return;
    const data = JSON.parse(await raw.text());
    if (epoch !== loadEpoch) return;
    imageUrl = URL.createObjectURL(picture);
    original.src = imageUrl;
    await original.decode();
    if (epoch !== loadEpoch) return;
    if (
      original.naturalWidth !== data.width ||
      original.naturalHeight !== data.height
    )
      throw new Error("원본과 분석 결과의 이미지 크기가 일치하지 않습니다.");
    current = data;
    savedExport = raw;
    $("#filename").textContent = next.title;
    $("#dimensions").textContent = data.width + " × " + data.height + " px";
    $("#preview").hidden = false;
    $("#result-origin").textContent = "저장된 분석";
    view.render(current, next.initialField);
    $("#save").disabled = false;
    status(resultSummary(current), "저장된 결과");
  } catch (error) {
    if (epoch === loadEpoch) displayError(error);
  }
}
async function initialize() {
  const epoch = loadEpoch;
  status("예제 목록을 불러오는 중입니다.", "불러오는 중");
  try {
    const manifest = JSON.parse(
      await (await asset("./cases/manifest.json")).text(),
    );
    cases = manifest.cases;
    const select = $("#case-select");
    select.replaceChildren(new Option("문서 선택", "", false, false));
    for (const item of cases) select.add(new Option(item.title, item.id));
    if (epoch !== loadEpoch) return;
    const requested =
      new URL(location.href).searchParams.get("case") ?? manifest.default;
    const selected = cases.find((c) => c.id === requested);
    if (!selected)
      throw new Error(
        "목록에 없는 예제입니다. 문서 선택에서 예제를 골라 주세요.",
      );
    await loadSaved(selected);
  } catch (error) {
    if (epoch === loadEpoch) displayError(error);
  }
}
function resultSummary(result) {
  const found = Object.values(result.fields).filter(
    (value) => value !== null,
  ).length;
  return (
    "인식한 줄 " + result.regions.length + "개 · 추출한 필드 " + found + "/3개"
  );
}
function status(text, badge, percent) {
  document.body.dataset.phase =
    badge === "실행 오류"
      ? "error"
      : badge === "분석 완료" || badge === "저장된 결과"
        ? "ready"
        : percent == null
          ? "idle"
          : "working";
  $("#status").textContent = text;
  $("#badge").textContent = badge;
  $("#badge").hidden = badge === "저장된 결과" || badge === "분석 완료";
  $("#progress").hidden = percent == null;
  if (percent != null) $("#progress").value = percent;
}
async function run(getFile, exampleEntry = null) {
  if (busy) return;
  ++loadEpoch;
  const photo = exampleEntry
    ? exampleEntry.mode === "photo"
    : $('input[name="mode"]:checked').value === "photo";
  resetResult();
  chooseEntry(exampleEntry);
  caseAddress(exampleEntry?.id || null);
  $("#case-name").textContent = exampleEntry?.title || "내 문서";
  $("#upload-open span").textContent = exampleEntry
    ? "내 문서 분석"
    : "문서 바꾸기";
  $("#result-origin").textContent = "이 기기에서 분석 중";
  if (dialog.open) dialog.close();
  lockInference(true);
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
    mountOriginal(originalWidth, originalHeight);
    $("#dimensions").textContent =
      originalWidth + " × " + originalHeight + " px";
    $("#filename").textContent = file.name;
    if (!exampleEntry) $("#case-name").textContent = file.name;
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
    $("#result-origin").textContent = "방금 실행한 분석";
    view.render(current, exampleEntry?.initialField);
    status(resultSummary(current), "분석 완료");
  } catch (error) {
    displayError(error);
    console.warn("Local analysis failed", error.name);
  } finally {
    active = false;
    if (worker) await worker.terminate();
    lockInference(false);
    $("#save").disabled = !current;
  }
}
$("#file").addEventListener("change", () => {
  const f = $("#file").files[0];
  if (f) run(() => f);
});
$("#case-select").addEventListener("change", (e) => {
  const next = cases.find((c) => c.id === e.target.value);
  if (next) loadSaved(next);
  else clear();
});
$("#run-case").addEventListener("click", () => {
  const chosen = entry;
  if (!chosen) return;
  run(async () => {
    const blob = await asset(chosen.image, chosen.imageSha256);
    return new File([blob], chosen.image.split("/").pop(), { type: blob.type });
  }, chosen);
});
$("#upload-open").addEventListener("click", () => {
  if (!busy) dialog.showModal();
});
$("#upload-close").addEventListener("click", () => dialog.close());
$("#mode").addEventListener("change", () => {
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
$("#zoom-fit").addEventListener("click", () => view.setZoom(false));
$("#zoom-pixel").addEventListener("click", () => view.setZoom(true));
$("#save").addEventListener("click", () => {
  if (!current) return;
  const url = URL.createObjectURL(
    savedExport ||
      new Blob([JSON.stringify(current, null, 2)], {
        type: "application/json",
      }),
  );
  const a = element("a");
  a.href = url;
  a.download = "munseo-local-result.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

$("#run-case").disabled = true;
$("#mode").dispatchEvent(new Event("change"));
initialize();
