/* Buying tools use the existing workspace and observed marketplace evidence. */
let studioMarket = {products:{},category_months:[]}, studioInventory = {}, studioSearchStats = {}, studioSelected = new Set();
let studioListing = null, studioNotifications = false, studioSeen = new Set(), studioTimer = null, studioScanTime = null;
const studioRequest = request;
request = async function(path, options) {
  const data = await studioRequest(path, options);
  if (path === '/api/workspace/listing-choices') {
    studioMarket = data.market || studioMarket;
    studioInventory = data.inventory || studioInventory;
    studioSearchStats = data.search_performance || {};
  }
  return data;
};
const studioRenderBase = render;
render = function() { studioRenderBase(); renderStudio(); };
function studioDefaults() {
  const w=state.workspace;
  w.searches ??= []; w.decisions ??= [];
  w.studio_settings ??= {budget:250,travel:0,scan_minutes:null,minimum_alert_profit:20,alert_enabled:false,stock_review_days:30};
  return w;
}
function studioSection(id, title, hint) {
  const s=el('section'); s.id=id; s.append(el('h2',title));
  if(hint)s.append(el('p',hint,'muted'));
  return s;
}
function studioInput(parent,label,value,type='text',attrs={}) {
  const l=el('label',label), i=el('input'); i.type=type; i.value=value??'';
  i.setAttribute('aria-label',label);
  for(const [k,v] of Object.entries(attrs))i.setAttribute(k,v);
  l.append(i); parent.append(l); return i;
}
function studioSelect(parent,label,items,value) {
  const l=el('label',label), s=el('select');
  s.setAttribute('aria-label',label);
  for(const [v,t] of items){const o=el('option',t);o.value=v;s.append(o)}
  s.value=String(value??'');l.append(s);parent.append(l);return s;
}
function studioForm(parent, action, fn) {
  const f=el('form'), grid=el('div',undefined,'grid'); f.append(grid);parent.append(f);
  const b=el('button',action);f.append(b);
  f.onsubmit=async e=>{e.preventDefault();try{await fn()}catch(err){message(err.message)}};
  return grid;
}
function studioChart(parent, months, label) {
  parent.append(el('h3',label));
  if(!months.length){parent.append(el('p','No verified dated sales available.','muted'));return}
  const data=months.slice(-12), max=Math.max(...data.map(x=>x.median),1);
  for(const m of data){const line=el('div',undefined,'studio-bar'), bar=el('span');
    bar.style.width=(m.median/max*100)+'%';
    line.append(el('small',m.month),bar,el('small',money(m.median)+' · '+m.sales+' sales'));parent.append(line)}
}
function studioCandidates(){return listings.filter(x=>!x.demo).sort((a,b)=>
  Number(b.eligible)-Number(a.eligible) || (b.net_profit??-Infinity)-(a.net_profit??-Infinity))}
