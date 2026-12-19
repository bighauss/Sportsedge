// Independent CFB margin baseline, retrospective research only.
// Node 18+: node research/audit/cfb_margin_baseline.mjs games.csv
import fs from "node:fs";
import {createHash} from "node:crypto";
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
function csv(s) {
  let a=[],v="",q=false;
  for(let i=0;i<s.length;i++){
    let c=s[i];
    if(c==='"'){if(q&&s[i+1]==='"'){v+='"';i++}else q=!q}
    else if(c===','&&!q){a.push(v);v=""}else v+=c;
  }
  if(q) throw Error("unclosed quote");
  a.push(v);return a;
}
const data=fs.readFileSync(process.argv[2]);
const lines=data.toString("utf8").trim().split(/\r?\n/);
const header="date,season,home_team,away_team,home_points,away_points,total_points,point_diff,winner,neutral_site,postseason";
if(lines.shift()!==header)throw Error("unexpected header");
const rows=lines.map(csv);
const ids=new Set();
for(const x of rows){
  if(x.length!==11 || !/^\d{4}-\d{2}-\d{2}$/.test(x[0]) ||
    !Number.isFinite(Date.parse(x[0])) || !x[2] || !x[3] || x[2]===x[3] ||
    !x.slice(4,8).every(v=>v!==""&&Number.isInteger(Number(v))) ||
    +x[4]<0 || +x[5]<0 || +x[4]+ +x[5]!==+x[6] || +x[4]- +x[5]!==+x[7] ||
    !["True","False"].includes(x[9]) || !Number.isInteger(+x[1]) ||
    +x[1]<2015 || +x[1]>2024)throw Error("invalid game row");
  const id=JSON.stringify(x.slice(0,4));
  if(ids.has(id))throw Error("duplicate game");ids.add(id);
}
const g=rows.map(x=>({date:x[0],season:+x[1],h:x[2],a:x[3],hs:+x[4],as:+x[5],neutral:x[9]==="True"})).sort((a,b)=>a.date.localeCompare(b.date));
function run(k,shrink){
  let ratings=new Map(),pred=[],year=0,n=0,tm=0,hm=0,hn=0;
  for(let i=0;i<g.length;){
    let j=i+1;while(j<g.length&&g[j].date===g[i].date)j++;
    if(g[i].season!==year){year=g[i].season;for(let [t,v] of ratings)ratings.set(t,v*shrink)}
    let mean=n?tm/n:56,hfa=hn?hm/hn:3;
    let updates=new Map();
    for(let x of g.slice(i,j)){
      let home=x.neutral?0:hfa,m=x.hs-x.as,t=x.hs+x.as,p=home+(ratings.get(x.h)||0)-(ratings.get(x.a)||0);
      pred.push({season:x.season,date:x.date,base:Math.abs(m-home),model:Math.abs(m-p),total:Math.abs(t-mean)});
      let e=k*(m-p)/2;
      updates.set(x.h,(updates.get(x.h)||0)+e);updates.set(x.a,(updates.get(x.a)||0)-e);
    }
    for(let [t,v] of updates)ratings.set(t,(ratings.get(t)||0)+v);
    for(let x of g.slice(i,j)){n++;tm+=x.hs+x.as;if(!x.neutral){hn++;hm+=x.hs-x.as}}
    i=j;
  }
  return pred;
}
const mean=a=>a.reduce((s,x)=>s+x,0)/a.length;
const grid=[];
for(let k of [.05,.1,.2,.3])for(let shrink of [.4,.7,1]){
  let p=run(k,shrink),v=p.filter(x=>x.season>=2020&&x.season<=2021);
  if(!v.length)throw Error("empty tuning cohort");
  grid.push({k,shrink,mae:mean(v.map(x=>x.model))});
}
grid.sort((a,b)=>a.mae-b.mae);
const best=grid[0],p=run(best.k,best.shrink).filter(x=>x.season>=2022);
if(!p.length)throw Error("empty test cohort");
const groups=Object.values(p.reduce((a,x)=>{let w=Math.floor(Date.parse(x.date)/604800000);let z=a[w]??={n:0,d:0};z.n++;z.d+=x.base-x.model;return a},{}));
// Python is the canonical resampling implementation; no independent JS RNG/CI algorithm.
const program = `import json,sys
sys.path.insert(0,sys.argv[1])
from shared_bootstrap import block_bootstrap
groups=json.load(sys.stdin)
print(json.dumps(block_bootstrap(dict(enumerate(groups)),lambda sample:sum(c["d"] for c in sample)/sum(c["n"] for c in sample),reps=10000,seed=98765,block_unit="week")))`;
const boot=JSON.parse(execFileSync(process.env.PYTHON || "python3", ["-c",program,fileURLToPath(new URL("../",import.meta.url))], {input:JSON.stringify(groups),encoding:"utf8"}));
console.log(JSON.stringify({status:"RETROSPECTIVE_PAPER_0U",input_sha256:createHash("sha256").update(data).digest("hex"),rows:g.length,unique:ids.size,best,grid,testN:p.length,blocks:groups.length,baselineMargin:mean(p.map(x=>x.base)),ratingMargin:mean(p.map(x=>x.model)),totalBaseline:mean(p.map(x=>x.total)),improvement95:boot.ci95,bootstrap:boot,limitations:"third-party final scores, no historical odds or original availability receipts; simple baseline comparison only; no promotion"},null,2));
