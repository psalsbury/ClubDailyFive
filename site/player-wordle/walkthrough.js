(()=>{
 const dialog=document.getElementById('wordleGuide'),offer={hidden:true};
 if(!dialog||!offer)return;
 const key='cdf:wordle-guide:v1';let step=0,returnFocus=null;
 const steps=[
 ['Find today’s player','<p>Name any player who has played for the club. You have <strong>five guesses</strong>.</p><p>Type two letters, then tap a name.</p>'],
 ['Read the colours','<div class="guide-example green">Green: exactly right</div><br><div class="guide-example amber">Amber: close</div><br><div class="guide-example miss">Grey: not close</div><p>Close means within 2 years for age and debut, within 1 for past clubs, the same continent, or the next position along.</p>'],
 ['Follow the arrows','<div class="guide-example miss">2014 ▲ The mystery player’s debut was later</div><br><div class="guide-example amber">24 ▼ He was a little younger</div><p>We keep a list of what you know as you go. Stuck after three guesses? You can see his initials.</p>']
 ];
 function remember(){try{localStorage.setItem(key,'seen')}catch(e){}}
 function render(){window.pwDiagnostic?.('tutorial_step_'+(step+1));document.getElementById('guideStep').textContent=`STEP ${step+1} OF ${steps.length}`;document.getElementById('guideTitle').textContent=steps[step][0];document.getElementById('guideBody').innerHTML=steps[step][1];document.getElementById('guideBack').hidden=step===0;document.getElementById('guideNext').textContent=step===steps.length-1?'Start playing':'Next';document.getElementById('guideTitle').focus();}
 function close(completed=false){window.pwDiagnostic?.(completed?'tutorial_completed':'tutorial_closed');remember();offer.hidden=true;dialog.close();returnFocus?.focus();}
 document.querySelectorAll('[data-guide-open]').forEach(b=>b.addEventListener('click',()=>{returnFocus=b;step=0;dialog.showModal();window.pwDiagnostic?.('tutorial_opened');render();}));
 document.getElementById('guideNext').onclick=()=>{if(step===steps.length-1)close(true);else{step++;render();}};
 document.getElementById('guideBack').onclick=()=>{if(step>0){step--;render();}};
 document.getElementById('guideClose').onclick=()=>close();
 dialog.addEventListener('cancel',e=>{e.preventDefault();close();});
})();
