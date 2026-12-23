const funnelClub=({coventry:'coventry-city',hull:'hull-city',ipswich:'ipswich-town',leeds:'leeds-united','man-city':'manchester-city','man-utd':'manchester-united',newcastle:'newcastle-united',tottenham:'tottenham-hotspur'})[GAME.club]||GAME.club;
window.cdfEvent?.(funnelClub,'wordle','selected');
const el=id=>document.getElementById(id),MAX=5;
const stateKey='pwgame:'+GAME.date+':'+GAME.club,clubKey='pw:'+GAME.club,statsKey='pwstats';
const keys=['debut_age','position','nationality','debut_year','prior_clubs'];
const POS=['Goalkeeper','Defender','Midfielder','Forward'],SHORT={Goalkeeper:'GK',Defender:'DEF',Midfielder:'MID',Forward:'FWD'};
const NATION={'Republic of Ireland':'Rep. of Ireland','Northern Ireland':'N. Ireland','Trinidad and Tobago':'Trinidad','Bosnia-Herzegovina':'Bosnia','Antigua and Barbuda':'Antigua','Central African Republic':'Central Africa'};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const stored=k=>{try{return JSON.parse(localStorage.getItem(k)||'null')}catch(e){return null}};
const keep=(k,v)=>{try{localStorage.setItem(k,JSON.stringify(v))}catch(e){window.pwDiagnostic?.('storage_error')}};
// guesses: [{id,name,values,marks,dir,continent,correct}]; attempts, done and marks are also read by the club list page.
let S={attempts:0,done:false,marks:[],guesses:[],answer:null,hint:''},busy=false;
const box=el('guess'),sug=el('suggestions'),rows=el('rows');

const api=async(action,extra='')=>{const r=await fetch('api.php?action='+action+'&club='+GAME.club+extra,{cache:'no-store'});if(!r.ok)throw new Error(action);return r.json()};
const save=()=>keep(stateKey,S);

const show=(k,v)=>k==='position'?(SHORT[v]||v):k==='nationality'?(NATION[v]||v):v;
function cell(k,g,i){
  const v=g.values[k],m=g.marks?g.marks[k]:'green',d=g.dir?g.dir[k]||0:0;
  const say=v+', '+(m==='green'?'exact':m==='amber'?'close':'not close')+(d>0?', go higher':d<0?', go lower':'');
  return '<span class="pwc '+m+(k==='nationality'?' nat':'')+'" style="--i:'+i+'" aria-label="'+esc(say)+'"><b>'+esc(show(k,v))+'</b>'+(d?'<i>'+(d>0?'▲':'▼')+'</i>':'')+'</span>';
}
function draw(fresh){
  if(S.legacy)return;
  const list=S.guesses.map((g,n)=>'<div class="pwrow'+(g.correct?' won':'')+(fresh&&n===S.guesses.length-1?' fresh':'')+'"><div class="pwname">'+(n+1)+'. '+esc(g.name)+'</div>'+keys.map((k,i)=>cell(k,g,i)).join('')+'</div>');
  for(let n=S.guesses.length;n<MAX&&!S.done;n++)list.push('<div class="pwrow empty'+(n===S.guesses.length?' next':'')+'" aria-hidden="true"><div class="pwname">'+(n+1)+'.</div>'+keys.map(()=>'<span class="pwc"></span>').join('')+'</div>');
  rows.innerHTML=list.join('');
  const left=MAX-S.attempts;el('left').textContent=left===1?'Last guess':left+' guesses left';el('left').classList.toggle('last',left===1);
  know();
  el('hintBtn').hidden=S.done||S.attempts<3||!!S.hint;
  el('hintText').hidden=!S.hint||S.done;el('hintText').textContent=S.hint?'💡 Initials: '+S.hint:'';
  el('legend').hidden=S.done;
}
// Everything the clues prove so far, worked out from the marks.
function know(){
  const box=el('know');if(!S.guesses.length||S.done){box.hidden=true;return}
  const range=(k,near)=>{let lo=-Infinity,hi=Infinity;for(const g of S.guesses){const v=Number(g.values[k]),m=g.marks[k],d=g.dir?.[k]||0;
    if(m==='green'){lo=hi=v;break}
    if(d>0){lo=Math.max(lo,m==='amber'?v+1:v+near+1);if(m==='amber')hi=Math.min(hi,v+near)}
    else if(d<0){hi=Math.min(hi,m==='amber'?v-1:v-near-1);if(m==='amber')lo=Math.max(lo,v-near)}}
    return [lo,hi]};
  const say=([lo,hi],min,up=' or over',down=' or under')=>lo===hi?String(lo):lo<=min&&hi===Infinity?'':lo<=min||lo===-Infinity?(hi===Infinity?'':hi+down):hi===Infinity?lo+up:lo+'–'+hi;
  let pos=[0,1,2,3];for(const g of S.guesses){const r=POS.indexOf(g.values.position),m=g.marks.position;pos=pos.filter(p=>m==='green'?p===r:m==='amber'?Math.abs(p-r)===1:Math.abs(p-r)>1)}
  let nat='',not=[],wrong=[];for(const g of S.guesses){const m=g.marks.nationality;if(m==='green'){nat=show('nationality',g.values.nationality);break}if(m==='amber'){nat=g.continent;wrong.push(g.values.nationality)}else if(!not.includes(g.continent))not.push(g.continent)}
  const green=S.guesses.some(g=>g.marks.nationality==='green');
  if(!green)nat=nat?nat+', not '+[...new Set(wrong)].join(' or '):not.length?'Not '+not.join(' or '):'';
  const bits=[['Age',say(range('debut_age',2),14)],['',pos.length<4?pos.map(p=>POS[p]).join(' or '):''],['',nat],['Debut',say(range('debut_year',2),1900,' or later',' or earlier')],['Past clubs',say(range('prior_clubs',1),0)]].filter(b=>b[1]);
  // Say why a range starts further away than the arrow suggests: only when a grey age or year set it.
  const grey=k=>{const r=range(k,2);return r[0]!==r[1]&&S.guesses.some(g=>{const v=Number(g.values[k]),d=g.dir?.[k]||0;return g.marks[k]!=='green'&&g.marks[k]!=='amber'&&(d>0&&r[0]===v+3||d<0&&r[1]===v-3)})};
  const ga=grey('debut_age'),gy=grey('debut_year');
  el('knowNote').hidden=!ga&&!gy;el('knowNote').textContent='Grey '+(ga&&gy?'age or year':ga?'age':'year')+' = more than 2 years out';
  box.hidden=!bits.length;el('knowList').innerHTML=bits.map(b=>'<span>'+(b[0]?'<small>'+b[0]+'</small> ':'')+esc(b[1])+'</span>').join('');
}

