
// Family Hisab V4 additions: page navigation, Udhari, language toggle and Josh voice agent.
const pageButtons=[...document.querySelectorAll('[data-page]')];
function openPage(name){document.querySelectorAll('.page').forEach(p=>p.classList.toggle('active',p.id==='page-'+name));pageButtons.forEach(b=>b.classList.toggle('active',b.dataset.page===name));}
pageButtons.forEach(b=>b.addEventListener('click',()=>openPage(b.dataset.page)));
const todayISO=()=>new Date().toISOString().slice(0,10);
if($('udDate')) $('udDate').value=todayISO();
$('udSave')?.addEventListener('click',async()=>{
 try{
  const body={person_name:$('udPerson').value.trim(),amount:Number($('udAmount').value),entry_date:$('udDate').value||todayISO(),due_date:$('udDue').value,note:$('udNote').value};
  if(!body.person_name||!body.amount)throw Error('Person name and amount are required');
  await api('/udhari',{method:'POST',body:JSON.stringify(body)});if('Notification'in window&&Notification.permission==='default')await Notification.requestPermission();
  $('udPerson').value='';$('udAmount').value='';$('udDue').value='';$('udNote').value='';
  await loadUdhari();speak('ઉધારીનો રેકોર્ડ સેવ થઈ ગયો.');
 }catch(e){alert(e.message)}
});
async function loadUdhari(){
 try{
  const rows=await api('/udhari'); const host=$('udList');
  host.innerHTML=rows.map(r=>`<div class="entry"><span><b>${esc(r.person_name)}</b> • ${money(r.amount)}<small>Added ${esc(r.entry_date)} ${r.due_date?'• Due '+esc(r.due_date):'• Weekly reminder'} • ${esc(r.status)}</small></span><span>${r.status==='pending'?`<button data-uddone="${r.id}">Done</button>`:''} <button class="danger" data-uddel="${r.id}">Delete</button></span></div>`).join('')||'<p class="muted">No udhari records yet.</p>';
  host.querySelectorAll('[data-uddone]').forEach(b=>b.onclick=async()=>{await api('/udhari/'+b.dataset.uddone+'/complete',{method:'POST'});loadUdhari()});
  host.querySelectorAll('[data-uddel]').forEach(b=>b.onclick=async()=>{if(confirm('Delete this udhari record?')){await api('/udhari/'+b.dataset.uddel,{method:'DELETE'});loadUdhari()}});
  const due=rows.filter(r=>{if(r.status!=='pending')return false;if(r.due_date)return r.due_date<=todayISO();const age=Math.floor((Date.now()-new Date(r.entry_date+'T00:00:00').getTime())/86400000);return age>=7&&age%7===0;});
  if(due.length&&'Notification'in window&&Notification.permission==='granted'&&!sessionStorage.getItem('udhari_notice_'+todayISO())){new Notification('Family Hisab • Udhari reminder',{body:due.map(x=>`${x.person_name}: ${money(x.amount)}`).join('\n')});sessionStorage.setItem('udhari_notice_'+todayISO(),'1')}
 }catch(e){if($('udList'))$('udList').textContent=e.message}
}
const origRefresh=window.refresh;
if(typeof origRefresh==='function'){window.refresh=async function(){await origRefresh();if(token)await loadUdhari();const fab=$('joshFab');if(fab)fab.hidden=false;}}
$('deleteFamily')?.addEventListener('click',()=>{$('deletePin').value='';$('deleteError').textContent='';$('deleteModal').hidden=false;});
$('deleteCancel')?.addEventListener('click',()=>{$('deleteModal').hidden=true;});
$('deleteConfirm')?.addEventListener('click',async()=>{
 const pin=$('deletePin').value;if(!pin){$('deleteError').textContent='Creator PIN is required.';return}
 if(!confirm('Final confirmation: permanently erase all family data?'))return;
 try{await api('/families/data',{method:'DELETE',body:JSON.stringify({pin})});localStorage.removeItem('fh_token');token=null;alert('Family data deleted. Create a new account to start again.');location.reload()}catch(e){$('deleteError').textContent=e.message}
});
function addCreatorSettings(){
 if(!family?.is_creator)return;
 const box=$('memberControls');if(!box)return;
 const title=document.createElement('div');title.className='settingsrow';title.innerHTML='<h4>Family settings</h4><button id="renameFamily">Rename family</button>';
 box.prepend(title);
 $('renameFamily').onclick=async()=>{const n=prompt('New family name',family.name);if(!n)return;try{await api('/families/name',{method:'PUT',body:JSON.stringify({name:n})});await refresh()}catch(e){alert(e.message)}};
 box.querySelectorAll('[data-kick]').forEach(b=>{if(b.dataset.extended)return;b.dataset.extended='1';const id=b.dataset.kick;const row=b.closest('.request');const nick=document.createElement('button');nick.textContent='Nickname';nick.onclick=async()=>{const v=prompt('Member nickname');if(v===null)return;try{await api('/families/members/'+id+'/nickname',{method:'PUT',body:JSON.stringify({nickname:v})});alert('Nickname saved')}catch(e){alert(e.message)}};const permanent=document.createElement('button');permanent.textContent='Permanent kick';permanent.className='danger';permanent.onclick=async()=>{if(!confirm('This member will never be allowed to rejoin this family. Continue?'))return;try{await api('/families/members/'+id+'?permanent=true',{method:'DELETE'});await refresh()}catch(e){alert(e.message)}};row?.lastElementChild?.append(nick,permanent)});
}
const origRefresh2=window.refresh;
if(typeof origRefresh2==='function'){window.refresh=async function(){await origRefresh2();addCreatorSettings();await checkPlatformAdmin();if($('joshFab')&&token)$('joshFab').hidden=false;};}
$('joshFab')?.addEventListener('click',()=>{$('joshPanel').hidden=false});
$('joshClose')?.addEventListener('click',()=>{$('joshPanel').hidden=true});
let joshRec=null,joshListening=false,joshAwaiting=false,joshPending=null;
function joshSpeak(t){$('joshStatus').textContent=t;speak(t)}
function categoryFrom(text){
 const t=text.toLowerCase();
 const rules=[
  [/દૂધ|milk|દહીં|curd|dudh|doodh/,'Groceries'],[/શાક|vegetable|ભાજી|ફળ|fruit|shaak|shak/,'Groceries'],[/કરિયાણું|કંસાર|ઘઉં|ચોખા|ખાંડ|grocery|sugar|rice|khand|khaand/,'Groceries'],
  [/બિલ|bill|વીજળી|લાઇટ|electricity|વોટર|પાણી|bijli/,'Bills'],[/બસ|bus|રિક્ષા|rickshaw|પેટ્રોલ|petrol|ડીઝલ|fuel|વાહન|auto|rickshaw/,'Transport'],
  [/ફી|school|શાળા|tuition|શિક્ષણ/,'Education'],[/દવા|medicine|doctor|હોસ્પિટલ|medical/,'Health'],[/ઘર|repair|મરામત/,'Household'],[/મોબાઇલ|mobile|recharge|ઇન્ટરનેટ|internet/,'Utilities']
 ];
 for(const [re,c] of rules)if(re.test(t))return c;return 'Household';
}
function parseMoney(text){let m=text.match(/(\d+(?:[.,]\d{1,2})?)/);return m?Number(m[1].replace(',','.')):0}
async function handleJoshCommand(raw){
 if(joshAwaiting==='command')joshAwaiting=false;
 const t=raw.toLowerCase().trim();
 if(/હા|yes|બરાબર|submit|ok/.test(t)&&joshAwaiting&&joshPending){
  try{await api('/entries',{method:'POST',body:JSON.stringify(joshPending)});joshAwaiting=false;joshPending=null;await refresh();joshSpeak('બરાબર સર, હિસાબ સેવ કરી દીધો છે. બીજું શું કરું?')}catch(e){joshSpeak(e.message)}return;
 }
 if(/ના|નહીં|cancel|રદ/.test(t)&&joshAwaiting){joshAwaiting=false;joshPending=null;joshSpeak('બરાબર, એન્ટ્રી રદ કરી છે. બીજું શું કરું?');return}
 if(/ગુજરાતી|gujarati|language.*gu/.test(t)){setLanguage('gu');joshSpeak('ભાષા ગુજરાતી કરી દીધી.');return}
 if(/english|અંગ્રેજી/.test(t)){setLanguage('en');joshSpeak('Language changed to English.');return}
 if(/ઉધારી|udhari/.test(t)){openPage('udhari');const amt=parseMoney(t);const name=(raw.match(/(?:પાસેથી|from|માટે|to)\s+([\p{L} ]+)/u)||[])[1]?.trim();if(amt&&name){$('udPerson').value=name;$('udAmount').value=amt;$('udDate').value=todayISO();joshSpeak(`${name} પાસેથી ${amt} રૂપિયા લેવાના છે. Add Udhari દબાવીને સેવ કરો.`)}else joshSpeak('ઉધારી પેજ ખોલ્યું છે. વિગતો ભરી શકો છો.');return}
 if(/ખર્ચ|expense|બિલ|પેટ્રોલ|દૂધ|શાક|ખાંડ|sugar|milk|grocery|spent/.test(t)||parseMoney(t)>0){
  const amount=parseMoney(raw);if(!amount){openPage('transactions');joshSpeak('કેટલી રકમનો ખર્ચ છે?');return}
  const desc=raw.replace(/(?:hello\s*josh|હેલો\s*જોશ)/ig,'').replace(/\d+(?:[.,]\d{1,2})?/,'').trim();
  const income=/આવક|કમાયા|salary|income/.test(t);
  joshPending={kind:income?'income':'expense',amount,description:desc||'Voice entry',category:categoryFrom(raw),entry_date:todayISO(),entry_time:new Date().toLocaleTimeString(),method:'josh_voice'};
  joshAwaiting=true;joshSpeak(`${amount} રૂપિયા, ${joshPending.category} કેટેગરીમાં. Submit કરું? હા અથવા ના કહો.`);return;
 }
 if(/આજના|આજ|today|records|રેકોર્ડ|હિસાબ|તારીખ/.test(t)){
  openPage('transactions');
  try{
   const dm=raw.match(/(\d{1,2})[\/-](\d{1,2})[\/-](\d{2,4})/);
   let day=todayISO();
   if(dm){let yy=dm[3].length===2?'20'+dm[3]:dm[3];day=`${yy}-${dm[2].padStart(2,'0')}-${dm[1].padStart(2,'0')}`;}
   const rows=await api('/entries?scope=family&start='+day+'&end='+day);
   $('entries').innerHTML=rows.map(e=>`<div class="entry"><span>${esc(e.description)}<small>${esc(e.entry_date)} • ${esc(e.category)} • ${esc(e.author)}</small></span><b>${e.kind==='income'?'+':'−'}${money(e.amount)}</b></div>`).join('')||'No records for this date';
   joshSpeak(`${day} ના ${rows.length} records બતાવ્યા છે.`);
  }catch(e){joshSpeak(e.message)}return
 }
 if(/સભ્ય|member|family settings|પરિવાર સેટિંગ/.test(t)){openPage('family');joshSpeak('Family settings ખોલ્યું છે.');return}
 if(/report|રિપોર્ટ/.test(t)){openPage('tools');tool('report');joshSpeak('Reports ખોલ્યા છે.');return}
 if(/family|પરિવાર|dashboard|overview|home|ઘર/.test(t)){openPage('dashboard');joshSpeak('Family dashboard ખોલ્યું છે.');return}
 const toolCommands=[[/budget|બજેટ/,'budget','Budget ખોલ્યું છે.'],[/saving goal|goal|બચત લક્ષ્ય/,'goal','Savings goals ખોલ્યા છે.'],[/loan|લોન/,'loan','Loans ખોલ્યા છે.'],[/bill|બિલ રિમાઇન્ડર/,'bill','Bill reminders ખોલ્યા છે.'],[/recurring|વારંવાર/,'recurring','Recurring entries ખોલી છે.'],[/audit|history|લોગ/,'audit','Audit history ખોલ્યો છે.'],[/backup|બેકઅપ/,'backup','Backup ખોલ્યું છે.'],[/voice setting|વોઇસ સેટિંગ/,'voiceSettings','Voice settings ખોલ્યા છે.'],[/family members|સભ્યો/,'members','Family members ખોલ્યા છે.']];
 for(const [re,id,msg] of toolCommands){if(re.test(t)){openPage('tools');tool(id);joshSpeak(msg);return}}
 if(/dark mode|theme|ડાર્ક મોડ/.test(t)){$('theme').click();joshSpeak('Theme બદલી છે.');return}
 try{const d=await api('/ai/insights',{method:'POST',body:JSON.stringify({question:raw})});joshSpeak(d.answer)}catch(_){joshSpeak('હું આ કામ સીધું આ એપમાં કરી શકતો નથી. તમે કહો: ખર્ચ ઉમેરો, આજના records બતાવો, dashboard ખોલો અથવા ઉધારી ઉમેરો.')}
}
function setLanguage(lang){
 document.documentElement.lang=lang;
 const dict={
  en:{'Overview':'Overview','Hisab':'Hisab','Udhari':'Udhari','Tools & Reports':'Tools & Reports','Family & Settings':'Family & Settings','Family Dashboard':'Family Dashboard','Personal Dashboard':'Personal Dashboard','New transaction':'New transaction','Transactions':'Transactions','Add Udhari':'Add Udhari','Rename family':'Rename family'},
  gu:{'Overview':'ઝાંખી','Hisab':'હિસાબ','Udhari':'ઉધારી','Tools & Reports':'ટૂલ્સ અને રિપોર્ટ','Family & Settings':'પરિવાર અને સેટિંગ્સ','Family Dashboard':'પરિવારનો હિસાબ','Personal Dashboard':'વ્યક્તિગત હિસાબ','New transaction':'નવો હિસાબ','Transactions':'હિસાબની યાદી','Add Udhari':'ઉધારી ઉમેરો','Rename family':'પરિવારનું નામ બદલો'}
 };
 document.querySelectorAll('[data-page]').forEach(b=>b.textContent=dict[lang][b.dataset.page==='dashboard'?'Overview':b.dataset.page==='transactions'?'Hisab':b.dataset.page==='udhari'?'Udhari':b.dataset.page==='tools'?'Tools & Reports':'Family & Settings']);
 localStorage.setItem('fh_lang',lang);
}
$('languageToggle')?.addEventListener('click',()=>setLanguage(localStorage.getItem('fh_lang')==='gu'?'en':'gu'));
if(localStorage.getItem('fh_lang'))setLanguage(localStorage.getItem('fh_lang'));
function startJosh(){
 const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!SR){joshSpeak('આ browserમાં voice recognition ઉપલબ્ધ નથી. Chrome desktop અજમાવો.');return}
 if(joshListening)return;
 joshRec=new SR();joshRec.lang=localStorage.getItem('fh_lang')==='en'?'en-IN':'gu-IN';joshRec.continuous=true;joshRec.interimResults=false;joshListening=true;
 $('joshStatus').textContent='Listening for “Hello Josh”…';
 joshRec.onresult=async ev=>{
  for(let i=ev.resultIndex;i<ev.results.length;i++){if(!ev.results[i].isFinal)continue;const said=ev.results[i][0].transcript.trim();const low=said.toLowerCase();
   if(joshAwaiting){await handleJoshCommand(said);continue}
   if(/hello\s*josh|હેલો\s*જોશ|હેલ્લો\s*જોશ/i.test(low)){const cmd=said.replace(/hello\s*josh|હેલો\s*જોશ|હેલ્લો\s*જોશ/ig,'').trim();joshSpeak('Hello sir, આજે તમારી શું મદદ કરી શકું?');if(cmd)await handleJoshCommand(cmd);else joshAwaiting='command';}
   else if(joshAwaiting==='command'){joshAwaiting=false;await handleJoshCommand(said)}
  }
 };
 joshRec.onerror=e=>{$('joshStatus').textContent='Voice error: '+e.error};
 joshRec.onend=()=>{if(joshListening){try{joshRec.start()}catch(_){}}};
 try{joshRec.start()}catch(e){joshListening=false;joshSpeak('Microphone શરૂ થઈ શક્યો નહીં.')}
}
$('joshStart')?.addEventListener('click',startJosh);
$('joshStop')?.addEventListener('click',()=>{joshListening=false;joshRec?.stop();joshSpeak('Josh બંધ છે.')});
// Voice expense: parse category and wait for a spoken yes/no before saving.
$('voice')?.addEventListener('click',()=>{
 const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!SR){alert('Chromeમાં Speech Recognition અજમાવો.');return}
 const r=new SR();r.lang=me?.voice?.language||'gu-IN';r.interimResults=false;
 r.onresult=e=>{const said=e.results[0][0].transcript;const amount=parseMoney(said);if(amount)$('amount').value=amount;$('desc').value=said.replace(/\d+(?:[.,]\d{1,2})?/,'').trim();$('cat').value=categoryFrom(said);kind=/આવક|કમાયા|salary|income/.test(said.toLowerCase())?'income':'expense';document.querySelectorAll('[data-kind]').forEach(b=>b.classList.toggle('active',b.dataset.kind===kind));const payload={kind,amount:Number($('amount').value),description:$('desc').value||'Voice entry',category:$('cat').value,entry_date:$('date').value||todayISO(),entry_time:new Date().toLocaleTimeString(),method:'voice'};joshPending=payload;joshAwaiting=true;speak(`${payload.amount} રૂપિયા, ${payload.category}. Submit કરું? હા અથવા ના કહો.`);$('voiceStatus').textContent='Voice entry ready. Say હા / ના after Josh listening is started, or use Save.';};
 r.onerror=e=>$('voiceStatus').textContent='Voice error: '+e.error;r.start();
});

