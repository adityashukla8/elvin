/* The page's only way out: its own app. Everything returns a promise and rejects with a plain sentence. */
(function(){
  async function call(path, data){
    var r, d;
    try{ r=await fetch(path, data===undefined?{}:{method:'POST',body:JSON.stringify(data)}); }catch(e){ throw new Error('The app is not answering. Check the connection.'); }
    try{ d=await r.json(); }catch(e){ d=null; }
    if(!r.ok) throw new Error((d&&d.error)||'That did not work.');
    return d;
  }
  function shrink(file, max){ return new Promise(function(ok, no){
    var im=new Image(), u=URL.createObjectURL(file);
    im.onload=function(){ var k=Math.min(1,max/Math.max(im.width,im.height)), c=document.createElement('canvas'); c.width=Math.round(im.width*k); c.height=Math.round(im.height*k);
      c.getContext('2d').drawImage(im,0,0,c.width,c.height); URL.revokeObjectURL(u); c.toBlob(function(b){ b?ok(b):no(new Error('That picture could not be read.')); },'image/jpeg',0.85); };
    im.onerror=function(){ no(new Error('That picture could not be read.')); }; im.src=u; }); }
  function dataUrl(blob){ return new Promise(function(ok,no){ var f=new FileReader(); f.onload=function(){ ok(f.result); }; f.onerror=no; f.readAsDataURL(blob); }); }
  // ---- voice: the hub reads text aloud with a natural voice and keeps the recording. Where it has no voice for a language, the browser's own is used.
  var ac=null, playing=null, clips={}, wait=function(ms){ return new Promise(function(ok){ setTimeout(ok,ms); }); };
  function sound(){ ac=ac||new (window.AudioContext||window.webkitAudioContext)(); if(ac.state==='suspended') ac.resume(); return ac; }
  addEventListener('pointerdown',function(){ if(ac) sound(); },true);
  function pieces(t){ var out=[''], bits=String(t||'').replace(/\s+/g,' ').trim().match(/[^.!?।]+[.!?।]*\s*/g)||[]; bits.forEach(function(b){ if((out[out.length-1]+b).length>700) out.push(''); out[out.length-1]+=b; }); return out.map(function(x){ return x.trim().slice(0,1800); }).filter(Boolean); }
  function clip(text,lang){ var k=(lang||'en')+text; if(!clips[k]) clips[k]=(async function(){ var r=await fetch('api/speak',{method:'POST',body:JSON.stringify({text:text,lang:lang||'en'})}); if(!r.ok) throw new Error('no voice'); return sound().decodeAudioData(await r.arrayBuffer()); })().catch(function(e){ delete clips[k]; throw e; }); return clips[k]; }
  function browserVoice(text,lang){ return new Promise(function(ok){ var est=1000+text.split(/\s+/).length*400, S=window.speechSynthesis; if(!S){ setTimeout(ok,est); return; } var u=new SpeechSynthesisUtterance(text); u.lang=lang||'en'; u.rate=.95; u.onend=u.onerror=ok; S.speak(u); setTimeout(ok,est*2+3000); }); }
  function hush(){ var p=playing; playing=null; if(p){ p.off=true; try{ p.src&&p.src.stop(); }catch(e){} p.end&&p.end(); } if(window.speechSynthesis) speechSynthesis.cancel(); }
  async function speak(text,o){ o=o||{}; hush(); var me=playing={}; sound();
    for(var i=0,p=pieces(text);i<p.length&&!me.off;i++){ var b=null; try{ b=await clip(p[i],o.lang); }catch(e){} if(me.off) return;
      if(b) await new Promise(function(ok){ var s=me.src=ac.createBufferSource(); s.buffer=b; s.connect(ac.destination); me.end=ok; s.onended=ok; s.start(); setTimeout(ok,b.duration*1000+1500); }); else await browserVoice(p[i],o.lang); }
    if(playing===me) playing=null; }
  async function photo(p){ return dataUrl(await shrink(typeof p==='string'?await (await fetch(p)).blob():p,1200)); }
  async function make(prompt,o){ var b={prompt:prompt,shape:o.shape}; if(o.image) b.image=await photo(o.image); var d=await call('api/ai',b), t=Date.now();
    while(d.job){ if(Date.now()-t>420000) throw new Error('That took too long. Try again.'); await wait(1600); d=await call('api/ai?job='+d.job); } return d.data; }
  // ---- listening: the page around the app records after a press, and this app's own address turns it into words
  async function listen(){
    if(parent===window) throw new Error('The microphone is not allowed here. Type instead.');
    hush(); var id=String(Math.random()).slice(2), level=0, on, fail, got, lost, said;
    var ready=new Promise(function(ok,no){ on=ok; fail=no; }), over=new Promise(function(ok,no){ got=ok; lost=no; }), send=function(what){ parent.postMessage({mic:id,do:what},'*'); };
    over.catch(function(){});
    addEventListener('message',function hear(e){ var d=e.data; if(e.source!==parent||!d||d.mic!==id) return;
      if(d.on) on(); else if('level' in d) level=d.level;
      else{ removeEventListener('message',hear); level=0; if(d.error) fail(new Error(d.error)); d.audio?got(d):lost(new Error('That was stopped.')); } });
    send('start'); await ready;
    return { level:function(){ return level; }, cancel:function(){ send('drop'); },
      stop:function(){ return said=said||(async function(){ send('stop'); var g=await over, a, d;
        try{ a=await fetch('api/listen?type='+encodeURIComponent(g.type),{method:'POST',body:new Blob([g.audio],{type:'text/plain'})}); d=await a.json(); }catch(e){ throw new Error('The app is not answering. Check the connection.'); }
        if(!a.ok) throw new Error(d.error||'That could not be heard. Try again.'); return d.text; })(); } };
  }
  window.Elvin={
    listen:listen, speak:speak, hush:hush, sound:sound, clip:clip,
    rows:function(t){ return call('api/t/'+t); },
    add:function(t,values){ return call('api/t/'+t,{op:'add',values:values}); },
    update:function(t,id,values){ return call('api/t/'+t,{op:'update',id:id,values:values}); },
    remove:function(t,id){ return call('api/t/'+t,{op:'remove',id:id}); },
    get:function(key,fallback){ return call('api/kv?key='+encodeURIComponent(key)).then(function(d){ return d.value==null?fallback:d.value; }); },
    set:function(key,value){ return call('api/kv',{key:key,value:value}); },
    wiki:function(titles,lang){ return call('api/wiki',{titles:[].concat(titles),lang:lang||'en'}); },
    run:function(name,data){ return call('api/x/'+name,data||{}); },
    web:function(url){ return call('api/web',{url:url}); },
    media:function(url){ return 'api/media?url='+encodeURIComponent(url); },
    ask:async function(prompt,o){ o=o||{}; if(o.shape) return make(prompt,o); var b={prompt:prompt,json:!!o.json}; if(o.image) b.image=await photo(o.image); var d=await call('api/ai',b); return o.json?d.data:d.text; },
    upload:async function(file){ var b=/^image\/(?!gif|svg)/.test(file.type)?await shrink(file,1600):file, r=await fetch('api/upload?type='+encodeURIComponent(b.type||'application/octet-stream'),{method:'POST',body:new Blob([b],{type:'text/plain'})}), d=await r.json(); if(!r.ok) throw new Error(d.error||'That file could not be saved.'); return d; },
    remind:function(o){ return call('api/remind',o); },
    reminders:function(){ return call('api/remind'); },
    docs:function(){ return call('api/docs'); },
    docText:function(id){ return call('api/docs?id='+encodeURIComponent(id)).then(function(d){ return d.text; }); }
  };
})();
