/* The page around an app. A sandboxed app cannot open the microphone, so this page records for it:
   only for an app made to listen, only right after the person pressed something in it, with a sign that stays while it is on. */
(function(){
  var frame=document.querySelector('iframe[data-voice]'), sign=document.getElementById('mic-on'), now=null;
  if(!frame) return;
  function tell(m){ frame.contentWindow.postMessage(m,'*'); }  // the app has no origin to name, and this frame can only ever show that app
  async function start(id){
    if(now) return tell({mic:id,error:'It is already listening.'});
    if(navigator.userActivation&&!navigator.userActivation.isActive) return tell({mic:id,error:'Press the button to speak.'});
    if(!navigator.mediaDevices||!window.MediaRecorder) return tell({mic:id,error:'This browser cannot record. Type instead.'});
    var me=now={id:id}, st;
    try{ st=await navigator.mediaDevices.getUserMedia({audio:true}); }catch(e){ now=null; return tell({mic:id,error:'The microphone is not allowed here. Type instead.'}); }
    var r=new MediaRecorder(st), parts=[], ac=new AudioContext(), an=ac.createAnalyser(), data=new Uint8Array(an.fftSize=512), tick, limit;
    ac.createMediaStreamSource(st).connect(an);
    r.ondataavailable=function(e){ if(e.data.size) parts.push(e.data); };
    r.onstop=function(){ clearInterval(tick); clearTimeout(limit); st.getTracks().forEach(function(t){ t.stop(); }); ac.close(); sign.hidden=true; now=null;
      tell(me.drop?{mic:id,dropped:true}:{mic:id,audio:new Blob(parts),type:(r.mimeType||'audio/webm').split(';')[0]}); };
    me.end=function(){ if(r.state!=='inactive') r.stop(); };
    tick=setInterval(function(){ an.getByteTimeDomainData(data); var q=0; data.forEach(function(v){ q+=Math.pow((v-128)/128,2); }); tell({mic:id,level:Math.min(1,Math.sqrt(q/data.length)*5)}); },50);
    limit=setTimeout(me.end,60000); r.start(); sign.hidden=false; tell({mic:id,on:true});
    if(me.early) me.end();
  }
  addEventListener('message',function(e){ var d=e.data;
    if(e.source!==frame.contentWindow||!d||typeof d.mic!=='string') return;
    if(d.do==='start') start(d.mic);
    else if(now&&now.id===d.mic&&(d.do==='stop'||d.do==='drop')){ now.drop=d.do==='drop'; now.end?now.end():now.early=true; } });
  sign.onclick=function(){ if(now&&now.end) now.end(); };
})();
