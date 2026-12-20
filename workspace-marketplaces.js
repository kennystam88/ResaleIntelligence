/* Manual sourcing for marketplaces without a confirmed live listings feed. */
let marketEditing=null;
const marketRenderBase=render;
render=function(){marketRenderBase();renderMarketSourcing()};
function renderMarketSourcing(){
  document.querySelectorAll('.market-sourcing').forEach(x=>x.remove());
  const host=$('content'), nav=host.querySelector('nav');
  if(!$('marketSourceNav')){const a=el('a','Marketplace sourcing');a.id='marketSourceNav';a.href='#market-sourcing';nav.append(a)}
  const section=studioSection('market-sourcing','Gumtree and Vinted sourcing',
    'Add a listing you have checked. Prices and availability are updated manually. These listings are evaluated alongside eBay.');
  section.classList.add('market-sourcing');host.prepend(section);
  const form=el('form'), grid=el('div',undefined,'grid');form.append(grid);section.append(form);
  const marketplace=studioSelect(grid,'Marketplace',[['Gumtree','Gumtree'],['Vinted','Vinted']],'Gumtree');
  const title=studioInput(grid,'Listing title','','text',{required:'',maxlength:250});
  const brand=studioInput(grid,'Brand','','text',{required:'',maxlength:80});
  const model=studioInput(grid,'Exact model or style','','text',{required:'',maxlength:120});
  const category=studioSelect(grid,'Category',state.categories.map(c=>[c,c]),'Other / Unclassified');
  const condition=studioSelect(grid,'Condition',['New','Like New','Refurbished','Used','Used - Working',
    'Used - Complete','Used - Incomplete','For Parts'].map(c=>[c,c]),'Used');
  const url=studioInput(grid,'Listing link','','url',{required:'',maxlength:1000});
  const asking=studioInput(grid,'Asking price £',0,'number',{required:'',min:0,step:'.01'});
  const delivery=studioInput(grid,'Delivery or collection £',0,'number',{min:0,step:'.01'});
  const fee=studioInput(grid,'Buyer fee £',0,'number',{min:0,step:'.01'});
  const total=el('p');form.append(total);
  function updateTotal(){total.textContent='Total buying cost '+money(Number(asking.value)+Number(delivery.value)+Number(fee.value))}
  for(const i of [asking,delivery,fee])i.oninput=updateTotal;updateTotal();
  const submit=el('button',marketEditing?'Update listing':'Add listing');form.append(submit);
  function reset(){marketEditing=null;form.reset();submit.textContent='Add listing';updateTotal()}
  form.append(labButton('Clear form',reset));
  async function refresh(text){
    await load();message(text);
  }
  form.onsubmit=async e=>{
    e.preventDefault();submit.disabled=true;
    try{
      await request('/api/workspace/manual-listings',{method:'POST',body:JSON.stringify({
        listing_id:marketEditing,marketplace:marketplace.value,title:title.value,brand:brand.value,model:model.value,category:category.value,
        condition:condition.value,url:url.value,asking_price:Number(asking.value),
        delivery:Number(delivery.value),buyer_fee:Number(fee.value)})});
      marketEditing=null;await refresh('Marketplace listing saved.');
    }catch(err){message(err.message)}finally{submit.disabled=false}
  };
  const saved=el('article');saved.append(el('h3','Recorded listings'));section.append(saved);
  const rows=labData.manual_listings||[];
  if(!rows.length)saved.append(el('p','No manually recorded listings yet.'));
  for(const row of rows){
    const a=el('article');a.append(link(row.title,row.listing_url),el('p',row.marketplace+' · '+row.listing_status+
      ' · '+money(row.purchase_price)+' total · Checked '+String(row.last_seen_at||'').slice(0,10)));
    a.append(labButton('Edit or recheck',()=>{
      marketEditing=row.id;marketplace.value=row.marketplace;title.value=row.title;brand.value=row.brand;model.value=row.model;
      category.value=row.category;condition.value=row.condition;url.value=row.listing_url;
      asking.value=row.details.asking_price;delivery.value=row.details.delivery;fee.value=row.details.buyer_fee;
      submit.textContent='Update listing';updateTotal();section.scrollIntoView();
    }));
    if(row.listing_status==='active')a.append(labButton('Archive listing',async()=>{
      await request('/api/workspace/manual-listings/'+row.id+'/archive',{method:'POST'});
      await refresh('Listing archived.');
    }));
    saved.append(a);
  }
  const evidence=el('article');evidence.append(el('h3','Record a completed sale'),
    el('p','Only record a price when you have checked that the exact item sold for that amount.'));
  section.append(evidence);
  const ef=el('form'), eg=el('div',undefined,'grid');ef.append(eg);evidence.append(ef);
  const product=studioSelect(eg,'Recorded product',[['','Choose a product'],...rows.map(r=>[r.id,r.title])],'');
  const soldPrice=studioInput(eg,'Actual sold price £','','number',{required:'',min:'.01',step:'.01'});
  const soldDate=studioInput(eg,'Sold date','','date',{required:'',max:today});
  const source=studioInput(eg,'Completed-sale evidence link','','url',{required:''});
  const confirmed=el('input');confirmed.type='checkbox';confirmed.required=true;
  const label=el('label','I checked the exact item, condition and sold price ');label.append(confirmed);ef.append(label);
  const eb=el('button','Record sold evidence');ef.append(eb);
  ef.onsubmit=async e=>{
    e.preventDefault();const row=rows.find(r=>String(r.id)===product.value);
    if(!row){message('Choose a recorded product.');return}
    eb.disabled=true;
    try{
      await request('/api/admin/completed-sales',{method:'POST',body:JSON.stringify({
        brand:row.brand,model:row.model,category:row.category,marketplace:row.marketplace,
        title:row.title,sale_price:Number(soldPrice.value),condition:row.condition,
        sold_at:soldDate.value,evidence_url:source.value})});
      await refresh('Completed-sale evidence recorded.');
    }catch(err){message(err.message)}finally{eb.disabled=false}
  };
}
