(function(){
  var $=function(id){return document.getElementById(id)}, room=document.querySelector('.room');
  var thread=$('thread'), form=$('composer'), say=$('say'), up=$('upload'), hint=$('hint'), out=$('result'), blank=$('blank'), send=$('send');
  var past=[]; // the last few turns, so an answer can follow from them
  var keep='', spoken=false, current=null, file=null, back=$('back'), live={}, stale=false, pending=null, face=document.querySelector('.msg.elvin .face');

  // everything from outside goes in as text, never as markup
  function el(tag, cls, text){ var e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; for(var i=3;i<arguments.length;i++) if(arguments[i]) e.appendChild(arguments[i]); return e; }
  function cap(s){ s=String(s||''); return s.charAt(0).toUpperCase()+s.slice(1); }
  function msg(who, text, small){ var p=el('p','',text), m=el('div','msg '+who); if(who==='elvin') m.appendChild(face.cloneNode(true)); if(small) p.appendChild(el('small','',small)); m.appendChild(p); thread.appendChild(m); thread.scrollTop=thread.scrollHeight; return p; }
  function toBoard(node){ $('board').scrollTop=0; if(matchMedia('(max-width:820px)').matches) node.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'}); }
  function show(node){ blank.hidden=true; back.hidden=false; out.replaceChildren(node); toBoard(back); rows(); }
  function go(path){ if(location.pathname!==path) history.pushState(null,'',path); }
  // under a running job in the conversation: only while the panel shows something else, because the panel has its own Stop
  function rows(){ Object.keys(live).forEach(function(id){ var r=live[id].row; if(r) r.hidden=current===id; }); }
  // back to the ideas and apps. A job that is running carries on
  function home(){ current=null; out.replaceChildren(); back.hidden=true; blank.hidden=false; rows(); toBoard(blank); $('board').focus({preventScroll:true}); if(stale) refresh(); }
  async function refresh(){ try{ var t=await (await fetch('/try')).text(), fresh=new DOMParser().parseFromString(t,'text/html').getElementById('blank'); if(fresh && !blank.hidden){ stale=false; blank.replaceChildren.apply(blank,Array.from(fresh.childNodes)); } }catch(e){} }
  async function open(id, kind){ current=id; if(live[id]){ show(working(kind,live[id].step,id)); return; }
    try{ var j=await (await fetch('/jobs/'+id+'.json')).json(); if(current!==id) return; if(j.status==='missing') throw 0; if(j.status==='running') follow(id,kind); else { show(finish(j,id)); current=null; } }
    catch(e){ if(current===id) show(el('p','notice','That result is not available in this browser.')); } }
  async function stopJob(id, kind){ var l=live[id]; if(!l || l.halting) return; l.halting=true; if(current===id) show(working(kind,l.step,id)); if(l.stop) l.stop.disabled=true;
    var d=await post('/jobs/'+id+'/stop').catch(function(){ return {ok:false}; }); if(d.ok!==true){ l.halting=false; l.bad=true; if(l.stop) l.stop.disabled=false; if(current===id) show(working(kind,l.step,id)); } }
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
  function working(kind, step, id){ var l=live[id]||{}, n=stage(kind,step), ol=el('ol','steps'); STEPS[kind].forEach(function(s,i){ var li=el('li',i<n?'past':i===n?'now':'',s); if(i===n) li.setAttribute('aria-current','step'); ol.appendChild(li); });
    var d=el('div','out'); d.appendChild(el('div','',null,el('h2','',kind==='make'?'Building your app':'Checking it now'),ol)); d.appendChild(el('p','notice',kind==='make'?'This usually takes about 5 minutes. Put the kettle on, Elvin will have it ready right here.':'Most checks take 10 to 30 seconds.'));
    var b=button('btn',l.halting?'Stopping…':kind==='make'?'Stop building':'Stop checking',function(){ stopJob(id,kind); }), box=el('div','acts',null,b); b.disabled=!!l.halting; if(l.bad) box.appendChild(el('p','notice','That did not go through. Please try again.')); d.appendChild(box); return d; }
  function halted(j){ var d=el('div','out'), top=el('div','verdict unknown',null,el('h2','','You stopped this'),el('p','',j.kind==='make'?'The app was not finished. Its half-built computer is being destroyed, and nothing was kept.':'The check was not finished. The throwaway computer is being destroyed, and nothing was kept.')); d.appendChild(top);
    var t=(j.request||{}).text; if(t) d.appendChild(el('div','acts',null,button('btn primary','Edit the request',function(){ fill(t); }))); return d; }
  function fill(t){ say.value=t; grow(); say.focus(); say.setSelectionRange(t.length,t.length); say.scrollTop=say.scrollHeight; hint.textContent='Ready to send, or change it first.'; form.classList.remove('filled'); void form.offsetWidth; form.classList.add('filled'); }

  function shot(src, cap2){ var im=el('img'); im.src=src; im.alt=cap2||'The page as it looked on the throwaway computer'; var box=el('div','shot-in',null,im), b=el('button','plain','Show the whole page'), fig=el('figure','shot'); b.type='button';
    b.onclick=function(){ b.textContent=fig.classList.toggle('full')?'Show less':'Show the whole page'; };
    im.onload=function(){ if(im.offsetHeight<=342) b.remove(); };
    fig.appendChild(box); fig.appendChild(el('figcaption','',null,el('span','',cap2||'What the page looked like, opened away from your device'),b)); return fig; }

  function day(d){ var t=new Date(String(d)+'T00:00:00'); return isNaN(t)?String(d||''):t.toLocaleDateString('en-GB',{day:'numeric',month:'long',year:'numeric'}); }
  function at(href, page){ href=String(href||''); return page && href.indexOf('#')<0?href+'#page='+page:href; }
  // only this site's own addresses become links
  function link(cls, text, href){ var a=el('a',cls,text); if(!/^\/(?!\/)/.test(href)) return el('span','',text); a.href=href; a.target='_blank'; a.rel='noopener'; return a; }
  async function post(path, data){ var fd=new FormData(); Object.keys(data||{}).forEach(function(k){ fd.append(k,data[k]); }); var res=await fetch(path,{method:'POST',body:fd}), d=await res.json().catch(function(){ return {}; }); if(!res.ok && d.ok!==false) d={ok:false}; return d; }
  function button(cls, text, act){ var b=el('button',cls,text); b.type='button'; b.onclick=act; return b; }

  // the message beside the real policy
  function versus(p){ var bad=(p.rows||[]).filter(function(x){ return !x.ok; }).length, whose=p.whose||'your', s=el('section','versus '+(bad?'off':'same')), ul=el('ul','pairs');
    s.appendChild(el('h3','','Checked against '+whose+' policy'));
    var intro=el('p','',bad?bad+(bad===1?' thing does':' things do')+' not match ':'What it says matches '); intro.appendChild(link('',p.title||'the policy',p.href)); intro.appendChild(document.createTextNode('.')); s.appendChild(intro);
    (p.rows||[]).forEach(function(x){ var mark=el('b','mark '+(x.ok?'yes':'no'),x.ok?'Matches':x.real?'Does not match':'Not in the policy'), real=el('div','',null,el('span','','The policy says'),el('p','',x.real||'Nothing about this'));
      if(x.page) real.appendChild(link('','Page '+x.page,at(p.href,x.page)));
      ul.appendChild(el('li',x.ok?'':'bad',null,el('div','top',null,el('h4','',x.label),mark),el('div','two',null,el('div','said',null,el('span','','The message says'),el('p','',x.said||'Nothing')),real))); });
    s.appendChild(ul); return s; }

  // nothing is kept until one of these buttons is pressed
  function saving(o, id){ var box=el('section','keep');
    function say2(cls, title, text, href){ box.className='keep '+cls; box.replaceChildren(el('h3','',title)); if(text) box.appendChild(el('p','',text)); if(href) box.appendChild(link('btn small','Open it',href)); }
    function done(x){ say2('saved',x.shared?'Saved and shared':'Saved for you only',x.reply||'You can now ask questions about it.',x.href); }
    if(o.state==='refused'){ say2('refused','Not added to your papers',o.reply||'Elvin does not keep files it does not trust.'); return box; }
    if(o.state==='saved'){ done(o); return box; }
    if(o.state!=='offer') return null;
    box.appendChild(el('h3','','Add this to your papers?')); box.appendChild(el('p','','Check what Elvin read. Nothing is kept until you choose.'));
    var dl=el('dl','facts2'); [['Document',o.title],['Name on it',o.holder]].concat((o.fields||[]).map(function(f){ return [f.label,f.value]; })).forEach(function(x){ if(x[1]) dl.appendChild(el('div','',null,el('dt','',x[0]),el('dd','',x[1]))); }); box.appendChild(dl);
    if(o.caution) box.appendChild(el('p','warn',o.caution));
    var note=el('p','notice'), acts=el('div','choose'); note.setAttribute('role','status');
    function busy(on){ acts.querySelectorAll('button').forEach(function(b){ b.disabled=on; }); }
    async function save(share){ busy(true); note.className='notice waiting'; note.textContent='Saving it to Box, then making it searchable. This takes up to 20 seconds.';
      try{ var d=await post('/papers/'+id+'/save',{share:share}); if(d.ok){ o=d.save||{}; done({shared:o.shared!=null?o.shared:!!share,reply:d.reply||o.reply,href:o.href}); return; } note.textContent=d.reply||'It was not saved. Please try again.'; }
      catch(e){ note.textContent='The connection dropped before Elvin could confirm it. Reload to see whether it was saved.'; } note.className='notice'; busy(false); }
    acts.appendChild(button('btn primary','Add for me only',function(){ save(0); })); acts.appendChild(button('btn','Add and share',function(){ save(1); }));
    acts.appendChild(button('plain','Not now',async function(){ busy(true); try{ var d=await post('/papers/'+id+'/decline'); if(!d.ok) throw 0; say2('','Not added','Elvin did not add this to your papers.'); }catch(e){ note.textContent='That did not go through. Nothing was saved.'; busy(false); } }));
    box.appendChild(acts); box.appendChild(note); return box; }

  function locked(list){ var open=list.some(function(x){ return !x.blocked; }), s=el('section','locked'+(open?' open':'')), ul=el('ul');
    s.appendChild(el('h3','',open?'This computer was not fully cut off':'Opened with no internet')); s.appendChild(el('p','','Elvin ran these tests on that computer, to see whether anything could get out. They are not things your file did.'));
    list.forEach(function(x){ ul.appendChild(el('li','',null,el('div','top',null,el('h4','',cap(x.try)),el('b','mark '+(x.blocked?'yes':'no'),x.blocked?'Blocked':'Not blocked')),x.target?el('p','',x.target):null,el('code','',x.result))); });
    s.appendChild(ul); return s; }

  function before(list){ var s=el('section','seen',null,el('h3','','Seen before'));
    list.forEach(function(m){ s.appendChild(el('p','',(m.who==='you'?'You checked something like it on ':'Someone else was sent something like it on ')+day(m.when)+(m.level==='danger'?'. It was marked “Do not trust this”.':'.'))); }); return s; }

  function answered(p, reply){ var d=el('div','out'), top=el('div','verdict '+(p.found?'found':'unknown')); top.appendChild(el('h2','',p.found?'What the paper says':'Not in the papers')); top.appendChild(el('p','',p.answer||reply)); top.appendChild(hear(p.answer||reply||'')); d.appendChild(top);
    if((p.sources||[]).length){ var s=el('section','sources',null,el('h3','','Where it says so')); p.sources.forEach(function(x){ var q=el('blockquote','',x.quote); s.appendChild(el('figure','',null,x.quote?q:null,el('figcaption','',null,el('span','',x.title+(x.page?', page '+x.page:'')),link('btn small',x.page?'Open page '+x.page:'Open it',at(x.href,x.page))))); }); d.appendChild(s); }
    if(p.found) d.appendChild(el('p','notice','Elvin can misread a paper. For a claim or a payment, read the page or call the company.')); return d; }

  function verdict(r, req, id){ var v=r.verdict||{}, d=el('div','out'), top=el('div','verdict '+(v.level||'unknown')), rs=(v.reasons||[]).slice();
    top.appendChild(el('h2','',r.level_word||'Could not check'));
    var say1=r.spoken||''; if(r.level_word && say1.indexOf(r.level_word+'.')===0) say1=say1.slice(r.level_word.length+1).trim();
    if(say1) top.appendChild(el('p','',cap(say1)+(/[.!?]$/.test(say1)?'':'.')));
    if(r.sprite) top.insertBefore(el('p','apart','Opened on a throwaway computer, not yours. That computer is now destroyed.'), top.children[1]||null);
    top.appendChild(hear((r.spoken||r.level_word||'')+(r.answer?(r.answer.original?' Your original says: ':' ')+r.answer.text:''))); d.appendChild(top);
    if(r.answer){ var a=r.answer, sec=el('section','reply2',null,el('h3','',a.original?'Your original says':'You asked'),el('p','asked',a.question),el('p','big',a.text));
      (a.sources||[]).forEach(function(x){ sec.appendChild(el('figure','',null,el('blockquote','',x.quote),el('figcaption','',null,el('span','',a.title+(x.page?', page '+x.page:'')),x.href?link('btn small','Open page '+x.page,x.href):null))); }); d.appendChild(sec); }
    if(r.papers && (r.papers.rows||[]).length) d.appendChild(versus(r.papers));
    if((r.memory||[]).length) d.appendChild(before(r.memory));
    if((r.hidden_text||[]).length){ var hid=el('section','hid',null,el('h3','','Hidden words in this file'),el('p','','You would not see these when reading it.')); r.hidden_text.forEach(function(t){ hid.appendChild(el('blockquote','',t)); }); d.appendChild(hid); }
    var kept=r.save && id?saving(r.save,id):null; if(kept) d.appendChild(kept);
    if((r.details||[]).length){ var dl=el('dl','bill'); r.details.forEach(function(x){ dl.appendChild(el('div','',null,el('dt','',x.label),el('dd','',x.value))); }); d.appendChild(el('section','',null,el('h3','','What the document says'),dl)); }
    var ul=el('ul','reasons'), seen=say1.toLowerCase(); function li(t){ ul.appendChild(el('li','',cap(t))); }
    rs.forEach(function(x){ if(rs.length>1 || seen.indexOf(x.toLowerCase())<0) li(x); });
    if(r.final_host) li('The real address is '+r.final_host+(r.domain_age_days!=null?', registered '+(r.domain_age_days>730?Math.floor(r.domain_age_days/365)+' years':r.domain_age_days+' days')+' ago':''));
    if((r.asks_for||[]).length && !/(asks for|mentions a|asks you)/.test(rs.join(' '))) li((r.kind==='url'||r.kind==='qr'?'It asks for: ':'It mentions: ')+r.asks_for.join(', '));
    if(r.payment) li('It is a '+r.payment.system+' payment code'+(r.payment.amount?' for '+r.payment.amount:'')+(r.payment.payee_name||r.payment.payee_id?', paying '+(r.payment.payee_name||r.payment.payee_id):''));
    if(r.from_addr) li('Sent from '+r.from_addr);
    (r.links||[]).forEach(function(l){ li('It links to '+(l.final_host||l.url)+(l.age_days!=null&&l.age_days<365?', a site registered '+l.age_days+' days ago':'')); });
    (r.attachments||[]).forEach(function(a){ li('Attachment: '+a.name); });
    if(ul.children.length) d.appendChild(el('section','',null,el('h3','','What Elvin found'),ul));
    if((r.isolation||[]).length) d.appendChild(locked(r.isolation));
    if(r.shot) d.appendChild(shot(r.shot));
    if(v.level==='clear') d.appendChild(el('p','notice','This is not a guarantee. Before paying or giving a password, call the company on a number you already have.'));
    var how=el('ul'); [ 'Opened on '+r.sprite+(r.sealed?', with its internet switched off':'')+', which has been destroyed', 'Took '+r.seconds_total+' seconds', 'Nothing was typed into any page' ].concat(r.error?['Problem: '+r.error]:[]).forEach(function(t){ how.appendChild(el('li','',t)); });
    d.appendChild(el('details','',null,el('summary','','How this was checked'),how)); return d; }

  function made(j){ var r=j.result||{}, d=el('div','out'), top;
    if(j.status==='done'){ top=el('div','verdict clear'); top.appendChild(el('h2','',r.title+' is ready')); top.appendChild(el('p','','Built and tested in '+(r.seconds<100?Math.round(r.seconds)+' seconds':Math.round(r.seconds/60)+' minutes')+', on its own computer. '+((r.web||[]).length?'It can reach only '+r.web.slice(0,3).join(', ')+(r.web.length>3?' and '+(r.web.length-3)+' more sites':'')+'.':'It has no internet access.'))); var a=el('a','btn primary','Open the app'); a.href='/a/'+r.slug+'/'; top.appendChild(a); d.appendChild(top); if(r.cannot) d.appendChild(el('p','notice',r.cannot)); if(r.shot) d.appendChild(shot(r.shot,'The first screen, from its test in a real browser')); var c=el('a','','Update it, undo, or see what it can reach'); c.href='/apps/'+r.slug+'/card'; d.appendChild(c); }
    else { top=el('div','verdict unknown'); top.appendChild(el('h2','',r.offline?'Apps are off right now':'Elvin could not build this')); top.appendChild(el('p','',cap(r.error||'Something went wrong.'))); d.appendChild(top); d.appendChild(el('p','notice',r.offline?'Your request was not used up. You can still open a finished one.':'The half-built computer was destroyed, and nothing is left running.')); if(!r.offline&&(j.request||{}).text){ var again=el('button','btn primary','Try again'), box=el('div','acts'); again.type='button'; again.onclick=function(){ if(pending) return; again.disabled=true; say.value=j.request.text; submit(); }; box.appendChild(again); d.appendChild(box); } if(r.offline){ var row=el('div','acts'); [['medicines','Medicines'],['policies','Policies'],['spending','Spending']].forEach(function(x){ var a=el('a','btn','Open '+x[1]); a.href='/a/sample-'+x[0]+'/'; row.appendChild(a); }); d.appendChild(row); } }
    return d; }

  function money(o){ var f=function(n){ return o.currency+Number(n).toLocaleString(o.currency==='₹'?'en-IN':undefined); }, d=el('div','out'), top=el('div','verdict '+o.level);
    top.appendChild(el('h2','',o.too_good?'Too good to be true':o.lead)); top.appendChild(el('p','',o.too_good?'It promises about '+o.rate+'% a year. Honest savings products do not pay that.':'It works out to about '+o.rate+'% a year.')); top.appendChild(hear(o.spoken)); d.appendChild(top);
    var dl=el('dl','bill'); [['You pay in total',f(o.paid)],['You get back',f(o.get)],['A '+o.safe_rate+'% deposit would give',f(o.fv_safe)]].forEach(function(x){ dl.appendChild(el('div','',null,el('dt','',x[0]),el('dd','',x[1]))); }); d.appendChild(dl);
    var ul=el('ul','reasons'); (o.assumed||[]).forEach(function(t){ ul.appendChild(el('li','',t)); }); d.appendChild(el('section','',null,el('h3','','What I assumed'),ul));
    d.appendChild(el('p','notice','Before signing, ask for the product’s registration number and check it on the regulator’s own site.')); return d; }

  function finish(j, id){ var r=j.result||{}; if(j.status==='stopped') return halted(j); if(j.kind==='make') return made(j); return verdict(r,j.request||{},id); }
  // every job is followed to its end, so asking something else meanwhile never loses an answer. Only the newest one draws on the panel
  function follow(id, kind, line){ current=id; var fails=0, last='', me=live[id]={step:''}; stale=true;
    if(line){ me.stop=button('btn small',kind==='make'?'Stop building':'Stop checking',function(){ stopJob(id,kind); }); me.row=el('span','answers',null,button('btn small','Show progress',function(){ go('/'+kind+'/'+id); open(id,kind); }),me.stop); line.appendChild(me.row); rows(); }
    (async function tick(){ try{ var res=await fetch('/jobs/'+id+'.json'), j=await res.json(), mine=current===id;
        if(j.status==='missing'){ delete live[id]; if(mine) show(el('p','notice','That result is not available in this browser.')); return; }
        if(j.status!=='running'){ delete live[id]; stale=true; if(mine){ show(finish(j,id)); current=null; } else if(!blank.hidden) refresh(); var t=j.status==='stopped'?'Stopped. Nothing was kept.':j.kind==='make'?(j.status==='done'?j.result.title+' is ready. You can open it on the result panel.':cap((j.result||{}).error)):((j.result||{}).spoken||'')+(((j.result||{}).save||{}).state==='offer'?' You can add it to your papers on the result panel.':''); if(line) line.textContent=t; else line=msg('elvin',t); if(!mine && j.status!=='stopped') line.appendChild(el('span','answers',null,button('btn small','Show it',function(){ go('/'+kind+'/'+id); open(id,kind); }))); past.push({who:'elvin',text:String(t).slice(0,400)}); thread.scrollTop=thread.scrollHeight; return; }
        me.step=j.step; var s=stage(kind,j.step); if(mine && String(s)!==last){ last=String(s); show(working(kind,j.step,id)); } fails=0;
      }catch(e){ if(++fails>8){ if(current===id) show(el('p','notice','The connection dropped. Reload the page to see the result.')); return; } }
      setTimeout(tick,1500); })(); }

  // while an answer is on its way, Send is a Stop button
  function wait(on){ pending=on; send.textContent=on?'Stop':'Send'; send.classList.toggle('primary',!on); send.classList.toggle('halt',!!on); }
  function halt(){ if(Date.now()-pending.at<400) return; pending.stopped=true; post('/ask/stop',{turn:pending.turn}).catch(function(){}); pending.ctl.abort(); }
  async function submit(){ var shown=false, text=say.value.trim(), f=file; if(!text && !f){ hint.textContent='Type something or attach a file.'; say.focus(); return; }
    hint.textContent=''; msg('me',text||'Please check this file',f?f.name:''); var fd=new FormData(); fd.append('text',text); fd.append('prev',keep); if(f) fd.append('upload',f);
    fd.append('history',JSON.stringify(past.slice(-10))); past.push({who:'me',text:text||'(sent a file)'});
    say.value=''; grow(); setFile(null); var p={turn:Array.from(crypto.getRandomValues(new Uint8Array(16)),function(b){ return ('0'+b.toString(16)).slice(-2); }).join(''),ctl:new AbortController(),at:Date.now()}; wait(p); fd.append('turn',p.turn); var line=msg('elvin','One moment…'); line.classList.add('waiting'); toEnd();
    try{ var r=await fetch('/ask',{method:'POST',body:fd,signal:p.ctl.signal}); if(!r.ok) throw 0; var d=await r.json(); keep=d.keep||''; line.textContent=d.reply; line.classList.remove('waiting'); past.push({who:'elvin',text:d.reply}); if((d.links||[]).length){ var ls=el('span','answers'); d.links.forEach(function(l){ var a=el('a','btn small',l.label); a.href=l.href; ls.appendChild(a); }); line.appendChild(ls); }
      if(d.state==='job'){ shown=true; go('/'+d.kind+'/'+d.job); follow(d.job,d.kind,line); show(working(d.kind,'',d.job)); }
      else if(d.state==='papers'){ current=null; shown=true; go('/try'); show(answered(d.papers||{},d.reply)); } else if(d.state==='offer'){ current=null; shown=true; go('/try'); show(money(d.offer)); } else if(d.state==='limit' && !current){ show(el('p','notice',d.reply)); } }
    catch(e){ past.pop(); line.classList.remove('waiting'); line.textContent=p.stopped?'Stopped.':'I could not send that. Check your connection and try again.'; if(!say.value){ say.value=text; grow(); } if(!file) setFile(f); }
    wait(null); if(shown) thread.scrollTop=thread.scrollHeight; else toEnd(); if(!matchMedia('(pointer:coarse)').matches) say.focus(); }

  form.onsubmit=function(e){ e.preventDefault(); if(pending) halt(); else submit(); };
  say.oninput=grow; say.onkeydown=function(e){ if(e.key==='Enter' && !e.shiftKey && !e.isComposing && !matchMedia('(pointer:coarse)').matches){ e.preventDefault(); if(!pending) form.requestSubmit(); } };
  say.onpaste=function(e){ var f=e.clipboardData && e.clipboardData.files[0]; if(f){ e.preventDefault(); setFile(f); } };
  up.onchange=function(){ setFile(up.files[0]); say.focus(); }; $('unfile').onclick=function(){ setFile(null); say.focus(); };
  ['dragover','dragleave','drop'].forEach(function(n){ room.addEventListener(n,function(e){ e.preventDefault(); form.classList.toggle('over',n==='dragover'); if(n==='drop' && e.dataTransfer.files[0]){ setFile(e.dataTransfer.files[0]); say.focus(); } }); });
  function paper(b){ var li=b.closest('li'), id=li.dataset.id, note=li.querySelector('.notice'), what=b.dataset.do, sure=li.querySelector('.sure');
    if(what==='ask' || what==='stay'){ sure.hidden=what==='stay'; li.querySelector(what==='ask'?'[data-do=stay]':'[data-do=ask]').focus(); return; }
    b.disabled=true; note.textContent='One moment…';
    post('/papers/'+id+'/'+what,what==='share'?{share:b.dataset.to}:{}).then(function(d){ if(!d.ok) throw 0; note.textContent='';
      if(what==='remove'){ var ul=li.parentNode; li.remove(); if(!ul.children.length) ul.replaceWith(el('p','notice','No papers left. Attach one to add it again.')); return; }
      var on=b.dataset.to==='1'; li.querySelector('.state').textContent=on?'Shared':'Only you'; b.dataset.to=on?'0':'1'; b.textContent=on?'Stop sharing':'Share'; b.disabled=false;
    }).catch(function(){ note.textContent='That did not go through. Please try again.'; b.disabled=false; }); };
  // an idea only fills the message box. Sending it is always a second step
  blank.onclick=function(e){ var d=e.target.closest('button[data-do]'); if(d) return paper(d); var b=e.target.closest('.starts button'); if(!b) return; if(b.dataset.file){ up.click(); return; } fill(b.textContent.trim()); };
  $('tohome').onclick=function(){ go('/try'); home(); };
  window.onpopstate=function(){ var m=location.pathname.match(/^\/(make|check)\/(\w+)$/); if(m) open(m[2],m[1]); else home(); };

  var rec=null, chunks=[], mic=$('mic'), micText=mic.querySelector('span');
  mic.onclick=async function(){ if(rec && rec.state==='recording'){ rec.stop(); return; }
    if(!navigator.mediaDevices || !window.MediaRecorder){ hint.textContent='This browser cannot record. Type instead.'; return; }
    try{ var stream=await navigator.mediaDevices.getUserMedia({audio:true}); }catch(e){ hint.textContent='The microphone is not allowed here. Type instead.'; return; }
    chunks=[]; rec=new MediaRecorder(stream); rec.ondataavailable=function(e){ chunks.push(e.data); };
    rec.onstop=async function(){ stream.getTracks().forEach(function(t){ t.stop(); }); mic.classList.remove('on'); micText.textContent='Speak'; hint.textContent='Writing it down…'; var fd=new FormData(); fd.append('audio',new Blob(chunks,{type:rec.mimeType||'audio/webm'}),'say.webm');
      try{ var d=await (await fetch('/elvin/voice',{method:'POST',body:fd})).json(); if(d.transcript){ say.value=(say.value?say.value+' ':'')+d.transcript; spoken=true; grow(); hint.textContent='Check the words, then send.'; say.focus(); } else hint.textContent=d.error||'I heard nothing. Try again.'; }catch(e){ hint.textContent='Voice is not available. Type instead.'; } };
    rec.start(); mic.classList.add('on'); micText.textContent='Stop'; hint.textContent='Listening…'; };

  var start=room.dataset.start, q=new URLSearchParams(location.search).get('q');
  if(start) fetch('/jobs/'+start+'.json').then(function(r){ return r.json(); }).then(function(j){ var req=j.request||{}; msg('me',req.text||'Please check this file',req.file||''); var line=j.status==='running'?msg('elvin',j.kind==='make'?'I am still building this.':'I am still checking this.'):null; follow(start,j.kind,line); if(line) show(working(j.kind,j.step,start)); }).catch(function(){ show(el('p','notice','That result could not be loaded. Check your connection and reload the page.')); });
  else if(q){ history.replaceState(null,'','/try'); say.value=q; grow(); say.focus(); hint.textContent='Ready to send.'; }
  else if(!matchMedia('(pointer:coarse)').matches) say.focus();
})();
