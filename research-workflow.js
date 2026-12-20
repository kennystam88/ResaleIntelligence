"use strict";
const ResaleResearch = (() => {
  const normal = value => String(value ?? "").trim().toLowerCase().replace(/\s+/g," ");
  const sensitive = new Set(["phones and tablets","computers","computer components","games consoles"]);
  function containsName(title, name) {
    const tokens=normal(name).match(/[a-z0-9]+/g);
    if (!tokens?.length) return false;
    return new RegExp("(?:^|[^a-z0-9])"+tokens.join("[^a-z0-9]*")+"(?:$|[^a-z0-9])","i").test(title);
  }
  function configuration(title) {
    const text=normal(title);
    if (/\b(?:body only|bare tool|tool only|no battery)\b/.test(text)) return "bare";
    if (/\b(?:with battery|with batteries|with charger|battery included|full kit)\b/.test(text)) return "kit";
    return "unspecified";
  }
  function capacity(title) {
    const values=new Set([...String(title||"").matchAll(/(?:^|[^a-z0-9])(\d+(?:\.\d+)?)\s*(gb|tb)\b(?!\s*ram\b)/gi)]
      .map(m=>Math.round(Number(m[1])*(m[2].toLowerCase()==="tb"?1024:1))));
    return values.size===1 ? String([...values][0])+"GB" : values.size>1 ? null : "";
  }
  function group(item) {
    if (!item || !item.brand || !item.model || !item.condition || /unknown|not specified/i.test(item.condition)) return null;
    const spec=capacity(item.title);
    if (spec===null || (sensitive.has(normal(item.category)) && !spec)) return null;
    const g={brand:item.brand,model:item.model,category:item.category||"Other / Unclassified",condition:item.condition,
      specification:spec,configuration:configuration(item.title)};
    g.key=JSON.stringify([normal(g.brand),normal(g.model),normal(g.category),normal(g.condition),normal(spec),g.configuration]);
    return g;
  }
  function recordGroup(r) {
    return group({...r,title:r.title || "",condition:r.condition});
  }
  function day(value) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value))) return NaN;
    const d=new Date(value+"T00:00:00Z");
    return Number.isFinite(d.getTime()) && d.toISOString().slice(0,10)===value ? d.getTime() : NaN;
  }
  function sourceKey(value) {
    try {
      const u=new URL(value);
      if (u.protocol!=="https:" || !u.hostname) return "";
      const id=u.pathname.match(/\/itm\/(?:[^/]+\/)?(\d+)/i);
      return id && /(^|\.)ebay\.(co\.uk|com)$/i.test(u.hostname) ? "ebay:"+id[1] : u.origin+u.pathname;
    } catch (_) { return ""; }
  }
  function validate(r, now=Date.now()) {
    const g=recordGroup(r), date=day(r.sold_at), price=Number(r.sale_price);
    if (!g || !r.title || !r.marketplace || !Number.isFinite(price) || price<=0 ||
        !Number.isFinite(date) || date>now || !sourceKey(r.evidence_url)) return "Missing or invalid model, condition, price, date or evidence URL.";
    if (!containsName(r.title,r.model) || !containsName(r.title,r.brand))
      return "Sold title must include the selected brand and model.";
    if (/\b(?:for parts|untested|faulty|spares|replacement|installation|display stand|incomplete|no figures|missing figures)\b/i.test(r.title))
      return "Parts, services and untested sales cannot be used here.";
    if (r.specification != null && normal(r.specification)!==normal(g.specification)) return "Capacity does not match the sold title.";
    return "";
  }
  function median(values) {
    if (!values.length) return null;
    const p=[...values].sort((a,b)=>a-b), i=Math.floor(p.length/2);
    return p.length%2 ? p[i] : (p[i-1]+p[i])/2;
  }
  function assess(item, records, costs, now=Date.now()) {
    const g=group(item);
    if (!g) return null;
    const seen=new Set(), matches=[];
    for (const r of records) {
      if (validate(r,now) || recordGroup(r)?.key!==g.key) continue;
      const source=sourceKey(r.evidence_url);
      if (seen.has(source)) continue;
      seen.add(source); matches.push(r);
    }
    if (!matches.length) return null;
    const recent=matches.filter(r=>now-day(r.sold_at)<=90*86400000);
    const estimate=median(recent.map(r=>Number(r.sale_price)));
    const price=Number(item.purchase_price);
    const {fee,post,pack,repair,returns,target,roi}=costs;
    if (estimate===null || !Number.isFinite(price) || price<=0 ||
        [fee,post,pack,repair,returns,target,roi].some(v=>!Number.isFinite(v)||v<0) || fee>100) return null;
    const available=estimate*(1-fee/100)-post-pack-repair-returns;
    const profit=available-price, capital=price+repair;
    const maxBuy=Math.max(0,Math.min(available-target,available/(1+roi/100)-repair));
    const returnPct=capital ? profit/capital*100 : 0;
    const risk=/\b(?:for parts|untested|faulty|spares|not working|cracked|damaged|incomplete|display stand|no figures|missing figures)\b/i.test(item.title+" "+item.condition);
    return {count:matches.length,recent:recent.length,estimate,profit,roi:returnPct,maxBuy,
      sufficient:matches.length>=4 && recent.length>=3,
      candidate:matches.length>=4 && recent.length>=3 && !risk && profit>=target && returnPct>=roi};
  }
  const columns=["brand","model","category","marketplace","title","sale_price","postage_price","condition","sold_at","evidence_url","external_sale_id","specification"];
  function parseCSV(text) {
    const rows=[]; let row=[], field="", quoted=false;
    text=String(text).replace(/^\uFEFF/,"");
    for (let i=0;i<text.length;i++) {
      const c=text[i];
      if (quoted) {
        if (c==='"' && text[i+1]==='"') { field+='"'; i++; }
        else if (c==='"') quoted=false;
        else field+=c;
      } else if (c==='"' && field==="") quoted=true;
      else if (c===",") { row.push(field); field=""; }
      else if (c==="\n" || c==="\r") {
        if (c==="\r" && text[i+1]==="\n") i++;
        row.push(field); if (row.some(x=>x.trim())) rows.push(row); row=[]; field="";
      } else field+=c;
    }
    if (quoted) throw new Error("Unclosed CSV quote.");
    row.push(field); if (row.some(x=>x.trim())) rows.push(row);
    const header=(rows.shift()||[]).map(x=>normal(x));
    if (!columns.filter(c=>!["category","postage_price","external_sale_id","specification"].includes(c)).every(c=>header.includes(c)))
      throw new Error("CSV is missing required columns.");
    if (rows.length>1000) throw new Error("Import up to 1,000 rows at a time.");
    return rows.map(r=>Object.fromEntries(header.map((h,i)=>[h,(r[i]||"").trim()])));
  }
  function csv(records) {
    const quote=v=>'"'+String(v??"").replace(/"/g,'""')+'"';
    return [columns.join(","),...records.map(r=>columns.map(c=>quote(r[c])).join(","))].join("\r\n");
  }
  return {group,validate,assess,sourceKey,parseCSV,csv,columns,median};
})();
if (typeof module!=="undefined" && module.exports) module.exports=ResaleResearch;

