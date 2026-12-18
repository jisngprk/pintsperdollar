(function(){var table=document.getElementById('ranking');if(!table)return;
var tbody=table.tBodies[0],rows=Array.prototype.slice.call(tbody.rows),countEl=document.getElementById('row-count');
var fForm=document.getElementById('f-form'),fBudget=document.getElementById('f-budget'),fBrand=document.getElementById('f-brand'),
fPump=document.getElementById('f-pump'),fStock=document.getElementById('f-stock'),fSearch=document.getElementById('f-search');
function apply(){var form=fForm.value,budget=parseFloat(fBudget.value),brand=fBrand.value,shown=0,q=(fSearch.value||'').toLowerCase();
rows.forEach(function(r){var p=parseFloat(r.dataset.price),ok=true;
if(form&&r.dataset.form!==form)ok=false;if(!isNaN(budget)&&!(p<=budget))ok=false;
if(brand&&r.dataset.brand!==brand)ok=false;if(fPump.checked&&r.dataset.pump!=='1')ok=false;
if(fStock.checked&&r.dataset.stock!=='1')ok=false;if(q&&r.dataset.name.indexOf(q)===-1)ok=false;
r.style.display=ok?'':'none';if(ok)shown++;});
if(countEl)countEl.textContent='Showing '+shown+' of '+rows.length+' models';}
[fForm,fBudget,fBrand,fPump,fStock].forEach(function(el){el.addEventListener('change',apply);});
fSearch.addEventListener('input',apply);
var state={};table.querySelectorAll('th button[data-sort]').forEach(function(btn){btn.addEventListener('click',function(){
var idx=parseInt(btn.dataset.sort,10),type=btn.dataset.type||'num',dir=state[idx]==='asc'?'desc':'asc';state={};state[idx]=dir;
table.querySelectorAll('.arrow').forEach(function(a){a.textContent='';});btn.querySelector('.arrow').textContent=dir==='asc'?' \u25B2':' \u25BC';
var sorted=rows.slice().sort(function(a,b){var av=a.cells[idx].dataset.v,bv=b.cells[idx].dataset.v;
var ae=(av===''||av===undefined),be=(bv===''||bv===undefined);if(ae&&be)return 0;if(ae)return 1;if(be)return -1;
var c=type==='text'?String(av).localeCompare(String(bv)):parseFloat(av)-parseFloat(bv);return dir==='asc'?c:-c;});
sorted.forEach(function(r){tbody.appendChild(r);});rows=sorted;});});apply();})();