// ---------- Choosing a name ----------
let timer,pick=-1,asked=0;
function choices(){return [...sug.querySelectorAll('button')]}
function hilite(n){const c=choices();if(!c.length)return;pick=(n+c.length)%c.length;c.forEach((b,i)=>b.classList.toggle('on',i===pick));c[pick].scrollIntoView({block:'nearest'})}
box.oninput=()=>{clearTimeout(timer);timer=setTimeout(async()=>{
  const q=box.value.trim(),mine=++asked;pick=-1;
  if(q.length<2){sug.innerHTML='';return}
  let a;try{a=await api('suggest','&q='+encodeURIComponent(q))}catch(e){return}
  if(mine!==asked||S.done)return;
  const used=S.guesses.map(g=>String(g.id));
  sug.innerHTML=a.length?a.map(x=>'<button type="button" data-id="'+x.id+'"'+(used.includes(String(x.id))?' disabled':'')+'>'+esc(x.name)+(used.includes(String(x.id))?' <small>guessed</small>':'')+'</button>').join(''):'<p>No '+esc(GAME.name)+' player found</p>';
  sug.querySelectorAll('button:not([disabled])').forEach(b=>b.onclick=()=>play(b.dataset.id));
},120)};
box.onkeydown=e=>{
  if(e.key==='ArrowDown'){e.preventDefault();hilite(pick+1)}
  else if(e.key==='ArrowUp'){e.preventDefault();hilite(pick-1)}
  else if(e.key==='Enter'){e.preventDefault();const c=choices().filter(b=>!b.disabled);(pick>=0?choices()[pick]:c.length===1?c[0]:null)?.click()}
  else if(e.key==='Escape')sug.innerHTML='';
};
document.addEventListener('click',e=>{if(!e.target.closest('.search'))sug.innerHTML=''});

async function play(id){
  if(S.done||busy)return;
  busy=true;sug.innerHTML='';window.pwDiagnostic?.('guess_selected');
  let r;try{r=await api('guess','&player='+id);if(!r.values)throw new Error('guess')}
  catch(e){busy=false;el('left').textContent='No connection. Try that again.';return}
  box.value='';asked++;
  if(S.attempts===0)window.cdfEvent?.(funnelClub,'wordle','started');
  S.attempts++;window.pwDiagnostic?.('guess_'+S.attempts);
  S.guesses.push({id,name:r.name,values:r.values,marks:r.marks,dir:r.dir,continent:r.continent,correct:r.correct});
  S.marks.push(keys.map(k=>r.marks[k]==='green'?'🟩':r.marks[k]==='amber'?'🟨':'⬛').join(''));
  save();draw(true);busy=false;
  if(r.correct||S.attempts>=MAX)await finish(!!r.correct);else if(matchMedia('(pointer:fine)').matches)box.focus();
}
el('hintBtn').onclick=async()=>{try{const r=await api('hint');S.hint=r.initials||''}catch(e){return}save();draw()};

