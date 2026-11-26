import {readTsv} from "./pipeline.js";

const compact = text => text.normalize("NFKC").replace(/\s/g,"");
const totalLabels = [
  [5,/실결제|최종결제|결제금액|결제액|청구금액|카드청구|받을금액|받으실금액|지불금액|승인금액/],
  [4,/결제합계|주문합계|총합계|총금액|총액|합계/],
  [3,/신용카드|카드결제|현금결제|결제금/],
];
const exclude = /할인|적립|포인트|공급가|부가세|과세|면세|거스름|받은돈|잔액|소계|취소|재발행/;
function surface(w,h) {
  const c=document.createElement("canvas");
  c.width=Math.max(1,Math.round(w)); c.height=Math.max(1,Math.round(h)); return c;
}
function context(c) {return c.getContext("2d",{willReadFrequently:true});}

function paperBox(source) {
  const s=Math.min(1,384/Math.max(source.width,source.height));
  const thumb=surface(source.width*s,source.height*s), w=thumb.width,h=thumb.height, n=w*h;
  const t=context(thumb);t.drawImage(source,0,0,w,h);
  const rgba=t.getImageData(0,0,w,h).data, gray=new Uint8Array(n), hist=new Uint32Array(256);
  let sum=0;
  for(let i=0;i<n;i++) {
    gray[i]=(19595*rgba[i*4]+38470*rgba[i*4+1]+7471*rgba[i*4+2]+32768)>>16;
    hist[gray[i]]++;sum+=gray[i];
  }
  let weight=0,moment=0,best=-1,threshold=0;
  for(let i=0;i<256;i++) {
    weight+=hist[i];moment+=hist[i]*i;
    if(!weight||weight===n)continue;
    const score=(sum/n*weight-moment)**2/(weight*(n-weight));
    if(score>best){best=score;threshold=i;}
  }
  let mask=Uint8Array.from(gray,v=>Number(v>threshold));
  // Close narrow text gaps with a three-pixel, four-connected structuring element.
  for(const dilate of [true,true,true,false,false,false]) {
    const out=new Uint8Array(n);
    for(let y=1;y<h-1;y++) for(let x=1;x<w-1;x++) {
      const i=y*w+x,v=mask[i]+mask[i-1]+mask[i+1]+mask[i-w]+mask[i+w];
      out[i]=dilate ? Number(v>0) : Number(v===5);
    }
    mask=out;
  }
  const queue=new Int32Array(n);let largest=0,box=[0,0,w,h];
  for(let i=0;i<n;i++) {
    if(!mask[i])continue;
    let first=0,end=1,l=w,t=h,r=0,b=0;queue[0]=i;mask[i]=0;
    while(first<end) {
      const j=queue[first++], y=Math.floor(j/w),x=j-y*w;
      l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
      for (const k of [j-1,j+1,j-w,j+w]) if(k>=0 && k<n && mask[k]){mask[k]=0;queue[end++]=k;}
    }
    if(end>largest){largest=end;box=[l,t,r+1,b+1];}
  }
  const full=[0,0,source.width,source.height], [l,t0,r,b]=box;
  if(largest<n*.12 || largest<(r-l)*(b-t0)*.55 || w<12 || h<12)return full;
  return [Math.max(0,Math.floor((l-3)*source.width/w)),Math.max(0,Math.floor((t0-3)*source.height/h)),
    Math.min(source.width,Math.ceil((r+3)*source.width/w)),Math.min(source.height,Math.ceil((b+3)*source.height/h))];
}

