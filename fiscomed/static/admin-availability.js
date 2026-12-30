(function(){
 'use strict';
 const form=document.getElementById('availability-form');
 if(!form)return;
 const sections=Array.from(form.querySelectorAll('[data-week]')), select=document.getElementById('av-week-select');
 const prev=document.getElementById('av-prev'),next=document.getElementById('av-next');
 const selected=document.getElementById('av-selected'),count=document.getElementById('av-count'),dirty=document.getElementById('av-dirty'),weekCount=document.getElementById('av-week-count');
 if(!sections.length)return;
 form.classList.add('av-js');
 const inputs=()=>Array.from(form.querySelectorAll('input[name=slot]'));
 const initial=new Set(inputs().filter(i=>i.checked).map(i=>i.value));
 let index=Math.max(0,Math.min(sections.length-1,Number(select.value)||0)),submitting=false;
 const isBusy=i=>i.closest('.av-slot').classList.contains('av-busy');
 const changed=()=>inputs().some(i=>i.checked!==initial.has(i.value));
 function refresh(){
   const checked=inputs().filter(i=>i.checked);
   selected.textContent=checked.length;
   count.textContent=checked.filter(i=>!isBusy(i)).length;
   dirty.textContent=changed()?'· Cambios sin guardar':'· Sin cambios';
   weekCount.textContent=sections[index].querySelectorAll('.av-slot:not(.av-busy) input:checked').length+' libres habilitados esta semana';
   inputs().forEach(i=>{const state=i.closest('.av-slot').querySelector('.av-state');if(!isBusy(i))state.textContent=i.checked?'Abierto':'Cerrado';});
   form.querySelectorAll('[data-toggle-day]').forEach(btn=>{
      const items=inputs().filter(i=>i.dataset.day===btn.dataset.toggleDay);
      btn.textContent=items.every(i=>i.checked)?'Limpiar':'Todo';
   });
 }
 function show(n){
   index=Math.max(0,Math.min(sections.length-1,n));
   sections.forEach((section,i)=>section.hidden=i!==index);
   select.value=String(index);prev.disabled=index===0;next.disabled=index===sections.length-1;
   form.action='/admin/disponibilidad?semana='+index;
   refresh();
 }
 prev.addEventListener('click',()=>show(index-1));
 next.addEventListener('click',()=>show(index+1));
 select.addEventListener('change',()=>show(Number(select.value)));
 form.addEventListener('change',refresh);
 form.querySelectorAll('[data-toggle-day]').forEach(btn=>btn.addEventListener('click',()=>{
   const items=inputs().filter(i=>i.dataset.day===btn.dataset.toggleDay);
   const all=items.every(i=>i.checked);items.forEach(i=>i.checked=!all);refresh();
 }));
 form.addEventListener('submit',()=>{submitting=true;});
 window.addEventListener('beforeunload',e=>{if(!submitting&&changed()){e.preventDefault();e.returnValue='';}});
 show(index);
})();
