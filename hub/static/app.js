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
        try{ var r=await fetch('/elf/voice',{method:'POST',body:fd}); var d=await r.json(); if(d.transcript){ target.value=(target.value?target.value+' ':'')+d.transcript; if(hint) hint.textContent='Heard it. Check the words, then choose a button.'; } else if(hint){ hint.textContent=d.error||'Nothing heard.'; } }catch(e){ if(hint) hint.textContent='Could not reach the voice service.'; } };
      rec.start(); mic.classList.add('on'); mic.querySelector('span').textContent='Stop'; if(hint) hint.textContent='Listening… press Stop when done.';
    });
  }
  var up=$('#upload'); if(up){ up.addEventListener('change', function(){ var n=$('#attachname'); if(n) n.textContent=up.files[0]?up.files[0].name.slice(0,24):'Attach'; }); }
  // job pages: poll until done, then reload
  var job=$('#job'); if(job && job.dataset.status==='running'){ var id=job.dataset.job; var t=setInterval(async function(){ try{ var d=await (await fetch('/jobs/'+id+'.json')).json(); var s=$('#step'); if(s && d.step) s.textContent=d.step; if(d.status && d.status!=='running'){ clearInterval(t); location.reload(); } }catch(e){} }, 2000); }
  var ch=$('#change'); if(ch && ch.dataset.status==='building'){ var cid=ch.dataset.cid; var t2=setInterval(async function(){ try{ var d=await (await fetch('/changes/'+cid+'.json')).json(); if(d.status && d.status!=='building'){ clearInterval(t2); location.reload(); } }catch(e){} }, 2500); }
  // speak the verdict
  var play=$('#play'); if(play){ var audio=null; play.addEventListener('click', function(){ if(audio){ audio.pause(); audio=null; play.textContent='Hear it'; return; } audio=new Audio('/elf/speak?text='+encodeURIComponent(play.dataset.text)); audio.onended=function(){ audio=null; play.textContent='Hear it'; }; audio.onerror=function(){ play.textContent='Voice not available'; }; audio.play(); play.textContent='Stop'; }); if(job && job.dataset.status==='done' && !sessionStorage.getItem('spoke'+job.dataset.job)){ sessionStorage.setItem('spoke'+job.dataset.job,'1'); setTimeout(function(){ play.click(); }, 400); } }
  // permission card: internet test
  var nt=$('#nettest'); if(nt){ nt.addEventListener('click', async function(){ var out=$('#netout'); out.textContent='Trying…'; nt.disabled=true; try{ var d=await (await fetch('/apps/'+nt.dataset.slug+'/internet-test',{method:'POST'})).json(); var r=d.result||{}; out.textContent = r.reached_internet ? 'It reached the internet. That should not happen.' : 'Blocked by the host: '+(r.error||'no route'); }catch(e){ out.textContent='Could not run the test.'; } nt.disabled=false; }); }
})();
