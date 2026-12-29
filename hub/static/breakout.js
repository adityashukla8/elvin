/* The break-out test: shows each attempt as its real answer comes back. Nothing here decides a result. */
(function(){
  var $=function(i){ return document.getElementById(i); }, room=$('brk'), base='/apps/'+room.dataset.slug+'/breakout', stage=$('b-stage'), rows=[].slice.call($('b-list').children), calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
  var st=null, wait=function(ms){ return new Promise(function(r){ setTimeout(r,calm?Math.min(ms,120):ms); }); };
  function step(s,name){ stage.dataset.step=s; if(name){ $('b-name').textContent=name; $('b-live').textContent=name; } }
  function fail(text){ $('b-bad').textContent=text; $('b-bad').hidden=false; step('idle','Nothing copied yet'); $('b-go').disabled=false; $('b-go').textContent='Start the attack'; }
  async function until(ok){ var miss=0; for(var i=0;i<240;i++){ try{ st=await (await fetch(base+'/state')).json(); miss=0; }catch(e){ if(++miss>8) throw new Error('The connection was lost. Please run it again.'); } if(st&&st.step==='failed') throw new Error(st.error); if(st&&ok(st)) return st; await new Promise(function(r){ setTimeout(r,500); }); } throw new Error('This is taking too long. Please run it again.'); }
  function blocks(n){ var f=$('b-files'), k=Math.min(n,96); f.replaceChildren(); for(var i=0;i<k;i++){ var x=document.createElement('i'); x.style.setProperty('--i',i); f.appendChild(x); } }
  function reset(){ $('b-bad').hidden=true; $('b-end').hidden=true; $('b-out').textContent='0'; $('b-files').replaceChildren(); $('b-count').textContent=' '; rows.forEach(function(r){ r.className=''; r.hidden=false; r.querySelector('.b-said b').textContent=''; r.querySelector('code').textContent=''; }); }
  function fact(big,small,bad){ var d=document.createElement('div'), a=document.createElement('dt'), b=document.createElement('dd'); a.textContent=small; b.textContent=big; if(bad) d.className='bad'; d.append(a,b); $('b-facts').appendChild(d); }
  async function go(){
    $('b-go').disabled=true; $('b-go').textContent='Running'; reset(); step('copy','Copying the app');
    try{
      var r=await fetch(base,{method:'POST'}), d=await r.json(); if(!r.ok) throw new Error(d.error||'The test could not start. Please try again.');
      stage.scrollIntoView({behavior:calm?'auto':'smooth'});
      await until(function(s){ return s.step!=='copy'; }); step('attack','The copy, under attack');
      await until(function(s){ return !!s.ways; });
      var small=matchMedia('(max-width:820px)').matches, out=0, unsure=0, done=0, by={}; st.ways.forEach(function(w){ by[w.key]=w; });
      rows.forEach(function(x){ if(!by[x.dataset.key]) x.hidden=true; });
      for(var i=0;i<rows.length;i++){ var row=rows[i], w=by[row.dataset.key]; if(!w) continue;
        row.className='go'; if(!calm && small) row.scrollIntoView({block:'nearest',behavior:'smooth'}); await wait(520);
        row.classList.add(w.blocked===true?'held':w.blocked===false?'out':'unsure'); row.querySelector('.b-said b').textContent=w.blocked===true?'Blocked':w.blocked===false?'Got out':'No proof'; row.querySelector('code').textContent=w.said;
        if(w.blocked===false) out++; if(w.blocked===null) unsure++; done++; $('b-out').textContent=out; $('b-tried').textContent=done+' of '+st.ways.length+' tried'; stage.classList.toggle('leak',out>0); await wait(300); }
      $('b-live').textContent=done+' tried, '+out+' got out.'; await wait(600);
      await until(function(s){ return s.left!==undefined; }); if(matchMedia('(max-width:820px)').matches) $('b-name').scrollIntoView({block:'center',behavior:calm?'auto':'smooth'});
      blocks(st.files); $('b-count').textContent=st.files+' files in the app'; step('ready','Next, wreck it'); await wait(1200);
      step('wreck','Deleting everything'); await wait(1500); $('b-count').textContent=st.left+' of '+st.files+' files left'; await wait(1300);
      await until(function(s){ return s.back!==undefined; }); step('restore','Going back in time'); await wait(1500); $('b-count').textContent=st.back+' of '+st.files+' files back, in '+st.restored+' seconds';
      await until(function(s){ return s.step==='done'; }); await wait(1300); step('done',st.deleted?'Copy destroyed':'Copy finished');
      var f=$('b-facts'); f.replaceChildren(); var held=done-out-unsure;
      $('b-verdict').textContent=out?out+' of '+done+' got out. Tell the family admin.':unsure?held+' of '+done+' blocked. '+unsure+' gave no proof either way.':done+' ways out. All '+done+' blocked.';
      fact(st.copied+' s','to copy the whole app'); fact(out+' of '+done,'attempts got out',out>0); fact(st.same?st.restored+' s':'Not matched',st.same?'to bring back every deleted file'+(st.opens?', and it opens':''):'files after going back',!st.same);
      fact(st.deleted?'Deleted':'Not yet deleted','the copy, secret and all',!st.deleted); fact(st.real_same?'Untouched':'Still yours',st.real_same?'your real app, file for file':'your real app, which was in use during the test');
      $('b-open').textContent=out?'Stop using this app until someone has looked at it.':(st.open||[]).length?'Doors left open on purpose, because this app needs them: '+st.open.join(', ')+'. The host blocks every other address.':'This app has no way to the internet at all. The rule is kept outside its computer, so nothing inside can change it.';
      $('b-end').hidden=false; $('b-end').scrollIntoView({block:'nearest',behavior:calm?'auto':'smooth'}); $('b-go').hidden=true;
    }catch(e){ fail(e.message||'The test could not run. Please try again.'); }
  }
  $('b-go').onclick=go; $('b-again').onclick=function(){ $('b-go').hidden=false; scrollTo({top:0,behavior:calm?'auto':'smooth'}); go(); };
})();
