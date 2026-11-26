// Browser implementation of the FP32 crop/geometry and evidence contract.
const ROLES = ["title", "field", "item", "total"];
export const LABELS = {issuer: "발행처", date: "발행일", amount: "합계"};

export function readTsv(tsv, plain, width, height) {
  const lines = new Map();
  for (const row of tsv.split(/\r?\n/).slice(1)) {
    const [level, page, block, paragraph, line, , left, top, w, h, conf, ...parts] = row.split("\t");
    const key = [page, block, paragraph, line].join("/");
    if (level === "4") {
      const x = Number(left), y = Number(top);
      lines.set(key, {box: [Math.max(0,x), Math.max(0,y), Math.min(width,x+Number(w)), Math.min(height,y+Number(h))], words: []});
    } else if (level === "5" && lines.has(key) && parts.join("\t").trim()) {
      lines.get(key).words.push([parts.join("\t").trim(), Number(conf)]);
    }
  }
  const spacings = new Map();
  for (const line of plain.trim().split(/\r?\n/)) {
    const key = line.replace(/\s/g, "");
    if (!spacings.has(key)) spacings.set(key, line.trim());
  }
  const result = [];
  for (const {box, words} of lines.values()) {
    if (!words.length || box[2] <= box[0] || box[3] <= box[1]) continue;
    const raw = words.map(w => w[0]).join(" ");
    const length = words.reduce((s,[word]) => s + [...word].length, 0);
    const weighted = words.reduce((s,[word,conf]) => s + conf * [...word].length, 0);
    result.push({box, text: spacings.get(raw.replace(/\s/g,"")) || raw,
      confidence: Math.round(Math.max(0,Math.min(1,weighted/length/100))*10000)/10000});
  }
  return result;
}

// Separable bilinear filtering, expanded support on downsampling, integer
// luminance conversion and per-pass rounding follow Pillow's 8-bit L path.
function filterWeights(source, target) {
  const scale = source/target, radius = Math.max(1,scale);
  return Array.from({length:target}, (_,i) => {
    const center = (i+.5)*scale;
    const first = Math.max(0, Math.floor(center-radius+.5));
    const end = Math.min(source, Math.floor(center+radius+.5));
    const weights = Array.from({length:end-first}, (_,j)=>Math.max(0,1-Math.abs(first+j+.5-center)/radius));
    const sum = weights.reduce((a,b)=>a+b,0);
    return {first, weights:weights.map(w=>Math.round(w/sum*4194304))};
  });
}

function resizeCrop(pixels, box) {
  const [x1,y1,x2,y2] = box, width = x2-x1, height = y2-y1;
  const wx = filterWeights(width,96), wy = filterWeights(height,24);
  const gray = new Uint8Array(width*height);
  for (let y=0;y<height;y++) {
    for (let x=0;x<width;x++) {
      const i = ((y+y1)*pixels.width+x+x1)*4, rgba = pixels.data;
      gray[y*width+x] = (19595*rgba[i]+38470*rgba[i+1]+7471*rgba[i+2]+32768)>>16;
    }
  }
  function sample(bytes, offset, stride, filter) {
    let sum=2097152;
    for (let i=0;i<filter.weights.length;i++) sum+=bytes[offset+(i+filter.first)*stride]*filter.weights[i];
    return Math.floor(sum/4194304);
  }
  function horizontal(bytes,w,h) {
    const out=new Uint8Array(h*96);
    for(let y=0;y<h;y++) for(let x=0;x<96;x++) out[y*96+x]=sample(bytes,y*w,1,wx[x]);
    return out;
  }
  function vertical(bytes,w) {
    const out=new Uint8Array(w*24);
    for(let y=0;y<24;y++) for(let x=0;x<w;x++) out[y*w+x]=sample(bytes,x,w,wy[y]);
    return out;
  }
  // Pillow 13 changes pass order on tall crops to reduce intermediate storage.
  const verticalFirst=height>24 && height-24>2*(width-96);
  const resized=verticalFirst ? horizontal(vertical(gray,width),width,24)
                              : vertical(horizontal(gray,width,height),96);
  return Float32Array.from(resized, p=>1-Math.fround(p/255));
}

export function lineInputs(pixels, regions) {
  const {width:w, height:h} = pixels, n = regions.length;
  const centers = regions.map(r=>(r.box[1]+r.box[3])/2);
  const crops = new Float32Array(n*96*24), geometry = new Float32Array(n*10);
  regions.forEach(({box},i)=>{
    const [x1,y1,x2,y2] = box;
    crops.set(resizeCrop(pixels,box),i*96*24);
    const delta = centers.map(v=>v-centers[i]);
    const above = delta.filter(v=>v < -(y2-y1)/2).map(v=>-v);
    const below = delta.filter(v=>v > (y2-y1)/2);
    const distance = rows => rows.length ? Math.min(1,4*Math.min(...rows)/h) : 1;
    geometry.set([x1/w,y1/h,x2/w,y2/h,(x2-x1)/w,8*(y2-y1)/h,
      above.length/Math.max(1,n-1),below.length/Math.max(1,n-1),distance(above),distance(below)],i*10);
  });
  return {crops,geometry};
}