function upright(source,box,angle) {
  const [x,y,r,b]=box,cw=r-x,ch=b-y, side=angle%180!==0;
  const width=side?ch:cw,height=side?cw:ch;
  const scale=Math.min(1,1900/width,2300/height);
  const dst=surface(width*scale,height*scale),ctx=context(dst);
  ctx.save();ctx.scale(dst.width/width,dst.height/height);
  if(angle===90){ctx.translate(0,cw);ctx.rotate(-Math.PI/2);}
  else if(angle===180){ctx.translate(cw,ch);ctx.rotate(Math.PI);}
  else if(angle===270){ctx.translate(ch,0);ctx.rotate(Math.PI/2);}
  ctx.drawImage(source,x,y,cw,ch,0,0,cw,ch);ctx.restore();
  function mapPoint(xx,yy){
    if(angle===90)return [x+cw-yy,y+xx];
    if(angle===270)return [x+yy,y+ch-xx];
    if(angle===180)return [x+cw-xx,y+ch-yy];
    return [x+xx,y+yy];
  }
  function mapBox(bb,ocrW,ocrH){
    const a=mapPoint(bb[0]*width/ocrW,bb[1]*height/ocrH);
    const b=mapPoint(bb[2]*width/ocrW,bb[3]*height/ocrH);
    return [Math.floor(Math.min(a[0],b[0])),Math.floor(Math.min(a[1],b[1])),
      Math.ceil(Math.max(a[0],b[0])),Math.ceil(Math.max(a[1],b[1]))];
  }
  function toFrameBox(original){
    function point(xx,yy){
      const u=xx-x,v=yy-y;
      if(angle===90)return [v,cw-u];
      if(angle===180)return [cw-u,ch-v];
      if(angle===270)return [ch-v,u];
      return [u,v];
    }
    const a=point(original[0],original[1]),b=point(original[2],original[3]);
    return [Math.max(0,Math.floor(Math.min(a[0],b[0])*dst.width/width)),
      Math.max(0,Math.floor(Math.min(a[1],b[1])*dst.height/height)),
      Math.min(dst.width,Math.ceil(Math.max(a[0],b[0])*dst.width/width)),
      Math.min(dst.height,Math.ceil(Math.max(a[1],b[1])*dst.height/height))];
  }
  return {canvas:dst,mapBox,toFrameBox};
}

function normalized(frame,thick=false) {
  const w=frame.width,h=frame.height,ctx=context(frame);
  const input=ctx.getImageData(0,0,w,h), out=surface(w,h), oc=context(out);
  const gray=new Uint8Array(w*h), summed=new Float64Array((w+1)*(h+1));
  for(let y=0;y<h;y++){
    let row=0;
    for(let x=0;x<w;x++){
      const i=y*w+x,j=i*4;
      gray[i]=(19595*input.data[j]+38470*input.data[j+1]+7471*input.data[j+2]+32768)>>16;
      row+=gray[i];summed[(y+1)*(w+1)+x+1]=summed[y*(w+1)+x+1]+row;
    }
  }
  const rad=Math.max(12,Math.round(w/35)),hist=new Uint32Array(256);
  for(let y=0;y<h;y++){
    const t=Math.max(0,y-rad),b=Math.min(h,y+rad+1);
    for(let x=0;x<w;x++){
      const l=Math.max(0,x-rad),r=Math.min(w,x+rad+1);
      const bg=(summed[b*(w+1)+r]-summed[t*(w+1)+r]-summed[b*(w+1)+l]+summed[t*(w+1)+l])/((b-t)*(r-l));
      const i=y*w+x;
      gray[i]=Math.min(255,Math.floor(235*gray[i]/Math.max(1,bg)));hist[gray[i]]++;
    }
  }
  let low=0,high=255,left=0,right=0;
  while(low<254 && left+hist[low]<w*h*.01)left+=hist[low++];
  while(high>1 && right+hist[high]<w*h*.01)right+=hist[high--];
  for(let y=0;y<h;y++) for(let x=0;x<w;x++){
    const i=y*w+x;
    let v=gray[i];
    if(thick && y>0 && y<h-1 && x>0 && x<w-1){
      for(let dy=-1;dy<=1;dy++)for(let dx=-1;dx<=1;dx++) v=Math.min(v,gray[i+dy*w+dx]);
    }
    input.data[4*i]=input.data[4*i+1]=input.data[4*i+2]=Math.max(0,Math.min(255,255*(v-low)/Math.max(1,high-low)));
  }
  oc.putImageData(input,0,0);
  if(!thick)return out;
  const stretched=surface(Math.min(2400,w*1.6),h);context(stretched).drawImage(out,0,0,stretched.width,h);
  return stretched;
}

