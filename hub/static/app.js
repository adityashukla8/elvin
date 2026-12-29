(function(){
  var $=function(s){return document.querySelector(s)};
  // microphone: fills the text box with what was said
  var mic=$('#mic'); if(mic){
    var target=document.getElementById(mic.dataset.target||'heytext'), hint=$('#hint'), rec=null, chunks=[];
    mic.addEventListener('click', async function(){
      if(rec && rec.state==='recording'){ rec.stop(); return; }
      if(!navigator.mediaDevices || !window.MediaRecorder){ if(hint) hint.textContent='This browser cannot record. Type instead.'; return; }
    try{ var stream=await navigator.mediaDevices.getUserMedia({audio:true}); }catch(e){ if(hint) hint.textContent='Microphone not allowed. Type instead.'; return; }
      chunks=[]; rec=new MediaRecorder(stream); rec.ondataavailable=function(e){chunks.push(e.data)};
      rec.onstop=async function(){ stream.getTracks().forEach(function(t){t.stop()}); mic.classList.remove('on'); mic.querySelector('span').textContent='Speak'; if(hint) hint.textContent='Listening done…';
        var fd=new FormData(); fd.append('audio', new Blob(chunks,{type:rec.mimeType||'audio/webm'}), 'say.webm');
        try{ var r=await fetch('/elvin/voice',{method:'POST',body:fd}); var d=await r.json(); if(d.transcript){ target.value=(target.value?target.value+' ':'')+d.transcript; if(hint) hint.textContent='Check the words, then send.'; } else if(hint){ hint.textContent=d.error||'Nothing heard.'; } }catch(e){ if(hint) hint.textContent='Could not reach the voice service.'; } };
      rec.start(); mic.classList.add('on'); mic.querySelector('span').textContent='Stop'; if(hint) hint.textContent='Listening… press Stop when done.';
    });
  }
  // forms marked data-live save without leaving the page, and always say how it went
  document.querySelectorAll('form[data-live]').forEach(function(f){ var b=f.querySelector('[type=submit]'), out=f.querySelector('[role=status]'), label=b.textContent;
    function tell(kind,text){ out.className='flash '+kind; out.textContent=text; out.hidden=false; out.scrollIntoView({block:'nearest'}); }
    f.addEventListener('input',function(){ out.hidden=true; });
    f.addEventListener('submit',async function(e){ e.preventDefault(); if(b.disabled) return; b.disabled=true; b.textContent='Saving…'; out.hidden=true;
      try{ var r=await fetch(f.action,{method:'POST',body:new FormData(f),headers:{'x-elvin':'1'}}), d=await r.json().catch(function(){ return {}; }); if(r.ok&&d.ok) tell('ok',f.dataset.live); else tell('bad',d.error||'That was not saved. Please try again in a minute.'); }
      catch(x){ tell('bad','That was not saved, because the connection dropped. Check it and press Save again.'); }
      b.disabled=false; b.textContent=label; }); });
  // every other form shows that it is working, and cannot be sent twice
  document.querySelectorAll('.narrow form:not([data-live])').forEach(function(f){ f.addEventListener('submit',function(e){ if(e.defaultPrevented) return; if(f.dataset.sent){ e.preventDefault(); return; } f.dataset.sent=1; var b=e.submitter; if(b){ setTimeout(function(){ b.disabled=true; b.textContent='Working…'; },0); } }); });
  addEventListener('pageshow',function(e){ if(e.persisted) location.reload(); });
  var ch=$('#change'); if(ch && ch.dataset.status==='building'){ var cid=ch.dataset.cid; var t2=setInterval(async function(){ try{ var d=await (await fetch('/changes/'+cid+'.json')).json(); if(d.status && d.status!=='building'){ clearInterval(t2); location.reload(); } }catch(e){} }, 2500); }
  // landing page: each row plays its picture on hover, focus or tap
  document.querySelectorAll('[data-tabs]').forEach(function(box){ var tabs=[].slice.call(box.querySelectorAll('[role=tab]')), stage=box.querySelector('.stage'), now=-1, wait; document.documentElement.classList.add('js');
    var panel=function(t){ return document.getElementById(t.getAttribute('aria-controls')); };
    function pick(i, focus){ tabs.forEach(function(t,k){ t.setAttribute('aria-selected',k===i); t.tabIndex=k===i?0:-1; panel(t).classList.remove('on'); }); void stage.offsetWidth; panel(tabs[i]).classList.add('on'); now=i; if(focus) tabs[i].focus(); }
    tabs.forEach(function(t,i){ t.onclick=function(){ clearTimeout(wait); pick(i); };
      t.onpointerenter=function(e){ if(e.pointerType!=='mouse'||i===now) return; clearTimeout(wait); wait=setTimeout(function(){ pick(i); },110); }; t.onpointerleave=function(){ clearTimeout(wait); };
      t.onkeydown=function(e){ var d={ArrowDown:1,ArrowRight:1,ArrowUp:-1,ArrowLeft:-1}[e.key]; if(d){ e.preventDefault(); pick((i+d+tabs.length)%tabs.length,true); } }; });
    pick(0);
    // the first picture waits until it can be seen
    if(window.IntersectionObserver){ stage.classList.add('hold'); new IntersectionObserver(function(es){ es.forEach(function(e){ stage.classList.toggle('hold',!e.isIntersecting); }); },{threshold:.35}).observe(stage); } });
  // landing page: a connector tile opens on hover, focus or tap, and one is always open
  document.querySelectorAll('.plugs').forEach(function(box){ var tiles=[].slice.call(box.children), wait;
    function open(t){ tiles.forEach(function(x){ var on=x===t; x.classList.toggle('open',on); x.querySelector('button').setAttribute('aria-expanded',on); }); }
    tiles.forEach(function(t){ var b=t.querySelector('button'); b.onclick=function(){ clearTimeout(wait); open(t); }; b.onfocus=function(){ if(b.matches(':focus-visible')) open(t); };
      t.onpointerenter=function(e){ if(e.pointerType!=='mouse'||!matchMedia('(min-width:1101px)').matches) return; clearTimeout(wait); wait=setTimeout(function(){ open(t); },90); }; t.onpointerleave=function(){ clearTimeout(wait); }; });
    open(tiles[0]); });
  // landing page: the four islands play one after another, once. Pressing one plays it again
  var life=$('.life'); if(life && window.IntersectionObserver && !matchMedia('(prefers-reduced-motion:reduce)').matches){ var isles=[].slice.call(life.children), again=$('.again button'), waits=[];
    var show=function(li,go){ li.classList.remove('on','go'); void li.offsetWidth; li.classList.add('on'); if(go) li.classList.add('go'); };
    var stop=function(){ waits.forEach(clearTimeout); waits=[]; }, wide=function(){ return matchMedia('(min-width:1001px)').matches; };
    var run=function(){ stop(); isles.forEach(function(li){ li.classList.remove('on','go'); }); isles.forEach(function(li,i){ waits.push(setTimeout(function(){ show(li,true); },i*3300)); }); waits.push(setTimeout(function(){ again.hidden=false; },4*3300)); };
    life.classList.add('play'); again.onclick=run;
    isles.forEach(function(li){ li.querySelector('.act').onclick=function(){ stop(); isles.forEach(function(x){ if(x!==li&&!x.classList.contains('on')) x.classList.add('on'); }); again.hidden=!wide(); show(li); }; });
    var seen=new IntersectionObserver(function(es){ es.forEach(function(e){ if(!e.isIntersecting) return; if(e.target===life){ if(wide()){ seen.disconnect(); run(); } } else if(!wide()){ seen.unobserve(e.target); show(e.target); } }); },{threshold:.45});
    seen.observe(life); isles.forEach(function(li){ seen.observe(li); }); }
  // permission card: internet test
  var nt=$('#nettest'); if(nt){ nt.addEventListener('click', async function(){ var out=$('#netout'); out.textContent='Trying…'; nt.disabled=true; try{ var d=await (await fetch('/apps/'+nt.dataset.slug+'/internet-test',{method:'POST'})).json(); var r=d.result||{}; out.textContent = r.reached_internet ? 'It reached a site it should not. Tell the family admin.' : r.reached_internet===false ? 'Blocked, as it should be. The app tried example.com and the host refused.' : 'The app did not answer. Try again in a few seconds.'; }catch(e){ out.textContent='Could not run the test.'; } nt.disabled=false; }); }
})();
