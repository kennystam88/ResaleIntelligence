let dailyRenderBase=render;
render=function(){dailyRenderBase();renderDailyTools()};
function renderDailyTools(){
  const w=state.workspace, host=$('content');
  document.querySelectorAll('.daily-tools').forEach(n=>n.remove());
  const section=studioSection('daily-tools','Daily sourcing desk',
    'Compare recorded opportunities and manage your next actions. Gumtree and Vinted entries need manual checking.');
  section.classList.add('daily-tools');host.prepend(section);
  const settings=w.lab_settings??={};
  settings.marketplace_fee_rates??={};settings.review_checks??={};
  const rows=studioCandidates(), now=Date.now();
  const actions=el('article');actions.append(el('h3','Today’s actions'));section.append(actions);
  const pending=rows.filter(x=>x.lab?.inbox_status==='new');
  actions.append(el('p',pending.length+' listings awaiting review'));
  for(const x of pending.slice(0,5))actions.append(link(x.title,x.listing_url),document.createTextNode(' · '));
  for(const p of w.purchases.filter(p=>p.sale_price==null||p.returned)){
    if(!p.listed_channel)actions.append(el('p',p.title+' · Prepare listing'));
    if(p.asking_price!=null&&Date.parse(p.bought_at)<now-30*86400000)actions.append(el('p',p.title+' · Review asking price'));
  }
  for(const x of rows.filter(x=>x.manual&&Date.parse(x.last_seen_at)<now-24*3600000).slice(0,10))
    actions.append(el('p',x.title+' · Recheck availability'));
  const ranking=el('article');ranking.append(el('h3','All-marketplace ranking'));section.append(ranking);
  for(const x of rows.slice(0,15)){
    const p=el('p');p.append(link(x.title,x.listing_url),document.createTextNode(' · '+x.marketplace+' · '+
      (x.net_profit==null?'Profit unknown':money(x.net_profit)+' estimated profit')));ranking.append(p);
  }
  const maps=el('article');maps.append(el('h3','Local collection map'));section.append(maps);
  for(const x of rows.filter(x=>x.location).slice(0,15)){
    maps.append(link(x.title+' · '+x.location,'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent(x.location)),el('br'));
  }
  if(!maps.querySelector('a'))maps.append(el('p','No location information available yet.'));
  const drops=el('article');drops.append(el('h3','Percentage price drops'));section.append(drops);
  for(const x of watched){const h=x.history||[];if(h.length>1&&h[1].price>0&&h[0].price<h[1].price)
    drops.append(el('p',x.title+' · '+((h[1].price-h[0].price)/h[1].price*100).toFixed(1)+'% reduction'))}
  const fees=el('article');fees.append(el('h3','Selling fees by marketplace'));section.append(fees);
  const rates={};
  for(const name of ['eBay UK','Gumtree','Vinted']){
    rates[name]=labInput(fees,name+' fee %',settings.marketplace_fee_rates[name]??(w.rules.fee_rate*100),{max:100});
  }
  const preferred=studioSelect(fees,'Default selling channel',['eBay UK','Gumtree','Vinted'].map(n=>[n,n]),settings.selling_channel||'eBay UK');
  fees.append(labButton('Save fee assumptions',async()=>{
    for(const [name,input] of Object.entries(rates))settings.marketplace_fee_rates[name]=Number(input.value);
    settings.selling_channel=preferred.value;
    await save();
  }));
  const calc=el('article');calc.append(el('h3','Negotiation and purchase scenarios'));section.append(calc);
  const pick=studioSelect(calc,'Choose bargain',[['','Select a listing'],...rows.map(x=>[x.listing_id,x.title])],'');
  const buy=labInput(calc,'Agreed purchase price £',0), sell=labInput(calc,'Expected resale £',0);
  const repair=labInput(calc,'Repair cost £',0), other=labInput(calc,'Other costs £',Number(w.rules.postage)+Number(w.rules.packaging));
  const channel=studioSelect(calc,'Selling channel',['eBay UK','Gumtree','Vinted'].map(n=>[n,n]),'eBay UK');
  const out=el('p');calc.append(out);
  function recalc(){
    const rate=Number(settings.marketplace_fee_rates[channel.value]??w.rules.fee_rate*100)/100;
    const net=Number(sell.value)*(1-rate)-Number(buy.value)-Number(repair.value)-Number(other.value);
    out.textContent='Resell profit '+money(net)+' · Keep cost '+money(Number(buy.value)+Number(repair.value))+
      ' · Repair expense '+money(repair.value)+' · Selling fees '+money(Number(sell.value)*rate);
  }
  pick.onchange=()=>{const x=labItem(Number(pick.value));if(x){buy.value=x.purchase_price;sell.value=x.resale_estimate??0}recalc()};
  for(const i of [buy,sell,other,repair])i.oninput=recalc;channel.onchange=recalc;recalc();
  calc.append(labButton('Record purchase',async()=>{
    const x=labItem(Number(pick.value));if(!x){message('Choose a listing first.');return}
    w.purchases.push({title:x.title,category:x.category||'Other / Unclassified',bought_at:today,
      purchase_price:Number(buy.value),estimated_profit:Number(sell.value)*(1-Number(settings.marketplace_fee_rates[channel.value]??w.rules.fee_rate*100)/100)
      -Number(buy.value)-Number(repair.value)-Number(other.value),other_costs:Number(repair.value)+Number(other.value)});
    await save();
  }));
  const review=el('article');review.append(el('h3','Photo and authenticity review'),
    el('p','Upload a photo for visual inspection. Record visible wear, model details and authenticity checks yourself.'));
  section.append(review);
  const rp=studioSelect(review,'Listing to review',[['','Choose listing'],...rows.map(x=>[x.listing_id,x.title])],'');
  const file=studioInput(review,'Preview photo','','file',{accept:'image/*'});
  const preview=el('img');preview.style.maxWidth='220px';preview.hidden=true;review.append(preview);
  let photoUrl=null;file.onchange=()=>{if(photoUrl)URL.revokeObjectURL(photoUrl);if(file.files[0]){
    photoUrl=URL.createObjectURL(file.files[0]);preview.src=photoUrl;preview.hidden=false}else preview.hidden=true};
  const checks=[];
  for(const text of ['Model identified','Visible wear checked','Condition confirmed','Brand labels checked','Authenticity concerns reviewed']){
    const l=el('label'),c=el('input');c.type='checkbox';c.value=text;l.append(c,document.createTextNode(' '+text));review.append(l);checks.push(c)}
  rp.onchange=()=>{for(const c of checks)c.checked=(settings.review_checks[rp.value]||[]).includes(c.value)};
  review.append(labButton('Save review checks',async()=>{
    if(!rp.value){message('Choose a listing first.');return}
    settings.review_checks[rp.value]=checks.filter(c=>c.checked).map(c=>c.value);await save();
  }));
  const search=el('article');search.append(el('h3','Search all records'));section.append(search);
  const query=studioInput(search,'Search term',''), results=el('div');search.append(results);
  query.oninput=()=>{results.replaceChildren();const q=query.value.trim().toLowerCase();if(!q)return;
    for(const x of rows.filter(x=>x.title.toLowerCase().includes(q)).slice(0,25))
      results.append(link('Listing · '+x.title,x.listing_url),el('br'));
    for(const p of w.purchases.filter(p=>p.title.toLowerCase().includes(q)))results.append(el('p','Stock · '+p.title));
    for(const c of w.comparisons.filter(c=>c.title.toLowerCase().includes(q)))results.append(el('p','Comparison · '+c.title+' · '+c.marketplace));
  };
  const report=el('article');report.append(el('h3','Sourcing and profit review'));section.append(report);
  const byMarket={};for(const x of rows.filter(x=>Date.parse(x.last_seen_at)>=now-7*86400000)){const b=byMarket[x.marketplace]??={count:0,eligible:0,profit:0};
    b.count++;if(x.eligible)b.eligible++;if(x.net_profit!=null)b.profit+=x.net_profit}
  report.append(el('p','Listings checked in the last seven days'));
  for(const [name,b] of Object.entries(byMarket))report.append(el('p',name+' · '+b.count+' listings · '+b.eligible+' eligible · '+money(b.profit)+' combined estimated profit'));
  const sold=w.purchases.filter(p=>p.sale_price!=null&&!p.returned), returns=w.purchases.filter(p=>p.returned);
  report.append(el('p','Returned stock '+returns.length+' · Recorded sold items '+sold.length));
  for(const p of sold){const costs=(p.fees||0)+(p.postage||0)+(p.other_costs||0)+(p.return_cost||0);
    const actual=p.sale_price-p.purchase_price-costs;
    report.append(el('p',p.title+' · Actual '+money(actual)+' · Costs '+money(costs)+
      (p.estimated_profit==null?'':' · Difference '+money(actual-p.estimated_profit))));
  }
}
