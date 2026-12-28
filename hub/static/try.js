(function(){
  var $=function(id){return document.getElementById(id)}, room=document.querySelector('.room');
  var thread=$('thread'), form=$('composer'), say=$('say'), up=$('upload'), hint=$('hint'), out=$('result'), blank=$('blank'), send=$('send');
  var past=[]; // the last few turns, so an answer can follow from them
  var keep='', spoken=false, current=null, file=null, face=document.querySelector('.msg.elvin .face');

  // everything from outside goes in as text, never as markup
  function el(tag, cls, text){ var e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; for(var i=3;i<arguments.length;i++) if(arguments[i]) e.appendChild(arguments[i]); return e; }
  function cap(s){ s=String(s||''); return s.charAt(0).toUpperCase()+s.slice(1); }
  function msg(who, text, small){ var p=el('p','',text), m=el('div','msg '+who); if(who==='elvin') m.appendChild(face.cloneNode(true)); if(small) p.appendChild(el('small','',small)); m.appendChild(p); thread.appendChild(m); thread.scrollTop=thread.scrollHeight; return p; }
  function show(node){ blank.hidden=true; blank.style.display='none'; out.replaceChildren(node); $('board').scrollTop=0; if(matchMedia('(max-width:820px)').matches) out.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'}); }
  // on a phone the page scrolls, not the thread, and the message box covers its foot
  function toEnd(){ thread.scrollTop=thread.scrollHeight; if(!matchMedia('(max-width:820px)').matches) return; var m=thread.lastElementChild; m.style.scrollMarginTop='72px'; m.style.scrollMarginBottom=(form.offsetHeight+28)+'px'; m.scrollIntoView({block:m.offsetHeight>innerHeight-form.offsetHeight-120?'start':'end'}); }
  function grow(){ say.style.height='auto'; say.style.height=Math.min(say.scrollHeight,220)+'px'; }
  function setFile(f){ if(f){ var bad=!f.size?'That file is empty.':f.size>20*1024*1024?'That file is over 20 MB. Please choose a smaller one.':''; hint.textContent=bad; if(bad) f=null; } file=f||null; $('file').hidden=!file; $('filename').textContent=file?file.name:''; if(!file) up.value=''; }

  function hear(text){ var b=el('button','btn small','Hear it'), a=null; b.type='button';
    b.onclick=function(){ if(a){ a.pause(); a=null; b.textContent='Hear it'; return; } a=new Audio('/elvin/speak?text='+encodeURIComponent(text)); a.onended=function(){ a=null; b.textContent='Hear it'; }; a.onerror=function(){ a=null; b.textContent='Voice is not available'; }; a.play().catch(function(){}); b.textContent='Stop'; };
    if(spoken){ spoken=false; setTimeout(function(){ b.click(); },300); } return b; }

  var STEPS={check:['A fresh computer is starting','Opening it there, away from yours','Comparing what it found with the rules'],
             make:['Understanding what you need','Preparing a sealed computer','Writing the app','Testing it before you see it']};
  function stage(kind, step){ step=step||''; if(kind==='check') return /writing/.test(step)?2:/opening/.test(step)?1:0; return /starting it|check failed/.test(step)?3:/writing/.test(step)?2:/forking/.test(step)?1:0; }
  function working(kind, step){ var n=stage(kind,step), ol=el('ol','steps'); STEPS[kind].forEach(function(s,i){ var li=el('li',i<n?'past':i===n?'now':'',s); if(i===n) li.setAttribute('aria-current','step'); ol.appendChild(li); });
    var d=el('div','out'); d.appendChild(el('div','',null,el('h2','',kind==='make'?'Building your app':'Checking it now'),ol)); d.appendChild(el('p','notice',kind==='make'?'This usually takes a few minutes. You can leave this page open.':'Most checks take 10 to 30 seconds.')); return d; }

  function shot(src, cap2){ var im=el('img'); im.src=src; im.alt=cap2||'The page as it looked on the throwaway computer'; var box=el('div','shot-in',null,im), b=el('button','plain','Show the whole page'), fig=el('figure','shot'); b.type='button';
    b.onclick=function(){ b.textContent=fig.classList.toggle('full')?'Show less':'Show the whole page'; };
    im.onload=function(){ if(im.offsetHeight<=342) b.remove(); };
    fig.appendChild(box); fig.appendChild(el('figcaption','',null,el('span','',cap2||'What the page looked like, opened away from your device'),b)); return fig; }

  function verdict(r, req){ var v=r.verdict||{}, d=el('div','out'), top=el('div','verdict '+(v.level||'unknown')), rs=(v.reasons||[]).slice();
    top.appendChild(el('h2','',r.level_word||'Could not check'));
    var say1=r.spoken||''; if(r.level_word && say1.indexOf(r.level_word+'.')===0) say1=say1.slice(r.level_word.length+1).trim();
    if(say1) top.appendChild(el('p','',cap(say1)+(/[.!?]$/.test(say1)?'':'.')));
    if(r.sprite) top.insertBefore(el('p','apart','Opened on a throwaway computer, not yours. That computer is now destroyed.'), top.children[1]||null);
    top.appendChild(hear(r.spoken||r.level_word||'')); d.appendChild(top);
    if((r.details||[]).length){ var dl=el('dl','bill'); r.details.forEach(function(x){ dl.appendChild(el('div','',null,el('dt','',x.label),el('dd','',x.value))); }); d.appendChild(el('section','',null,el('h3','','What the document says'),dl)); }
    var ul=el('ul','reasons'), seen=say1.toLowerCase(); function li(t){ ul.appendChild(el('li','',cap(t))); }
    rs.forEach(function(x){ if(rs.length>1 || seen.indexOf(x.toLowerCase())<0) li(x); });
    if(r.final_host) li('The real address is '+r.final_host+(r.domain_age_days!=null?', registered '+(r.domain_age_days>730?Math.floor(r.domain_age_days/365)+' years':r.domain_age_days+' days')+' ago':''));
    if((r.asks_for||[]).length && !/(asks for|mentions a|asks you)/.test(rs.join(' '))) li((r.kind==='url'||r.kind==='qr'?'It asks for: ':'It mentions: ')+r.asks_for.join(', '));
    if(r.payment) li('It is a '+r.payment.system+' payment code'+(r.payment.amount?' for '+r.payment.amount:'')+(r.payment.payee_name||r.payment.payee_id?', paying '+(r.payment.payee_name||r.payment.payee_id):''));
    if(r.from_addr) li('Sent from '+r.from_addr);
    (r.links||[]).forEach(function(l){ li('It links to '+(l.final_host||l.url)+(l.age_days!=null&&l.age_days<365?', a site registered '+l.age_days+' days ago':'')); });
    (r.attachments||[]).forEach(function(a){ li('Attachment: '+a.name); });
    (r.memory||[]).forEach(function(m){ li(m.who==='you'?'You checked something like this on '+m.when:'Someone in your family was sent something like this on '+m.when); });
    if(ul.children.length) d.appendChild(el('section','',null,el('h3','','What Elvin found'),ul));
    if(r.shot) d.appendChild(shot(r.shot));
    if(v.level==='clear') d.appendChild(el('p','notice','This is not a guarantee. Before paying or giving a password, call the company on a number you already have.'));
    var how=el('ul'); [ 'Opened on '+r.sprite+(r.sealed?', with its internet switched off':'')+', which has been destroyed', 'Took '+r.seconds_total+' seconds', 'Nothing was typed into any page' ].concat(r.error?['Problem: '+r.error]:[]).forEach(function(t){ how.appendChild(el('li','',t)); });
    d.appendChild(el('details','',null,el('summary','','How this was checked'),how)); return d; }

  function made(j){ var r=j.result||{}, d=el('div','out'), top;
    if(j.status==='done'){ top=el('div','verdict clear'); top.appendChild(el('h2','',r.title+' is ready')); top.appendChild(el('p','','Built and tested in '+(r.seconds<100?Math.round(r.seconds)+' seconds':Math.round(r.seconds/60)+' minutes')+', on its own computer. '+((r.web||[]).length?'It can reach only '+r.web.slice(0,3).join(', ')+(r.web.length>3?' and '+(r.web.length-3)+' more sites':'')+'.':'It has no internet access.'))); var a=el('a','btn primary','Open the app'); a.href='/a/'+r.slug+'/'; top.appendChild(a); d.appendChild(top); if(r.cannot) d.appendChild(el('p','notice',r.cannot)); if(r.shot) d.appendChild(shot(r.shot,'The first screen, from its test in a real browser')); var c=el('a','','Change it, undo, or see what it can reach'); c.href='/apps/'+r.slug+'/card'; d.appendChild(c); }
    else { top=el('div','verdict unknown'); top.appendChild(el('h2','',r.offline?'Apps are off right now':'Elvin could not build this')); top.appendChild(el('p','',cap(r.error||'Something went wrong.'))); d.appendChild(top); d.appendChild(el('p','notice',r.offline?'Your request was not used up. You can still open a finished one.':'The half-built computer was destroyed, and nothing is left running.')); if(!r.offline&&(j.request||{}).text){ var again=el('button','btn primary','Try again'), box=el('div','acts'); again.type='button'; again.onclick=function(){ if(send.disabled) return; again.disabled=true; say.value=j.request.text; submit(); }; box.appendChild(again); d.appendChild(box); } if(r.offline){ var row=el('div','acts'); [['medicines','Medicines'],['policies','Policies'],['spending','Spending']].forEach(function(x){ var a=el('a','btn','Open '+x[1]); a.href='/a/sample-'+x[0]+'/'; row.appendChild(a); }); d.appendChild(row); } }
    return d; }

  function money(o){ var f=function(n){ return o.currency+Number(n).toLocaleString(o.currency==='₹'?'en-IN':undefined); }, d=el('div','out'), top=el('div','verdict '+o.level);
    top.appendChild(el('h2','',o.too_good?'Too good to be true':o.lead)); top.appendChild(el('p','',o.too_good?'It promises about '+o.rate+'% a year. Honest savings products do not pay that.':'It works out to about '+o.rate+'% a year.')); top.appendChild(hear(o.spoken)); d.appendChild(top);
    var dl=el('dl','bill'); [['You pay in total',f(o.paid)],['You get back',f(o.get)],['A '+o.safe_rate+'% deposit would give',f(o.fv_safe)]].forEach(function(x){ dl.appendChild(el('div','',null,el('dt','',x[0]),el('dd','',x[1]))); }); d.appendChild(dl);
    var ul=el('ul','reasons'); (o.assumed||[]).forEach(function(t){ ul.appendChild(el('li','',t)); }); d.appendChild(el('section','',null,el('h3','','What I assumed'),ul));
    d.appendChild(el('p','notice','Before signing, ask for the product’s registration number and check it on the regulator’s own site.')); return d; }

  function finish(j){ var r=j.result||{}; if(j.kind==='make') return made(j); return verdict(r,j.request||{}); }
  // every job is followed to its end, so asking something else meanwhile never loses an answer. Only the newest one draws on the panel
  function follow(id, kind, line){ current=id; var fails=0, last='';
    (async function tick(){ try{ var res=await fetch('/jobs/'+id+'.json'), j=await res.json(), mine=current===id;
        if(j.status==='missing'){ if(mine) show(el('p','notice','That result is not available in this browser.')); return; }
        if(j.status!=='running'){ if(mine){ show(finish(j)); current=null; } var t=j.kind==='make'?(j.status==='done'?j.result.title+' is ready. You can open it on the result panel.':cap((j.result||{}).error)):((j.result||{}).spoken||''); if(line) line.textContent=t; else line=msg('elvin',t); if(!mine){ var o=el('a','btn small','Show it'), w=el('span','answers'); o.href='/'+kind+'/'+id; w.appendChild(o); line.appendChild(w); } past.push({who:'elvin',text:String(t).slice(0,400)}); thread.scrollTop=thread.scrollHeight; return; }
        var s=stage(kind,j.step); if(mine && String(s)!==last){ last=String(s); show(working(kind,j.step)); } fails=0;
      }catch(e){ if(++fails>8){ if(current===id) show(el('p','notice','The connection dropped. Reload the page to see the result.')); return; } }
      setTimeout(tick,1500); })(); }

  async function submit(){ var shown=false, text=say.value.trim(), f=file; if(!text && !f){ hint.textContent='Type something or attach a file.'; say.focus(); return; }
    hint.textContent=''; msg('me',text||'Please check this file',f?f.name:''); var fd=new FormData(); fd.append('text',text); fd.append('prev',keep); if(f) fd.append('upload',f);
    fd.append('history',JSON.stringify(past.slice(-10))); past.push({who:'me',text:text||'(sent a file)'});
    say.value=''; grow(); setFile(null); send.disabled=true; var line=msg('elvin','One moment…'); line.classList.add('waiting'); toEnd();
    try{ var r=await fetch('/ask',{method:'POST',body:fd}); if(!r.ok) throw 0; var d=await r.json(); keep=d.keep||''; line.textContent=d.reply; line.classList.remove('waiting'); past.push({who:'elvin',text:d.reply}); if((d.links||[]).length){ var ls=el('span','answers'); d.links.forEach(function(l){ var a=el('a','btn small',l.label); a.href=l.href; ls.appendChild(a); }); line.appendChild(ls); }
      if(d.state==='job'){ shown=true; show(working(d.kind,'')); history.replaceState(null,'','/'+d.kind+'/'+d.job); follow(d.job,d.kind,line); }
      else if(d.state==='offer'){ current=null; shown=true; show(money(d.offer)); } else if(d.state==='limit' && !current){ show(el('p','notice',d.reply)); } }
    catch(e){ past.pop(); line.classList.remove('waiting'); line.textContent='I could not send that. Check your connection and try again.'; say.value=text; grow(); setFile(f); }
    send.disabled=false; if(shown) thread.scrollTop=thread.scrollHeight; else toEnd(); if(!matchMedia('(pointer:coarse)').matches) say.focus(); }

  form.onsubmit=function(e){ e.preventDefault(); if(!send.disabled) submit(); };
  say.oninput=grow; say.onkeydown=function(e){ if(e.key==='Enter' && !e.shiftKey && !e.isComposing && !matchMedia('(pointer:coarse)').matches){ e.preventDefault(); form.requestSubmit(); } };
  say.onpaste=function(e){ var f=e.clipboardData && e.clipboardData.files[0]; if(f){ e.preventDefault(); setFile(f); } };
  up.onchange=function(){ setFile(up.files[0]); say.focus(); }; $('unfile').onclick=function(){ setFile(null); say.focus(); };
  ['dragover','dragleave','drop'].forEach(function(n){ room.addEventListener(n,function(e){ e.preventDefault(); form.classList.toggle('over',n==='dragover'); if(n==='drop' && e.dataTransfer.files[0]){ setFile(e.dataTransfer.files[0]); say.focus(); } }); });
  $('starts').onclick=function(e){ var b=e.target.closest('button'); if(!b) return; if(b.dataset.file){ up.click(); return; } say.value=b.textContent; grow(); say.focus(); };

  var rec=null, chunks=[], mic=$('mic'), micText=mic.querySelector('span');
  mic.onclick=async function(){ if(rec && rec.state==='recording'){ rec.stop(); return; }
    if(!navigator.mediaDevices || !window.MediaRecorder){ hint.textContent='This browser cannot record. Type instead.'; return; }
    try{ var stream=await navigator.mediaDevices.getUserMedia({audio:true}); }catch(e){ hint.textContent='The microphone is not allowed here. Type instead.'; return; }
    chunks=[]; rec=new MediaRecorder(stream); rec.ondataavailable=function(e){ chunks.push(e.data); };
    rec.onstop=async function(){ stream.getTracks().forEach(function(t){ t.stop(); }); mic.classList.remove('on'); micText.textContent='Speak'; hint.textContent='Writing it down…'; var fd=new FormData(); fd.append('audio',new Blob(chunks,{type:rec.mimeType||'audio/webm'}),'say.webm');
      try{ var d=await (await fetch('/elvin/voice',{method:'POST',body:fd})).json(); if(d.transcript){ say.value=(say.value?say.value+' ':'')+d.transcript; spoken=true; grow(); hint.textContent='Check the words, then send.'; say.focus(); } else hint.textContent=d.error||'I heard nothing. Try again.'; }catch(e){ hint.textContent='Voice is not available. Type instead.'; } };
    rec.start(); mic.classList.add('on'); micText.textContent='Stop'; hint.textContent='Listening…'; };

  var start=room.dataset.start, q=new URLSearchParams(location.search).get('q');
  if(start) fetch('/jobs/'+start+'.json').then(function(r){ return r.json(); }).then(function(j){ var req=j.request||{}; msg('me',req.text||'Please check this file',req.file||''); if(j.status==='running') show(working(j.kind,j.step)); follow(start,j.kind); });
  else if(q){ history.replaceState(null,'','/try'); say.value=q; grow(); say.focus(); hint.textContent='Ready to send.'; }
  else if(!matchMedia('(pointer:coarse)').matches) say.focus();
})();
