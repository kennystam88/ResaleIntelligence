"use strict";
const $ = id => document.getElementById(id);
const money = n => Number(n).toLocaleString("en-GB", {style:"currency", currency:"GBP"});
const storageKey = "resalePersonalNotesV1";
let listings = [], notes = {}, loading = false;
try { notes = JSON.parse(localStorage.getItem(storageKey) || "{}") || {}; } catch (_) {}
function persist() {
  try { localStorage.setItem(storageKey, JSON.stringify(notes)); }
  catch (_) { $("savedStatus").textContent = "Browser storage is unavailable. Export your notes before leaving."; }
  $("savedCount").textContent = Object.keys(notes).length;
}
function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = String(text);
  if (cls) e.className = cls;
  return e;
}
function button(label, action) {
  const b = el("button", label);
  b.type = "button"; b.addEventListener("click", action); return b;
}
function link(label, url) {
  const a = el("a", label);
  a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; return a;
}
function listingLink(url) {
  try {
    const u = new URL(url);
    return u.protocol === "https:" && /(^|\.)ebay\.(co\.uk|com)$/.test(u.hostname) ? u.href : null;
  } catch (_) { return null; }
}
function keyOf(item) { return String(item.listing_id); }
function saved(item) { return Object.prototype.hasOwnProperty.call(notes, keyOf(item)); }
function saveItem(item) {
  const key = keyOf(item);
  if (saved(item)) delete notes[key];
  else notes[key] = {listing_id:item.listing_id, title:item.title, purchase_price:item.purchase_price,
    listing_url:listingLink(item.listing_url), saved_at:new Date().toISOString(), stage:"Watching", actual_profit:"",
    expected_sale:window.personalResearchAssessment?.(item)?.estimate ?? item.resale_estimate ?? "", actual_sale:"", note:""};
  persist(); render(); renderNotes();
}
function evidenceLevel(item) {
  if (item.eligible) return "buy";
  if (item.valuation?.valuation_available) return "verified";
  if (item.valuation?.provisional_price != null) return "early";
  return "unknown";
}
function useScenario(item) {
  $("buy").value = item.purchase_price ?? "";
  $("sell").value = item.resale_estimate ?? item.valuation?.provisional_price ?? "";
  calculate(); $("calcFields").scrollIntoView({behavior:"smooth", block:"center"});
}
function researchLinks(title) {
  const row = el("div", null, "actions");
  const q = encodeURIComponent(title || "");
  row.append(link("eBay sold", "https://www.ebay.co.uk/sch/i.html?_nkw="+q+"&LH_Sold=1&LH_Complete=1"),
    link("Gumtree search", "https://www.gumtree.com/search?search_category=all&q="+q),
    link("Vinted search", "https://www.vinted.co.uk/catalog?search_text="+q));
  return row;
}
function card(item) {
  const c = el("article", null, "card");
  const level = evidenceLevel(item);
  c.append(el("span", {buy:"Buy candidate",verified:"Verified valuation",early:"Early estimate",unknown:"No verified valuation"}[level],
    "badge"+(level==="buy" || level==="verified" ? " good" : "")));
  if ((item.reasons || []).some(reason => reason.startsWith("Outside the focused model list;"))) {
    c.append(el("span", "Outside focused models · review needed", "badge"));
  }
  c.append(el("h3", item.title), el("div", money(item.purchase_price ?? 0), "price"));
  if (item.shipping_unknown) c.append(el("small", "Delivery cost unknown · profit withheld", "notice"));
  c.append(el("p", [item.category, item.condition || "Condition unknown", item.marketplace].filter(Boolean).join(" · "), "muted"));
  const v = item.valuation || {};
  if (v.valuation_available) {
    c.append(el("p", "Estimated resale "+money(item.resale_estimate)+" · "+(v.sales_count ?? 0)+" comparable sales"));
    if (item.net_profit != null) c.append(el("p", "Estimated net "+money(item.net_profit)+
      (item.roi != null ? " · "+Number(item.roi).toFixed(1)+"% ROI" : ""), "good"));
    if (item.maximum_buy != null) c.append(el("small", "Maximum buy at current settings "+money(item.maximum_buy)));
  } else if (v.provisional_price != null) {
    c.append(el("p", "Early indication "+money(v.provisional_price)+" from "+v.sales_count+
      " comparable sale(s). More evidence needed.", "notice"));
  } else c.append(el("p", "No reliable resale price yet. Review sold evidence.", "notice"));
  const personal=window.personalResearchAssessment?.(item);
  if (personal) {
    c.append(el("p","Personal research estimate "+money(personal.estimate)+" · "+personal.recent+
      " recent reviewed sale(s)","notice"));
    if (personal.sufficient) c.append(el("p","Personal estimated net "+money(personal.profit)+
      " · ROI "+personal.roi.toFixed(1)+"%"+(personal.candidate ? " · Meets targets" : ""),"good"));
    else c.append(el("small",personal.shipping_unknown
      ? "Delivery cost unknown; personal profit ranking withheld."
      : "More matching evidence needed before personal ranking."));
  }
  const seen = new Date(item.last_seen_at);
  if (!Number.isNaN(seen.getTime())) c.append(el("small", "Last seen "+seen.toLocaleString("en-GB")));
  const detail = el("details");
  detail.append(el("summary", "Reasons and research"));
  const list = el("ul");
  for (const reason of (item.reasons || [])) list.append(el("li", reason));
  detail.append(list, researchLinks([item.brand,item.model].filter(Boolean).join(" ") || item.title));
  c.append(detail);
  const history=el("details"), historyBody=el("div", "Open to load observed asking prices.", "muted");
  history.append(el("summary","Price history"), historyBody);
  let historyLoaded=false;
  history.addEventListener("toggle",async()=>{
    if (!history.open || historyLoaded) return;
    historyLoaded=true; historyBody.textContent="Loading…";
    try {
      const response=await fetch("/api/listing-price-history/"+encodeURIComponent(item.listing_id));
      if (!response.ok) throw new Error();
      const data=await response.json();
      historyBody.replaceChildren();
      if (!data.history.length) historyBody.textContent="No price changes recorded yet.";
      else for (const entry of data.history) historyBody.append(el("div",
        money(entry.price)+" · "+new Date(entry.observed_at).toLocaleString("en-GB")));
    } catch (_) { historyLoaded=false; historyBody.textContent="History unavailable. Reopen to retry."; }
  });
  c.append(history);
  const actions = el("div", null, "actions");
  const url = listingLink(item.listing_url);
  if (url) actions.append(link("View listing", url));
  actions.append(button(saved(item) ? "Remove saved" : "Save", () => saveItem(item)),
    button("Calculate", () => useScenario(item)));
  c.append(actions); return c;
}
function render() {
  const query = $("search").value.trim().toLowerCase(), cat = $("category").value;
  const filter = $("evidence").value, sort = $("sort").value;
  let rows = listings.filter(x => (!cat || x.category===cat) &&
    (!query || [x.title,x.brand,x.model].join(" ").toLowerCase().includes(query)) &&
    (filter==="all" || evidenceLevel(x)===filter || (filter==="verified" && evidenceLevel(x)==="buy")));
  if (sort==="price") rows.sort((a,b)=>(a.purchase_price ?? Infinity)-(b.purchase_price ?? Infinity));
  if (sort==="profit") rows.sort((a,b)=>(b.net_profit ?? -Infinity)-(a.net_profit ?? -Infinity));
  if (sort==="personal") rows.sort((a,b)=>
    (window.personalResearchAssessment?.(b)?.sufficient ? window.personalResearchAssessment(b).profit : -Infinity)-
    (window.personalResearchAssessment?.(a)?.sufficient ? window.personalResearchAssessment(a).profit : -Infinity));
  if (sort==="recent") rows.sort((a,b)=>String(b.last_seen_at).localeCompare(String(a.last_seen_at)));
  $("status").textContent = rows.length+" of "+listings.length+" listings shown.";
  $("cards").replaceChildren(...rows.map(card));
}
function renderNotes() {
  const entries = Object.values(notes);
  $("savedStatus").textContent = entries.length ? entries.length+" saved listing(s)." : "No saved listings yet.";
  $("savedCards").replaceChildren(...entries.map(n => {
    const c = el("article", null, "card");
    c.append(el("h3", n.title), el("p", "Saved at "+money(n.purchase_price ?? 0)));
    const stage = el("select");
    for (const s of ["Watching","Considering","Bought","Listed","Sold","Skipped"]) {
      const o = el("option", s); o.value=s; stage.append(o);
    }
    stage.value=n.stage || "Watching";
    stage.addEventListener("change", ()=>{n.stage=stage.value; persist();});
    const profit = el("input"); profit.type="number"; profit.step=".01"; profit.value=n.actual_profit ?? "";
    profit.addEventListener("change", ()=>{n.actual_profit=profit.value; persist();});
    const expected=el("input"); expected.type="number"; expected.min="0"; expected.step=".01"; expected.value=n.expected_sale ?? "";
    expected.addEventListener("change",()=>{n.expected_sale=expected.value;persist();renderNotes();});
    const actual=el("input"); actual.type="number"; actual.min="0"; actual.step=".01"; actual.value=n.actual_sale ?? "";
    actual.addEventListener("change",()=>{n.actual_sale=actual.value;persist();renderNotes();});
    const note = el("input"); note.value=n.note || ""; note.placeholder="Condition, costs or next action";
    note.addEventListener("change", ()=>{n.note=note.value; persist();});
    for (const [label, field] of [["Stage",stage],["Expected sale £",expected],["Actual sale £",actual],["Actual profit £",profit],["Notes",note]]) {
      const l=el("label", label); l.append(field); c.append(l);
    }
    const evidence=el("details");
    evidence.append(el("summary","Personal sold-price research"));
    evidence.append(el("p","Record only completed sales of the same model, specification and condition. These notes remain on this device and do not create a verified app valuation.","muted"));
    const comps=Array.isArray(n.comps) ? n.comps : [];
    for (const [index,comp] of comps.entries()) {
      const row=el("div",money(comp.price)+" · "+comp.date+" · "+(comp.source || "Source not recorded")+" ");
      row.append(button("Remove",()=>{comps.splice(index,1); n.comps=comps; persist(); renderNotes();}));
      evidence.append(row);
    }
    if (comps.length) {
      const prices=comps.map(x=>Number(x.price)).filter(x=>Number.isFinite(x)&&x>0).sort((a,b)=>a-b);
      const mid=Math.floor(prices.length/2);
      if (prices.length) {
        const estimate=prices.length%2 ? prices[mid] : (prices[mid-1]+prices[mid])/2;
        evidence.append(el("p","Personal median "+money(estimate)+" from "+prices.length+" recorded sale(s).","result"),
          button("Use in calculator",()=>{
            $("buy").value=n.purchase_price ?? ""; $("sell").value=estimate.toFixed(2);
            calculate(); $("calcFields").scrollIntoView({behavior:"smooth",block:"center"});
          }));
      }
    }
    const price=el("input"); price.type="number"; price.min=".01"; price.step=".01"; price.placeholder="Sold price £";
    const date=el("input"); date.type="date";
    const source=el("input"); source.placeholder="Source or listing reference";
    const message=el("small");
    evidence.append(price,date,source,button("Add completed sale",()=>{
      if (!Number.isFinite(Number(price.value)) || Number(price.value)<=0 || !date.value || !source.value.trim()) {
        message.textContent="Enter a price, sale date and source reference."; return;
      }
      if (date.value>new Date().toISOString().slice(0,10)) { message.textContent="Sale date cannot be in the future."; return; }
      if (comps.some(c=>c.source===source.value.trim())) { message.textContent="That source is already recorded."; return; }
      comps.push({price:Number(price.value),date:date.value,source:source.value.trim()});
      n.comps=comps; persist(); renderNotes();
    }),message,researchLinks(n.title));
    c.append(evidence);
    const actions=el("div",null,"actions"), url=listingLink(n.listing_url);
    if (url) actions.append(link("View listing",url));
    actions.append(button("Remove",()=>{delete notes[String(n.listing_id)]; persist(); renderNotes(); render();}));
    c.append(actions); return c;
  }));
  const sold=entries.filter(n=>n.stage==="Sold" && n.actual_profit!=="" && Number.isFinite(Number(n.actual_profit)));
  if (sold.length) $("savedStatus").textContent += " Recorded profit on "+sold.length+" sold item(s) "+money(sold.reduce((s,n)=>s+Number(n.actual_profit),0))+".";
  const errors=entries.filter(n=>n.stage==="Sold" && Number(n.expected_sale)>0 && Number(n.actual_sale)>0)
    .map(n=>Number(n.actual_sale)-Number(n.expected_sale)).sort((a,b)=>a-b);
  if (errors.length) {
    const mid=Math.floor(errors.length/2), bias=errors.length%2 ? errors[mid] : (errors[mid-1]+errors[mid])/2;
    $("savedStatus").textContent += " Median actual minus expected sale price "+money(bias)+" across "+errors.length+" item(s).";
  }
  $("comparison").hidden=entries.length<2;
  $("comparisonRows").replaceChildren(...entries.map(n=>{
    const current=listings.find(x=>keyOf(x)===String(n.listing_id));
    return el("p",n.title+" · Saved "+money(n.purchase_price ?? 0)+
      (current ? " · Last observed "+money(current.purchase_price ?? 0) : " · No current observation")+
      " · "+(n.stage || "Watching"));
  }));
}
function calculate() {
  const n = id => Number($(id).value);
  const values=["buy","sell","fee","post","pack","repair","returns","target","roi"].map(n);
  if (values.some(v=>!Number.isFinite(v)||v<0) || n("fee")>100 || !$("sell").value || !$("buy").value) {
    $("calcResult").textContent="Enter valid non-negative amounts and a fee percentage up to 100."; return;
  }
  const available=n("sell")*(1-n("fee")/100)-n("post")-n("pack")-n("repair")-n("returns");
  const profit=available-n("buy"), capital=n("buy")+n("repair");
  const roi=capital ? profit/capital*100 : 0;
  const max=Math.max(0,Math.min(available-n("target"),(available-n("repair")*n("roi")/100)/(1+n("roi")/100)));
  $("calcResult").textContent="Scenario net "+money(profit)+" · ROI "+roi.toFixed(1)+"% · Maximum buy "+money(max);
}
async function refresh() {
  if (loading) return;
  loading=true; $("status").textContent="Loading listings…";
  try {
    const all=[]; let offset=0;
    while (true) {
      const response=await fetch("/api/opportunities?limit=100&offset="+offset);
      if (!response.ok) throw new Error("Listing request failed");
      const data=await response.json();
      all.push(...data.opportunities.filter(x=>!x.demo));
      if (!data.has_more || !data.returned) break;
      offset+=data.returned;
    }
    const previous=new Map(listings.map(x=>[keyOf(x),x.purchase_price]));
    if ("Notification" in window && Notification.permission==="granted") {
      for (const x of all) if (saved(x) && previous.has(keyOf(x)) &&
        Number(x.purchase_price)<Number(previous.get(keyOf(x)))) {
        new Notification("Saved listing price dropped", {body:x.title+" · "+money(x.purchase_price)});
      }
    }
    listings=all;
    const selected=$("category").value;
    $("category").replaceChildren(el("option","All categories"));
    $("category").firstChild.value="";
    for (const cat of [...new Set(all.map(x=>x.category).filter(Boolean))].sort()) {
      const o=el("option",cat); o.value=cat; $("category").append(o);
    }
    $("category").value=selected;
    $("total").textContent=all.length;
    $("verified").textContent=all.filter(x=>x.valuation?.valuation_available).length;
    $("eligible").textContent=all.filter(x=>x.eligible).length;
    render();
    renderNotes();
    document.dispatchEvent(new Event("listingsUpdated"));
  } catch (_) { $("status").textContent="Listings could not be refreshed. Try again shortly."; }
  finally { loading=false; }
}
async function scanInfo() {
  try {
    const r=await fetch("/scanner/status"); if (!r.ok) throw new Error();
    const s=await r.json();
    const interval=Math.round(s.scan_interval_seconds/60);
    if (!s.configured) {
      $("scanInfo").textContent="Live scanning is disabled. Configure EBAY_CLIENT_ID and EBAY_CLIENT_SECRET.";
    } else if (s.last_error) {
      $("scanInfo").textContent="Last eBay scan failed: "+s.last_error;
    } else if (!s.last_finished) {
      $("scanInfo").textContent="Scanner configured; waiting for its first eBay scan.";
    } else {
      const finished=new Date(s.last_finished).toLocaleString("en-GB");
      $("scanInfo").textContent="Last scan "+finished+" · screened "+s.last_results_received+
        " eBay result(s) across "+s.last_searches_succeeded+" successful search(es) · "+
        s.last_searches_failed+" failed, "+s.last_searches_skipped+" skipped · added "+
        s.last_added+" new listing(s) · scan interval "+interval+" minutes"+
        (s.last_partial_error ? " · Partial failures: "+s.last_partial_error : "")+
        (s.coverage_minutes ? " · Full search rotation about "+s.coverage_minutes+" minutes" : "")+
        ". Availability depends on the host and eBay responses.";
    }
  } catch (_) { $("scanInfo").textContent="Scan schedule currently unavailable."; }
}
$("discoverTab").onclick=()=>{$("discover").hidden=false; $("saved").hidden=true;};
$("savedTab").onclick=()=>{$("discover").hidden=true; $("saved").hidden=false; renderNotes();};
for (const id of ["search","category","evidence","sort"]) $(id).addEventListener("input",render);
$("refresh").onclick=refresh;
$("calcFields").addEventListener("input",calculate);
$("notify").onclick=async()=>{
  if (!("Notification" in window)) { $("notifyStatus").textContent=" Browser reminders unavailable."; return; }
  const permission=await Notification.requestPermission();
  $("notifyStatus").textContent=permission==="granted" ? " Reminders enabled while this page is open." : " Reminders not enabled.";
};
$("export").onclick=()=>{
  const url=URL.createObjectURL(new Blob([JSON.stringify(notes,null,2)],{type:"application/json"}));
  const a=el("a"); a.href=url; a.download="resale-notes.json"; a.click(); URL.revokeObjectURL(url);
};
$("import").onclick=()=>$("importFile").click();
$("importFile").onchange=async e=>{
  try {
    const data=JSON.parse(await e.target.files[0].text());
    if (!data || typeof data!=="object" || Array.isArray(data)) throw new Error();
    for (const n of Object.values(data)) if (n && Number.isInteger(n.listing_id) && typeof n.title==="string") {
      const key=String(n.listing_id);
      if (!Object.prototype.hasOwnProperty.call(notes,key)) notes[key]={listing_id:n.listing_id,title:n.title,
        purchase_price:Number(n.purchase_price)||0,listing_url:listingLink(n.listing_url),stage:String(n.stage||"Watching"),
        actual_profit:String(n.actual_profit??""),note:String(n.note||""),saved_at:String(n.saved_at||""),
        expected_sale:String(n.expected_sale??""),actual_sale:String(n.actual_sale??""),
        comps:Array.isArray(n.comps) ? n.comps.filter(c=>c && Number(c.price)>0 && typeof c.date==="string")
          .map(c=>({price:Number(c.price),date:c.date,source:String(c.source||"")})) : []};
    }
    persist(); renderNotes(); render();
  } catch (_) { $("savedStatus").textContent="Unable to read this notes file."; }
  e.target.value="";
};
persist(); renderNotes(); calculate(); refresh(); scanInfo();
setInterval(refresh,15*60*1000);
