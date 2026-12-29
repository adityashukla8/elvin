/* The guided tour. The card stays in one place and the page beside it changes. Everything shown is either live or recorded from a real run. */
(function(){
  var E=window.Elvin, el=E.el, $=function(id){return document.getElementById(id)}, room=document.querySelector('.room'), calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
  var data=null, at=-1, card=null, sound=new Audio(), timer=0, quiet=false, was='';
  try{ quiet=localStorage.getItem('elvin-tour-quiet')==='1'; }catch(e){}
  var ASKED='Create an app for a small child that explains anything visually in 3D. Tap any part of the 3D object and a voice explains that part.';

  function said(who, text){ return el('blockquote','t-said',null,el('span','',who),el('p','',text)); }
  function real(text){ return el('p','t-real',text||'Recorded from a real check, with an invented insurer.'); }
  function panel(){ var d=el('div','out'); for(var i=0;i<arguments.length;i++) if(arguments[i]) d.appendChild(arguments[i]); return d; }

  var STEPS=[
    {t:'Go on, tap the volcano', p:'You are using a real app, and it came from a few plain words. No app store had it, because only one family needed it. That used to mean going without.',
     draw:function(){ var f=el('iframe'), im=el('img'), wait=el('p','','Waking its computer…'), box=el('div','t-live',null,f,el('div','t-cover',null,im,wait)); f.title='Tap and Discover 3D, a live sample app'; f.allow='autoplay'; im.src='/static/apps/volcano.webp'; im.alt='';
       f.onload=function(){ box.classList.add('on'); }; f.src='/a/sample-volcano/?bare=1'; return box; }},
    {t:'This is all it took', p:'No forms, no templates, no developer. If you can describe what you need, you can have it. You can type it, or just say it out loud.',
     draw:function(){ var p=el('p',''), q=el('blockquote','t-ask',null,p), n=0; if(calm) p.textContent=ASKED; else { p.setAttribute('aria-label',ASKED); timer=setInterval(function(){ n+=2; p.textContent=ASKED.slice(0,n); if(n>=ASKED.length) clearInterval(timer); },45); } return panel(q,real('The real request behind the volcano app.')); }},
    {t:'It tests the app before you do', p:'Nobody wants an app that half works. This one needed a fix, and Elvin found it and made it on its own. It took four minutes, on a computer made for this app alone.',
     draw:function(){ var steps=['understanding','forking','writing','starting it'], n=0, d=el('div','t-build'); function put(done){ var w=E.working('make',steps[Math.min(n,3)],''); w.querySelectorAll('.acts,.notice').forEach(function(x){ x.remove(); }); if(done){ w.querySelectorAll('.steps li').forEach(function(li){ li.className='past'; }); w.querySelector('h2').textContent='Your app is ready'; } d.replaceChildren(w,real('The real steps, sped up.')); }
       if(calm) put(true); else { put(); timer=setInterval(function(){ n++; if(n>3){ clearInterval(timer); put(true); } else put(); },1500); } return d; }},
    {t:'Change your mind, break nothing', p:'Say what should be different. Elvin changes a copy first, so the app you rely on stays exactly as it is until you say yes. If you regret it later, undo it.',
     draw:function(){ var row=el('div','t-two',null,el('div','',null,el('h4','','The app you use'),el('p','','Untouched, with everything you saved in it')),el('div','new',null,el('h4','','The changed copy'),el('p','','Same data. Open it, try it, then decide')));
       return panel(said('You say','Make the text bigger, and add a dinosaur'),row,el('div','t-keys',null,el('span','btn primary','Keep the new one'),el('span','btn','Throw it away'),el('span','btn','Undo the last change')),real('An example. These buttons work in your own apps.')); }},
    {t:'Everyone at home gets their own', p:'Mum’s medicines. Dad’s policies. Paintings from any country. Each app lives alone on its own computer, so none of them can look inside another.',
     draw:function(){ var ul=el('ul','library'); [['volcano','Tap and Discover 3D'],['medicines','Mum’s medicines'],['policies','Family policies'],['globe','World Art Globe'],['timeline','History Timeline'],['watch','Paste and Watch']].forEach(function(x){ var im=el('img'), a=el('a','open',null,el('span','pic',null,im),el('span','name',x[1])); im.src='/static/apps/'+x[0]+'.webp'; im.alt=''; a.href='/a/sample-'+x[0]+'/'; a.target='_blank'; a.rel='noopener'; ul.appendChild(el('li','',null,a)); }); return panel(ul,real('Six samples you can open right now.')); }},
    {t:'Five facts, five lies', p:'Scams work because they look right and rush you. Elvin put this message next to the real policy and showed what does not match. You get proof, not just a warning.',
     draw:function(){ return panel(said('A text message arrives',data.scam.text),E.versus(data.scam.papers),real()); }},
    {t:'This file gave orders to the AI', p:'Hidden words in it told any AI to call it safe. Elvin shows them to you instead. It opened the file on a computer with no internet, then destroyed that computer. Yours was never involved.',
     draw:function(){ var h=el('section','hid',null,el('h3','','Hidden words in this file'),el('p','','You would not see these when reading it.')); data.file.hidden_text.forEach(function(t){ h.appendChild(el('blockquote','',t)); }); return panel(h,E.locked(data.file.isolation),real()); }},
    {t:'Your papers, finally useful', p:'Policies go in a drawer until the day you need one. Ask in your own words, and the answer comes with the page it was read from. You can check it before you rely on it.',
     draw:function(){ return panel(said('You ask','Does the policy cover cataract surgery?'),E.answered(data.papers,data.papers.answer),real('A real answer, from an invented policy.')); }},
    {t:'Now, what do you need?', p:'Start with one small thing that keeps bothering you at home. Pick an idea or use your own words. If Elvin can build it, it is yours in minutes.', last:true}
  ];

  var early=[]; function pictures(){ if(!early.length) early=['volcano','medicines','policies','globe','timeline','watch'].map(function(x){ var im=new Image(); im.src='/static/apps/'+x+'.webp'; return im; }); }
  var held=false; function voice(){ sound.pause(); if(held){ held=false; say(); } if(quiet) return; sound.src='/static/tour/'+(at+1)+'.mp3'; sound.play().catch(function(e){ if(e.name==='NotAllowedError' && card){ held=true; say(); } }); var n=new Audio(); n.preload='auto'; if(at+2<=STEPS.length) n.src='/static/tour/'+(at+2)+'.mp3'; }
  function say(){ card.voice.textContent=held?'Play voice':quiet?'Voice off':'Voice on'; card.voice.setAttribute('aria-pressed',String(!quiet&&!held)); }
  function step(n){ if(n<0||n>=STEPS.length) return; clearInterval(timer); var s=STEPS[n], fwd=n>=at; at=n;
    card.count.textContent=(n+1)+' of '+STEPS.length; card.title.textContent=s.t; card.text.textContent=s.p; card.back.hidden=n===0; card.next.textContent=s.last?'Start':n===0?'How was it made?':'Next'; card.bar.style.transform='scaleX('+(n+1)/STEPS.length+')';
    room.classList.toggle('t-last',!!s.last);
    if(s.last) E.home(true); else { var d=el('div','t-stage'+(fwd?'':' rev'),null,s.draw()); E.put(d); }
    voice(); card.next.focus({preventScroll:true}); }
  function end(){ clearInterval(timer); sound.pause(); sound.removeAttribute('src'); document.removeEventListener('keydown',keys); room.classList.remove('touring','t-last'); $('composer').inert=false; card.box.remove(); card=null; at=-1; E.home(true); history.replaceState(null,'','/try'); if(!matchMedia('(pointer:coarse)').matches) $('say').focus(); }
  function keys(e){ if(e.target.closest && e.target.closest('input,textarea,select')) return; if(e.key==='Escape') end(); else if(e.key==='ArrowRight') step(at+1); else if(e.key==='ArrowLeft') step(at-1); }

  async function begin(){ if(card) return; try{ data=data||await (await fetch('/static/tour.json')).json(); }catch(e){ $('hint').textContent='The tour could not be loaded. Please try again.'; return; } if(card) return;
    var b=function(cls,text,act){ var x=el('button',cls,text); x.type='button'; x.onclick=act; return x; }, c={count:el('span','t-count'),title:el('h2',''),text:el('p',''),bar:el('i','')};
    c.voice=b('plain','',function(){ if(held){ voice(); return; } quiet=!quiet; try{ localStorage.setItem('elvin-tour-quiet',quiet?'1':'0'); }catch(e){} say(); voice(); }); c.back=b('btn','Back',function(){ step(at-1); }); c.next=b('btn primary','Next',function(){ if(STEPS[at].last) end(); else step(at+1); });
    var said=el('div','t-words',null,c.title,c.text); said.setAttribute('aria-live','polite');
    c.box=el('section','t-card',null,el('div','t-line',null,c.bar),el('div','t-top',null,c.count,c.voice,b('plain','Close',end)),said,el('div','t-nav',null,c.back,c.next)); c.box.setAttribute('aria-label','Guided tour');
    card=c; room.classList.add('touring'); $('composer').inert=true; room.querySelector('.talk').prepend(c.box); say(); document.addEventListener('keydown',keys); step(0); pictures(); }

  document.addEventListener('click',function(e){ if(e.target.closest('[data-tour]')){ e.preventDefault(); begin(); } });
  if(new URLSearchParams(location.search).has('tour')) begin();
})();