if (typeof document!=="undefined") {
  const researchStorage="resaleReviewedEvidenceV1";
  let reviewed=[], groups=new Map(), evidenceIndex=new Map(), pending=[];
  let serverResults=null, calculationTimer, revision=0;
  try { reviewed=JSON.parse(localStorage.getItem(researchStorage)||"[]"); } catch (_) {}
  if (!Array.isArray(reviewed)) reviewed=[];
  function storeResearch() {
    try { localStorage.setItem(researchStorage,JSON.stringify(reviewed)); }
    catch (_) { $("researchMessage").textContent="Browser storage is unavailable. Export a backup."; }
  }
  function indexEvidence() {
    evidenceIndex=new Map();
    for (const r of reviewed) {
      if (r.excluded) continue;
      const g=ResaleResearch.group(r);
      if (!g) continue;
      if (!evidenceIndex.has(g.key)) evidenceIndex.set(g.key,[]);
      evidenceIndex.get(g.key).push(r);
    }
  }
  function costs() {
    return Object.fromEntries(["fee","post","pack","repair","returns","target","roi"].map(k=>[k,Number($(k).value)]));
  }
  window.personalResearchAssessment=item=>{
    if (serverResults!==null) return serverResults[String(item.listing_id)] || null;
    const g=ResaleResearch.group(item);
    return g ? ResaleResearch.assess(item,evidenceIndex.get(g.key)||[],costs()) : null;
  };
  function scheduleCalculation() {
    const current=++revision;
    clearTimeout(calculationTimer); serverResults=null;
    if (!reviewed.some(r=>!r.excluded) || !listings.length) {
      $("researchCalculationStatus").textContent="Add reviewed sales to calculate personal rankings."; return;
    }
    $("researchCalculationStatus").textContent="Recalculating with the app’s valuation and scoring rules…";
    calculationTimer=setTimeout(async()=>{
      try {
        const sales=reviewed.filter(r=>!r.excluded).map(r=>Object.fromEntries(
          ["brand","model","category","condition","title","sale_price","sold_at","evidence_url"].map(k=>[k,r[k]])));
        const response=await fetch("/api/personal-assessments",{method:"POST",
          headers:{"Content-Type":"application/json"},body:JSON.stringify({sales,costs:costs()})});
        if (!response.ok) throw new Error();
        const result=await response.json();
        if (current!==revision) return;
        serverResults=result.assessments;
        $("researchCalculationStatus").textContent="Calculated using the app’s valuation and scoring rules. Evidence remains personal.";
      } catch (_) {
        if (current!==revision) return;
        $("researchCalculationStatus").textContent="App calculation unavailable. Showing provisional calculations on this device.";
      }
      renderResearch(); render();
    },800);
  }
  function selectedGroup() { return groups.get($("researchModel").value); }
  function queryFor(g) { return [g.brand,g.model,g.specification].filter(Boolean).join(" "); }
  function researchLinksForSelection() {
    const g=selectedGroup(), box=$("researchLinks"); box.replaceChildren();
    if (!g) return;
    const q=encodeURIComponent(queryFor(g));
    box.append(link("Free eBay Product Research","https://www.ebay.co.uk/sh/research?marketplace=EBAY-UK&tabName=SOLD&keywords="+q),
      link("eBay sold search","https://www.ebay.co.uk/sch/i.html?_nkw="+q+"&LH_Sold=1&LH_Complete=1"));
  }
  function updateGroups() {
    const old=$("researchModel").value;
    groups=new Map();
    for (const item of listings) {
      const g=ResaleResearch.group(item); if (!g) continue;
      if (!groups.has(g.key)) groups.set(g.key,{...g,count:0,lowest:Infinity});
      const v=groups.get(g.key); v.count++; v.lowest=Math.min(v.lowest,Number(item.purchase_price)||Infinity);
    }
    const ordered=[...groups.values()].sort((a,b)=>b.count-a.count || a.lowest-b.lowest || a.key.localeCompare(b.key));
    const select=$("researchModel"); select.replaceChildren();
    if (!ordered.length) select.append(el("option","No exact model groups available"));
    const priority=el("optgroup"); priority.label="Priority 20";
    const other=el("optgroup"); other.label="Other models";
    for (const [i,g] of ordered.entries()) {
      const o=el("option",queryFor(g)+" · "+g.condition+" · "+g.configuration+" · "+g.count+" listing(s)");
      o.value=g.key; (i<20 ? priority : other).append(o);
    }
    if (ordered.length) select.append(priority);
    if (ordered.length>20) select.append(other);
    if (groups.has(old)) select.value=old;
    researchLinksForSelection();
    renderResearch(); scheduleCalculation();
  }
  function addRows(rows) {
    if (reviewed.length+rows.length>1000) {
      $("researchMessage").textContent="Keep up to 1,000 reviewed sales per browser. Export a backup before removing older records."; return;
    }
    const seen=new Set(reviewed.map(r=>ResaleResearch.sourceKey(r.evidence_url)));
    let added=0, errors=[];
    for (const [i,r] of rows.entries()) {
      const error=ResaleResearch.validate(r), key=ResaleResearch.sourceKey(r.evidence_url);
      if (error || seen.has(key)) { errors.push("Row "+(i+1)+": "+(error||"Duplicate evidence URL.")); continue; }
      seen.add(key); reviewed.push({...r,sale_price:Number(r.sale_price),postage_price:Number(r.postage_price)||0}); added++;
    }
    indexEvidence(); storeResearch(); scheduleCalculation(); renderResearch(); render();
    $("researchMessage").textContent=added+" reviewed sale(s) added. "+(errors.length ? errors.length+" skipped. "+errors.slice(0,3).join(" ") : "");
  }
  function renderResearch() {
    const records=$("researchRecords");
    records.replaceChildren();
    if (!reviewed.length) records.append(el("p","No reviewed sales recorded yet.","muted"));
    for (const [i,r] of reviewed.entries()) {
      const line=el("p",[r.brand,r.model,r.condition,r.specification,money(r.sale_price),r.sold_at].filter(Boolean).join(" · ")+" ");
      if (r.excluded) line.append(el("small"," · Excluded "));
      line.append(button(r.excluded ? "Restore" : "Exclude from ranking",()=>{
        r.excluded=!r.excluded;indexEvidence();storeResearch();scheduleCalculation();renderResearch();render();
      }));
      records.append(line);
    }
    const ranking=$("personalRanking"); ranking.replaceChildren();
    const candidates=listings.map(item=>({item,a:window.personalResearchAssessment(item)}))
      .filter(x=>x.a?.candidate).sort((a,b)=>b.a.profit-a.a.profit).slice(0,20);
    if (!candidates.length) ranking.append(el("p","No personal candidates yet. Add matching recent completed sales and check the cost settings.","muted"));
    for (const {item,a} of candidates) {
      const c=el("article",null,"card");
      c.append(el("h3",item.title),el("p","Personal estimated net "+money(a.profit)+" · ROI "+a.roi.toFixed(1)+"%","good"),
        el("small",a.recent+" recent of "+a.count+" reviewed sales · Maximum buy "+money(a.maxBuy)));
      const url=listingLink(item.listing_url); if (url) c.append(link("View listing",url));
      ranking.append(c);
    }
  }
  function downloadCSV(name,rows) {
    const url=URL.createObjectURL(new Blob([ResaleResearch.csv(rows)],{type:"text/csv;charset=utf-8"}));
    const a=el("a"); a.href=url; a.download=name; a.click(); URL.revokeObjectURL(url);
  }
  $("researchTab").onclick=()=>{
    $("discover").hidden=true; $("saved").hidden=true; $("researchWorkflow").hidden=false;
    updateGroups();
  };
  for (const id of ["discoverTab","savedTab"]) $(id).addEventListener("click",()=>{$("researchWorkflow").hidden=true;});
  $("researchModel").onchange=researchLinksForSelection;
  $("addResearch").onclick=()=>{
    const g=selectedGroup();
    if (!g || !$("researchConfirm").checked) {
      $("researchMessage").textContent="Choose a model and confirm the completed-sale evidence first."; return;
    }
    const r={brand:g.brand,model:g.model,category:g.category,condition:g.condition,specification:g.specification,
      marketplace:"eBay UK",title:$("researchTitle").value.trim(),sale_price:$("researchPrice").value,
      postage_price:0,sold_at:$("researchDate").value,evidence_url:$("researchUrl").value.trim(),external_sale_id:""};
    const error=ResaleResearch.validate(r);
    if (error) { $("researchMessage").textContent=error; return; }
    if (ResaleResearch.group(r)?.key!==g.key) {
      $("researchMessage").textContent="Sold title configuration must match the selected listing group."; return;
    }
    addRows([r]);
    for (const id of ["researchTitle","researchPrice","researchDate","researchUrl"]) $(id).value="";
    $("researchConfirm").checked=false;
  };
  $("researchTemplate").onclick=()=>{
    const g=selectedGroup();
    downloadCSV("sold-research-template.csv",g ? [{...g,marketplace:"eBay UK",postage_price:0}] : []);
  };
  $("researchExport").onclick=()=>downloadCSV("reviewed-sold-evidence.csv",reviewed.filter(r=>!r.excluded));
  $("researchImport").onclick=()=>$("researchFile").click();
  $("researchFile").onchange=async e=>{
    pending=[]; $("importReview").hidden=true; $("importConfirm").checked=false;
    try {
      const file=e.target.files[0];
      if (!file || file.size>1000000) throw new Error("Choose a CSV under 1 MB.");
      const rows=ResaleResearch.parseCSV(await file.text());
      if (!rows.length) throw new Error("The CSV has no data rows.");
      const errors=rows.map((r,i)=>({i,error:ResaleResearch.validate(r)})).filter(x=>x.error);
      if (errors.length) throw new Error("Correct CSV row "+(errors[0].i+2)+": "+errors[0].error);
      pending=rows; $("importPreview").textContent=rows.length+" valid row(s) ready for review. First: "+rows[0].title+".";
      $("importReview").hidden=false;
    } catch (error) { $("researchMessage").textContent=error.message||"Unable to read CSV."; }
    e.target.value="";
  };
  $("applyResearch").onclick=()=>{
    if (!$("importConfirm").checked || !pending.length) {
      $("researchMessage").textContent="Confirm your review before adding the CSV."; return;
    }
    addRows(pending); pending=[]; $("importReview").hidden=true; $("importConfirm").checked=false;
  };
  const costKey="resalePersonalCostsV1";
  try {
    const savedCosts=JSON.parse(localStorage.getItem(costKey)||"{}");
    for (const k of ["fee","post","pack","repair","returns","target","roi"])
      if (Number.isFinite(savedCosts[k]) && savedCosts[k]>=0 && (k!=="fee" || savedCosts[k]<=100)) $(k).value=savedCosts[k];
  } catch (_) {}
  $("calcFields").addEventListener("input",()=>{
    try { localStorage.setItem(costKey,JSON.stringify(costs())); } catch (_) {}
    scheduleCalculation();renderResearch();render();
  });
  document.addEventListener("listingsUpdated",updateGroups);
  indexEvidence(); updateGroups(); calculate();
}