export async function classify(session, pixels, regions) {
  if (!regions.length) return;
  const {crops,geometry} = lineInputs(pixels, regions);
  const n = regions.length;
  const {logits} = await session.run({crops:new ort.Tensor("float32",crops,[n,1,24,96]),
    geometry:new ort.Tensor("float32",geometry,[n,10])});
  regions.forEach((r,i)=>{
    const values = logits.data.slice(i*4,i*4+4);
    r.role = ROLES[values.indexOf(Math.max(...values))];
  });
}

function value(field,text) {
  if (field === "issuer") {
    if (!/[가-힣A-Za-z]/.test(text) || [...text].length>80) return null;
    return /^[가-힣\s]+$/.test(text) ? text.replace(/\s/g,"") : text;
  }
  if (field === "date") {
    const m = /^(\d{4})[-./](\d{1,2})[-./](\d{1,2})$/.exec(text);
    if (!m) return null;
    const [y,mo,d] = m.slice(1).map(Number);
    const date = new Date(0);
    date.setUTCFullYear(y,mo-1,d);
    if (y<1 || date.getUTCFullYear()!==y || date.getUTCMonth()!==mo-1 || date.getUTCDate()!==d) return null;
    return [m[1],String(mo).padStart(2,"0"),String(d).padStart(2,"0")].join("-");
  }
  const m = /^(?:₩)?(\d{1,3}(?:,\d{3})+|\d+)(?:원)?$/.exec(text);
  return m && m[1].length<=24 ? BigInt(m[1].replaceAll(",","")).toString() : null;
}

function candidate(field, region) {
  const text = region.text.trim().normalize("NFKC"), label = LABELS[field].split("").join("\\s*");
  const roleMatches = region.role === (field === "amount" ? "total" : "field");
  const m = new RegExp("^"+label+"\\s*[:|]?\\s*(.+)$").exec(text);
  if (m) {
    const v = value(field,field==="issuer" ? m[1].trim() : m[1].replace(/\s/g,""));
    if (v!==null) return {rank:3+Number(roleMatches),value:v};
  }
  if (!roleMatches || field==="issuer") return null;
  const re = field==="date" ? /^\D{0,8}(\d{4}[-./]\d{1,2}[-./]\d{1,2})$/ : /^\D{0,8}(\d[\d,]*원)$/;
  const fallback = re.exec(text.replace(/\s/g,""));
  const v = fallback && value(field,fallback[1]);
  return v!==null ? {rank:1,value:v} : null;
}

export function fieldsFrom(regions) {
  const fields = {}, evidence = {}, warnings = [];
  for (const field of Object.keys(LABELS)) {
    fields[field] = null; evidence[field] = null;
    const scored = regions.map((r,i)=>({candidate:candidate(field,r),index:i})).filter(x=>x.candidate);
    if (!scored.length) { warnings.push("missing_"+field); continue; }
    const best = Math.max(...scored.map(x=>x.candidate.rank));
    const finalists = scored.filter(x=>x.candidate.rank===best);
    if (new Set(finalists.map(x=>x.candidate.value)).size>1) {warnings.push("ambiguous_"+field);continue;}
    finalists.sort((a,b)=>regions[b.index].confidence-regions[a.index].confidence || a.index-b.index);
    const {candidate:c,index} = finalists[0];
    fields[field] = c.value; evidence[field] = index;
    if (best===1) warnings.push("role_fallback_"+field);
    if (regions[index].confidence<.7) warnings.push("low_confidence_"+field);
  }
  if (evidence.amount!==null && regions[evidence.amount].confidence>=.7) {
    const items = regions.filter(r=>r.role==="item");
    const amounts = items.map(r=>{
      const m = /\d+\s*개\s+([\d,]+)\s*원\s*$/.exec(r.text.normalize("NFKC"));
      return r.confidence>=.7 && m ? value("amount",m[1]) : null;
    });
    if (amounts.length && amounts.every(x=>x!==null) &&
        amounts.reduce((a,v)=>a+BigInt(v),0n)!==BigInt(fields.amount)) warnings.push("amount_item_sum_mismatch");
  }
  if (!regions.length) warnings.unshift("no_text_detected");
  return {fields,evidence,warnings};
}