// Route voice-entry through the same Josh confirmation flow (one microphone listener).
$('voice').onclick=()=>{if(!joshListening)startJosh();joshAwaiting='command';joshSpeak('બોલો સર, કેટલો ખર્ચ થયો અને શેના માટે?');};

// Platform creator-only account maintenance. Backend verifies the configured creator phone and PIN.
const adminBtn=document.createElement('button');adminBtn.id='platformAdmin';adminBtn.className='ghost';adminBtn.textContent='Platform Creator: update account';
adminBtn.hidden=true;
async function checkPlatformAdmin(){try{const a=await api('/creator-admin/access');adminBtn.hidden=!a.allowed}catch(_){adminBtn.hidden=true}}
adminBtn.onclick=async()=>{
 const phone=prompt('Target member mobile number');if(!phone)return;
 const admin_pin=prompt('Platform creator admin PIN');if(!admin_pin)return;
 try{
  const target=await api('/creator-admin/find',{method:'POST',body:JSON.stringify({phone,admin_pin})});
  const name=prompt('New name (leave blank to keep unchanged)',target.name);
  const newPhone=prompt('New mobile number (leave blank to keep unchanged)',target.phone);
  const pin=prompt('New member PIN (leave blank to keep unchanged)');
  await api('/creator-admin/member',{method:'PUT',body:JSON.stringify({admin_pin,user_id:target.user_id,name:name||null,phone:newPhone||null,pin:pin||null})});
  alert('Account updated. The member must sign in with the new details.');
 }catch(e){alert(e.message)}
};
const settingsBox=$('memberSettings');if(settingsBox)settingsBox.append(adminBtn);