// ---------- The end ----------
async function finish(won){
  S.done=true;S.won=won;window.pwDiagnostic?.('completed');window.cdfEvent?.(funnelClub,'wordle','completed');
  const old=stored(clubKey)||{},y=new Date(Date.parse(GAME.date+'T12:00:00Z')-86400000).toISOString().slice(0,10);
  S.streak=(old.date===y?Number(old.streak)||0:0)+1;
  keep(clubKey,{date:GAME.date,done:true,streak:S.streak,won});
  const st=stored(statsKey)||{p:0,w:0,d:[0,0,0,0,0]};st.p++;if(won){st.w++;st.d[S.attempts-1]++}keep(statsKey,st);save();
  try{const r=await api('finish','&won='+(won?1:0)+'&guesses='+S.attempts);S.answer={name:r.answer,values:r.values};save()}catch(e){}
  setTimeout(()=>result(true),won?900:700);
}
function result(fresh){
  document.body.classList.add('game-complete');draw();
  const last=S.guesses[S.guesses.length-1],won=S.won,ans=S.answer||(won&&last?{name:last.name,values:last.values}:null);
  const st=stored(statsKey)||{p:1,w:won?1:0,d:[0,0,0,0,0]},top=Math.max(1,...st.d);
  el('result').innerHTML='<p class="pwr-k">'+(won?['','First guess!','Superb!','Great work!','Well played!','Just in time!'][S.attempts]:'Not today')+'</p>'
    +(ans?'<h2>'+esc(ans.name)+'</h2><div class="pwr-v">'+keys.map((k,i)=>'<span><small>'+['Debut age','Position','Nation','Debut','Past clubs'][i]+'</small><b>'+esc(show(k,ans.values[k]))+'</b></span>').join('')+'</div>':'')
    +'<p class="pwr-g" aria-label="Your guesses">'+S.marks.join('<br>')+'</p>'
    +'<div class="pwr-s"><span><b>'+st.p+'</b>played</span><span><b>'+Math.round(st.w/Math.max(1,st.p)*100)+'%</b>won</span><span><b>'+(S.streak||1)+'</b>day streak</span></div>'
    +'<div class="pwr-d" aria-label="Wins by number of guesses">'+st.d.map((n,i)=>'<div><small>'+(i+1)+'</small><i class="'+(won&&S.attempts===i+1?'me':'')+'" style="width:'+Math.max(8,n/top*100)+'%">'+n+'</i></div>').join('')+'</div>';
  el('result').hidden=false;el('share').hidden=false;el('choose-club').hidden=false;el('nextIn').hidden=false;
  const f=stored('dailyfive:result:'+funnelClub+':'+GAME.date)||stored('dailyfive:'+GAME.name+':'+GAME.date);el('other-game').hidden=!!f;
  tick();if(fresh)el('result').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth',block:'nearest'});
}
el('share').onclick=async()=>{
  const t='Player Wordle: '+GAME.name+' '+(S.won?S.attempts:'X')+'/5'+(S.hint?' 💡':'')+'\n'+S.marks.join('\n')+(S.streak>1?'\n🔥 '+S.streak+' days':'')+'\nCan you get today’s player?\nhttps://clubdailyfive.com/player-wordle/'+GAME.club;
  const ok=()=>window.cdfEvent?.(funnelClub,'wordle','shared');
  if(navigator.share)navigator.share({text:t}).then(ok).catch(()=>{});
  else try{await navigator.clipboard.writeText(t);ok();el('share').textContent='Copied!'}catch(e){}
};
// The next player comes at midnight UK time. GAME.left: seconds to go when the page was made.
const opened=Date.now();
function tick(){const s=Math.max(0,GAME.left-Math.floor((Date.now()-opened)/1000)),p=n=>String(n).padStart(2,'0');
  el('nextIn').innerHTML=s?'Next player in <b>'+p(Math.floor(s/3600))+':'+p(Math.floor(s/60)%60)+':'+p(s%60)+'</b>':'<a href="">Play the new player</a>'}
setInterval(()=>{if(!el('nextIn').hidden&&!document.hidden)tick()},1000);

const old=stored(stateKey);
if(old){
  S={...S,...old,marks:Array.isArray(old.marks)?old.marks:[],guesses:Array.isArray(old.guesses)?old.guesses:[]};
  if(old.rows&&!S.guesses.length&&S.attempts){S.legacy=true;rows.innerHTML=old.rows;S.won=(stored(clubKey)||{}).won===true;S.streak=(stored(clubKey)||{}).streak} // a game begun before the redesign
}
draw();
if(S.done){(S.answer?Promise.resolve():api('answer').then(a=>{S.answer={name:a.answer,values:a.values};save()}).catch(()=>{})).then(()=>result())}
fetch('api.php?action=start&club='+GAME.club,{cache:'no-store'}).catch(()=>{});
