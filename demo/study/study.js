const sources = {
  uipath: {
    image:
      "https://dev-assets.cms.uipath.com/assets/images/activities/document-understanding-overview-of-the-compact-validation-station-529074-e50cb0b8-d6578076.webp",
    title: "UiPath Compact Validation Station",
    detail:
      "1920 × 1020. 왼쪽의 송장 번호 INV-3337을 선택하면 오른쪽 원본에서 그 숫자가 강조됩니다.",
  },
  azure: {
    image:
      "https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/media/overview/analyze-receipt.png?view=doc-intel-3.1.0",
    title: "Azure Document Intelligence Studio",
    detail:
      "1613 × 700. 호텔 영수증의 필드와 값은 펼쳐 놓고 여섯 개 품목은 한 줄로 접었습니다.",
  },
  kdl: {
    image:
      "https://is1-ssl.mzstatic.com/image/thumb/PurpleSource211/v4/70/69/6c/70696c5a-a528-09c9-d591-fbc9cb7c272b/deepagent-06-1284x2778.jpg/1284x2778bb.jpg",
    title: "한국딥러닝 DEEP Agent 모바일",
    detail:
      "1284 × 2778. 페이지와 원본 썸네일 아래에 필드명과 값이 정렬됩니다. 제작사가 앱스토어에 올린 소개 이미지입니다.",
  },
  doctr: {
    image:
      "https://raw.githubusercontent.com/mindee/doctr/1434fdedfba0be92de8ff4a8c3e3942efcc7345f/docs/images/demo_update.png",
    title: "docTR Streamlit 데모",
    detail:
      "영수증 원본, 검출기 열지도, OCR 상자, 재구성 결과에서 어느 단계가 실패했는지 좁힐 수 있습니다.",
  },
};

const el = (id) => document.getElementById(id);
let measurements;
function renderComparison() {
  const mobile = el("device").value === "mobile";
  const previous = mobile ? "before-mobile" : "before";
  const current = mobile ? "mobile" : "desktop";
  const selected = sources[el("ref").value] || {
    image: "../docs/screens/" + previous + ".png",
    title: "이전 문서렌즈",
    detail: "이전 버전의 기본 배율. 이미지를 누르면 원본 크기로 열립니다.",
  };
  document.querySelector(".pair").classList.toggle("mobile", mobile);
  el("source").alt = selected.title;
  el("source").src = el("source-open").href = selected.image;
  el("source-caption").textContent = selected.detail;
  el("current").src = el("current-open").href =
    "../docs/screens/" + current + ".png";
  if (!measurements?.after) return;
  const find = (rows) =>
    rows.find((row) => row.viewport_css_px[0] === (mobile ? 390 : 1440));
  const before = find(measurements.before);
  const after = find(measurements.after);
  if (!before || !after) return;
  el("observation").textContent =
    "문서렌즈 전후 실측 · 원본 가시 폭 " +
    Math.round(before.visible_midline_width_css_px) +
    " → " +
    Math.round(after.visible_midline_width_css_px) +
    "px · 처음 보이는 인식 상자 " +
    before.visible_annotation_boxes +
    " → " +
    after.visible_annotation_boxes +
    "개";
}
el("source").referrerPolicy = "no-referrer";
el("source").addEventListener("error", () => {
  el("source-caption").textContent +=
    " 이미지 서버가 응답하지 않으면 아래 ‘국내외 제품별 화면과 출처’에서 제작사의 설명을 열 수 있습니다.";
});
el("device").addEventListener("change", renderComparison);
el("ref").addEventListener("change", renderComparison);
el("device").value = matchMedia("(max-width: 650px)").matches
  ? "mobile"
  : "desktop";
renderComparison();
fetch("../docs/screens/viewport-measurements.json")
  .then((response) => response.json())
  .then((data) => {
    measurements = data;
    renderComparison();
  })
  .catch(() => {});