function renderStudio() {
  const w=studioDefaults();
  document.querySelectorAll('.studio-section').forEach(x=>x.remove());
  const host=$('content'), nav=host.querySelector('nav');
  if(!$('studioNav')){const n=el('span');n.id='studioNav';for(const [id,t] of [['decisions','Decisions'],['monitoring','Monitoring'],['inventory','Inventory'],['trends','Trends']]){const a=el('a',t);a.href='#'+id;n.append(a,document.createTextNode(' · '))}nav.append(n)}
  const add=s=>{s.classList.add('studio-section');host.append(s)};
  const decisions=studioSection('decisions','Bargain decision centre','Review the evidence before buying. Scores and timing are estimates.');
  add(decisions);
  const shortlist=el('article');shortlist.append(el('h3','Today’s top five'));
  for(const x of studioCandidates().filter(x=>x.eligible).slice(0,5)){
    const p=el('p');p.append(link(x.title,x.listing_url),document.createTextNode(' · '+money(x.net_profit)+' estimated profit'));shortlist.append(p)}
  if(shortlist.children.length===1)shortlist.append(el('p','No evidence-backed bargains yet.'));
  decisions.append(shortlist);
  const sort=studioSelect(decisions,'Rank opportunities',[['profit','Profit'],['confidence','Evidence confidence'],['personal','Your decision history']],window.studioSort||'profit');
  const soonLabel=el('label','Ending within 24 hours '),soon=el('input');soon.type='checkbox';soonLabel.append(soon);decisions.append(soonLabel);
  const newLabel=el('label','New in the last 24 hours '),fresh=el('input');fresh.type='checkbox';newLabel.append(fresh);decisions.append(newLabel);
  const localLabel=el('label','Match saved local area '),local=el('input');local.type='checkbox';localLabel.append(local);decisions.append(localLabel);
  const cards=el('div');decisions.append(cards);
  function drawCards(){
    cards.replaceChildren(); const rows=studioCandidates().filter(x=>
      (!soon.checked||(x.insight.hours_remaining!=null&&x.insight.hours_remaining>=0&&x.insight.hours_remaining<=24))&&
      (!fresh.checked||x.insight.newly_seen)&&
      (!local.checked||(w.studio_settings.local_area&&String(x.location||'').toLowerCase().includes(w.studio_settings.local_area.toLowerCase()))));
    const preference={};for(const d of w.decisions){const x=listings.find(l=>l.listing_id===d.listing_id);
      const c=d.category||x?.category||'Other';preference[c]=(preference[c]||0)+(d.outcome==='buy'?1:d.outcome==='skip'?-1:0)}
    if(sort.value==='confidence')rows.sort((a,b)=>b.insight.confidence-a.insight.confidence);
    if(sort.value==='personal')rows.sort((a,b)=>(preference[b.category]||0)-(preference[a.category]||0)||Number(b.eligible)-Number(a.eligible)||(b.net_profit??-Infinity)-(a.net_profit??-Infinity));
    if(!rows.length)cards.append(el('p','No live listings available yet.'));
    for(const x of rows.slice(0,20)){
      const i=x.insight, a=el('article');a.append(link(x.title,x.listing_url),
        el('p',i.recommendation+' · Risk '+i.risk+' · Evidence '+i.confidence+'/100 · '+i.evidence_count+' sales'),
        el('p','Buy '+money(x.purchase_price)+' · '+(x.net_profit==null?'No profit estimate':'Profit '+money(x.net_profit))+
          ' · '+(x.maximum_buy==null?'Maximum buy unknown':'Maximum buy '+money(x.maximum_buy))),
        el('small',(i.within_budget?'Within budget':'Over available budget')+' · '+(i.break_even==null?'Break-even unavailable':'Break-even '+money(i.break_even))));
      const compare=button(studioSelected.has(x.listing_id)?'Remove comparison':'Compare',()=>{if(studioSelected.has(x.listing_id))studioSelected.delete(x.listing_id);else if(studioSelected.size<4)studioSelected.add(x.listing_id);else{message('Compare up to four listings.');return}drawCards();drawCompare()});
      a.append(compare,button('Analyse',()=>{studioListing=x.listing_id;scenarioSelect.value=String(x.listing_id);fillScenario();scenario.scrollIntoView()}));
      if(i.time_to_sell)a.append(el('p','Your category median time to sell: '+i.time_to_sell.days+' days ('+i.time_to_sell.samples+' sales)'));
      if(i.hours_remaining!=null&&i.hours_remaining>=0)a.append(el('small','Listing ends in '+i.hours_remaining+' hours'));
      if(x.location)a.append(el('small',' · '+x.location));
      if(x.manual)a.append(el('p','Manually checked · '+String(x.last_seen_at||'').slice(0,10)));
      cards.append(a);
    }
  }
  sort.onchange=()=>{window.studioSort=sort.value;drawCards()};
  soon.onchange=local.onchange=fresh.onchange=drawCards;
  const comparison=el('article');decisions.append(comparison);
  function drawCompare(){comparison.replaceChildren(el('h3','Side-by-side comparison'));
    for(const x of studioCandidates().filter(x=>studioSelected.has(x.listing_id)))comparison.append(el('p',
      x.title+' · Buy '+money(x.purchase_price)+' · Profit '+(x.net_profit==null?'unknown':money(x.net_profit))+' · '+x.insight.risk+' risk'));
    if(!studioSelected.size)comparison.append(el('small','Select Compare on up to four listings.'))}
  const scenario=el('article');scenario.append(el('h3','What-if calculator and buying checklist'));decisions.append(scenario);
  const choices=studioCandidates();
  const scenarioSelect=studioSelect(scenario,'Listing',[['','Choose a listing'],...choices.map(x=>[x.listing_id,x.title])],studioListing||'');
  let buy,sell,condition,travel,scenarioResult,outcome,checks=[];
  const sg=studioForm(scenario,'Save decision',async()=>{
    const x=choices.find(l=>String(l.listing_id)===scenarioSelect.value);if(!x){message('Choose a listing first.');return}
    w.decisions.push({listing_id:x.listing_id,title:x.title,outcome:outcome.value,decided_at:today,
      predicted_profit:x.net_profit,category:x.category||'Other / Unclassified',checks:checks.filter(c=>c.checked).map(c=>c.value)});await save();
  });
  buy=studioInput(sg,'Purchase price £',0,'number',{min:0,step:'.01'});
  sell=studioInput(sg,'Expected sale £',0,'number',{min:0,step:'.01'});
  condition=studioInput(sg,'Condition adjustment %',0,'number',{min:-100,max:100,step:1});
  travel=studioInput(sg,'Travel £',w.studio_settings.travel,'number',{min:0,step:'.01'});
  outcome=studioSelect(sg,'Decision',[['consider','Consider'],['buy','Buy'],['skip','Skip']],'consider');
  const checkBox=el('div',undefined,'checks');scenario.append(checkBox);
  const travelTool=el('article');travelTool.append(el('h3','Travel cost calculator'));scenario.append(travelTool);
  const miles=studioInput(travelTool,'Return journey miles',0,'number',{min:0,step:'.1'});
  const rate=studioInput(travelTool,'Cost per mile £',0.45,'number',{min:0,step:'.01'});
  travelTool.append(button('Use travel estimate',()=>{travel.value=(Number(miles.value)*Number(rate.value)).toFixed(2);calc()}));
  for(const label of ['Confirm exact model','Check condition','Check included accessories','Confirm collection or postage','Review sold evidence']){
    const l=el('label'),c=el('input');c.type='checkbox';c.value=label;l.append(c,document.createTextNode(label));checkBox.append(l);checks.push(c)}
  scenarioResult=el('p');scenario.append(scenarioResult);
  const marketEvidence=el('div');scenario.append(marketEvidence);
  function calc(){const r=w.rules, b=Number(buy.value), s=Number(sell.value)*(1+Number(condition.value)/100);
    const fixed=Number(r.postage)+Number(r.packaging)+Number(r.repairs)+Number(r.returns)+Number(travel.value);
    const rate=Number(r.fee_rate), net=s*(1-rate)-b-fixed;
    const max=Math.max(0,Math.min(s*(1-rate)-fixed-Number(r.min_profit),(s*(1-rate)-fixed-Number(r.repairs)*Number(r.min_roi)/100)/(1+Number(r.min_roi)/100)));
    scenarioResult.textContent='Estimated profit '+money(net)+' · ROI '+(b+Number(r.repairs)>0?(100*net/(b+Number(r.repairs))).toFixed(1)+'%':'unknown')+
      ' · Break-even sale '+(rate<1?money((b+fixed)/(1-rate)):'unavailable')+' · Maximum buy '+money(max)}
  function fillScenario(){const x=choices.find(l=>String(l.listing_id)===scenarioSelect.value);
    marketEvidence.replaceChildren();
    if(x){buy.value=x.purchase_price;sell.value=x.resale_estimate??0;
      const comparisons=w.comparisons.filter(c=>c.title.toLowerCase()===x.title.toLowerCase());
      for(const c of comparisons)marketEvidence.append(el('p',c.marketplace+' · '+c.kind+' '+money(c.price)+' · '+c.observed_at));
    }calc()}
  scenarioSelect.onchange=fillScenario;for(const i of [buy,sell,condition,travel])i.oninput=calc;
  fillScenario();drawCards();drawCompare();
  const monitoring=studioSection('monitoring','Monitoring and alerts','Saved searches are included in scheduled eBay scans. Browser alerts require this page to stay open.');
  add(monitoring);
  const settings=w.studio_settings;
  let budget,trip,interval,minAlert,enabled,review,area;
  let alertCategories=[];
  const mg=studioForm(monitoring,'Save monitoring preferences',async()=>{
    w.studio_settings={budget:Number(budget.value),travel:Number(trip.value),scan_minutes:interval.value?Number(interval.value):null,
      minimum_alert_profit:Number(minAlert.value),alert_enabled:enabled.checked,stock_review_days:Number(review.value),local_area:area.value.trim(),
      alert_categories:alertCategories.filter(c=>c.checked).map(c=>c.value)};await save();
  });
  budget=studioInput(mg,'Total buying budget £',settings.budget,'number',{min:0,step:'.01'});
  trip=studioInput(mg,'Default travel £',settings.travel,'number',{min:0,step:'.01'});
  interval=studioInput(mg,'Scan interval minutes (blank for default)',settings.scan_minutes,'number',{min:5,max:1440,step:1});
  minAlert=studioInput(mg,'Alert minimum profit £',settings.minimum_alert_profit,'number',{min:0,step:'.01'});
  review=studioInput(mg,'Review stock after days',settings.stock_review_days,'number',{min:1,max:365,step:1});
  area=studioInput(mg,'Local area or postcode prefix',settings.local_area||'','text',{maxlength:80});
  const en=el('label','Enable in-app alerts ');enabled=el('input');enabled.type='checkbox';enabled.checked=settings.alert_enabled;en.append(enabled);mg.append(en);
  const alertCategoryBox=el('div',undefined,'checks');monitoring.append(el('p','Alert categories (leave empty for all)'),alertCategoryBox);
  for(const cat of state.categories){const l=el('label'),c=el('input');c.type='checkbox';c.value=cat;c.checked=(settings.alert_categories||[]).includes(cat);
    l.append(c,document.createTextNode(cat));alertCategoryBox.append(l);alertCategories.push(c)}
  let term,target;
  const sg2=studioForm(monitoring,'Add saved search',async()=>{
    const t=term.value.trim();if(!t)return;
    if(w.searches.some(s=>s.term.toLowerCase()===t.toLowerCase())){message('Search already saved.');return}
    w.searches.push({term:t,enabled:true,target_price:target.value===''?null:Number(target.value)});await save();
  });
  term=studioInput(sg2,'Search term','','text',{required:'',maxlength:100});
  target=studioInput(sg2,'Target buy price £ (optional)','','number',{min:0,step:'.01'});
  for(const [index,s] of w.searches.entries()){
    const a=el('article');const matches=choices.filter(x=>x.title.toLowerCase().includes(s.term.toLowerCase()));
    a.append(el('h3',s.term),el('p',(s.enabled?'Enabled':'Paused')+' · '+matches.length+' matching current listings · '+
      matches.filter(x=>x.eligible).length+' eligible'+(s.target_price==null?'':' · Target '+money(s.target_price))),
      button(s.enabled?'Pause':'Resume',async()=>{s.enabled=!s.enabled;await save()}),
      button('Remove',async()=>{w.searches.splice(index,1);await save()}));
    const stats=studioSearchStats[s.term];if(stats)a.append(el('small',stats.observed+' historical listings · '+stats.buy_decisions+' buy decisions · '+stats.skip_decisions+' skips'));
    monitoring.append(a);
  }
  const alertBox=el('article');alertBox.id='studioAlertBox';monitoring.append(alertBox);
  const reminders=el('article');reminders.append(el('h3','Watchlist reminders'));
  for(const x of watched){const h=x.history||[];
    if(h.length>=2&&h[0].price<h[1].price)reminders.append(el('p',x.title+' · Price dropped '+money(h[1].price-h[0].price)));
    if(x.listing_status!=='active')reminders.append(el('p',x.title+' · Check availability'))}
  if(reminders.children.length===1)reminders.append(el('small','No recent price drops or availability reminders.'));
  monitoring.append(reminders);
  monitoring.append(button('Enable browser notifications',async()=>{
    if(!('Notification' in window)){message('Browser notifications are unavailable.');return}
    studioNotifications=(await Notification.requestPermission())==='granted';
    updateStudioAlerts();
    message(studioNotifications?'Browser notifications enabled for this page.':'Browser notifications were not enabled.');
  }));
  updateStudioAlerts();
  const inventory=studioSection('inventory','Inventory and profit reports','Record costs and sale dates for accurate realised profit and time-to-sell reports.');
  add(inventory);const report=studioInventory;
  inventory.append(el('p','Capital tied up '+money(report.capital_tied_up||0)+' · Budget remaining '+money(report.budget_remaining??settings.budget)),
    el('p','Realised profit '+money(report.realised_profit||0)+' · Recorded expenses '+money(report.expenses||0)),
    el('p',report.median_days_to_sell==null?'Time to sell needs at least three dated sales.':'Your median time to sell '+report.median_days_to_sell+' days ('+report.duration_samples+' sales)'),
    el('p',report.mean_absolute_error==null?'Forecast accuracy needs completed sales with estimates.':'Average absolute forecast error '+money(report.mean_absolute_error)+' across '+report.forecast_samples+' sales'));
  for(const [m,p] of Object.entries(report.monthly||{}).sort().reverse())inventory.append(el('p',m+' · Realised profit '+money(p)));
  for(const [c,v] of Object.entries(report.categories||{}).sort((a,b)=>b[1].profit-a[1].profit))
    inventory.append(el('p',c+' · '+v.sold+'/'+v.purchases+' sold · '+money(v.profit)));
  for(const [index,p] of w.purchases.entries()){
    const item=(report.items||[]).find(r=>r.index===index),a=el('article');
    a.append(el('h3',p.title),el('p',item?.closed?'Sold · Profit '+money(item.profit):'In stock · '+(item?.age_days??'?')+' days'+(item?.review?' · Review price':'')));
    let sold,rc,returned,other,price,suggest,source,asking;
    const ig=studioForm(a,'Save inventory details',async()=>{
      p.sold_at=sold.value||null;p.returned=returned.checked;p.return_cost=Number(rc.value);p.other_costs=Number(other.value);
      p.sale_price=price.value===''?null:Number(price.value);p.listing_title=suggest.value;
      p.asking_price=asking.value===''?null:Number(asking.value);
      p.source_listing_id=source.value?Number(source.value):null;await save();
    });
    sold=studioInput(ig,'Sold on',p.sold_at,'date');price=studioInput(ig,'Sale price £',p.sale_price,'number',{min:0,step:'.01'});
    rc=studioInput(ig,'Return expenses £',p.return_cost||0,'number',{min:0,step:'.01'});
    other=studioInput(ig,'Other expenses £',p.other_costs||0,'number',{min:0,step:'.01'});
    asking=studioInput(ig,'Current asking price £',p.asking_price,'number',{min:0,step:'.01'});
    const rl=el('label','Returned to stock ');returned=el('input');returned.type='checkbox';returned.checked=!!p.returned;rl.append(returned);ig.append(rl);
    suggest=studioInput(ig,'Listing title',p.listing_title||p.title,'text',{maxlength:250});
    source=studioSelect(ig,'Evidence listing',[['','None'],...choices.map(x=>[x.listing_id,x.title])],p.source_listing_id||'');
    const priceHint=el('p');function suggestPrice(){const x=choices.find(l=>String(l.listing_id)===source.value);
      const estimate=x?.resale_estimate;
      priceHint.textContent=estimate!=null?'Evidence-based suggested resale price '+money(estimate):'No linked resale estimate.';
      if(item?.review&&Number(asking.value)>0){const proposed=Math.min(Number(asking.value)*.95,estimate??Infinity);
        priceHint.textContent+=' · Consider reviewing a price of '+money(proposed)+' (5% reduction guide).'}}
    source.onchange=asking.oninput=suggestPrice;suggestPrice();a.append(priceHint);
    let details=studioInput(a,'Item details for description draft',p.title);
    const draft=el('textarea');draft.rows=5;draft.style.width='100%';a.append(button('Suggest title',()=>{
      suggest.value=details.value.trim().replace(/\s+/g,' ').slice(0,80);
    }),button('Draft listing text',()=>{
      draft.value=(suggest.value||p.title)+'\n\nItem details: '+details.value+'\nCondition: [describe condition]\nIncluded items: [list accessories]\nCollection or postage: [confirm details]';
    }),draft);inventory.append(a);
  }
  let reinvest;const rg=studioForm(inventory,'Calculate reinvestment',async()=>{result.textContent='Potential reinvestment '+money(Math.max(0,report.realised_profit||0)*Number(reinvest.value)/100)});
  reinvest=studioInput(rg,'Reinvest %',50,'number',{min:0,max:100});const result=el('p');inventory.append(result);
  const trends=studioSection('trends','Market trends and evidence','Counts reflect the verified sales and active listings in this app, not the entire market.');
  add(trends);const trendSelect=studioSelect(trends,'Product price history',[['','Choose a listing'],...choices.map(x=>[x.listing_id,x.title])],'');
  const chart=el('article');trends.append(chart);
  trendSelect.onchange=()=>{chart.replaceChildren();const x=choices.find(l=>String(l.listing_id)===trendSelect.value);if(!x)return;
    const i=x.insight;chart.append(el('p','Observed active listings '+i.active_listings+' · Recent verified sales '+i.recent_sales+
      ' · '+(i.saturation_ratio==null?'Saturation unknown':'Active/sales ratio '+i.saturation_ratio)));
    studioChart(chart,i.months,'Monthly median sold price');};
  const cats=[...new Set(studioMarket.category_months.map(m=>m.category))];
  const cat=studioSelect(trends,'Category seasonal history',[['','Choose a category'],...cats.map(c=>[c,c])],'');
  const catChart=el('article');trends.append(catChart);
  cat.onchange=()=>{catChart.replaceChildren();const months=studioMarket.category_months.filter(m=>m.category===cat.value);
    studioChart(catChart,months,'Category price history');
    const years=new Set(months.map(m=>m.month.slice(0,4)));
    if(years.size>=2){const counts={};for(const m of months){const k=m.month.slice(5);counts[k]=(counts[k]||0)+m.sales}
      const peak=Object.entries(counts).sort((a,b)=>b[1]-a[1])[0];catChart.append(el('p','Most observed sales by calendar month: '+peak[0]+' ('+peak[1]+' records). Coverage may vary.'));
    }else catChart.append(el('p','Seasonal comparison needs at least two years of observations.'));};
  const cross=el('article');cross.append(el('h3','Marketplace price comparison'));trends.append(cross);
  const crossQuery=studioInput(cross,'Filter recorded comparisons by item','');
  const crossResult=el('div');cross.append(crossResult);
  function drawCross(){crossResult.replaceChildren();const q=crossQuery.value.trim().toLowerCase();
    if(!q){crossResult.append(el('small','Enter an item name to compare its recorded prices.'));return}
    const groups={};for(const c of w.comparisons.filter(c=>c.title.toLowerCase().includes(q))){
      const key=c.marketplace+' · '+c.kind;(groups[key]??=[]).push(c.price)}
    for(const [key,values] of Object.entries(groups)){values.sort((a,b)=>a-b);const n=values.length;
      const med=n%2?values[(n-1)/2]:(values[n/2-1]+values[n/2])/2;
      crossResult.append(el('p',key+' · Median '+money(med)+' · '+n+' observations'))}
    if(!Object.keys(groups).length)crossResult.append(el('small','No matching comparisons recorded.'))}
  crossQuery.oninput=drawCross;drawCross();
  if(!document.getElementById('studioStyle')){const style=el('style');style.id='studioStyle';style.textContent='.studio-bar{display:flex;align-items:center;gap:8px;margin:5px 0}.studio-bar span{display:inline-block;background:#4b86d1;height:12px;max-width:45%;border-radius:3px}.studio-section textarea{background:#111c2e;color:white;border:1px solid #526174;border-radius:6px;padding:8px}.studio-section button{margin:3px}.studio-section input{max-width:100%}@media(max-width:600px){main{padding:10px}section,article{padding:12px}.grid{grid-template-columns:1fr}input:not([type=checkbox]),select{width:100%}nav{gap:8px}.studio-bar small{font-size:11px}}';document.head.append(style)}
  if(studioTimer)clearInterval(studioTimer);
  if(settings.alert_enabled)studioTimer=setInterval(pollStudio,60000);
}
function updateStudioAlerts(){
  const box=$('studioAlertBox');if(!box||!state)return;
  const w=state.workspace, alerts=studioCandidates().filter(x=>x.insight.alert||x.insight.target_hit);
  box.replaceChildren(el('h3','Current alerts'));
  if(!w.studio_settings.alert_enabled){box.append(el('p','Bargain alerts are off. Target matches are still shown.','muted'))}
  for(const x of alerts){box.append(el('p',x.title+' · '+(x.insight.target_hit?'Target price reached':x.insight.newly_seen?'New bargain found':'Profit threshold reached')));
    if(studioNotifications&&!studioSeen.has(x.listing_id)){new Notification('Resale Intelligence',{body:x.title});studioSeen.add(x.listing_id)}}
  if(!alerts.length)box.append(el('p','No matching alerts.'));
}
async function pollStudio(){try{
  const status=await fetch('/scanner/status').then(r=>r.json());
  if(status.last_finished===studioScanTime)return;
  studioScanTime=status.last_finished;
  const data=await request('/api/workspace/listing-choices');listings=data.opportunities;updateStudioAlerts()
}catch{}}
