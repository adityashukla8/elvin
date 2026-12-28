(function(){
  var $=function(s){return document.querySelector(s)};
  // microphone: fills the text box with what was said
  var mic=$('#mic'); if(mic){
    var target=document.getElementById(mic.dataset.target||'heytext'), hint=$('#hint'), rec=null, chunks=[];
    mic.addEventListener('click', async function(){
      if(rec && rec.state==='recording'){ rec.stop(); return; }
      try{ var stream=await navigator.mediaDevices.getUserMedia({audio:true}); }catch(e){ if(hint) hint.textContent='Microphone not allowed. Type instead.'; return; }
      chunks=[]; rec=new MediaRecorder(stream); rec.ondataavailable=function(e){chunks.push(e.data)};
      rec.onstop=async function(){ stream.getTracks().forEach(function(t){t.stop()}); mic.classList.remove('on'); mic.querySelector('span').textContent='Speak'; if(hint) hint.textContent='Listening done…';
        var fd=new FormData(); fd.append('audio', new Blob(chunks,{type:rec.mimeType||'audio/webm'}), 'say.webm');
        try{ var r=await fetch('/elf/voice',{method:'POST',body:fd}); var d=await r.json(); if(d.transcript){ target.value=(target.value?target.value+' ':'')+d.transcript; if(hint) hint.textContent='Check the words, then send.'; } else if(hint){ hint.textContent=d.error||'Nothing heard.'; } }catch(e){ if(hint) hint.textContent='Could not reach the voice service.'; } };
      rec.start(); mic.classList.add('on'); mic.querySelector('span').textContent='Stop'; if(hint) hint.textContent='Listening… press Stop when done.';
    });
  }
  var ch=$('#change'); if(ch && ch.dataset.status==='building'){ var cid=ch.dataset.cid; var t2=setInterval(async function(){ try{ var d=await (await fetch('/changes/'+cid+'.json')).json(); if(d.status && d.status!=='building'){ clearInterval(t2); location.reload(); } }catch(e){} }, 2500); }
  // landing page: the three test messages
  document.querySelectorAll('[data-tabs]').forEach(function(box){ var tabs=[].slice.call(box.querySelectorAll('[role=tab]')); document.documentElement.classList.add('js');
    function pick(i, focus){ tabs.forEach(function(t,k){ t.setAttribute('aria-selected',k===i); t.tabIndex=k===i?0:-1; document.getElementById(t.getAttribute('aria-controls')).classList.toggle('on',k===i); }); if(focus) tabs[i].focus(); }
    tabs.forEach(function(t,i){ t.onclick=function(){ pick(i); }; t.onkeydown=function(e){ var d={ArrowDown:1,ArrowRight:1,ArrowUp:-1,ArrowLeft:-1}[e.key]; if(d){ e.preventDefault(); pick((i+d+tabs.length)%tabs.length,true); } }; }); pick(0); });
  // permission card: internet test
  var nt=$('#nettest'); if(nt){ nt.addEventListener('click', async function(){ var out=$('#netout'); out.textContent='Trying…'; nt.disabled=true; try{ var d=await (await fetch('/apps/'+nt.dataset.slug+'/internet-test',{method:'POST'})).json(); var r=d.result||{}; out.textContent = r.reached_internet ? 'It reached the internet. That should not happen.' : 'Blocked by the host: '+(r.error||'no route'); }catch(e){ out.textContent='Could not run the test.'; } nt.disabled=false; }); }
})();
