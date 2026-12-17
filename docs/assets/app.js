/* Offline view. All benchmarks and simulation samples come from the exported bundle. */
'use strict';
(() => {
const D = window.NPU_SITE_DATA;
const $ = s => document.querySelector(s), all = s => [...document.querySelectorAll(s)];
const url = 'https://github.com/nvy-max/riscv-systolic-npu-soc';
function preference(k, fallback) {
  try {return localStorage.getItem('npu.'+k) || fallback} catch {return fallback}
}
function save(k,v) {try {localStorage.setItem('npu.'+k,v)} catch {}}
let en = preference('lang','zh') === 'en';
const T = (zh,english) => en ? english : zh;
const fmt = (n,d=0) => n.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
const pct = n => fmt(n,2)+'%';
const rate = n => fmt(n,n<1 && n>.99 ? 3 : 2)+'×';
const dim = n => n+'×'+n;
const cyc = () => T('拍','cycles');
const I = {
 chip:'M5 5H19V19H5Z M9 9H15V15H9Z M9 2V5M15 2V5M9 19V22M15 19V22M2 9H5M2 15H5M19 9H22M19 15H22',
 flow:'M3 12H7L10 4L14 20L17 12H21',
 bars:'M4 20V13H8V20ZM10 20V8H14V20ZM16 20V4H20V20Z',
 layers:'M12 3L22 8L12 13L2 8ZM2 12L12 17L22 12M2 16L12 21L22 16',
 terminal:'M3 4H21V20H3ZM6 9L9 12L6 15M12 15H17',
 sun:'M16 12A4 4 0 1 1 8 12A4 4 0 1 1 16 12M12 2V4M12 20V22M2 12H4M20 12H22M5 5L6.5 6.5M17.5 17.5L19 19M5 19L6.5 17.5M17.5 6.5L19 5',
 moon:'M20.5 14A9 9 0 0 1 10 3.5A9 9 0 1 0 20.5 14Z',
 globe:'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M3 12H21M12 3C6 8 6 16 12 21C18 16 18 8 12 3Z',
 git:'M8 21V18C8 17 8.5 16 9 16C3 15 3 12 3 10C3 8 4 7 5 6C4 5 4.5 3 5 2.5L9 4Q12 3 15 4L19 2.5Q20 4 19 6C20 7 21 8 21 10C21 12 21 15 15 16Q16 17 16 18V21M8 19Q5 20 4 18L2 16',
 fifo:'M3 5H21V19H3ZM7 9V15M12 9V15M17 9V15',
 ram:'M3 3H21V10H3ZM3 14H21V21H3ZM6 6.5H7M6 17.5H7M14 6.5H18M14 17.5H18',
 grid:'M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z',
 reset:'M3 5V11H9M3 11A9 9 0 1 1 5 18',
 prev:'M5 5V19M19 5L9 12L19 19Z',next:'M19 5V19M5 5L15 12L5 19Z',
 play:'M6 4L19 12L6 20Z', pause:'M7 5H10V19H7ZM14 5H17V19H14Z',
 silent:'M3 9H7L12 5V19L7 15H3ZM16 10L21 15M16 15L21 10',
 sound:'M3 9H7L12 5V19L7 15H3ZM16 9Q19 12 16 15M19 6Q25 12 19 18',
 clock:'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M12 6V12L16 14',
 info:'M21 12A9 9 0 1 1 3 12A9 9 0 1 1 21 12M12 11V16M12 7.5V8',
 copy:'M8 8H20V21H8ZM4 16V3H16',
 plus:'M5 12H19M12 5V19',minus:'M5 12H19',fit:'M3 9V3H9M15 3H21V9M3 15V21H9M15 21H21V15',
 out:'M6 18L18 6M8 6H18V16', ok:'M4 12L9 17L20 6',
 pulse:'M2 14H6V6H11V18H16V10H22', storage:'M4 5H20V19H4ZM8 9V15M12 9V15M16 9V15'
};
const icon = name => `<svg class="icon i-${name}" viewBox="0 0 24 24" aria-hidden="true"><path d="${I[name]}"/></svg>`;
const button = (id,ic,label,txt='') => `<button id="${id}" title="${label}" aria-label="${label}">${icon(ic)}${txt}</button>`;
const seg = (id, list, selected) => `<div class="seg" id="${id}">${list.map(([value,label])=>
  `<button data-v="${value}" aria-pressed="${value==selected}">${label}</button>`).join('')}</div>`;
function wireSeg(id,cb) {
  $('#'+id).onclick = e => {
    const b=e.target.closest('button');
    if (!b) return;
    all('#'+id+' button').forEach(el=>el.setAttribute('aria-pressed',el===b));
    cb(b.dataset.v);
  };
}
const modes = [['flow','flow'],['performance','bars'],['physical','layers'],['reproduce','terminal']];
const theme = () => document.documentElement.dataset.theme;
document.documentElement.dataset.theme = preference('theme','dark');
function header() {
  const nav = [T('数据流演示','Dataflow'),T('性能分析','Performance'),T('PPA 与版图','PPA & layout'),T('复现指南','Reproduce')];
  $('#topbar').innerHTML = `<a class="brand" href="#">
    <svg viewBox="0 0 40 40" width="37" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
    <rect x="6" y="6" width="28" height="28" rx="6"/>
    ${[12,20,28].map(x=>`<path d="M${x} 2V6M${x} 34V38M2 ${x}H6M34 ${x}H38"/>`).join('')}
    <path d="M12 12H18V18H12ZM22 12H28V18H22ZM12 22H18V28H12ZM22 22H28V28H22Z" fill="currentColor" stroke="none"/></svg>
    <span>RISC-V <em>NPU</em></span></a>
    <nav>${modes.map(([id,ic],i)=>`<a href="#${id}">${icon(ic)}${nav[i]}</a>`).join('')}</nav>
    <div class="options">${button('lang','globe',T('切换到英语','Switch to Chinese'),T('EN','中文'))}
    ${button('theme',theme()==='dark'?'sun':'moon',T('切换主题','Change theme'))}
    <a class="git" title="GitHub" href="${url}" target="_blank" rel="noopener">${icon('git')}<span>GitHub</span></a></div>`;
  $('#lang').onclick=()=>{en=!en;save('lang',en?'en':'zh');render()};
  $('#theme').onclick=()=>{
    const v=theme()==='dark'?'light':'dark';
    document.documentElement.dataset.theme=v; save('theme',v);
    $('#theme').innerHTML=icon(v==='dark'?'sun':'moon');
  };
}
function markSection(){
  let idx=0;
  modes.forEach(([id],i)=>{if($('#'+id).getBoundingClientRect().top<145) idx=i});
  if(innerHeight+scrollY>=document.documentElement.scrollHeight-5) idx=modes.length-1;
  all('nav a').forEach((a,i)=>a.classList.toggle('current',i===idx));
}
window.addEventListener('scroll',markSection,{passive:true});
const findRun = (N,Dm,mode='ping',gap=0)=>D.profile.find(r=>r.N===N&&r.D===Dm&&r.mode===mode&&r.gap===gap);
const aiRow = (batch,engine='npu')=>D.ai.find(x=>x.batch===batch&&x.engine===engine);
const post = D.post, sta=post.legacy, baseline = D.mmio.baseline;
const drc = post.iterations.at(-1);
const speed = findRun(8,8).speedup_mmio;
const colors=['mint','purple','blue','gold'];
// Small line illustrations, separate from the quantitative plots.
function illustration(i) {
  const network=[[12,34,56],[6,23,42,61],[15,34,53],[24,44]];
  const x=j=>j*24+6;
  const levels=network.map((col,j)=>col.map(y=>`<circle cx="${x(j)}" cy="${y}" r="3" fill="var(--panel)" stroke-width="1.6"/>`).join('')).join('');
  const lines=network.slice(1).map((col,j)=>col.map(y=>network[j].map(z=>`<path d="M${x(j)} ${z}L${x(j+1)} ${y}"/>`).join('')).join('')).join('');
  const art=[
    `<path d="M9 52A36 36 0 1 1 77 52" stroke-width="4" opacity=".2"/><path d="M9 52A36 36 0 0 1 66 13" stroke-width="4"/>
    ${Array.from({length:13},(_,j)=>`<path d="M43 12V17" stroke-width="1.7" transform="rotate(${j*18-108} 43 40)"/>`).join('')}
    <path d="M40 37L67 20L46 43Z" fill="currentColor"/><circle cx="43" cy="40" r="5" fill="var(--panel)" stroke-width="2"/>`,
    `<g opacity=".42">${lines}</g>${levels}`,
    [24,13,2].map((y,j)=>`<g transform="translate(0 ${y})"><path d="M6 19L43 1L80 19V24L43 42L6 24Z" fill="var(--panel)"/>
    <path d="M6 19L43 37L80 19M43 37V42" />
    <path d="M6 19L43 1L80 19L43 37Z" fill="currentColor" opacity=".14"/>
    ${j===2?[1,2,3,4].map(k=>`<path opacity=".55" d="M${6+k*7.4} ${19-k*3.6}l37 18M${80-k*7.4} ${19-k*3.6}l-37 18"/>`).join(''):''}</g>`).join(''),
    `<path d="M3 14H83M3 34H83M3 54H83" stroke-dasharray="2 4" opacity=".4"/>
    <path d="M3 21H14V7H33V21H51V7H69V21H83M3 41H22V27H41V41H60V27H78V41H83M3 61H14V47H33V61H69V47H83" stroke-width="1.9"/>`
  ];
  return `<svg class="art" viewBox="0 0 86 68" fill="none" stroke="currentColor" stroke-linejoin="round" aria-hidden="true">${art[i]}</svg>`;
}
function metrics(){
  const ai=aiRow(8);
  const cards=[
    [T('原生 8×8 加速比','Native 8×8 speedup'),fmt(speed,2),'×',`${fmt(baseline[8])} → ${fmt(findRun(8,8).cycles)} ${cyc()} · vs MMIO`,'performance'],
    [T('INT8 推理准确率','INT8 accuracy'),fmt(ai.correct*100/ai.images,2),'%',`${ai.correct} / ${ai.images} · Bit-Exact`,'inference'],
    [T('布线后主频','Post-route Fmax'),fmt(sta.fmax_mhz,2),'MHz',`Nangate45 · ${drc} DRC`,'physical'],
    [T('DiffTest 指令比对','DiffTest commits'),fmt(D.commits),'',T('定位 JALR 最低位缺陷','JALR bit 0 mismatch'),'difftest']
  ];
  $('#metrics').innerHTML=cards.map(([label,value,unit,note,link],i)=>`<a class="card metric ${colors[i]}" href="#${link}">
    <div><span>${label}</span><strong>${value}<small>${unit}</small></strong><div class="muted">${note}</div></div>${illustration(i)}</a>`).join('');
}


const mm=D.mmio, slots=16, n=Math.sqrt(slots);
const states = ['FREE','LOADING','READY','EXEC','RESULT','SAVING'];
const cmd = x => x ? ['LOAD','COMPUTE','STORE','FENCE'][(x-1)>>1]+(x===7?'':' '+bank((x-1)%2)) : '';
const bank=i=>'AB'[i];
function legacyFrame(t) {
  const [input,ctrl,mac,wait] = mm.phases;
  const start=input+ctrl, active=t>=start&&t<start+mac;
  const phase=t<input?0:t<start?1:active?2:t<start+mac+wait?3:4;
  const write=mm.writes.indexOf(t),read=mm.reads.indexOf(t),poll=mm.polls.indexOf(t);
  return {active,phase,write,read,poll,owner:0,queue:[],count:0,bankB:0,bankA:[1,2,3,4,5][phase],
          step:active?t-start:undefined};
}
function buildFrames(kind) {
  const legacy=kind==='mmio';
  const {frames,tiles}=D.trace[legacy?'one':kind];
  let acc=Array(slots).fill(0), progress=[0,0], written=[0,0], previous=-1;
  return Array.from({length:legacy?mm.baseline[4]:frames.length},(_,t)=>{
    const f=legacy?legacyFrame(t):frames[t], tile=tiles[f.owner];
    if(f.active && f.step===0) {acc.fill(0);previous=-1}
    if(f.active) previous=f.step;
    if(legacy && f.write>=0) progress[0]++;
    if(legacy && f.read>=0) written[0]++;
    if(f.r===3) progress[f.sp]++;
    if(f.w===3) written[f.sp]++;
    const cells=acc.map((_,i)=>{
      const r=Math.floor(i/n), c=i%n, k=f.step-r-c;
      const active=k>=0&&k<n;
      const a=active?tile.a[r*n+k]:null,b=active?tile.b[k*n+c]:null;
      if(active) acc[i]+=a*b;
      return {r,c,k,active,a,b,acc:acc[i],finished:previous>=r+c+n};
    });
    return {...f,cells,progress:[...progress],written:[...written],used:cells.filter(p=>p.active).length};
  });
}
const timelines = Object.fromEntries(['one','pair','mmio'].map(id=>[id,buildFrames(id)]));
let mode='pair', t=timelines.pair.findIndex(f=>f.r===3 && f.used>=slots*.75);
let playing=false, timer, hz=5, audio, sound=false;
const frames=()=>timelines[mode];
function chime(){
  if(!sound||!audio) return;
  const o=audio.createOscillator(), gain=audio.createGain(), now=audio.currentTime;
  o.frequency.value=880; gain.gain.setValueAtTime(.06,now);
  gain.gain.exponentialRampToValueAtTime(.0001,now+.32);
  o.connect(gain).connect(audio.destination); o.start();o.stop(now+.34);
}
const title=(ic,txt,side='')=>`<div class="part-title">${icon(ic)}<b>${txt}</b>${side}</div>`;
function flow(){
  $('#flow').innerHTML=`
  <div class="flowhead"><h2>${icon('flow')}${T('脉动阵列数据流','Systolic dataflow')}</h2>
    ${seg('mode',[['pair',T('多块双缓冲','Ping-pong')],['mmio',T('旧版 MMIO','Legacy MMIO')],['one',T('单块 4×4','Single 4×4')]],mode)}
  </div>
  <div class="stage">
   <div class="board">
    <svg class="tracks" viewBox="0 0 1000 340" preserveAspectRatio="none" aria-hidden="true">
      <defs>${['mint','blue','purple','wire'].map(c=>`<marker id="tip-${c}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0 0L8 4L0 8Z" fill="var(--${c})"/></marker>`).join('')}</defs>
      <path id="link-cpu" d="M210 46H260"/><text x="235" y="38">PUSH</text>
      <path id="link-irq" d="M260 88H210"/><text x="235" y="80">IRQ</text>
      <path id="link-dma" d="M210 253H260"/><text x="235" y="244">AXI4</text>
      <path id="link-cmd" d="M415 127V170"/><text x="436" y="152">CMD</text>
      <path id="link-mmio" d="M105 127V170"/>
      <path id="link-a" d="M560 231H582Q590 231 590 222V163Q590 155 598 155H620"/>
      <path id="link-b" d="M560 287H595Q603 287 603 279V238Q603 230 611 230H620"/>
      <path id="link-out" d="M620 314H560"/><text x="590" y="306">ACC</text>
    </svg>
    <div class="module cpu">
      ${title('chip','TinyRISC-V','<small>RV32IM</small>')}
      <div id="cpustate"></div><div id="irq"></div>
    </div>
    <div class="module fifo">
      ${title('fifo',T('命令队列','Command FIFO'),'<small id="depth"></small>')}
      <div id="tickets"></div><div id="queue-event"></div>
    </div>
    <div class="module mem">
      ${title('ram',T('外部内存','Memory'),'<small id="memory"></small>')}
      <div id="channel"></div><div id="burst"></div><div id="signals"></div>
    </div>
    <div class="module sp">
      ${title('layers',T('双缓冲 Scratchpad','Scratchpad'),'<small id="select"></small>')}
      <div class="banks"><div id="ba"></div><div id="bb"></div></div>
    </div>
    <div class="module array">
      ${title('grid',T('4×4 脉动阵列','4×4 systolic array'),'<small id="pe-count"></small>')}
      <div class="pewrap">
       <div class="north">B ↓</div><div class="west">A →</div>
       <div id="cells">${Array.from({length:slots},(_,i)=>`<div class="pe" data-idx="${i}"><span></span><b></b></div>`).join('')}</div>
      </div>
      <div class="legend"><span class="mint">${T('乘加中','MAC')}</span><span class="blue">${T('已完成','Done')}</span><span class="idle">${T('空闲','Idle')}</span><small>INT8 → INT32</small></div>
    </div>
   </div>
  </div>
  <div class="transport">
   <div class="controls">${button('play','play',T('播放','Play'))}
    ${button('prev','prev',T('后退一拍','Previous cycle'))}
    ${button('next','next',T('前进一拍','Next cycle'))}
    ${button('reset','reset',T('重置','Reset'))}</div>
   <div class="cycle"><small>${T('周期','Cycle')}</small> <b id="tick"></b><span id="last"></span></div>
   <div class="scrub"><div id="windows"></div><input type="range" min="0" id="scrubber" aria-label="${T('跳转周期','Seek cycle')}"></div>
   <div class="rate">${T('速度','Speed')}<input type="range" id="hz" min="1" max="25" value="${hz}" aria-label="${T('每秒播放拍数','Cycles per second')}"><b id="speed">${hz} Hz</b></div>
   ${button('sound',sound?'sound':'silent',T('IRQ 提示音','IRQ sound'))}
  </div>
  <div class="explain">${icon('pulse')}<b>${T('本拍解说','This cycle')}</b><span id="narration"></span></div>
  <div class="trace-note">${icon('info')}<span id="window-note"></span><button id="jump">${T('定位计算波前','Jump to MAC')} ${icon('out')}</button></div>`;
  wireSeg('mode',id=>{mode=id;pause();t=0;initTimeline()});
  $('#play').onclick=toggle;
  $('#prev').onclick=()=>seek(t-1);
  $('#next').onclick=()=>seek(t+1);
  $('#reset').onclick=()=>seek(0);
  $('#jump').onclick=()=>seek(frames().findIndex(f=>f.used>=slots*.75));
  $('#hz').oninput=e=>{hz=+e.target.value;$('#speed').textContent=hz+' Hz'; if(playing)schedule()};
  $('#scrubber').oninput=e=>seek(+e.target.value,false);
  $('#sound').onclick=()=>{
    try {
      audio ||= new (window.AudioContext||window.webkitAudioContext)();
      audio.resume();sound=!sound;
      $('#sound').innerHTML=icon(sound?'sound':'silent');
      $('#sound').setAttribute('aria-pressed',sound);
    } catch {$('#sound').disabled=true}
  };
  initTimeline();
}
function initTimeline(){
  const list=frames();
  $('#scrubber').max=list.length-1;
  $('#last').textContent=' / '+list.length;
  $('#windows').innerHTML=list.map(f=>`<i class="${f.active?'mac':f.dma?'transfer':''}"></i>`).join('');
  const full=mode==='pair'?findRun(4,8):findRun(4,4);
  $('#window-note').textContent=mode==='mmio'
    ?T('MMIO 全程按验收记录重建，C 结果逐字回读。PE 使用同种子首个输入块。','MMIO reconstructed from recorded cycle anchors, using the same first input tile.')
    :`${T('SoC 实测','SoC capture')} · ${mode==='pair'?T('8×8 任务的首对分块','First tile pair of 8×8'):T('单块无后续预取，单双缓冲同速','No next tile to prefetch, both banks tie')} · ${T('入队至清中断','Push to IRQ clear')} ${list.length} ${cyc()} · ${T('完整任务','Full task')} ${fmt(full.cycles)} ${cyc()}`;
  updateFlow();
}
function pause(){playing=false;clearInterval(timer);playButton()}
function playButton(){
  const b=$('#play'),label=playing?T('暂停','Pause'):T('播放','Play');
  b.innerHTML=icon(playing?'pause':'play')+label;b.title=label;b.setAttribute('aria-label',label);
}
function schedule(){
  clearInterval(timer);
  timer=setInterval(()=>{
    if(t<frames().length-1) move(t+1,true);
    if(t===frames().length-1) pause();
  },1000/hz);
}
function toggle(){
  if(playing) return pause();
  if(t===frames().length-1)t=0;
  playing=true;updateFlow();schedule();
}
function seek(i,beep=true){pause();move(Math.max(0,Math.min(i,frames().length-1)),beep)}
function move(i,beep){
  const list=frames();
  if(beep && i===t+1 && list[i].irq && !list[t].irq)chime();
  t=i;updateFlow();
}
document.addEventListener('keydown',e=>{
  if(e.target.closest('input,button,a,select')||e.altKey||e.ctrlKey||e.metaKey)return;
  const box=$('#flow').getBoundingClientRect();
  if(box.bottom<150||box.top>innerHeight)return;
  if(['ArrowRight','ArrowLeft',' '].includes(e.key)){
    e.preventDefault(); if(e.key===' ')toggle();else seek(t+(e.key==='ArrowRight'?1:-1));
  }
});
function link(name,cl='wire',back=false){
  const p=$('#link-'+name);p.style.stroke='var(--'+cl+')';
  p.classList.toggle('lit',cl!=='wire');p.classList.toggle('back',back);
  p.setAttribute('marker-start',back?'url(#tip-'+cl+')':'none');
  p.setAttribute('marker-end',back?'none':'url(#tip-'+cl+')');
}
const meter=(size,value)=>`<div class="meter">${Array.from({length:size},(_,i)=>`<i class="${i<value?'full':''}"></i>`).join('')}</div>`;
function updateFlow(){
  const f=frames()[t],legacy=mode==='mmio', own=bank(f.owner);
  const cpu=legacy ? [T('搬运输入','Writing inputs'),'START',T('轮询 STATUS','Polling STATUS'),T('检查 DONE','Checking DONE'),T('回读结果','Reading results')][f.phase]
    :f.ack?T('清除中断','Clear interrupt'):f.irq?T('中断唤醒','IRQ handler'):f.sleep?T('WFI 等待中断','WFI · sleeping'):f.push?T('提交命令','Push command'):T('执行指令','Running');
  const busy=!!f.active;
  $('#cpustate').innerHTML=`<i class="dot"></i>${cpu}`;
  $('#cpustate').className=f.sleep?'gold':'mint';
  $('#irq').innerHTML=`<span class="${f.irq?'mint':''}"><i class="dot"></i> IRQ ${legacy?'—':+f.irq}</span><small>${legacy?'MMIO':f.ack?'ACK':f.irq?'PENDING':f.sleep?'WFI':'RUN'}</small>`;
  $('#depth').textContent=legacy?'—':`FIFO  ${f.count} / 8`;
  const tickets=f.queue.slice();
  if(f.push)tickets.push(f.push);
  $('#tickets').innerHTML=Array.from({length:4},(_,i)=>{
    const x=tickets[i],status=x&&i===f.queue.length?'enter':i===0&&f.pop?'exit':'';
    return `<div class="ticket ${x?['blue','mint','purple','gold'][(x-1)>>1]:''} ${status}">${cmd(x)}</div>`;
  }).join('');
  $('#queue-event').textContent=legacy?T('旁路 · CPU 直接写寄存器','Bypassed · CPU register access'):
    [f.pop?'− '+cmd(f.pop):'',f.push?'+ '+cmd(f.push):''].filter(Boolean).join('  /  ') ||
    (f.count?T('队首等待依赖','Head waiting for dependency'):T('队列为空','Queue empty'));
  const read=f.r===3,write=f.w===3;
  const line=legacy?'MMIO':f.b===3?'B':f.ar===3?'AR':f.w?'W':f.r?'R':f.aw===3?'AW':'';
  const flags=legacy?0:f[line.toLowerCase()]||0;
  const bankState=[f.bankA,f.bankB], loading=f.dma&&bankState[f.sp]===1;
  const saving=f.dma&&bankState[f.sp]===5;
  $('#memory').textContent=legacy?'MMIO':'RAM · AXI4';
  const label=legacy?f.write>=0?'WR '+bank(f.write%2):f.read>=0?'RD C':f.poll>=0?'STATUS':cpu:
    line?`${f.aw===3&&line==='W'?'AW + ':''}${line}   ${line==='R'?bank(f.matrix)+' · ':line==='W'?'C · ':''}${flags===3?T('握手','ACK'):T('等待','WAIT')}`:f.dma?'FIN':'IDLE';
  $('#channel').innerHTML=`<b>${legacy?'RIB':'AXI4 DMA'}</b><span>${label}</span>`;
  const total=legacy?(f.phase<4?8:16):saving?16:4;
  const beats=legacy?(f.phase<4?f.progress[0]:f.written[0]):f.dma?(saving?f.written[f.sp]:line==='AR'?0:line===''?total:Math.min(total,f.beat+(read?1:0))):0;
  $('#burst').innerHTML=meter(total,beats)+`<div><small>${legacy?'CPU · 32 bit':f.data?'0x'+f.data.toUpperCase():'INCR · 32 bit'}</small><b>${beats} / ${total}</b></div>`;
  $('#signals').innerHTML=legacy?`<small>${T('共享 RAM · 逐字搬运','Shared RAM · word I/O')}</small>`:
    `<span class="${flags&2?'blue':''}"><i class="dot"></i> VALID</span><span class="${flags&1?'blue':''}"><i class="dot"></i> READY</span>`;
  if(legacy) $('#select').textContent='MMIO';
  else {
    if(!$('#select .toggle')) $('#select').innerHTML='bank_sel <span class="toggle"><i></i>A　B</span>';
    $('#select .toggle').classList.toggle('right',!!f.owner);
  }
  for(const i of [0,1]){
    const target=$(i?'#bb':'#ba'), st=bankState[i],disabled=legacy&&i===1;
    const savingBank=st===5, limit=savingBank?16:8;
    const wordCount=savingBank?f.written[i]:st?f.progress[i]:0;
    const name=disabled?'—':legacy?'MMIO':`Bank ${bank(i)}`;
    const role=disabled?T('未接入','Bypassed'):legacy?['','WRITE','READY','EXEC','DONE','READ'][st]:states[st];
    target.className='bank '+(['','blue','blue','mint','purple','purple'][st]);
    target.innerHTML=`<div><b>${name}</b><i class="dot"></i></div><strong>${role}</strong>${meter(limit,wordCount)}
      <small>${disabled?'—':`${savingBank?'C':'A+B'} · ${wordCount}/${limit} ${T('字','words')}`}</small>`;
  }
  $('.board').classList.toggle('legacy',legacy);
  link('cpu',f.push?'blue':'wire');link('irq',f.irq?'mint':'wire');
  link('dma',loading||f.write>=0?'blue':saving||f.read>=0?'purple':'wire',!!saving||f.read>=0);
  link('mmio',legacy?'blue':'wire',f.phase===4);
  link('cmd',f.pop?'mint':'wire');
  link('a',busy&&!f.owner?'mint':'wire');link('b',busy&&f.owner?'mint':'wire');
  link('out',!busy&&bankState[f.owner]===3?'purple':'wire');
  $('#pe-count').textContent=`${f.used}/${slots} PE · ${pct(100*f.used/slots)}`;
  all('.pe').forEach((el,i)=>{
    const p=f.cells[i];
    el.className='pe '+(p.active?'working':p.finished?'finished':'');
    el.firstElementChild.textContent=p.active?`${p.a} × ${p.b}`:p.finished?'ACC':`PE ${p.r},${p.c}`;
    el.lastElementChild.textContent=p.acc;
    el.dataset.tip=`PE [${p.r}, ${p.c}]${p.active?`\nk = ${p.k}    a = ${p.a}    b = ${p.b}`:''}\nacc = ${p.acc}`;
  });
  $('#tick').textContent=String(t+1).padStart(3,'0');
  const range=$('#scrubber');range.value=t;
  range.setAttribute('aria-valuetext',`${t+1} / ${frames().length}`);
  $('#prev').disabled=t===0;$('#next').disabled=t===frames().length-1;
  playButton();
  const task=legacy?T('CPU '+cpu,'CPU · '+cpu):f.irq?cpu:
    f.pop===7?T('FENCE 退休，下一拍拉高中断','FENCE retires, IRQ next cycle'):
    f.pop===3||f.pop===4?T('启动阵列并清零累加器','Start array and clear accumulators'):
    busy?T(`Bank ${own} 供数，阵列推进第 ${f.step+1} 拍`,`Bank ${own} feeds MAC step ${f.step+1}`):
    f.sleep?T('CPU 处于 WFI','CPU in WFI'):`CPU · ${cpu}`;
  const transfer=legacy?(f.read>=0?`C[${f.read}]`:f.write>=0?`${bank(f.write%2)}[${Math.floor(f.write/2)}]`:T('无 DMA 预取','No DMA')) :
    loading?T(`DMA 正在${f.sp?'预取':'装载'} Bank ${bank(f.sp)}`,`DMA ${f.sp?'prefetches':'loads'} bank ${bank(f.sp)}`):
    saving?T(`DMA 回写 Bank ${bank(f.sp)}`,`DMA stores bank ${bank(f.sp)}`):
    mode==='one'?T('单块无需预取','No next tile'):T('DMA 空闲','DMA idle');
  $('#narration').textContent=T(`${task}，${transfer}，本拍 PE 利用率 ${pct(100*f.used/slots)}。`,
    `${task}, ${transfer}, ${pct(100*f.used/slots)} of PEs active.`);
}


const txt = (x,y,s,anchor='start',cls='')=>`<text x="${x}" y="${y}" text-anchor="${anchor}" class="${cls}">${s}</text>`;
const graph = (w,h,body,label)=>`<svg class="plot" viewBox="0 0 ${w} ${h}" role="img" aria-label="${label}">${body}</svg>`;
const hover = message=>`tabindex="0" data-tip="${message}"`;
const sectionTitle=(ic,heading,extra='')=>`<div class="section-title"><h2>${icon(ic)}${heading}</h2>${extra}</div>`;
const filter={d:8,n:4,g:0,limit:8,selected:new Set(['mmio','old','single','ping','native'])};
const archKeys=['mmio','old','single','ping','native'];
const archColor=['idle','coral','blue','mint','purple'];
const names=()=>['MMIO',T('旧布局 DMA','Gather DMA'),T('单缓冲 DMA','Single bank'),T('双缓冲 DMA','Ping-pong'),T('原生 8×8','Native 8×8')];
const labels=()=>[T('输入','Input'),'FC1',T('重缩放','Requant.'),'FC2',T('分类','Classify')];
const parts=['input','fc1','hidden','fc2','classify'];
const aiColors=['gold','blue','purple','mint','coral'];
const keyList=(titles,classes)=>`<div class="keys">${titles.map((title,i)=>`<span class="${classes[i]}">${title}</span>`).join('')}</div>`;
const points=(list,unit='')=>list.map(x=>[x,x+unit]);
const values=k=>[...new Set(D.profile.map(r=>r[k]))].sort((a,b)=>a-b);
function performanceSection(){
  const d=filter.d,n=filter.n;
  $('#performance').innerHTML=sectionTitle('bars',T('性能与消融实验','Performance & ablation'),`<a href="npu_profile.csv" download>npu_profile.csv ↓</a>`)+`
    <div class="card filters">
      <div><label>${T('矩阵尺寸','Matrix')}</label>${seg('dim',values('D').map(v=>[v,dim(v)]),d)}</div>
      <div><label>${T('物理阵列','Array')}</label>${seg('array',values('N').map(v=>[v,dim(v)]),n)}</div>
      <div><label>${T('SoC 固定延迟 / 拍','Fixed SoC gap')}</label>${seg('gap',points(values('gap')),filter.g)}</div>
      <div class="checks">${archKeys.map((id,i)=>`<label class="${archColor[i]}"><input type="checkbox" value="${id}" ${filter.selected.has(id)?'checked':''}>${names()[i]}</label>`).join('')}</div>
    </div>
    <div class="cols">
      <article class="card chart"><h3>${T('端到端周期与加速比','End-to-end cycles & speedup')}</h3><p id="base"></p>
        <div id="ablation"></div><div id="regression" class="insight"></div></article>
      <article class="card chart"><h3>${T('AXI 随机反压','Random AXI backpressure')}<a href="axi_random.csv" download>CSV ↓</a></h3>
      <p>${T('独立子系统 · 两个 4×4 块 · 每点','Subsystem · two 4×4 tiles ·')} ${D.curve[0].count} ${T('个配对种子，中位周期','paired seeds, median cycles')}</p>
      <div id="curve"></div>
      <div class="limit"><label for="limit">${T('随机停顿上限','Max random stall')}</label><input type="range" id="limit" min="0" max="${Math.max(...D.curve.map(r=>r.limit))}" value="${filter.limit}"><b id="gapread"></b></div>
      <p>${T('每次握手独立抽取 0–g 拍。仅有单缓冲和双缓冲两组扫描，独立于上方 SoC 尺寸和固定延迟。','Each handshake stalls 0–g cycles. Only the bank modes were swept. Independent of the SoC shape and fixed gap.')}</p></article>
    </div>
    <article id="inference" class="card chart"></article>`;
  for(const [id,key] of [['dim','d'],['array','n'],['gap','g']])wireSeg(id,val=>{filter[key]=+val;ablation()});
  all('.checks input').forEach(el=>el.onchange=()=>{
    if(el.checked)filter.selected.add(el.value);else filter.selected.delete(el.value);
    ablation();curve();
  });
  $('#limit').oninput=e=>{filter.limit=+e.target.value;curve()};
  ablation();curve();inference();
}
function ablation(){
  const {d,n,g,selected}=filter, base=baseline[d];
  const rows=[base?{cycles:base,N:4}:null,findRun(n,d,'gather-ping',g),findRun(n,d,'single',g),findRun(n,d,'ping',g),findRun(8,d,'ping',g)];
  const cpu=rows[2].cpu;
  const reference=base||cpu;
  const enabled=archKeys.map((x,i)=>selected.has(x)?i:-1).filter(i=>i>=0);
  const peak=Math.max(1,...enabled.map(i=>rows[i]?.cycles||0));
  const h=222,w=554;
  $('#base').textContent=`${dim(d)} · ${T('基准','Reference')} ${base?'MMIO':T('CPU（无 MMIO 实测）','CPU (no MMIO sample)')} ${fmt(reference)} ${cyc()}`;
  let svg='';
  const step=h/Math.max(enabled.length,1);
  enabled.forEach((i,j)=>{
    const y=(j+.5)*step, color=archColor[i], row=rows[i],l=names()[i];
    const alias=n===8&&i===4&&selected.has('ping');
    svg+=txt(0,y+5,l);
    if(!row||alias) {
      svg+=txt(125,y+5,alias?T('同 8×8 双缓冲','Same as 8×8 ping-pong'):T('— 无实测','— Not measured'),'start','sub');
      return;
    }
    const len=270*row.cycles/peak;
    const tip=`${l} · ${dim(row.N)}\n${fmt(row.cycles)} ${cyc()} · ${fmt(reference/row.cycles,5)}× vs ${base?'MMIO':'CPU'}`+
      (i?`\n${row.gops} GOPS · ${row.efficiency} GOPS/mm²\n${T('计算 / 搬运 / 控制','MAC / DMA / control')}   ${row.compute} / ${row.dma_exposed} / ${row.control}`:'');
    svg+=`<g class="${color}" ${hover(tip)}><rect width="${w}" y="${y-17}" height="34" fill="transparent"/>
      <rect x="115" y="${y-10}" width="${len}" height="20" rx="4" fill="currentColor"/>
      ${txt(471,y+5,fmt(row.cycles),'end','value')+txt(550,y+5,rate(reference/row.cycles),'end','colored')}</g>`;
  });
  $('#ablation').innerHTML=svg?graph(w,h,svg,T('消融实验','Ablation')):empty();
  const old=findRun(4,8,'gather-ping').cycles, compact=findRun(4,8).cycles, diff=old-baseline[8];
  $('#regression').innerHTML=T(`8×8 任务 · 4×4 阵列 · 零延迟<br>旧布局 <b>${fmt(old)} 拍</b>，比 MMIO 慢 ${diff} 拍。紧凑双缓冲降至 <strong>${fmt(compact)} 拍</strong>。`,
    `8×8 task · 4×4 array · zero gap<br>Gather costs <b>${fmt(old)} cycles</b>, ${diff} more than MMIO. Packed ping-pong takes <strong>${fmt(compact)}</strong>.`);
}
const empty=()=>`<div class="empty">${T('请勾选可用架构','Select an available architecture')}</div>`;
function curve(){
  const {limit,selected}=filter;
  $('#gapread').textContent=`0–${limit} ${cyc()}`;
  const keys=['single','ping'].filter(m=>selected.has(m));
  const rows=D.curve.filter(p=>p.limit<=limit&&keys.includes(p.mode));
  if(!rows.length){$('#curve').innerHTML=empty();return}
  const w=554,h=222,ymax=Math.ceil(Math.max(...rows.map(p=>p.cycles))/40)*40;
  const X=i=>50+(limit?484*i/limit:242),Y=y=>184-162*y/ymax;
  let svg='';
  for(let i=0;i<=4;i++){
    const v=ymax*i/4;
    svg+=`<path class="gridline" d="M50 ${Y(v)}H534"/>`+txt(39,Y(v)+5,v,'end','sub');
  }
  for(let i=0;i<=limit;i++)svg+=txt(X(i),208,i,'middle','sub');
  const idx=m=>archKeys.indexOf(m);
  for(const key of keys){
    const arr=rows.filter(row=>row.mode===key),c=archColor[idx(key)];
    svg+=`<g class="${c}"><polyline fill="none" stroke="currentColor" stroke-width="3" points="${arr.map(p=>[X(p.limit),Y(p.cycles)].join(',')).join(' ')}"/>`;
    for(const p of arr){
      const ref=D.curve.find(r=>r.mode==='single'&&r.limit===p.limit);
      const tip=`${names()[idx(key)]} · g = ${p.limit}\nP50  ${p.cycles}   P95  ${p.p95}\nMin  ${p.low}   Max  ${p.high}\n${fmt(ref.cycles/p.cycles,4)}× vs single`;
      svg+=`<g ${hover(tip)}><circle cx="${X(p.limit)}" cy="${Y(p.cycles)}" r="5" fill="var(--panel)" stroke="currentColor" stroke-width="2.5"/><circle cx="${X(p.limit)}" cy="${Y(p.cycles)}" r="9" fill="transparent"/></g>`;
    }
    svg+='</g>';
  }
  $('#curve').innerHTML=graph(w,h,svg,'AXI')+keyList(keys.map(k=>names()[idx(k)]),keys.map(k=>archColor[idx(k)]));
}
function inference(){
  const a=aiRow(1),b=aiRow(8),max=Math.max(...D.ai.map(r=>r.cycles_per_image));
  let svg='';
  D.ai.forEach((r,j)=>{
    const y=26+j*53;let x=105;
    svg+=txt(0,y+5,`B${r.batch} · ${r.engine.toUpperCase()}`);
    parts.forEach((p,i)=>{
      const length=390*r[p]/max;
      const info=`${r.engine.toUpperCase()} B${r.batch} · ${labels()[i]}\n${r[p]} ${cyc()} · ${r.speedup}×\n${r.cycles_per_image} ${T('拍/图','cycles/image')}`;
      svg+=`<rect ${hover(info)} class="${aiColors[i]}" x="${x}" y="${y-11}" width="${length}" height="22" rx="2" fill="currentColor"/>`;
      x+=length;
    });
    svg+=txt(600,y+5,fmt(r.cycles_per_image,2),'end','value')+txt(677,y+5,rate(r.speedup),'end',j%2?'mint colored':'sub');
  });
  $('#inference').innerHTML=`<h3>${T('INT8 手写数字推理','INT8 digit inference')}<a href="digit_mlp/summary.csv" download>CSV ↓</a></h3>
  <p>${T('每图平均周期 · 同批 CPU 作为基准','Mean cycles per image · speedup vs same-batch CPU')} · ${fmt(D.logits)} INT32 logits Bit-Exact</p>
  <div class="ai"><div>${graph(690,210,svg,'INT8')+keyList(labels(),aiColors)}</div>
  <table><thead><tr><th>${T('指标','Metric')}</th><th>Batch 1</th><th>Batch 8</th></tr></thead><tbody>
  ${[[T('有效分块 MAC','Useful tile MACs'),r=>pct(r.tile_pct)],[T('摊销 / 图','Per image'),r=>fmt(r.us_per_image,2)+' µs'],
    [T('整批响应','Batch latency'),r=>fmt(r.batch_latency_us,2)+' µs'],[T('折算 FPS','Projected FPS'),r=>fmt(r.fps)]].map(([name,fn])=>
    `<tr><td>${name}</td><td>${fn(a)}</td><td>${fn(b)}</td></tr>`).join('')}</tbody></table></div>
  <p>${T('有效分块 MAC 的分母为实际发出的块乘槽位。延迟按 NPU 综合频率','Tile efficiency counts issued MAC slots. Latency assumes the NPU synthesis frequency of')} ${b.MHz} MHz${T(' 折算，不含凑批等待。',', excluding batch assembly.')}</p>`;
}


const designs=D.pre.map(r=>({n:r.N,kge:r.kGE,area:r.area_um2,f: r.fmax_MHz,eff:r.peak_GOPS_mm2,
  power:['internal','switching','leakage','total'].map(k=>r['200MHz_'+k+'_mW']),
  blocks:['array','scratchpad','dma','control'].map(k=>r[k+'_um2'])}));
const size=designs[0].n;
designs.push({n:size,kge:post.kge,area:post.cell_area,f:sta.fmax_mhz,
  eff:2*size*size*sta.fmax_mhz*1000/post.cell_area,power:sta.post_mw,
  blocks:['standard','cts','dummy','hold'].map(k=>post.areas_um2[k])});
let view=2,detail=false,zoom=1,dx=0,dy=0;
const stageNames=['4×4 Pre-Layout','8×8 Pre-Layout','4×4 Post-Route'];
function physical(){
  $('#physical').innerHTML=sectionTitle('layers',T('PPA 与芯片版图','PPA & chip layout'),seg('views',stageNames.map((v,i)=>[i,v]),view))+
  `<div id="ppa"></div>
  <article class="card chart" id="gds"><h3>4×4 GDSII · OpenROAD / KLayout
    ${seg('photos',[['full',T('全景','Overview')],['zoom',T('局部细节','Detail')]],detail?'zoom':'full')}</h3>
    <div class="viewer"><div id="viewport"><img draggable="false" id="die" loading="lazy" alt="4×4 NPU · GDSII">
      <div class="zoomtools">${button('out','minus',T('缩小','Zoom out'))}<b id="scale"></b>${button('in','plus',T('放大','Zoom in'))}${button('fit','fit',T('适应窗口','Fit'))}</div></div>
      <aside><div class="eyebrow">NANGATE45  /  4×4</div>
      ${[[T('裸片尺寸','Die'),post.DieArea.slice(0,2).join(' × ')+' µm'],[T('路由 DRC','Routing DRC'),drc],
        [T('金属线长','Wirelength'),fmt(post.wire_um)+' µm'],[T('单元利用率','Cell utilization'),pct(post.util)],
        [T('详细布线迭代','DRC history'),post.iterations.join(' → ')],['CTS buffers',post.cts_buffers]].map(([k,v])=>`<div class="spec"><span>${k}</span><b>${v}</b></div>`).join('')}
      <h4>${T('寄生参数消融','SPEF ablation')}</h4>
      <p>${T('固定最终网表，无 SPEF','Final netlist without SPEF')} <strong>${fmt(1000/post.same_cells_no_spef_ns,2)} MHz</strong> → ${T('回标后','with SPEF')} <strong>${fmt(sta.fmax_mhz,2)} MHz</strong>。</p>
      <p>${T('单元尺寸优化和有利时钟偏斜抵消部分 RC 代价。相对同版 OpenSTA 综合基线','Cell resizing and favorable skew offset some RC cost. Relative to the same OpenSTA synthesis baseline')} <strong>+${pct(-sta.drop_pct)}</strong> · OpenROAD STA ${fmt(post.ord.fmax_mhz,2)} MHz</p>
      <p>${T('在图中滚轮缩放，拖动平移。','Use the wheel to zoom, drag to pan.')}</p></aside></div>
  </article>`;
  wireSeg('views',v=>{view=+v;ppa()});ppa();
  wireSeg('photos',v=>{detail=v==='zoom';photo();fit()});
  const vp=$('#viewport');let drag;
  vp.onwheel=e=>{e.preventDefault();scale(zoom*(e.deltaY<0?1.2:1/1.2),e.clientX,e.clientY)};
  vp.onpointerdown=e=>{
    if(e.target.closest('.zoomtools')||e.button!==0)return;
    vp.setPointerCapture(e.pointerId);drag=[e.clientX-dx,e.clientY-dy];
  };
  vp.onpointermove=e=>{if(drag){dx=e.clientX-drag[0];dy=e.clientY-drag[1];position()}};
  vp.onlostpointercapture=vp.onpointercancel=vp.onpointerup=()=>{drag=null};
  $('#in').onclick=()=>scale(zoom*1.35);
  $('#out').onclick=()=>scale(zoom/1.35);
  $('#fit').onclick=fit;photo();position();
}
function photo(){
  const img=$('#die');
  img.onload=position;
  img.src='figures/npu4x4_gdsii_'+(detail?'zoom':'full')+'.png';
}
function position(){
  const v=$('#viewport'),el=$('#die');
  if(!el)return;
  const bx=Math.max(0,(el.clientWidth*zoom-v.clientWidth)/2),by=Math.max(0,(el.clientHeight*zoom-v.clientHeight)/2);
  dx=Math.max(-bx,Math.min(bx,dx));dy=Math.max(-by,Math.min(by,dy));
  el.style.transform=`translate(${dx}px,${dy}px) scale(${zoom})`;
  $('#scale').textContent=fmt(100*zoom)+'%';
  $('#out').disabled=zoom<=1;$('#in').disabled=zoom>=12;
}
function fit(){zoom=1;dx=dy=0;position()}
function scale(value,cx,cy){
  const r=$('#viewport').getBoundingClientRect();
  const next=Math.min(12,Math.max(1,value));
  const x=cx===undefined?0:cx-r.left-r.width/2, y=cy===undefined?0:cy-r.top-r.height/2;
  dx=x+(dx-x)*next/zoom;dy=y+(dy-y)*next/zoom;zoom=next;position();
}
function ring(title,nums,names,total,unit,desc){
  let offset=0;
  const arcs=nums.map((v,i)=>{
    const len=100*v/total;
    const circle=`<circle class="${colors[i]}" cx="73" cy="73" r="57" pathLength="100" stroke-dasharray="${len} ${100-len}" stroke-dashoffset="${-offset}" stroke="currentColor" stroke-width="19" fill="none" transform="rotate(-90 73 73)" ${hover(names[i]+' · '+v+' '+unit+' · '+pct(len))}/>`;
    offset+=len;return circle;
  }).join('');
  return `<article class="card chart"><h3>${title}</h3><div class="ring"><svg viewBox="0 0 146 146">${arcs}
    ${txt(73,72,fmt(total,unit==='mW'?2:0),'middle','value')+txt(73,91,unit,'middle','sub')}</svg>
    <div>${names.map((name,i)=>`<div class="spec ${colors[i]}" ${hover(name+' · '+nums[i]+' '+unit)}><span><i class="dot"></i> ${name}</span><b>${pct(100*nums[i]/total)}</b></div>`).join('')}</div></div><p>${desc}</p></article>`;
}
function ppa(){
  const d=designs[view],routed=view===2;
  const areaNames=routed?[T('逻辑及修复','Logic & repair'),'CTS',T('时钟负载','Clock loads'),T('保持修复','Hold repair')]:
   [T('脉动阵列','Array'),'Scratchpad','AXI DMA',T('控制','Control')];
  $('#ppa').innerHTML=`<div class="stats">${[[T('等效门数','Gate count'),'kGE',r=>r.kge],['Fmax','MHz',r=>r.f],
  [T('功耗 @200 MHz','Power @200 MHz'),'mW',r=>r.power[3]],[T('峰值面积效率','Peak efficiency'),'GOPS/mm²',r=>r.eff]].map(([name,u,fn],i)=>{
    const max=Math.max(...designs.map(fn));
    return `<article class="card stat ${colors[i]}"><div>${name}</div><strong>${fmt(fn(d),2)} <small>${u}</small></strong>
      ${designs.map((item,j)=>`<button class="mini ${j===view?'on':''}" data-model="${j}" ${hover(stageNames[j]+' · '+fn(item)+' '+u)}>
        <span>${stageNames[j]}</span><i style="width:${100*fn(item)/max}%"></i></button>`).join('')}</article>`;
  }).join('')}</div><div class="cols">
    ${ring(routed?T('布线后单元面积构成','Routed cell area'):T('模块面积占比','Area by module'),d.blocks,areaNames,d.area,'µm²',
      routed?T('布线后网表已扁平化，按物理单元类别统计，不含 TAP 与 FILL。切至综合视图查看模块占比。','Flattened netlist grouped by physical cell class, excluding tap and fill. Select pre-layout for modules.'):
      T('按综合层次统计，Scratchpad 采用触发器实现。','Synthesis hierarchy, register-based scratchpad.'))}
    ${ring(T('200 MHz 功耗拆解','200 MHz power'),d.power.slice(0,3),['Internal','Switching','Leakage'],d.power[3],'mW',
      T('无向量功耗估算 · 输入翻转率 0.1 · Nangate45 typical','Vectorless estimate · input activity 0.1 · Nangate45 typical'))}</div>`;
  all('.mini').forEach(b=>b.onclick=()=>$('#views [data-v="'+b.dataset.model+'"]').click());
}
function reproduction(){
  const commands=['all','ppa','ai-demo','pnr'];
  const notes=[T('功能回归与差分','RTL and DiffTest'),T('综合和时序','Synthesis and STA'),T('完整整数推理','Integer inference'),T('4×4 物理实现','4×4 physical flow')];
  $('#reproduce').innerHTML=sectionTitle('terminal',T('工程边界与复现','Scope & reproduction'))+`<div class="cols">
    <article class="card chart" id="difftest"><h3>RV32IM · DiffTest</h3>
    <p>${T(`常规套件逐条比对 ${fmt(D.commits)} 次提交。独立定向用例捕获 JALR 目标最低位未清零。`,
          `${fmt(D.commits)} regular commits compared. A separate directed case catches the uncleared JALR target bit.`)}</p>
    <div class="mismatch">RTL ${D.pc[0]} ≠ ISS ${D.pc[1]} <a href="https://github.com/liangkangnan/tinyriscv/issues/18">#18 ↗</a></div>
    <p>${T('Nangate45 单角研究级估算，仅覆盖 NPU。无 SRAM Macro、I/O Pad Ring 或晶圆厂 DRC/LVS 签核。技术 LEF 未给天线比值阈值。共享 RAM 不模拟真实 DRAM，FPS 按 NPU 综合频率折算。','Nangate45 single-corner estimates for the NPU only. No SRAM macro, I/O pad ring or foundry DRC/LVS sign-off. Antenna ratio limits are absent. Shared RAM does not model DRAM. FPS assumes the NPU synthesis frequency.')}</p>
    </article>
    <article class="card chart"><h3>WSL2 / Ubuntu <a href="${url}">GitHub ↗</a></h3>
      ${commands.map((c,i)=>`<div class="command"><code>make ${c}</code><span>${notes[i]}</span>${button('copy'+i,'copy',T('复制','Copy')+' make '+c)}</div>`).join('')}
      <p>${T('在仓库根目录运行，依赖见 README。','Run at repository root. See README for dependencies.')}</p>
    </article></div>
    <details class="card"><summary>${T('逐拍判读、原始数据与复现脚本','Trace conventions, evidence & scripts')}</summary>
    <p>${T('播放条中绿色是阵列工作拍，蓝色是仅 DMA 工作拍。编号从 1 开始。FIFO、Bank 和总线为上升沿前采样，PE 数字为该沿累加后结果。A 向右、B 向下，部分和留在本地。bank_sel 显示计算侧 owner，空闲时保持上一值。','Green marks compute cycles and blue marks DMA-only cycles. Cycles are one-based. FIFO, bank and bus signals are sampled before each edge. The PE sum is shown after the edge. A moves east, B south, and sums stay local. bank_sel retains the last compute owner while idle.')}</p>
    <p>${T('多块回放中 DMA 和计算重叠','In the two-tile replay DMA overlaps compute for')} ${D.trace.pair.overlap} ${cyc()} · ${T('其中预取读握手','Prefetch read handshakes')} ${D.trace.pair.frames.filter(f=>f.active && f.r===3).length} · ${T('外存由共享 RAM 模拟，未引入 DRAM 时序。WFI 暂停取指，CPU 不执行后台任务。','Shared RAM stands in for external memory without DRAM timing. WFI stalls instruction fetch, with no background CPU work.')}</p>
    <div class="sources">${[...Object.values(D.sources),'scripts/export_site_data.py','scripts/capture_site_trace.py'].map(p=>
    `<a href="${p.startsWith('docs/')?p.slice(5):url+'/blob/main/'+p}">${p} ↗</a>`).join('')}</div></details>`;
  commands.forEach((c,i)=>{
    const btn=$('#copy'+i);
    btn.onclick=async()=>{
      try{await navigator.clipboard.writeText('make '+c)}catch{
        const sel=getSelection();sel.selectAllChildren(btn.parentNode.querySelector('code'));
        if(!document.execCommand('copy'))return;
        sel.removeAllRanges();
      }
      btn.innerHTML=icon('ok');setTimeout(()=>btn.innerHTML=icon('copy'),1300);
    };
  });
  $('footer').innerHTML=`<span>RISC-V NPU SoC · Apache-2.0</span><a href="${url}/blob/main/README.md">中文 README ↗</a><a href="${url}/blob/main/README_EN.md">English README ↗</a>`;
}
const tooltip=$('#tooltip');
function showTip(e){
  const el=e.target.closest('[data-tip]');
  if(!el){tooltip.hidden=true;return}
  const r=el.getBoundingClientRect();
  tooltip.textContent=el.dataset.tip;tooltip.hidden=false;
  tooltip.style.left=Math.max(6,Math.min(innerWidth-tooltip.offsetWidth-8,(e.clientX||r.left)+14))+'px';
  tooltip.style.top=Math.max(6,Math.min(innerHeight-tooltip.offsetHeight-8,(e.clientY||r.top)+16))+'px';
}
document.addEventListener('pointermove',showTip);
document.addEventListener('focusin',showTip);
for(const name of ['focusout','pointerout','scroll','keydown'])document.addEventListener(name,()=>tooltip.hidden=true);
window.addEventListener('resize',position);
function render(){
  document.documentElement.lang=en?'en':'zh-CN';
  document.title='RISC-V NPU · '+T('异构 SoC 实验室','SoC Explorer');
  header();metrics();flow();performanceSection();physical();reproduction();markSection();
}
render();
})();