function orientationScore(regions) {
  const text=compact(regions.map(r=>r.text).join(""));
  const labels=text.match(/영수증|결제|카드|구매|합계|금액|수량|할인|주문|가맹|부가세|승인|20\d\d[-./]\d{1,2}[-./]\d{1,2}/g)||[];
  return [labels.length,regions.reduce((sum,r)=>sum+r.confidence*r.text.length,0)];
}
function higher(a,b){return a[0]>b[0] || (a[0]===b[0] && a[1]>b[1]);}
function union(rows,key) {
  return [0,1,2,3].map((k)=>Math[k<2?"min":"max"](...rows.map(r=>r[key][k])));
}
function merge(rows,suffix) {
  return {text:rows.map(r=>r.text).join(" "),box:union(rows,"box"),frameBox:union(rows,"frameBox"),
    confidence:Math.min(...rows.map(r=>r.confidence)),ocr_pass:rows[0].ocr_pass+suffix};
}

function joins(regions,sparse) {
  const ordered=[...regions].sort((a,b)=>a.frameBox[1]-b.frameBox[1]||a.frameBox[0]-b.frameBox[0]);
  let source=ordered;
  if(sparse){
    const rows=[];
    for(const r of ordered){
      const [l,t,rr,b]=r.frameBox;
      const row=rows.slice(-4).reverse().find(members=>{
        const a=members[0].frameBox;
        return Math.min(b,a[3])-Math.max(t,a[1])>=.52*Math.max(b-t,a[3]-a[1]) &&
          members.every(m=>Math.min(rr,m.frameBox[2])-Math.max(l,m.frameBox[0])<.2*(rr-l));
      });
      if(row)row.push(r);else rows.push([r]);
    }
    source=rows.map(rs=>rs.length===1?rs[0]:merge(rs.sort((a,b)=>a.frameBox[0]-b.frameBox[0]),"-row"));
  }
  const extra=[];
  for(let i=0;i<source.length-1;i++){
    const a=source[i],b=source[i+1],label=compact(a.text).replace(/[:：]/g,"");
    if(!totalLabels.some(([,p])=>new RegExp("^(?:"+p.source+")$").test(label)) || !/^[₩￦\\]?\s*\d[\d,.\s]*원?$/.test(b.text.trim()))continue;
    const aa=a.frameBox,bb=b.frameBox,gap=bb[1]-aa[3],height=Math.max(aa[3]-aa[1],bb[3]-bb[1]);
    if(gap>=0 && gap<=1.3*height && (Math.min(aa[2],bb[2])>=Math.max(aa[0],bb[0])||Math.abs(aa[2]-bb[2])<=2*height))extra.push(merge([a,b],"-next"));
  }
  return [...source,...extra];
}

