/* Elvin illustrations: soft skies, flat warm colour printed slightly off its dark ink line. Everything is drawn in a 100 by 100 box.
   Illo.draw(ctx, name, x, y, size, {color, t, flip, turn})   x,y is the middle of the feet, size is the height in pixels
   Illo.sky(ctx, w, h, {sky, ground, t, seed, horizon})        Illo.names lists every drawing */
(function(root){
  var C={ink:'#14302b',cream:'#fbf3e2',paper:'#fffaf0',pine:'#0e6450',moss:'#6f9d64',leaf:'#a6c37c',sea:'#4f9aa8',sky:'#a9d6e0',mist:'#dcecee',sun:'#f3b843',peach:'#f7c9a3',clay:'#d9694a',brick:'#a8442a',rose:'#e59a9a',wood:'#8a5a3b',sand:'#e9cf9f',stone:'#a9b5b0',slate:'#4d666b',night:'#173a47',white:'#ffffff',skin1:'#f0c39c',skin2:'#c98d62',skin3:'#8a5838'};
  /* the page's style: storybook is bold and a little off register, atlas and studio are fine lined, quieter and exact */
  var plain=/^(atlas|studio)$/.test(document.documentElement.dataset.style||''), LINE=plain?.55:1;
  var tone=function(hex){ if(!plain||!/^#[0-9a-f]{6}$/i.test(hex)) return hex; var v=[1,3,5].map(function(i){ return parseInt(hex.substr(i,2),16); }), g=v[0]*.3+v[1]*.59+v[2]*.11; return '#'+v.map(function(n){ n=Math.round((n*.68+g*.32)*.94+15); return Math.min(255,n).toString(16).padStart(2,'0'); }).join(''); };
  if(plain) Object.keys(C).forEach(function(k){ if(k!=='ink'&&k!=='paper'&&k!=='white') C[k]=tone(C[k]); });
  var circle=function(x,y,r,s){ s=s||r; return 'M'+(x-r)+' '+y+'a'+r+' '+s+' 0 1 0 '+2*r+' 0a'+r+' '+s+' 0 1 0 '+(-2*r)+' 0Z'; }, box=function(x,y,w,h){ return 'M'+x+' '+y+'h'+w+'v'+h+'h'+(-w)+'Z'; };
  // each drawing: [path, fill or null, line weight (0 for none)]. '*' is the colour the caller may change
  var D={
   sun:[[circle(50,50,26),'*sun'],['M50 6v10M50 84v10M6 50h10M84 50h10M19 19l7 7M74 74l7 7M81 19l-7 7M26 74l-7 7',null,4]],
   moon:[['M62 14A38 38 0 1 0 88 66A32 32 0 0 1 62 14Z','*cream']],
   star:[['M50 8l12 28 30 3-23 20 7 30-26-16-26 16 7-30L8 39l30-3Z','*sun']],
   cloud:[['M22 76a17 17 0 0 1 2-34a22 22 0 0 1 42-8a19 19 0 0 1 14 42Z','*white']],
   rain:[['M22 58a15 15 0 0 1 2-30a20 20 0 0 1 38-7a17 17 0 0 1 14 37Z','*mist'],['M30 68l-5 14M48 68l-5 20M66 68l-5 14',null,4]],
   lightning:[['M56 4L22 56h22l-8 40 42-56H54Z','*sun']],
   tree:[['M44 98c3-16 2-30 0-40h12c-2 12-2 26 2 40Z','wood'],['M50 6c17 0 25 12 23 23c12 4 14 22 3 30c-8 8-20 6-26 3c-9 5-22 4-28-4c-9-10-6-25 5-29C25 17 34 6 50 6Z','*moss'],['M36 34c4-5 9-7 14-6M58 46c4-1 7-3 9-7',null,2.5]],
   pine:[[box(45,82,10,16),'wood'],['M50 4L72 36H62L80 60H68L88 86H12L32 60H20L38 36H28Z','*pine']],
   palm:[['M46 98c6-24 6-44 2-64l7-2c6 20 6 44 3 66Z','wood'],['M52 32C40 14 22 16 10 30c14-5 28-4 42 2ZM52 32C62 12 80 14 92 28c-14-4-28-2-40 4ZM52 32C36 32 24 44 22 60c8-12 18-20 30-28ZM52 32c16 0 28 10 30 28C74 48 64 40 52 32Z','*moss']],
   flower:[['M50 98V52M50 82c-10 0-16-6-18-14c10 0 16 6 18 14c2-8 8-14 18-14c-2 8-8 14-18 14',null,4],[circle(50,16,11)+circle(68,30,11)+circle(61,50,11)+circle(39,50,11)+circle(32,30,11),'*clay'],[circle(50,34,10),'sun']],
   leaf:[['M14 86C10 40 36 12 88 12C90 62 62 92 14 86Z','*moss'],['M14 86L66 34M36 64l-2-20M46 54l20 2',null,3]],
   seedling:[['M50 96V52',null,4],['M50 56C50 34 34 24 12 26C14 46 28 58 50 56ZM50 48C50 28 64 14 90 16C88 38 74 50 50 48Z','*leaf'],['M20 96c8-10 52-10 60 0Z','wood']],
   mountain:[['M2 98L38 18L56 54L68 38L98 98Z','*slate'],['M38 18L26 45l8-3 5 7 6-8 7 5Z','white']],
   wave:[['M2 98V62c10-26 34-34 50-20c-12-2-18 6-14 14c6 12 22 8 30-2c8-8 20-10 30-4v48Z','*sea'],['M12 78c12-6 22-6 32 2s26 6 42-4',null,3]],
   house:[[box(18,46,64,52),'*cream'],['M8 50L50 12L92 50Z','clay'],[box(42,68,16,30),'wood'],[box(25,58,12,12)+box(63,58,12,12),'sky'],['M70 30V14h9v24','brick']],
   hut:[['M22 98V56h56v42Z','*sand'],['M50 14C32 30 18 44 8 60h84C82 44 68 30 50 14Z','wood'],['M42 98V74a8 8 0 0 1 16 0v24Z','ink']],
   city:[[box(8,46,24,52),'stone'],[box(34,20,26,78),'*slate'],[box(62,36,30,62),'sand'],['M40 30h5M49 30h5M40 42h5M49 42h5M40 54h5M49 54h5M14 56h5M22 56h4M14 68h5M22 68h4M69 48h6M80 48h6M69 60h6M80 60h6',null,4]],
   factory:[['M6 98V54l22 12V54l22 12V54l22 12V20h14v78Z','*brick'],['M16 78h10M36 78h10M56 78h10',null,5],['M79 14c-6-8 4-10 0-14',null,3]],
   castle:[['M10 98V34h8v8h8v-8h8v22h32V34h8v8h8v-8h8v64Z','*stone'],['M42 98V80a8 8 0 0 1 16 0v18Z','wood'],['M50 56V14M50 14l18 7l-18 7','clay']],
   temple:[['M6 40L50 10L94 40Z','*sand'],[box(10,40,80,8)+box(6,90,88,8),'*sand'],[box(18,48,9,42)+box(37,48,9,42)+box(55,48,9,42)+box(74,48,9,42),'cream']],
   dome:[['M24 58C18 36 36 26 48 14c1-3 2-6 2-10c0 4 1 7 2 10C64 26 82 36 76 58Z','*cream'],[box(18,58,64,40),'*cream'],['M40 98V78a10 10 0 0 1 20 0v20Z','slate'],['M8 98V44l5-10l5 10v54ZM82 98V44l5-10l5 10v54Z','*cream']],
   pyramid:[['M50 14L96 96H4Z','*sand'],['M50 14L66 96H96Z','peach'],['M30 50h16M22 66h26M14 82h36',null,2.5]],
   tent:[['M50 14L92 98H8Z','*clay'],['M50 14L62 98H38Z','ink']],
   boat:[['M8 66h84l-14 24H22Z','*brick'],['M50 8v56',null,4],['M54 12c22 10 30 28 32 46H54Z','cream'],['M46 20C32 30 22 44 18 58h28Z','peach']],
   ship:[['M4 62h92l-12 30H18Z','*wood'],['M30 60V12M62 60V6',null,4],['M14 22c10 6 22 6 32 0v26c-10 6-22 6-32 0ZM46 14c10 6 24 6 34 0v32c-10 6-24 6-34 0Z','cream'],['M62 6l14 4l-14 4','clay']],
   rocket:[['M34 70L18 88l18-4ZM66 70l16 18l-18-4Z','clay'],['M50 4C68 20 70 46 64 80H36C30 46 32 20 50 4Z','*cream'],[circle(50,38,9),'sky'],['M42 84c0 6 4 8 8 14c4-6 8-8 8-14Z','sun']],
   car:[['M6 74V56l14-4l12-20h34l14 20l14 6v16Z','*clay'],['M36 38h12v14H28ZM54 38h9l9 14H54Z','sky'],[circle(26,76,11)+circle(74,76,11),'slate'],[circle(26,76,4)+circle(74,76,4),'cream']],
   train:[['M10 80V28h30v24h30V40h12v12h10v28Z','*pine'],[box(17,36,16,14),'sky'],[circle(24,84,10)+circle(50,84,10)+circle(76,84,10),'slate'],['M76 34c-6-8 6-12 0-22',null,4]],
   plane:[['M6 54c30-6 52-8 74-6c12 1 14 10 2 12L10 64Z','*cream'],['M40 54L24 20h12l26 32ZM40 60l-14 24h12l24-24Z','sea'],['M8 54L2 34h9l12 18Z','clay']],
   balloon:[['M50 4c26 0 38 20 34 38c-4 16-18 24-24 34H40C34 66 20 58 16 42C12 24 24 4 50 4Z','*clay'],['M50 4c-12 16-12 48-6 72h12c6-24 6-56-6-72Z','cream'],['M42 76l2 8M58 76l-2 8',null,2.5],[box(41,84,18,13),'wood']],
   bike:[['M24 74L40 42h28l10 32M40 42l16 32H24M56 74L70 42M34 34h12M68 42l-4-12h12',null,4],[circle(24,74,16)+circle(78,74,16),null,4]],
   earth:[[circle(50,50,42),'*sea'],['M20 24c12-2 22 2 26 10c2 8-8 10-10 18c-2 8-10 6-14 0c-2-8-8-10-12-8c1-8 4-14 10-20ZM56 10c14 2 24 10 30 22c-8 4-10-2-18 0s-6-6-12-8s-6-10 0-14ZM58 50c12-4 24 0 32 6c-3 14-12 24-22 30c-8-4-4-14-10-20s-8-12 0-16Z','moss']],
   planet:[[circle(50,50,28),'*peach'],['M26 40c16 6 34 6 48 0M24 56c18 6 34 6 52 0',null,3],['M24 62C4 74 2 82 14 82c20 0 56-22 72-42c8-12 2-16-14-10',null,4]],
   drop:[['M50 6C64 30 80 46 80 64a30 30 0 0 1-60 0C20 46 36 30 50 6Z','*sea'],['M34 64c0 9 5 14 12 16',null,4]],
   fire:[['M50 4c4 18 28 28 28 56a28 34 0 0 1-56 2c0-14 8-20 12-30c4 6 6 8 8 14c6-12 10-24 8-42Z','*clay'],['M50 50c2 10 14 14 14 28a14 16 0 0 1-28 0c0-12 12-16 14-28Z','sun']],
   heart:[['M50 90C20 66 6 50 8 32C10 12 36 6 50 28C64 6 90 12 92 32c2 18-12 34-42 58Z','*clay']],
   brain:[['M48 16C38 6 24 12 24 24C10 26 6 42 14 52C8 66 18 80 32 78c4 10 16 10 18 2V20ZM52 16c10-10 24-4 24 8c14 2 18 18 10 28c6 14-4 28-18 26c-4 10-16 10-18 2V20Z','*rose'],['M24 40c8-4 14 0 14 8M30 64c4-6 10-6 14-2M76 40c-8-4-14 0-14 8M70 64c-4-6-10-6-14-2',null,3]],
   eye:[['M4 50C24 18 76 18 96 50C76 82 24 82 4 50Z','white'],[circle(50,50,19),'*sea'],[circle(50,50,8),'ink'],[circle(56,43,4),'white',0]],
   bone:[['M22 20a10 10 0 0 1 18 6l34 38a10 10 0 1 1 4 18a10 10 0 1 1-18-4L26 40a10 10 0 1 1-4-20Z','*cream']],
   cell:[[circle(50,50,42),'*rose'],[circle(56,46,16),'clay'],[circle(26,58,5)+circle(40,76,5)+circle(74,72,6)+circle(30,30,4),'cream']],
   atom:[['M50 50m-44 0a44 16 0 1 0 88 0a44 16 0 1 0-88 0M28 12a44 16 60 1 0 44 76a44 16 60 1 0-44-76M72 12a44 16 120 1 0-44 76a44 16 120 1 0 44-76',null,3],[circle(50,50,9),'*clay'],[circle(94,50,5)+circle(28,12,5)+circle(28,88,5),'sun']],
   flask:[['M38 6h24M42 8v30L16 84c-4 8 0 12 8 12h52c8 0 12-4 8-12L58 38V8','cream'],['M30 62h40l13 22c3 6 0 10-6 10H23c-6 0-9-4-6-10Z','*sea'],[circle(44,78,4)+circle(58,70,3),'white']],
   gear:[['M43 6h14l3 12 9 4 11-7 10 10-7 11 4 9 12 3v14l-12 3-4 9 7 11-10 10-11-7-9 4-3 12H43l-3-12-9-4-11 7-10-10 7-11-4-9-12-3V48l12-3 4-9-7-11 10-10 11 7 9-4Z','*stone'],[circle(50,55,14),'cream']],
   bulb:[['M50 6a32 32 0 0 1 18 58c-4 4-5 8-5 12H37c0-4-1-8-5-12A32 32 0 0 1 50 6Z','*sun'],['M38 76h24v8l-6 10H44l-6-10Z','stone'],['M42 44l8 8l8-8M50 52v24',null,3]],
   magnet:[['M12 20h22v36a16 16 0 0 0 32 0V20h22v36a38 38 0 0 1-76 0Z','*clay'],[box(12,12,22,18)+box(66,12,22,18),'cream']],
   magnifier:[['M62 62l28 28',null,11],[circle(42,42,32),'*mist'],['M24 40c2-10 8-15 16-16',null,4]],
   telescope:[['M10 44L74 12l12 24L22 66Z','*slate'],['M48 54L28 98M50 54l22 44M50 54v44',null,4],['M74 12l8-4l14 26l-10 2Z','sun']],
   computer:[[box(8,14,84,58),'*slate'],[box(16,22,68,42),'sky'],['M38 72h24l6 20H32Z','stone']],
   phone:[['M28 4h44a6 6 0 0 1 6 6v80a6 6 0 0 1-6 6H28a6 6 0 0 1-6-6V10a6 6 0 0 1 6-6Z','*slate'],[box(29,14,42,64),'sky'],[circle(50,87,4),'cream']],
   book:[['M50 24C38 12 20 12 6 18v66c14-6 32-6 44 6c12-12 30-12 44-6V18C80 12 62 12 50 24Z','*cream'],['M50 24v66M16 32c8-2 16-1 24 4M16 46c8-2 16-1 24 4M84 32c-8-2-16-1-24 4M84 46c-8-2-16-1-24 4',null,3]],
   scroll:[['M20 10h60a10 10 0 0 1 0 18H72v52a10 10 0 0 1-10 12H18a10 10 0 0 1 0-18h8V22','*sand'],['M36 40h26M36 52h26M36 64h18',null,3]],
   letter:[[box(6,22,88,60),'*cream'],['M6 22l44 36l44-36',null,4]],
   coin:[[circle(50,50,42),'*sun'],[circle(50,50,31),'sun'],['M50 32l6 12 13 2-10 9 3 13-12-7-12 7 3-13-10-9 13-2Z','cream']],
   crown:[['M10 84L4 28l24 20L50 14l22 34l24-20l-6 56Z','*sun'],[circle(50,68,6)+circle(28,70,4)+circle(72,70,4),'clay']],
   trophy:[['M24 10h52v24a26 28 0 0 1-52 0ZM24 18H8c0 18 8 26 18 28M76 18h16c0 18-8 26-18 28','*sun'],['M44 60h12v18h14v14H30V78h14Z','wood']],
   flag:[['M22 98V6',null,5],['M22 10c20-8 34 8 62 0v38c-28 8-42-8-62 0Z','*clay']],
   shield:[['M50 4l38 12v30c0 26-16 42-38 50C28 88 12 72 12 46V16Z','*sea'],['M32 48l13 14l24-28',null,6]],
   sword:[['M46 66V16l4-12l4 12v50Z','*mist'],['M28 66h44v8H28Z','sun'],[box(45,74,10,20),'wood']],
   clock:[[circle(50,50,42),'*cream'],['M50 24v26l18 12',null,5],['M50 12v5M50 83v5M12 50h5M83 50h5',null,4]],
   hourglass:[['M20 6h60M20 94h60',null,6],['M26 8h48c0 24-16 30-20 42c4 12 20 18 20 42H26c0-24 16-30 20-42C42 38 26 32 26 8Z','*mist'],['M34 26h32c-4 10-12 14-16 22c-4-8-12-12-16-22ZM30 90c2-12 14-18 20-26c6 8 18 14 20 26Z','sand']],
   key:[[circle(28,34,20),'*sun'],['M42 48L86 90M68 72l10-10M78 82l8-8',null,7],[circle(28,34,7),'cream']],
   lock:[['M28 46V30a22 22 0 0 1 44 0v16',null,8],[box(16,46,68,48),'*sun'],['M50 64v14',null,7]],
   gift:[[box(12,40,76,56),'*clay'],[box(6,26,88,16),'*clay'],[box(43,26,14,70),'cream'],['M50 26C36 24 26 16 32 8c8-6 16 8 18 18c2-10 10-24 18-18c6 8-4 16-18 18Z','sun']],
   ball:[[circle(50,50,42),'*clay'],['M10 38c24 12 56 12 80 0M10 62c24-12 56-12 80 0',null,4]],
   drum:[['M10 34v40c0 24 80 24 80 0V34Z','*clay'],['M10 34a40 14 0 1 0 80 0a40 14 0 1 0-80 0Z','cream'],['M12 46l16 40l16-34l12 36l16-36l14 28',null,3]],
   note:[['M38 78V18l44-10v58',null,6],[circle(27,80,12,10)+circle(71,68,12,10),'*pine']],
   apple:[['M50 30C36 18 12 24 12 52c0 24 18 46 28 44c6-2 14-2 20 0c10 2 28-20 28-44C88 24 64 18 50 30Z','*clay'],['M50 30c0-10 2-16 8-24',null,5],['M56 20c8-12 20-12 28-8c-6 12-18 14-28 8Z','moss']],
   bread:[['M12 90V50C0 40 6 20 26 18h48c20 2 26 22 14 32v40Z','*sand'],['M32 36l8 14M50 34l8 14M68 34l6 12',null,4]],
   pot:[['M12 40h76l-6 50H18Z','*slate'],['M4 40h92v8H4Z','stone'],['M34 28c-6-8 6-10 0-20M54 28c-6-8 6-10 0-20M72 28c-6-8 6-10 0-20',null,3.5]],
   cup:[['M14 28h58v42c0 26-58 26-58 0Z','*cream'],['M72 38h12c10 0 10 26-6 28h-8',null,5],['M32 18c-5-6 5-8 0-14M52 18c-5-6 5-8 0-14',null,3]],
   cat:[['M22 98C16 70 26 54 40 50h22c16 6 20 28 14 48Z','*peach'],['M20 54L18 12l18 12h28L82 12l-2 42C74 72 26 72 20 54Z','*peach'],[circle(38,40,3.5)+circle(62,40,3.5),'ink',0],['M46 50l4 4l4-4M50 54v5M76 96c18-2 20-22 10-32',null,3]],
   dog:[['M24 98c-4-28 4-42 16-46h22c14 6 18 24 14 46Z','*sand'],['M24 20c14-12 38-12 52 0v26C72 66 28 66 24 46Z','*sand'],['M24 18C8 20 8 44 16 54c8-2 12-10 10-30ZM76 18c16 2 16 26 8 36c-8-2-12-10-10-30Z','wood'],[circle(40,34,3.5)+circle(60,34,3.5),'ink',0],['M44 44h12l-6 7ZM50 51v5',"ink",2]],
   bird:[['M8 48l18-8c4-20 32-26 44-8c4 8 14 14 26 14C90 70 66 86 44 82C28 80 20 66 22 54Z','*sea'],['M44 50c12-4 24 0 30 10c-10 10-28 8-30-10Z','mist'],[circle(36,38,3.5),'ink',0],['M44 82v14M56 82v14',null,3.5]],
   fish:[['M6 50C22 22 56 22 74 46l20-18v44L74 54C56 78 22 78 6 50Z','*clay'],[circle(26,46,4),'ink',0],['M42 34c6 10 6 22 0 32',null,3]],
   elephant:[['M20 96V60C16 30 40 18 62 24c18 2 28 16 28 32v40H74V76H42v20Z','*stone'],['M34 28c-18 0-28 12-26 30c0 14-2 22-8 28c10 4 16-4 18-16c2-6 10-8 16-14Z','*stone'],['M36 26c14-2 20 10 16 26c-14 4-22-6-16-26Z','rose'],[circle(24,44,3),'ink',0]],
   horse:[['M12 98l6-34c-4-18 8-24 24-24h14L68 14l6-8l4 10c10 4 14 14 14 24l-10 4l-8-4l-6 22l6 36H64l-6-26H32l-6 26Z','*wood'],['M68 14C56 18 52 28 50 40',null,5],[circle(80,24,2.6),'ink',0]],
   butterfly:[['M50 46C40 14 8 8 8 30c0 18 20 24 42 18C26 50 16 66 24 80c12 10 24-10 26-30c2 20 14 40 26 30c8-14-2-30-26-32c22 6 42 0 42-18C92 8 60 14 50 46Z','*clay'],['M50 34v42M50 34l-8-14M50 34l8-14',null,4]],
   dino:[['M4 88C20 84 24 70 26 58c4-20 20-26 34-20V18c0-10 30-14 34 0c2 10-6 14-20 14v26c-2 12-8 16-12 18v22H50V80H40v18H28V82C20 90 12 92 4 88Z','*moss'],[circle(78,18,3),'ink',0],['M36 46l-4-10M48 40l-2-10',null,4]]
  };
  var skins=['skin1','skin2','skin3'];
  function person(o,k){ var cloth=o.color||'clay', skin=o.skin||skins[(o.seed||0)%3], hair=o.hair||'ink', long=o.long, a=[
     ['M34 98V74h32v24H54V84h-8v14Z','slate'],['M30 78C28 54 34 44 50 44s22 10 20 34Z',cloth]];
    a.push(k==='wave'?['M68 50c10-4 14-14 14-24',null,7]:['M68 52c6 8 8 14 6 24',null,7],['M32 52c-6 8-8 14-6 24',null,7]);
    if(long) a.push(['M32 24c0-24 36-24 36 0v24H32Z',hair]); a.push([circle(50,27,16),skin],['M33 26C32 6 68 6 67 26C58 24 48 22 44 16C42 22 38 25 33 26Z',hair],[circle(44,29,1.9)+circle(56,29,1.9),'ink',0],['M45 36c3 3 7 3 10 0',null,2]);
    if(o.crown) a.push(['M36 12l-2-12l9 6l7-8l7 8l9-6l-2 12Z','sun']); if(o.beard) a.push(['M35 32c2 20 28 20 30 0c-6 4-8 2-15 2s-9 2-15-2Z',hair]); return a; }
  D.person=person; D.wave_person=function(o){ return person(o,'wave'); }; D.child=function(o){ return person(o); };
  D.king=function(o){ return person(Object.assign({crown:1,beard:1,color:'brick'},o)); }; D.queen=function(o){ return person(Object.assign({crown:1,long:1,color:'pine'},o)); };
  D.scientist=function(o){ return person(Object.assign({color:'white'},o)); }; D.elder=function(o){ return person(Object.assign({beard:1,hair:'mist',color:'sea'},o)); };
  D.people=function(o){ return null; };
  var cache={}, P=function(d){ return cache[d]||(cache[d]=new Path2D(d)); };
  function hue(c,own){ if(c==null) return null; if(c[0]==='*') c=own||c.slice(1); return C[c]||c; }
  function draw(ctx,name,x,y,size,o){ o=o||{};
    if(name==='people'){ [[-.42,.86,1,'sea'],[.42,.86,2,'moss'],[0,1,0,'clay']].forEach(function(p,i){ draw(ctx,'person',x+p[0]*size,y-(i<2?size*.03:0),size*p[1],{seed:p[2],color:p[3],long:i===1,t:o.t}); }); return true; }
    var d=D[name]||(o.paths&&o.paths); if(!d) return false; if(typeof d==='function') d=d(o); if(name==='child') size*=.72;
    var k=size/100; ctx.save(); ctx.translate(x,y); if(o.turn) { ctx.translate(0,-size/2); ctx.rotate(o.turn); ctx.translate(0,size/2); } ctx.scale(o.flip?-k:k,k); ctx.translate(-50,-98); ctx.lineJoin=ctx.lineCap='round'; ctx.strokeStyle=o.ink||C.ink;
    var off=o.flat||plain?0:1.5; // the colour sits slightly off its line, as in a cheap print
    d.forEach(function(s){ var f=hue(s[1],o.color&&typeof D[name]!=='function'?o.color:null), p=P(s[0]); if(f){ ctx.save(); if(s[2]!==0) ctx.translate(off,off); ctx.fillStyle=f; ctx.fill(p); ctx.restore(); } if(s[2]!==0){ ctx.lineWidth=(s[2]||2.6)*(o.line||1)*LINE; ctx.stroke(p); } });
    ctx.restore(); return true; }
  function rnd(seed){ var s=(seed||7)>>>0; return function(){ s=(s*1664525+1013904223)>>>0; return s/4294967296; }; }
  var SKY={morning:['#bfe1ea','#e6efe2','#fbdcb8'],noon:['#8fcbdc','#c5e5ea','#eef5ec'],dusk:['#3f6f86','#e0a184','#f9d08f'],night:['#0c2a35','#173f4d','#2f6470'],paper:['#fbf3e2','#fbf3e2','#f5e8cd'],space:['#071a22','#0d2a35','#143a45']};
  Object.keys(SKY).forEach(function(k){ SKY[k]=SKY[k].map(tone); });
  function hills(ctx,w,y,h,col,r,amp){ ctx.beginPath(); ctx.moveTo(0,h); ctx.lineTo(0,y); var a=r()*6,b=r()*6; for(var i=0;i<=40;i++){ var q=i/40; ctx.lineTo(q*w,y+Math.sin(q*5+a)*amp+Math.sin(q*11+b)*amp*.35); } ctx.lineTo(w,h); ctx.closePath(); ctx.fillStyle=tone(col); ctx.fill(); }
  function sky(ctx,w,h,o){ o=o||{}; var s=SKY[o.sky]||SKY.morning, dark=o.sky==='night'||o.sky==='space', hz=h*(o.horizon||.72), r=rnd(o.seed), t=o.t||0, g=ctx.createLinearGradient(0,0,0,o.ground&&o.ground!=='none'?hz*1.05:h), u=Math.min(w,h);
    g.addColorStop(0,s[0]); g.addColorStop(.6,s[1]); g.addColorStop(1,s[2]); ctx.fillStyle=g; ctx.fillRect(0,0,w,h);
    if(dark){ for(var i=0;i<70;i++){ ctx.globalAlpha=.35+.5*r(); ctx.fillStyle='#fbf3e2'; ctx.beginPath(); ctx.arc(r()*w,r()*hz*.9,u*(.001+.0022*r()),0,7); ctx.fill(); } ctx.globalAlpha=1; }
    else if(o.sky!=='paper'&&!plain){ ctx.globalAlpha=.85; for(var j=0;j<4;j++){ var cx=((r()*w+t*u*.012*(j+1))%(w*1.3))-w*.15, cy=hz*(o.clear?o.clear+.2*r():.12+.42*r()), cs=u*(.07+.08*r()); ctx.fillStyle='#fffdf6'; [[0,0,1.5,.34],[-.5,-.12,.6,.36],[.25,-.28,.8,.5]].forEach(function(e){ ctx.beginPath(); ctx.ellipse(cx+e[0]*cs,cy+e[1]*cs,e[2]*cs,e[3]*cs*.8,0,0,7); ctx.fill(); }); } ctx.globalAlpha=1; }
    var G=o.ground||'hills', n=dark||o.sky==='dusk';
    if(G==='hills'||G==='meadow'){ if(G==='hills') hills(ctx,w,hz-h*.07,h,n?'#2d5b5d':'#b9d3b4',r,h*.035); hills(ctx,w,hz-h*.02,h,n?'#24504a':'#94bb86',r,h*.02); hills(ctx,w,hz+h*.05,h,n?'#1b4039':'#6f9d64',r,h*.012); }
    else if(G==='sea'){ ctx.fillStyle=tone(n?'#1d5563':'#6cb0bb'); ctx.fillRect(0,hz,w,h); ctx.strokeStyle='#fffdf6'; ctx.lineCap='round'; ctx.lineWidth=u*.004; ctx.globalAlpha=.55; for(var k=0;k<16;k++){ var wx=r()*w+Math.sin(t+k)*u*.01, wy=hz+(h-hz)*(.08+.9*r()), wl=u*(.02+.05*r()); ctx.beginPath(); ctx.moveTo(wx,wy); ctx.quadraticCurveTo(wx+wl/2,wy-u*.008,wx+wl,wy); ctx.stroke(); } ctx.globalAlpha=1; }
    else if(G==='desert'){ hills(ctx,w,hz-h*.03,h,n?'#8f6a56':'#f0d3a0',r,h*.035); hills(ctx,w,hz+h*.05,h,n?'#7a5444':'#e3b97d',r,h*.02); }
    else if(G==='city'){ ctx.fillStyle=tone(n?'#1c3f4a':'#a9c6c8'); for(var x=-10;x<w;){ var bw=u*(.05+.06*r()), bh=h*(.08+.2*r()); ctx.fillRect(x,hz-bh,bw,bh+h); x+=bw+u*.006; } ctx.fillStyle=tone(n?'#14302b':'#d9cdb4'); ctx.fillRect(0,hz,w,h); }
    else if(G==='floor'){ ctx.fillStyle=tone('#d8a877'); ctx.fillRect(0,hz,w,h); ctx.strokeStyle='rgba(20,48,43,.18)'; ctx.lineWidth=u*.003; for(var z=0;z<5;z++){ var fy=hz+(h-hz)*z*z/16; ctx.beginPath(); ctx.moveTo(0,fy); ctx.lineTo(w,fy); ctx.stroke(); } }
    return hz; }
  function svg(name,size,o){ var c=document.createElement('canvas'), q=Math.min(devicePixelRatio||1,2); c.width=c.height=size*q; c.style.width=c.style.height=size+'px'; c.setAttribute('aria-hidden','true'); draw(c.getContext('2d'),name,size*q/2,size*q*.98,size*q*.95,o); return c; }
  /* a painted scene behind an element: items are placed in percent, y is where the feet stand, size is a share of the smaller side */
  function backdrop(el,o){ o=o||{}; var c=document.createElement('canvas'); c.className='painted'; c.setAttribute('aria-hidden','true'); if(getComputedStyle(el).position==='static') el.style.position='relative'; el.style.isolation='isolate'; el.prepend(c);
    var paint=function(){ var w=el.clientWidth, h=el.clientHeight, q=Math.min(devicePixelRatio||1,2); if(!w||!h) return; h=Math.min(h,4000); c.width=w*q; c.height=h*q; var x=c.getContext('2d'); x.scale(q,q); sky(x,w,h,o); (o.items||[]).forEach(function(i,n){ draw(x,i.draw,i.x*w/100,i.y*h/100,(i.size||20)*Math.min(w,h)/100,{color:i.color,flip:i.flip,seed:n}); }); }; new ResizeObserver(paint).observe(el); paint(); return {canvas:c,set:function(n){ Object.assign(o,n); paint(); }}; }
  root.Illo={plain:plain,face:document.documentElement.dataset.style==='studio'?'Onest':'"Brygada 1918"',backdrop:backdrop,colors:C,draw:draw,sky:sky,element:svg,names:Object.keys(D),skies:Object.keys(SKY),grounds:['hills','meadow','sea','desert','city','floor','none'],random:rnd};
})(window);
