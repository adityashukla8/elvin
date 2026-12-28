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
  window.Elf={
    rows:function(t){ return call('api/t/'+t); },
    add:function(t,values){ return call('api/t/'+t,{op:'add',values:values}); },
    update:function(t,id,values){ return call('api/t/'+t,{op:'update',id:id,values:values}); },
    remove:function(t,id){ return call('api/t/'+t,{op:'remove',id:id}); },
    get:function(key,fallback){ return call('api/kv?key='+encodeURIComponent(key)).then(function(d){ return d.value==null?fallback:d.value; }); },
    set:function(key,value){ return call('api/kv',{key:key,value:value}); },
    run:function(name,data){ return call('api/x/'+name,data||{}); },
    web:function(url){ return call('api/web',{url:url}); },
    media:function(url){ return 'api/media?url='+encodeURIComponent(url); },
    ask:async function(prompt,o){ o=o||{}; var b={prompt:prompt,json:!!o.json}; if(o.image) b.image=await dataUrl(await shrink(o.image,1200)); var d=await call('api/ai',b); return o.json?d.data:d.text; },
    upload:async function(file){ var b=/^image\/(?!gif|svg)/.test(file.type)?await shrink(file,1600):file, r=await fetch('api/upload?type='+encodeURIComponent(b.type||'application/octet-stream'),{method:'POST',body:new Blob([b],{type:'text/plain'})}), d=await r.json(); if(!r.ok) throw new Error(d.error||'That file could not be saved.'); return d; },
    remind:function(o){ return call('api/remind',o); },
    reminders:function(){ return call('api/remind'); },
    docs:function(){ return call('api/docs'); },
    docText:function(id){ return call('api/docs?id='+encodeURIComponent(id)).then(function(d){ return d.text; }); }
  };
})();