function candidates(r) {
  const text=r.text.normalize("NFKC"),c=compact(text),out=[];
  if(!/유효기간|만료|교환기간|발행기한/.test(c)){
    for(const m of text.matchAll(/(?<!\d)((?:19|20)\d\d|\d{2})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})(?!\d)/g)){
      let y=Number(m[1]);const mo=Number(m[2]),day=Number(m[3]);
      if(m[1].length===2){
        if(!/거래|결제|구매|발행|주문|접수|\d{1,2}\s*:\s*\d{2}/.test(text))continue;
        y+=y<80?2000:1900;
      }
      const d=new Date(Date.UTC(y,mo-1,day));
      if(d.getUTCMonth()===mo-1&&d.getUTCDate()===day)
        out.push(["date",d.toISOString().slice(0,10),2+Number(/거래일|결제일|구매|발행일|주문|접수/.test(c))]);
    }
  }
  const issuer=/(?:발행처|상호명?)\s*[:：]\s*([가-힣A-Za-z][가-힣A-Za-z0-9 ()]{1,39})/.exec(text);
  if(issuer)out.push(["issuer",issuer[1].trim(),3]);
  if(exclude.test(c)&&!/할인후|최종결제|실결제/.test(c))return out;
  for(const [rank,pat] of totalLabels){
    const m=pat.exec(c);if(!m)continue;
    const offsets=[...text.matchAll(/\S/g)].map(t=>t.index);
    const tail=text.slice(offsets[m.index+m[0].length-1]+1);
    if(/번호|\*\*|\d[:/\-]\d|%|[-−]\d/.test(tail))break;
    const amounts=[...tail.matchAll(/(?<![\d.,])(?:\d{1,3}(?:\s*[,.]\s*\d{3})+|\d{2,10})(?![\d.,])/g)]
      .map(v=>v[0].replace(/\D/g,"")).filter(v=>v.length<=9&&!/^0\d/.test(v));
    if(new Set(amounts).size===1)out.push(["amount",amounts[0],rank]);
    break;
  }
  return out;
}
export function photoFields(passes) {
  const regions=[...(passes[0]||[])],fields={issuer:null,date:null,amount:null},evidence={...fields},warnings=[];
  const groups={issuer:new Map(),date:new Map(),amount:new Map()};
  passes.forEach((rows,i)=>rows.forEach(r=>candidates(r).forEach(([key,v,rank])=>{
    if(!groups[key].has(v))groups[key].set(v,[]);
    groups[key].get(v).push({rank,i,r});
  })));
  for(const key of Object.keys(fields)) {
    const options=Array.from(groups[key],([value,rows])=>{
      const tier=Math.max(...rows.map(x=>x.rank)),support=new Set(rows.map(x=>x.i)).size;
      const source=[...rows].sort((a,b)=>b.rank-a.rank||b.r.confidence-a.r.confidence)[0].r;
      return {value,source,priority:key==="amount"?[tier,support]:[support,tier]};
    }).sort((a,b)=>b.priority[0]-a.priority[0]||b.priority[1]-a.priority[1]);
    if(!options.length){warnings.push("missing_"+key);continue;}
    const winner=options[0];
    if(options[1]&&!higher(winner.priority,options[1].priority)){warnings.push("ambiguous_"+key);continue;}
    fields[key]=winner.value;
    if(!regions.includes(winner.source))regions.push(winner.source);
    evidence[key]=regions.indexOf(winner.source);
    if(options.length>1)warnings.push("competing_"+key);
    if(winner.source.confidence<.7)warnings.push("low_confidence_"+key);
  }
  if(!regions.length)warnings.unshift("no_text_detected");
  return {fields,evidence,warnings,regions};
}
export async function readPhoto(source,worker,step) {
  const box=paperBox(source);
  let angle=(box[2]-box[0])>1.2*(box[3]-box[1])?90:0;
  let frame=upright(source,box,angle),lang="kor";
  const used=[];
  async function read(f,patch,psm,language,label,percent) {
    step(label,percent);
    if(lang!==language){await worker.reinitialize(language,1);lang=language;}
    await worker.setParameters({tessedit_pageseg_mode:String(psm)});
    const {data}=await worker.recognize(patch,{}, {text:true,tsv:true});
    const rows=readTsv(data.tsv,data.text,patch.width,patch.height);
    if(rows.length>320)throw new Error("인식한 줄이 320개를 넘습니다. 필요한 부분을 잘라 다시 선택하세요.");
    used.push(label);
    return rows.map(r=>({...r,frameBox:r.box,box:f.mapBox(r.box,patch.width,patch.height),ocr_pass:label}));
  }
  let raw=await read(frame,frame.canvas,6,"kor","방향과 글자 확인",15);
  if(angle===90 || orientationScore(raw)[0]<2){
    const other=(angle+180)%360,alternate=upright(source,box,other);
    const second=await read(alternate,alternate.canvas,6,"kor","반대 방향 비교",29);
    if(higher(orientationScore(second),orientationScore(raw))){raw=second;angle=other;frame=alternate;}
  }
  const norm=normalized(frame.canvas), passes=[joins(raw,false)];
  passes.push(joins(await read(frame,norm,4,"kor","밝기 보정 후 단락 인식",42),false));
  passes.push(joins(await read(frame,norm,11,"kor","흩어진 금액과 날짜 인식",57),true));
  const thick=normalized(frame.canvas,true);
  passes.push(joins(await read(frame,thick,6,"kor+eng","한·영 혼합 글자 인식",69),false));
  if(!photoFields(passes).fields.date){
    passes.push(joins(await read(frame,norm,6,"eng","날짜 숫자 재확인",78),false));
  }
  const result=photoFields(passes);
  result.regions=result.regions.map(({frameBox,...rest})=>rest);
  return {...result,photo:{paper_box:box,rotation_ccw:angle,passes:used},
    layout:{canvas:frame.canvas,regions:result.regions.map(r=>({box:frame.toFrameBox(r.box)}))}};
}
