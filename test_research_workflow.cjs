const test=require("node:test");
const assert=require("node:assert/strict");
const R=require("./research-workflow.js");
const now=Date.parse("2026-12-20T12:00:00Z");
const item={brand:"Makita",model:"DHP482",category:"Power Tools",condition:"Used",
  title:"Makita DHP482 cordless drill",purchase_price:40};
const costs={fee:10,post:4,pack:1,repair:0,returns:0,target:10,roi:20};
function sale(i,extra={}) {
  return {...item,marketplace:"eBay UK",sale_price:90+i,sold_at:"2026-12-10",
    evidence_url:"https://www.ebay.co.uk/itm/"+(100000000+i),...extra};
}
test("reviewed comparable sales drive profit and maximum buy",()=>{
  const a=R.assess(item,[1,2,3,4].map(i=>sale(i)),costs,now);
  assert.equal(a.estimate,92.5); assert.equal(a.profit,38.25);
  assert.equal(a.recent,4); assert.equal(a.candidate,true);
});
test("thin or old evidence cannot produce a candidate",()=>{
  assert.equal(R.assess(item,[sale(1)],costs,now).candidate,false);
  assert.equal(R.assess(item,[1,2,3,4].map(i=>sale(i,{sold_at:"2025-01-01"})),costs,now),null);
});
test("different conditions and repeated item IDs do not inflate evidence",()=>{
  const a=R.assess(item,[sale(1),sale(1,{evidence_url:"https://www.ebay.co.uk/itm/name/100000001?x=2"}),
    sale(2,{condition:"New"}),sale(3)],costs,now);
  assert.equal(a.count,2); assert.equal(a.candidate,false);
});
test("capacity and ambiguous specifications are kept separate",()=>{
  const phone={brand:"Apple",model:"iPhone 14",category:"Phones and Tablets",condition:"Used",title:"Apple iPhone 14 128GB"};
  assert.equal(R.group({...phone,title:"Apple iPhone 14"}),null);
  assert.equal(R.group({...phone,title:"Apple iPhone 14 128GB / 256GB"}),null);
  assert.notEqual(R.group(phone).key,R.group({...phone,title:"Apple iPhone 14 256GB"}).key);
});
test("invalid dates, future sales, missing titles and parts are rejected",()=>{
  for (const extra of [{sold_at:"2026-02-30"},{sold_at:"2027-01-01"},{title:"Makita DHP482 stator replacement"},
    {title:"Other product"},{evidence_url:""},{sale_price:0}])
    assert.ok(R.validate(sale(1,extra),now));
});
test("CSV preserves quotes and commas and rejects incomplete input",()=>{
  const row=sale(1,{title:'Makita DHP482 drill, "used"'});
  const parsed=R.parseCSV(R.csv([row]));
  assert.equal(parsed[0].title,row.title); assert.equal(parsed[0].sale_price,"91");
  assert.throws(()=>R.parseCSV("brand,model\nA,B"));
});
test("faulty listings cannot become personal candidates",()=>{
  const a=R.assess({...item,title:item.title+" faulty"},[1,2,3,4].map(i=>sale(i)),costs,now);
  assert.equal(a.candidate,false);
});