// Translate the core interface text nodes as well as navigation labels.
const translations={
 'Family Dashboard':'પરિવારનો હિસાબ','Personal Dashboard':'વ્યક્તિગત હિસાબ','Family Income':'પરિવારની આવક','Family Expense':'પરિવારનો ખર્ચ','Family Savings':'પરિવારની બચત','My Income':'મારી આવક','My Expense':'મારો ખર્ચ','My Balance':'મારું બેલેન્સ','New transaction':'નવો વ્યવહાર','Expense':'ખર્ચ','Income':'આવક','Amount ₹':'રકમ ₹','Description / વસ્તુ':'વિગત / વસ્તુ','Category (auto detected by voice)':'કેટેગરી (વોઇસથી આપમેળે)','Review & Save':'ચકાસો અને સેવ કરો','Speak expense':'ખર્ચ બોલો','Receipt OCR':'બિલ સ્કેન કરો','Personal':'વ્યક્તિગત','Family list':'પરિવારની યાદી','Transactions':'વ્યવહારો','Add Udhari':'ઉધારી ઉમેરો','Person name':'વ્યક્તિનું નામ','Return date (optional)':'પરત કરવાની તારીખ (વૈકલ્પિક)','Note (optional)':'નોંધ (વૈકલ્પિક)','Delete family data':'પરિવારનો ડેટા ડિલીટ કરો','Join family':'પરિવારમાં જોડાઓ','Invite code:':'ઇન્વાઇટ કોડ:','Login':'લોગિન','Create account':'એકાઉન્ટ બનાવો','Continue':'આગળ વધો','Lock':'લોક','Logout':'લોગઆઉટ'
};
function translateCore(lang){
 const map=lang==='gu'?translations:Object.fromEntries(Object.entries(translations).map(([en,gu])=>[gu,en]));
 const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
 while((n=walker.nextNode())){const raw=n.nodeValue.trim();if(map[raw])n.nodeValue=n.nodeValue.replace(raw,map[raw]);}
 document.querySelectorAll('input[placeholder]').forEach(el=>{if(map[el.placeholder])el.placeholder=map[el.placeholder]});
}
const originalSetLanguage=setLanguage;
setLanguage=function(lang){translateCore(lang);originalSetLanguage(lang);};
if(localStorage.getItem('fh_lang')==='gu')translateCore('gu');
const langObserver=new MutationObserver(()=>{const lang=localStorage.getItem('fh_lang')||'en';if(lang==='gu')translateCore('gu');});
langObserver.observe(document.body,{childList:true,subtree:true});

let deferredInstall=null;
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();deferredInstall=e;$('installApp').hidden=false;});
$('installApp')?.addEventListener('click',async()=>{if(!deferredInstall){joshSpeak('Chrome menuમાંથી Install app અથવા Add to Home Screen પસંદ કરો.');return}deferredInstall.prompt();await deferredInstall.userChoice;deferredInstall=null;$('installApp').hidden=true;});
