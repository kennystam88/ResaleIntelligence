/* Additional research, planning and stock tools for the buying workspace. */
let labData={}, labProduct=null, labEvidence=null, labQuick=0;
const labRequest=request;
request=async function(path,options){
  const result=await labRequest(path,options);
  if(path==='/api/workspace/listing-choices')labData=result;
  return result;
};
const labRenderBase=render;
render=function(){labRenderBase();renderLab()};
function labDefaults(){
  const w=state.workspace;
  w.inbox??=[];w.excluded_evidence??=[];w.reviewed_evidence??=[];w.approved_evidence??=[];
  w.lab_settings??={misspelling_searches:false,clearance_searches:false,
    dashboard_sections:['inbox','analysis','evidence','money','stock','review'],weekly_reinvestment:50};
  return w;
}
function labSection(id,title,description){
  const s=studioSection('lab-'+id,title,description);s.classList.add('lab-section');return s;
}
function labItem(id){return listings.find(x=>x.listing_id===id)}
function labButton(text,fn){return button(text,async()=>{try{await fn()}catch(e){message(e.message)}})}
function labInput(parent,label,value=0,attrs={}){
  return studioInput(parent,label,value,'number',{min:0,step:'.01',...attrs});
}
function labCalculator(parent,title,fields,calculate){
  const a=el('article');a.append(el('h3',title));parent.append(a);
  const g=el('div',undefined,'grid');a.append(g);const inputs={};
  for(const [key,label,value,attrs] of fields)inputs[key]=labInput(g,label,value,attrs);
  const out=el('p');a.append(out);
  function update(){const v={};for(const [k,i] of Object.entries(inputs))v[k]=Number(i.value);
    out.textContent=calculate(v)}
  for(const i of Object.values(inputs))i.oninput=update;
  update();return a;
}
function labCSV(name,headers,rows){
  const quote=v=>'"'+String(v??'').replace(/"/g,'""')+'"';
  const csv=[headers,...rows].map(r=>r.map(quote).join(',')).join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  const a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function renderLab(){
  const w=labDefaults(), host=$('content'), nav=host.querySelector('nav');
  document.querySelectorAll('.lab-section').forEach(n=>n.remove());
  if(!$('labNav')){const n=el('span');n.id='labNav';const a=el('a','Research & planning');a.href='#lab-inbox';n.append(a);nav.append(n)}
  const labels={inbox:'Opportunity inbox',analysis:'Listing research',evidence:'Evidence review',money:'Money planner',stock:'Stock control',review:'Weekly review'};
  const controls=labSection('settings','Workspace layout and searches','Choose the tools shown here and optionally expand scheduled searches.');
  host.append(controls);
  const checks={};for(const [id,label] of Object.entries(labels)){
    const l=el('label'),c=el('input');c.type='checkbox';c.checked=w.lab_settings.dashboard_sections.includes(id);
    l.append(c,document.createTextNode(' '+label));controls.append(l);checks[id]=c;
  }
  function option(label,value){const l=el('label'),c=el('input');c.type='checkbox';c.checked=value;l.append(c,document.createTextNode(' '+label));controls.append(l);return c}
  const miss=option('Search common misspellings, up to 10 extra searches per scan',w.lab_settings.misspelling_searches);
  const clearance=option('Search clearance and job lots, 3 extra searches per scan',w.lab_settings.clearance_searches);
  controls.append(labButton('Save layout and search choices',async()=>{
    w.lab_settings.dashboard_sections=Object.keys(checks).filter(k=>checks[k].checked);
    w.lab_settings.misspelling_searches=miss.checked;w.lab_settings.clearance_searches=clearance.checked;await save();
  }));
  const sections={};for(const [id,label] of Object.entries(labels)){
    sections[id]=labSection(id,label);host.append(sections[id]);
    sections[id].hidden=!w.lab_settings.dashboard_sections.includes(id);
  }
  const inbox=sections.inbox;
  inbox.append(el('p','Review new listings, record a note or dismiss them. Quick review moves through the current shortlist.'));
  const filter=studioSelect(inbox,'Inbox status',[['new','New'],['reviewed','Reviewed'],['dismissed','Dismissed'],['all','All']],'new');
  const quick=el('article'), list=el('div');inbox.append(quick,list);
  const all=studioCandidates();
  function itemState(id){return w.inbox.find(i=>i.listing_id===id)||{listing_id:id,status:'new',note:'',specification_checks:[]}}
  function setItem(id,changes){let i=w.inbox.find(x=>x.listing_id===id);if(!i){i=itemState(id);w.inbox.push(i)}Object.assign(i,changes)}
  async function mark(id,status){const x=labItem(id),rank=all.findIndex(r=>r.listing_id===id)+1;
    setItem(id,{status,...(status==='new'?{}:{last_profit:x?.net_profit??null,last_rank:rank||null})});await save()}
  function drawInbox(){
    const rows=all.filter(x=>filter.value==='all'||itemState(x.listing_id).status===filter.value);
    list.replaceChildren();quick.replaceChildren(el('h3','Quick decision'));
    labQuick=Math.min(labQuick,Math.max(0,rows.length-1));const x=rows[labQuick];
    if(x){quick.append(link(x.title,x.listing_url),el('p','Buy '+money(x.purchase_price)+' · '+(x.net_profit==null?'Profit unknown':money(x.net_profit)+' estimated profit')),
      labButton('Previous',()=>{labQuick=Math.max(0,labQuick-1);drawInbox()}),
      labButton('Next',()=>{labQuick=Math.min(rows.length-1,labQuick+1);drawInbox()}),
      labButton('Reviewed',()=>mark(x.listing_id,'reviewed')),labButton('Dismiss',()=>mark(x.listing_id,'dismissed')));
    }else quick.append(el('p','No listings in this view.'));
    for(const r of rows.slice(0,50)){const a=el('article'),s=itemState(r.listing_id);
      a.append(link(r.title,r.listing_url),el('p',(r.lab.flags||[]).join(' · ')||'No title flags'));
      const note=studioInput(a,'Review note',s.note);a.append(labButton('Save note',async()=>{setItem(r.listing_id,{note:note.value});await save()}),
        labButton('Mark reviewed',()=>mark(r.listing_id,'reviewed')),labButton('Dismiss',()=>mark(r.listing_id,'dismissed')),
        labButton('Restore to new',()=>mark(r.listing_id,'new')));list.append(a)}
  }
  filter.onchange=()=>{labQuick=0;drawInbox()};drawInbox();
  const analysis=sections.analysis;
  analysis.append(el('p','Listing clues are based on titles and recorded evidence. Check the actual item before making an offer.'));
  const discovery=el('article');discovery.append(el('h3','Opportunity map and overlooked listings'));analysis.append(discovery);
  const categories={};for(const x of all){const c=x.category||'Unclassified';const b=categories[c]??={count:0,eligible:0};
    b.count++;if(x.eligible)b.eligible++}
  for(const [c,v] of Object.entries(categories).sort((a,b)=>b[1].eligible-a[1].eligible))
    discovery.append(el('p',c+' · '+v.eligible+' eligible / '+v.count+' observed'));
  const overlooked=all.filter(x=>x.lab.overlooked).slice(0,5);
  discovery.append(el('h3','Potentially overlooked bargains'));
  for(const x of overlooked)discovery.append(link(x.title,x.listing_url),el('small',' · '+x.lab.discount_pct+'% below resale'));
  if(!overlooked.length)discovery.append(el('small','No matching overlooked-listing clues yet.'));
  discovery.append(el('h3','Undervalued candidates'));
  for(const x of all.filter(x=>x.lab.undervalued).slice(0,10))discovery.append(link(x.title,x.listing_url),
    el('small',' · '+x.lab.discount_pct+'% below estimated resale'));
  const bundles=all.filter(x=>x.lab.flags.includes('Possible bundle')||x.lab.flags.includes('Clearance wording')).slice(0,10);
  discovery.append(el('h3','Bundle and clearance leads'));
  for(const x of bundles)discovery.append(link(x.title,x.listing_url),el('small',' · '+x.lab.flags.join(', ')));
  if(!bundles.length)discovery.append(el('small','No matching bundle or clearance wording.'));
  const pick=studioSelect(analysis,'Research listing',[['','Choose a listing'],...all.map(x=>[x.listing_id,x.title])],labProduct||'');
  const detail=el('article');analysis.append(detail);
  function drawAnalysis(){
    detail.replaceChildren();const x=labItem(Number(pick.value));if(!x)return;labProduct=x.listing_id;
    const l=x.lab;detail.append(link(x.title,x.listing_url),
      el('p',l.discount_pct==null?'No resale benchmark for discount calculation.':l.discount_pct+'% below estimated resale before costs'),
      el('p','Suggested opening offer '+money(l.opening_offer)+(x.maximum_buy==null?' · Maximum unknown':' · Maximum '+money(x.maximum_buy))),
      el('p',l.risk_adjusted_profit==null?'Risk-adjusted profit unavailable.':'Confidence-weighted profit '+money(l.risk_adjusted_profit)),
      el('p',l.downside_profit==null?'Downside estimate unavailable.':'Profit at lowest comparable price '+money(l.downside_profit)),
      el('p',l.profit_per_day==null?'Profit per day needs your dated sales history.':'Estimated profit per day '+money(l.profit_per_day)),
      el('p',(l.flags||[]).join(' · ')||'No title warnings'));
    if(l.possible_relist)detail.append(el('small','Matching seller and title records may indicate a relist. Confirm manually.'));
    const prior=itemState(x.listing_id),rank=all.findIndex(r=>r.listing_id===x.listing_id)+1;
    if(prior.last_rank)detail.append(el('p','Rank since last review '+(prior.last_rank-rank)+' places (positive means higher).'+
      (prior.last_profit!=null&&x.net_profit!=null?' Profit change '+money(x.net_profit-prior.last_profit):'')));
    for(const reason of l.explanation||[])detail.append(el('small',reason+' · '));
    const alternatives=el('div');alternatives.append(el('h3','Alternative models'));
    for(const id of l.alternatives){const a=labItem(id);if(a)alternatives.append(el('p',a.title+' · '+(a.net_profit==null?'Unknown profit':money(a.net_profit))),
      labButton('Research '+a.title,()=>{pick.value=String(id);drawAnalysis()}))}
    detail.append(alternatives);
    const current=itemState(x.listing_id), spec=el('div',undefined,'checks'), selected=[];
    detail.append(el('h3','Specification checklist'),spec);
    for(const text of ['Exact model','Variant or capacity','Condition','Included accessories','Serial or edition where relevant']){
      const label=el('label'),c=el('input');c.type='checkbox';c.value=text;c.checked=current.specification_checks?.includes(text);
      label.append(c,document.createTextNode(text));spec.append(label);selected.push(c);
    }
    detail.append(labButton('Save specification checks',async()=>{setItem(x.listing_id,{specification_checks:selected.filter(c=>c.checked).map(c=>c.value)});await save()}),
      labButton('Review sold evidence',()=>{labProduct=x.listing_id;openEvidence(x.product_id);sections.evidence.hidden=false;sections.evidence.scrollIntoView()}));
  }
  pick.onchange=drawAnalysis;drawAnalysis();
  const evidence=sections.evidence;
  evidence.append(el('p','Review individual completed-sale records. Excluded records stop contributing to valuations and trend charts.'));
  const products=[...new Map(all.filter(x=>x.product_id).map(x=>[x.product_id,x])).values()];
  const queue=el('article');queue.append(el('h3','Evidence collection inbox'));evidence.append(queue);
  for(const x of products.filter(x=>!x.valuation?.valuation_available||x.valuation?.freshness!=='recent').slice(0,20))
    queue.append(labButton(x.title,()=>openEvidence(x.product_id)));
  queue.append(link('Open full evidence collection queue',location.origin+'/evidence'));
  const ep=studioSelect(evidence,'Evidence product',[['','Choose a product'],...products.map(x=>[x.product_id,x.title])],labEvidence||'');
  const evidenceBody=el('div');evidence.append(evidenceBody);
  async function openEvidence(id){
    if(!id){evidenceBody.replaceChildren(el('p','This listing has no matched product.'));return}
    labEvidence=id;ep.value=String(id);evidenceBody.replaceChildren(el('p','Loading evidence…'));
    try{
      const data=await request('/api/workspace/evidence/'+id);
      if(Number(ep.value)!==Number(id))return;
      evidenceBody.replaceChildren(el('h3','Valuation evidence'));
      const x=products.find(r=>r.product_id===id), sales=data.sales||[];
      if(x){const v=x.valuation||{};evidenceBody.append(el('p','Current valuation: '+(x.resale_estimate==null?'Unavailable':money(x.resale_estimate))+
        ' · '+(v.sales_count||0)+' comparable sales · '+(v.confidence_score||0)+'/100 confidence'),
        el('p','Matching checks product, specification, condition and outliers. Condition adjustments may apply.'),
        el('p','Exact condition matches '+(v.exact_matches||0)+' · Adjusted matches '+(v.adjusted_matches||0)+
          ' · Outliers removed '+(v.outliers_removed||0)+(v.minimum_price!=null?' · Range '+money(v.minimum_price)+'–'+money(v.maximum_price):'')),
        el('small','The estimate uses the median of matched, condition-adjusted sale prices after outlier removal.'));
        if((v.sales_count||0)<4||(v.recent_sales_count||0)<3||(v.confidence_score||0)<70){
          const research=el('article');research.append(el('h3','Claude web research (not verified evidence)'),
            el('p','On demand, Claude can search for completed prices and assess this opportunity. Its research will not be added as sold data or change the BUY score.'));
          const ask=labButton('Ask Claude to research this listing',async()=>{
            ask.disabled=true;research.append(el('p','Searching the web…'));
            try{
              const result=await request('/api/ai-research/'+x.listing_id,{method:'POST'});
              research.replaceChildren(el('h3','Claude research (not verified evidence)'),el('p',result.assessment),
                el('p',result.disclaimer));
              for(const source of result.sources||[])research.append(link(source.title,source.url),document.createTextNode(' · '));
            }finally{ask.disabled=false}
          });
          research.append(ask);evidenceBody.append(research);
        }
      }
      const included=sales.filter(s=>(s.verified||w.approved_evidence.includes(s.id))&&!w.excluded_evidence.includes(s.id)), byCondition={},bySource={};
      const latest=included.map(s=>String(s.sold_at||'').slice(0,10)).filter(Boolean).sort().at(-1);
      if(!latest||Date.now()-Date.parse(latest)>90*86400000)evidenceBody.append(el('p','Evidence review due · No included sale in the last 90 days.'));
      for(const s of included){(byCondition[s.condition||'Unknown']??=[]).push(s.sale_price);
        bySource[s.data_source||s.marketplace]=(bySource[s.data_source||s.marketplace]||0)+1}
      for(const [source,n] of Object.entries(bySource))evidenceBody.append(el('p',source+' · '+n+' records'));
      for(const [condition,prices] of Object.entries(byCondition)){
        prices.sort((a,b)=>a-b);const n=prices.length, med=n%2?prices[(n-1)/2]:(prices[n/2-1]+prices[n/2])/2;
        evidenceBody.append(el('p',condition+' · '+n+' records · '+money(prices[0])+' to '+money(prices[n-1])+' · Median '+money(med)));
      }
      const chart=el('article');chart.append(el('h3','Price distribution of available records'));
      const bins={};for(const s of included){const k=Math.floor(s.sale_price/10)*10;bins[k]=(bins[k]||0)+1}
      for(const [p,n] of Object.entries(bins).sort((a,b)=>Number(a[0])-Number(b[0]))){
        const line=el('div',undefined,'studio-bar'),bar=el('span');bar.style.width=Math.min(45,n/Math.max(included.length,1)*100)+'%';
        line.append(el('small',money(p)+'–'+money(Number(p)+10)),bar,el('small',String(n)));chart.append(line)}
      evidenceBody.append(chart);
      if(!sales.length)evidenceBody.append(el('p','No completed-sale records for this product.'));
      for(const s of sales){
        const a=el('article'),excluded=w.excluded_evidence.includes(s.id),reviewed=w.reviewed_evidence.includes(s.id);
        a.append(el('h3',s.title),el('p',money(s.sale_price)+' · '+(s.condition||'Unknown condition')+' · '+String(s.sold_at||'Undated').slice(0,10)),
          el('small',(s.data_source||s.marketplace)+' · '+(excluded?'Excluded':w.approved_evidence.includes(s.id)?'Approved':
            !s.verified?'Unverified':reviewed?'Reviewed':'Verified')));
        if(s.listing_url)a.append(link('Evidence source',s.listing_url));
        a.append(labButton(excluded?'Restore record':'Exclude record',async()=>{
          w.excluded_evidence=excluded?w.excluded_evidence.filter(i=>i!==s.id):[...w.excluded_evidence,s.id];
          if(!w.reviewed_evidence.includes(s.id))w.reviewed_evidence.push(s.id);await save();
        }));
        if(!s.verified&&!w.approved_evidence.includes(s.id)&&!excluded)a.append(labButton('Approve record',async()=>{
          if(!confirm('Have you checked the exact product, condition and completed sale price?'))return;
          w.approved_evidence.push(s.id);if(!w.reviewed_evidence.includes(s.id))w.reviewed_evidence.push(s.id);await save();
        }));
        a.append(labButton('Mark reviewed',async()=>{if(!w.reviewed_evidence.includes(s.id))w.reviewed_evidence.push(s.id);await save()}));
        evidenceBody.append(a);
      }
    }catch(e){evidenceBody.replaceChildren(el('p',e.message))}
  }
  ep.onchange=()=>{if(ep.value)openEvidence(Number(ep.value));else{labEvidence=null;evidenceBody.replaceChildren()}};
  if(labEvidence)openEvidence(labEvidence);
  const moneySection=sections.money;
  const plan=labData.budget_plan||{};moneySection.append(el('h3','Budget combinations'),
    el('p','Best confidence-weighted combination of up to three items from the top 20 eligible candidates. Costs shown are purchase prices.'));
  for(const id of plan.listing_ids||[]){const x=labItem(id);if(x)moneySection.append(el('p',x.title+' · '+money(x.purchase_price)))}
  moneySection.append(el('p','Purchase total '+money(plan.cost||0)+' · Remaining '+money(plan.remaining||0)+
    ' · Weighted profit '+money(plan.risk_adjusted_profit||0)));
  const capital=labData.lab_inventory?.capital_by_category||{};
  const concentration=el('article');concentration.append(el('h3','Category concentration'));moneySection.append(concentration);
  for(const [c,v] of Object.entries(capital))concentration.append(el('p',c+' · '+money(v.amount)+' · '+v.share+'%'+(v.share>=50?' · High concentration':'')));
  if(!Object.keys(capital).length)concentration.append(el('small','No stock capital recorded.'));
  const cash=el('article');cash.append(el('h3','Cash-flow calendar'));moneySection.append(cash);
  const days=studioInventory.median_days_to_sell;
  if(days==null)cash.append(el('p','Forecast dates require at least three dated sales.'));
  else for(const p of w.purchases.filter(p=>p.sale_price==null||p.returned)){
    const d=new Date(p.bought_at+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+Math.round(days));
    cash.append(el('p',d.toISOString().slice(0,10)+' · '+p.title+' · Estimated return of capital '+money(p.purchase_price)));
  }
  labCalculator(moneySection,'Repair economics',[
    ['as','Expected sale as-is £',50],['fixed','Expected sale repaired £',80],['repair','Repair cost £',15],['buy','Purchase cost £',25]
  ],v=>{const f=1-w.rules.fee_rate, before=v.as*f-v.buy,after=v.fixed*f-v.buy-v.repair;
    return 'Before other costs, as-is profit '+money(before)+' · Repaired '+money(after)+' · Repair benefit '+money(after-before)});
  labCalculator(moneySection,'Loss-limit planner',[
    ['buy','Purchase price £',50],['sale','Low sale price £',40],['cost','Other costs £',10],['limit','Maximum acceptable loss £',10]
  ],v=>{const net=v.sale*(1-w.rules.fee_rate)-v.buy-v.cost;
    return 'Downside profit '+money(net)+' · '+(net < -v.limit?'Exceeds loss limit':'Within loss limit')});
  labCalculator(moneySection,'Bundle versus separate sales',[
    ['bundle','Combined sale price £',80],['unit','Average individual sale £',35],['count','Number of items',3,{step:1}],['extra','Extra costs per separate sale £',5]
  ],v=>{const n=Math.floor(v.count),combined=v.bundle*(1-w.rules.fee_rate),split=n*(v.unit*(1-w.rules.fee_rate)-v.extra);
    return 'Combined proceeds '+money(combined)+' · Separate proceeds '+money(split)+' · Difference '+money(split-combined)});
  const bundle=el('article');bundle.append(el('h3','Itemised bundle valuation'));moneySection.append(bundle);
  const components=el('div'), bundleOut=el('p');bundle.append(components);
  const componentRows=[];
  function bundleTotal(){let total=0;for(const r of componentRows)total+=Number(r.qty.value)*Number(r.price.value);
    bundleOut.textContent='Individual resale total '+money(total)+' · After selling fees '+money(total*(1-w.rules.fee_rate))+
      ' before postage and other costs'}
  function addComponent(){const row=el('div',undefined,'grid');components.append(row);
    const name=studioInput(row,'Component',''),qty=labInput(row,'Quantity',1,{step:1}),price=labInput(row,'Resale per item £',0);
    const r={name,qty,price};componentRows.push(r);qty.oninput=price.oninput=bundleTotal;
    row.append(labButton('Remove component',()=>{componentRows.splice(componentRows.indexOf(r),1);row.remove();bundleTotal()}));bundleTotal()}
  bundle.append(labButton('Add component',addComponent),bundleOut);addComponent();
  labCalculator(moneySection,'Growth simulator',[
    ['capital','Starting capital £',250],['roi','Profit per cycle %',20],['cycles','Cycles per month',1,{step:1,max:10}],
    ['reinvest','Reinvest profit %',50,{max:100}],['months','Months',12,{step:1,max:36}]
  ],v=>{let capital=v.capital,withdrawn=0;for(let i=0;i<Math.floor(v.months)*Math.floor(v.cycles);i++){
    const profit=capital*v.roi/100;capital+=profit*v.reinvest/100;withdrawn+=profit*(1-v.reinvest/100)}
    return 'Illustrative ending capital '+money(capital)+' · Withdrawn profit '+money(withdrawn)});
  const stock=sections.stock;
  stock.append(el('p','Track stock references, storage, preparation and sales channels.'));
  const issues=labData.lab_inventory?.issues||[];
  const savings=w.purchases.reduce((n,p)=>n+Math.max(0,(p.original_asking_price||0)-p.purchase_price),0);
  stock.append(el('p','Recorded negotiation savings '+money(savings)));
  const reconcile=el('article');reconcile.append(el('h3','Stock reconciliation'));stock.append(reconcile);
  if(!issues.length)reconcile.append(el('p','No recorded reconciliation issues.'));
  for(const issue of issues)reconcile.append(el('p',issue));
  async function photoData(file){
    const url=URL.createObjectURL(file);
    try{
      const image=new Image();image.src=url;await image.decode();
      const scale=Math.min(1,900/Math.max(image.width,image.height)),canvas=document.createElement('canvas');
      canvas.width=Math.round(image.width*scale);canvas.height=Math.round(image.height*scale);
      canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);
      let quality=.8,data=canvas.toDataURL('image/jpeg',quality);
      while(data.length>400000&&quality>.3){quality-=.1;data=canvas.toDataURL('image/jpeg',quality)}
      if(data.length>400000)throw Error('Photo is too large after resizing.');
      return data;
    }finally{URL.revokeObjectURL(url)}
  }
  for(const p of w.purchases){
    const a=el('article');a.append(el('h3',p.title));stock.append(a);
    const ref=studioInput(a,'Stock reference',p.stock_ref||'','text',{maxlength:40});
    const location=studioInput(a,'Storage location',p.storage_location||'','text',{maxlength:100});
    const listed=studioInput(a,'Listed on',p.listed_channel||'','text',{maxlength:80});
    const sold=studioInput(a,'Sold on marketplace',p.sold_channel||'','text',{maxlength:80});
    const original=labInput(a,'Original asking price £',p.original_asking_price??'',{});
    const prep=el('div',undefined,'checks'), pc=[];a.append(el('h3','Preparation'),prep);
    for(const text of ['Cleaned','Tested','Photographed','Description ready','Listed','Packed']){
      const l=el('label'),c=el('input');c.type='checkbox';c.value=text;c.checked=(p.preparation||[]).includes(text);
      l.append(c,document.createTextNode(text));prep.append(l);pc.push(c)}
    let photos=[...(p.photos||[])];const gallery=el('div');a.append(el('h3','Stock photos'),gallery);
    function drawPhotos(){gallery.replaceChildren();photos.forEach((src,i)=>{
      const img=el('img');img.src=src;img.alt='Stock photo '+(i+1);img.style.maxWidth='140px';img.style.maxHeight='120px';
      gallery.append(img,labButton('Remove photo',()=>{photos.splice(i,1);drawPhotos()}))})}
    drawPhotos();
    const upload=studioInput(a,'Add photos (up to three)','','file',{accept:'image/*',multiple:''});
    upload.onchange=async()=>{try{
      const files=[...upload.files];if(files.length+photos.length>3)throw Error('Keep up to three photos per item.');
      const added=await Promise.all(files.map(photoData));
      const otherSize=w.purchases.reduce((n,q)=>n+(q===p?0:(q.photos||[]).reduce((t,v)=>t+v.length,0)),0);
      if(otherSize+[...photos,...added].reduce((n,v)=>n+v.length,0)>6000000)throw Error('Workspace photo limit is 6 MB.');
      photos.push(...added);drawPhotos();upload.value='';
    }catch(e){message(e.message);upload.value=''}};
    a.append(labButton('Save stock details',async()=>{
      p.stock_ref=ref.value.trim();p.storage_location=location.value;p.listed_channel=listed.value;p.sold_channel=sold.value;
      p.original_asking_price=original.value===''?null:Number(original.value);
      p.preparation=pc.filter(c=>c.checked).map(c=>c.value);p.photos=photos;await save();
    }));
  }
  stock.append(labButton('Export inventory CSV',()=>labCSV('resale-inventory.csv',
    ['Stock reference','Item','Category','Bought','Purchase price','Sale price','Sold date','Fees','Postage','Other costs','Return costs','Returned','Storage','Listed on','Sold on marketplace','Profit'],
    w.purchases.map(p=>[p.stock_ref,p.title,p.category,p.bought_at,p.purchase_price,p.sale_price,p.sold_at,p.fees,p.postage,p.other_costs,p.return_cost,p.returned,
      p.storage_location,p.listed_channel,p.sold_channel,p.sale_price!=null&&!p.returned?
      (p.sale_price-p.purchase_price-(p.fees||0)-(p.postage||0)-(p.other_costs||0)-(p.return_cost||0)).toFixed(2):'']))));
  const review=sections.review, week=labData.weekly_review||{};
  review.append(el('p',(week.start||'')+' to '+(week.end||'')),el('p','Realised profit '+money(week.profit||0)+' · '+(week.sales||0)+' sales'),
    el('p',(week.decisions||0)+' decisions · '+(week.skipped||0)+' skipped with estimates'),
    el('p','Skipped estimates '+money(week.skipped_estimates||0)+' are hypothetical and were not earned.'));
  const notes=el('textarea');notes.rows=5;notes.style.width='100%';notes.value=w.lab_settings.weekly_notes||'';
  review.append(el('h3','Lessons and next actions'),notes,labButton('Save weekly notes',async()=>{w.lab_settings.weekly_notes=notes.value.slice(0,4000);await save()}),
    labButton('Export weekly review CSV',()=>labCSV('resale-weekly-review.csv',['Start','End','Sales','Profit','Decisions','Skipped','Skipped estimates','Notes'],
      [[week.start,week.end,week.sales,week.profit,week.decisions,week.skipped,week.skipped_estimates,w.lab_settings.weekly_notes]])));
}
