// the profile menu closes on a click elsewhere, on Escape, and when focus leaves it
(function(){ var m=document.querySelector('.me-menu'); if(!m) return; var s=m.querySelector('summary');
  document.addEventListener('click',function(e){ if(m.open && !m.contains(e.target)) m.open=false; });
  document.addEventListener('keydown',function(e){ if(m.open && e.key==='Escape'){ m.open=false; s.focus(); } });
  m.addEventListener('focusout',function(e){ if(e.relatedTarget && !m.contains(e.relatedTarget)) m.open=false; }); })();
