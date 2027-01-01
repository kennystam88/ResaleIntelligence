const form=document.getElementById("evaluator");
const money=n=>n==null?"—":"£"+Number(n).toFixed(2);
form.addEventListener("submit",async event=>{
 event.preventDefault();
 const button=document.getElementById("submit"), error=document.getElementById("error"), output=document.getElementById("output");
 error.textContent="";output.hidden=true;button.disabled=true;button.textContent="Researching…";
 const payload={brand:document.getElementById("brand").value,model:document.getElementById("model").value,
 category:document.getElementById("category").value,asking_price:Number(document.getElementById("price").value),
 condition:document.getElementById("condition").value,selling_channel:document.getElementById("channel").value,
 repair_cost:Number(document.getElementById("repair").value||0),purchase_shipping_cost:Number(document.getElementById("purchase-shipping").value||0),accessories:document.getElementById("accessories").value,
 notes:document.getElementById("notes").value,resale_override:document.getElementById("override").value?Number(document.getElementById("override").value):null};
 try{
  const response=await fetch("/api/manual-evaluator/assess",{method:"POST",headers:{"Content-Type":"application/json","x-admin-token":document.getElementById("token").value},body:JSON.stringify(payload)});
  const data=await response.json();if(!response.ok)throw new Error(data.detail||"Assessment failed.");
  document.getElementById("decision").textContent=data.decision;
  const metrics=document.getElementById("metrics");metrics.replaceChildren();
  const range=data.resale_estimate_range?`${money(data.resale_estimate_range.low)}–${money(data.resale_estimate_range.high)}`:money(data.resale_estimate);
  const items=[["Resale range (median)",range],["Maximum purchase",money(data.maximum_purchase_price)],["Net profit",data.profit?money(data.profit.net_profit):"Not calculated"],["ROI",data.profit?Number(data.profit.roi).toFixed(1)+"%":"—"],["Verified sales",String(data.valuation?.sales_count??0)],["Confidence",`${data.confidence_level||"Low"} (${data.valuation?.confidence_score??0}/100)`]];
  items.forEach(([label,value])=>{const box=document.createElement("div");box.className="metric";const small=document.createElement("small");small.textContent=label;const strong=document.createElement("strong");strong.textContent=value;box.append(small,strong);metrics.append(box)});
  document.getElementById("message").textContent=data.message||"";
  const details=document.getElementById("details");details.textContent=JSON.stringify({valuation:data.valuation,sold_comps:data.research?.sold_comps,claude_status:data.research?.claude_status,claude_invoked:data.research?.claude_invoked,assessment:data.research?.assessment,sources:data.research?.sources,costs:data.costs},null,2);
  output.hidden=false;
 }catch(err){error.textContent=err.message}
 finally{button.disabled=false;button.textContent="Research and assess bargain"}
});