'use strict';
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=x=>x==null?'—':Number(x).toLocaleString('ru-RU');
const dt=t=>t?new Date(t*1000).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'}):'—';
const paths={
 shield:'M12 2.5 4 5.7v5.5c0 4.7 3.8 8.3 8 10.3 4.2-2 8-5.6 8-10.3V5.7L12 2.5ZM12 8v4m0 3v.2',
 send:'M21 3 3 10l7 3 3 7 8-17ZM10 13l11-10',
 arrow:'M5 19 19 5M6 5h13v13',next:'m9 5 7 7-7 7',prev:'m15 5-7 7 7 7',
 close:'M5 5l14 14M19 5 5 19',clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l4 2',
 tune:'M3 7h3m4 0h11M6 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0ZM3 17h11m4 0h3m-7 0a2 2 0 1 0 4 0 2 2 0 1 0-4 0Z',
 db:'M3 6a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0M3 6v12a9 3.5 0 0 0 18 0V6M3 12a9 3.5 0 0 0 18 0',
 search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0ZM16 16l5 5',
 people:'M15 20v-1a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v1M12 7.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0ZM16 4a3.5 3.5 0 0 1 0 7m1 3a5 5 0 0 1 5 5v1',
 download:'M4 16v4h16v-4M12 3v12m-5-5 5 5 5-5',
 text:'M4 4h16v16H4ZM8 9h8m-8 5h5',sort:'m7 9 5 5 5-5'
};
const icon=n=>'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[n]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(x=>x.outerHTML=icon(x.dataset.icon));
const labels={idle:'Ожидание',running:'Идёт поиск',paused:'Пауза',stopped:'Остановлен',waiting:'Пауза Telegram',done:'Завершён'};
const groups={all:'Все',candidates:'Кандидаты',ok:'Подходят',near:'Почти подходят',review:'На проверке',reject:'Исключены'};
const sections={
 search:['Поиск каналов','По темам, публикациям и похожим каналам Telegram'],
 results:['Результаты','Текущая выборка по сохранённым каналам'],
 base:['База каналов','Все сохранённые карточки, включая отклонённые'],
 history:['История','Запуски, параметры и события поиска'],
 settings:['Настройки','Подключение аккаунта и локальная база']
};
const columns={title:'Канал',score:'Балл',subs:'Подписчики',reach:'Охват',er:'ER, %',week:'За 7 дн.',status:'Статус'};
const statuses=['избранное','написал','ответил','договорились','отказ'];
let key=location.hash.slice(1);
try{if(key){sessionStorage.setItem('atlas-tab',key);history.replaceState(null,'',location.pathname)}else key=sessionStorage.getItem('atlas-tab')||''}catch{}
let f,init,current='search',snap={job:{state:'idle'}},lastLog=0,seenJob=0,jobId=0,group='all',
 pageNo=1,pageResult=null,sort='score',desc=true,requestId=0,saveTimer,searchTimer,toastTimer,loginStep='idle';
let writeChain=Promise.resolve(),saveVersion=0,invalidDraft=false;
const isList=()=>current==='results'||current==='base';
const joined=x=>x.join(', ');

const groupTag=x=>'<span class="group '+x+'">'+esc(groups[x])+'</span>';
const dl=items=>'<dl>'+items.map(([a,b])=>'<dt>'+esc(a)+'</dt><dd>'+esc(b)+'</dd>').join('')+'</dl>';
const options=(items,selected='',blank='Без статуса')=>['',...items].map(x=>'<option value="'+esc(x)+'" '+(x===selected?'selected':'')+'>'+esc(x||blank)+'</option>').join('');
const action=(id,fn)=>$(id).onclick=()=>run(fn);
async function run(fn){
 try{await fn()}catch(err){show(err.message||'Не удалось выполнить действие.',true)}
}
function show(message,err=false){
 clearTimeout(toastTimer);
 if($('drawer').open){
  let x=$('dialogMessage');
  if(x){x.textContent=message;x.scrollIntoView({block:'nearest'});return}
 }
 $('toast').hidden=false;$('toast').textContent=message;
 toastTimer=setTimeout(()=>$('toast').hidden=true,err?6500:3500);
}
async function api(url,data,binary=false){
 let r;
 try{r=await fetch('/api/'+url,{method:data?'POST':'GET',headers:{'X-Atlas':key,'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined})}
 catch{throw Error('Сервер недоступен. Проверьте окно приложения.')}
 if(!r.ok){
  const body=await r.json().catch(()=>({}));
  if(body.fields)AtlasForm.serverErrors(body.fields);
  throw Error(body.detail||'Не удалось выполнить запрос. Повторите ещё раз.')
 }
 return binary?r.blob():r.json()
}
function modal(title,html){
 $('dialogTitle').textContent=title;
 $('dialogBody').innerHTML=html+'<p class="warning" id="dialogMessage" role="alert"></p>';
 if(!$('drawer').open)$('drawer').showModal();
 $('drawer').scrollTop=0
}
const close=()=>$('drawer').close();
action('close',close);
action('restrictionsHelp',()=>modal('Ограничения отбора',$('restrictionsInfo').innerHTML));
$('drawer').addEventListener('click',e=>{if(e.target===$('drawer')&&e.clientX<$('drawer').getBoundingClientRect().left)close()});
function displayProfile(){
 for(const name of ['keywords','phrases','seeds'])$(name).value=f[name].join(', ');
 $('match_all').checked=f.match_all;
 invalidDraft=!AtlasForm.readSearch();
 renderSummary()
}
function renderSummary(){
 $('summary').innerHTML='<span>'+icon('people')+fmt(f.subs_min)+'–'+fmt(f.subs_max)+' подписчиков</span><span>'+icon('clock')+'До '+f.max_inactive_days+' дн. без постов</span><span>'+icon('text')+'От '+f.min_week+' постов в неделю</span>';
 if(snap.job.state==='idle')$('limitInfo').textContent='Лимит проверок · '+fmt(f.max_check);
}
function save(value){
 clearTimeout(saveTimer);
 const copy=structuredClone(value),version=++saveVersion;
 const report=msg=>{if(version===saveVersion)$('autosave').textContent=msg};
 report('Сохранение…');
 writeChain=writeChain.catch(()=>{}).then(async()=>{
  try{
   const result=await api('profile',copy);
   report(invalidDraft?'Черновик поиска не сохранён':'Настройки сохранены');
   return result
  }catch(e){report('Не удалось сохранить');throw e}
 });
 return writeChain
}
function readQuery(focus=false){
 if(!f)return false;
 const values=AtlasForm.readSearch(focus);
 invalidDraft=!values;
 if(invalidDraft){
  $('autosave').textContent='Черновик поиска не сохранён';
  return false
 }
 Object.assign(f,values);
 return true
}
function editQuery(){
 clearTimeout(saveTimer);
 saveVersion++;
 if(!readQuery())return;
 $('autosave').textContent='Изменения…';
 saveTimer=setTimeout(()=>run(()=>save(f)),550)
}
for(const k of ['keywords','seeds','phrases','match_all'])$(k).oninput=editQuery;
async function go(name,job=0){
 if(!f)return;
 if(current==='search'&&name!=='search'){
  if(readQuery())await save(f);
  else show('Используются последние корректные настройки. Черновик остался на вкладке поиска.')
 }
 current=name;jobId=job;group=name==='results'?'candidates':'all';pageNo=1;requestId++;
 $('q').value='';$('statusFilter').value='';
 document.title='Atlas — '+sections[name][0];
 $('pageTitle').textContent=sections[name][0];$('subtitle').textContent=sections[name][1];
 document.querySelectorAll('nav button').forEach(b=>{if(b.dataset.go===name)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
 document.querySelectorAll('.view').forEach(x=>x.hidden=x.id!==(isList()?'list':name)+'Page');
 $('pageTitle').focus({preventScroll:true});window.scrollTo(0,0);
 if(isList()){pageResult=null;$('grid').innerHTML='<div class="empty">Считаем совпадения…</div>';await draw()}
 if(name==='history')await historyList();
 if(name==='settings')authUI();
}
document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>run(()=>go(b.dataset.go)));
action('local',()=>{if(readQuery(true))return go('results')});
const numeric={
 subs_min:'Подписчики от',subs_max:'Подписчики до',max_inactive_days:'Дней без постов, до',min_week:'Постов за 7 дней, от',
 min_reach:'Охват от',min_score:'Балл от (0–100)',min_er:'ER от, %',max_er:'ER до, % (0 — без лимита)',
 min_personal:'Личных постов от, %',max_ad_share:'Рекламных постов до, %',want:'Цель по кандидатам',max_check:'Лимит проверок'
};
const flags={ru_only:'Преимущественно русский текст',need_chat:'Только с публичным чатом',require_ad_signal:'Указаны условия сотрудничества',skip_checked:'Использовать данные, обновлённые за сутки'};
function filters(values=f){
 const nums=Object.entries(numeric).map(([k,l])=>'<label class="field">'+l+'<input id="n_'+k+'" type="number" step="'+(k.endsWith('_er')?.1:1)+'" min="0" required value="'+values[k]+'"></label>');
 const checks=Object.entries(flags).map(([k,l])=>'<label class="check"><input type="checkbox" id="n_'+k+'" '+(values[k]?'checked':'')+'>'+l+'</label>').join('');
 modal('Фильтры','<form id="filterForm"><h3>Аудитория и активность</h3><div class="pair">'+nums.slice(0,10).join('')+'</div>'+
 '<p>Охват — медиана просмотров до 10 последних постов старше суток. ER — её доля от числа подписчиков.</p>'+checks+
 '<h3>Исключения</h3><label class="field">В названии, описании и публикациях<textarea rows="3" id="sw">'+esc(joined(values.stopwords))+'</textarea></label>'+
 '<label class="field">Только в названии и описании<textarea rows="3" id="swh">'+esc(joined(values.stopwords_head))+'</textarea></label>'+
 '<p>Разделяйте слова запятой. Звёздочка заменяет окончание, например «магазин*». Одного совпадения со стоп-словом достаточно для исключения.</p>'+
 '<h3>Ограничения поиска</h3><div class="pair">'+nums.slice(10).join('')+'</div>'+
 '<p>Школьные каналы и отказ от рекламы исключаются всегда. Для допуска площадки нужна независимая проверка ограничения 18+.</p>'+
 '<div class="fixed actions"><button class="black" type="submit">Применить</button><button type="button" class="outline" id="reset">Сбросить</button></div></form>');
 AtlasForm.drawer();
 action('reset',()=>filters(init.defaults));
 $('filterForm').onsubmit=e=>{e.preventDefault();run(async()=>{
  const checked=AtlasForm.readFilters(true);
  if(!checked)return;
  const next={...f,...checked};
  for(const k in flags)next[k]=$('n_'+k).checked;
  f=await save(next);close();renderSummary();pageNo=1;
  if(isList())await draw();
  show(snap.job.state==='running'?'Изменения применены к базе. Текущий запуск сохранит свои параметры.':'Фильтры применены.')
 })}
}
document.querySelectorAll('[data-do="filters"]').forEach(b=>b.onclick=()=>filters());
action('relax',async()=>{
 const p=await api('preview',f);
 const changes=Object.entries(numeric).filter(([k])=>p.profile[k]!==f[k]).map(([k,l])=>[l,fmt(f[k])+' → '+fmt(p.profile[k])]);
 modal('Ослабить фильтры','<p>Предпросмотр по всей базе. Тема, стоп-слова и требование 18+ сохраняются.</p>'+
 dl([['Проходят по метрикам',p.before.candidates+' → '+p.after.candidates],['Допущены к размещению',p.before.accepted+' → '+p.after.accepted]])+
 '<h3>Что изменится</h3>'+dl(changes)+'<div class="actions"><button id="acceptRelax" class="black">Применить</button><button id="cancelRelax" class="outline">Отмена</button></div>');
 action('cancelRelax',close);action('acceptRelax',async()=>{f=await save(p.profile);renderSummary();close();pageNo=1;await draw()})
});
function query(){
 return {profile:f,q:$('q').value,status:$('statusFilter').value,job:jobId,group,page:pageNo,size:30,sort,descending:desc}
}
async function draw(){
 const id=++requestId;
 const data=await api('list',query());
 if(id!==requestId||!isList())return;
 pageResult=data;pageNo=data.page;
 $('groupTabs').innerHTML=Object.entries(groups).filter(([v])=>v!==(current==='base'?'candidates':'all')).map(([v,label])=>'<button class="plain '+(v===group?'selected':'')+'" aria-pressed="'+(v===group)+'" data-group="'+v+'">'+label+' <b>'+fmt(data.counts[v]||0)+'</b></button>').join('');
 $('groupTabs').querySelectorAll('button').forEach(b=>b.onclick=()=>run(()=>{group=b.dataset.group;pageNo=1;return draw()}));
 $('applied').innerHTML='<span>'+esc((f.keywords.concat(f.phrases).join(', ')||'Все темы').slice(0,100))+' · '+fmt(f.subs_min)+'–'+fmt(f.subs_max)+' подписчиков'+(jobId?' · Запуск №'+jobId:'')+'</span><button class="plain" id="editTopic">Изменить тему</button>'+
 (jobId?'<button class="plain" id="clearJob">Вся база</button>':'')+
 '<select class="mobileSort" aria-label="Сортировка" id="mobileSort">'+Object.entries(columns).map(([k,l])=>'<option value="'+k+'" '+(sort===k?'selected':'')+'>'+l+'</option>').join('')+'</select>';
 action('editTopic',async()=>{await go('search');$('keywords').focus()});
 if(jobId)action('clearJob',()=>go('base'));
 $('mobileSort').onchange=e=>run(()=>{sort=e.target.value;desc=sort!=='title';pageNo=1;return draw()});
 const head=Object.entries(columns).map(([k,label])=>'<th scope="col" '+(sort===k?'aria-sort="'+(desc?'descending':'ascending')+'"':'')+'><button class="plain" data-sort="'+k+'">'+label+(sort===k?icon('sort'):'')+'</button></th>').join('');
 const rows=data.rows.map((r,i)=>{
  const t=(k,val)=>'<td data-col="'+columns[k]+'">'+esc(val)+'</td>';
  return '<tr data-row="'+i+'"><td><button class="channel plain"><strong>'+esc(r.title)+'</strong><span class="sub">@'+esc(r.username)+'</span></button></td>'+
    t('score',r.score)+t('subs',fmt(r.subs))+t('reach',fmt(r.reach))+t('er',fmt(r.er))+t('week',fmt(r.week))+t('status',r.status||'—')+'<td>'+groupTag(r.group)+'</td></tr>'
 }).join('');
 const empty=group==='ok'?'Нет допущенных площадок. Проверьте раздел «На проверке». Для добавления площадки в подборку требуется подтверждённое ограничение доступа 18+.':
 group==='near'?'Сюда попадают площадки, которым не хватило показателей активности или охвата.':'Измените тему, строку поиска или параметры отбора.';
 $('grid').innerHTML=rows?'<table><thead><tr>'+head+'<th scope="col">Отбор</th></tr></thead><tbody>'+rows+'</tbody></table>':
 '<div class="empty"><h2>Нет совпадений</h2><p>'+empty+'</p><button class="outline" id="allRows">Показать все</button></div>';
 if(!rows)action('allRows',()=>go('base'));
 $('grid').querySelectorAll('[data-sort]').forEach(b=>b.onclick=()=>run(()=>{
   const k=b.dataset.sort;desc=k===sort?!desc:k!=='title';sort=k;pageNo=1;return draw()
 }));
 $('grid').querySelectorAll('[data-row]').forEach(b=>b.onclick=()=>detail(data.rows[+b.dataset.row]));
 const n=data.total;
 $('range').textContent=(n?((pageNo-1)*30+1)+'–'+Math.min(n,pageNo*30)+' из ':'')+fmt(n);
 $('pageNo').textContent=pageNo+' / '+Math.max(1,Math.ceil(n/30));
 $('prev').disabled=pageNo<=1;$('next').disabled=pageNo*30>=n;
 $('export').disabled=!data.eligible;
 $('export').innerHTML=icon('download')+'Excel · '+fmt(data.eligible);
 $('export').title='Скачать подтверждённые каналы по текущим фильтрам со всех страниц';
 $('reasons').innerHTML=data.reasons.length?dl(data.reasons):'<p>Причин отказа в этой выборке нет.</p>'
}
function detail(r){
 const name=esc(r.username);
 const evidence=r.blocked?'':(
 '<h3>Ограничение доступа 18+</h3><p>Возраст автора и отметка «18+» в описании не подтверждают состав аудитории. Укажите проверенное условие, которое ограничивает доступ к размещению. Без него площадка останется вне выгрузки.</p>'+
 (r.verified?'<p>Проверено · '+esc(r.proof)+'</p><button class="outline small" id="revoke">Снять подтверждение</button>':
 '<label class="field">Основание проверки без личных данных<textarea id="proof" maxlength="250" rows="2" placeholder="Источник и способ ограничения доступа"></textarea></label>'+
 '<label class="check"><input type="checkbox" id="verifiedByUser">Я проверил ограничение доступа 18+ для размещения</label><div class="actions"><button id="confirmAge" class="outline small">Подтвердить на 30 дней</button></div>'));
 modal('Карточка канала','<h3>'+esc(r.title)+'</h3><div class="context">'+
  (r.blocked?'':('<a rel="noopener noreferrer" target="_blank" href="https://t.me/'+encodeURIComponent(r.username)+'">@'+name+' '+icon('arrow')+'</a>'))+
  groupTag(r.group)+'</div><p>'+esc(r.source)+' · '+esc(r.fetched||'Нет даты')+(r.archived?' · Архивная карточка':'')+'</p>'+
  '<h3>Результат проверки</h3>'+(r.reasons.length?'<ul>'+r.reasons.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>':'<p>Все выбранные условия выполнены.</p>')+
  (r.matched.length?'<p>Совпадения · '+esc(joined(r.matched))+'</p>':'')+
  dl([['Балл',r.score+' / 100'],['Подписчики',fmt(r.subs)],['Медианный охват',fmt(r.reach)],['ER',fmt(r.er)+'%'],['Постов за 7 дней',fmt(r.week)],['Дней без постов',fmt(r.days)],['Личные публикации',fmt(r.personal)+'%'],['Признаки рекламы',fmt(r.ads)+'%']])+
  (r.contact?'<p>Открытый контакт для сотрудничества · '+esc(r.contact)+'</p>':'')+
  '<label class="field">Статус<select id="mark">'+options(statuses,r.status)+'</select></label>'+
  evidence+(r.blocked?'':'<div class="actions"><button id="refreshOne" class="black">Обновить из Telegram</button></div>'));
 async function patch(data){
  await api('channel',{id:r.id,...data});await draw();return pageResult.rows.find(x=>x.id===r.id)
 }
 $('mark').onchange=()=>run(async()=>{await patch({status:$('mark').value});$('dialogMessage').textContent='Статус сохранён.'});
 if($('confirmAge'))action('confirmAge',async()=>{
   if(!$('verifiedByUser').checked||$('proof').value.trim().length<12)throw Error('Опишите основание (от 12 символов) и подтвердите проверку.');
   await patch({proof:$('proof').value});close();show('Подтверждение сохранено. Выборка пересчитана.')
 });
 if($('revoke'))action('revoke',async()=>{await patch({proof:''});close()});
 if($('refreshOne'))action('refreshOne',async()=>{close();await doJob('refresh',r.id)})
}
$('q').oninput=()=>{clearTimeout(searchTimer);pageNo=1;searchTimer=setTimeout(()=>run(draw),200)};
$('statusFilter').onchange=()=>run(()=>{pageNo=1;return draw()});
action('prev',()=>{pageNo--;return draw()});action('next',()=>{pageNo++;return draw()});
action('export',async()=>{
 const blob=await api('export',query(),true);
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='Atlas-'+new Date().toISOString().slice(0,10)+'.xlsx';a.click();
 setTimeout(()=>URL.revokeObjectURL(a.href),10000)
});
async function historyList(){
 const items=await api('history');
 $('history').innerHTML=items.map(x=>'<button class="listRow" data-job="'+x.id+'"><span>№ '+x.id+' · '+esc(JSON.parse(x.keywords||'[]').join(', ')||'Поиск каналов')+'<small class="muted">'+dt(x.created)+'</small></span><span>'+fmt(x.checked)+' проверено</span><span>'+esc(labels[x.state])+'</span>'+icon('next')+'</button>').join('')||
 '<div class="empty"><h2>Запусков пока нет</h2><p>Новые поиски в Telegram появятся здесь. Пересчёт базы не создаёт запуск.</p><button id="toSearch" class="black">К поиску</button></div>';
 if($('toSearch'))action('toSearch',()=>go('search'));
 $('history').querySelectorAll('button[data-job]').forEach((b,i)=>b.onclick=()=>run(async()=>{
  const j=items[i], x=await api('history/'+j.id);
  modal('Запуск №'+j.id,'<h3>'+dt(j.created)+'</h3><p>'+esc(j.reason||labels[j.state])+'</p>'+
   dl([['Проверено',j.checked],['Кандидатов',j.added],['Пропущено',j.errors],['Темы',joined(x.profile.keywords)||'—'],['Фразы',joined(x.profile.phrases)||'—']])+
   '<div class="actions"><button id="jobList" class="black">Открыть каналы</button><button id="reuse" class="outline">Повторить параметры</button></div>'+
   '<p>Каналы из этого запуска с текущими метриками и фильтрами.</p><h3>Журнал</h3><div class="dialogLog">'+x.events.map(z=>esc(dt(z.ts)+'  '+z.msg)).join('\n')+'</div>');
  action('jobList',async()=>{close();await go('results',j.id)});
  action('reuse',async()=>{f=await save(x.profile);displayProfile();close();await go('search')})
 }))
}
let changing=false,polling=false;
async function doJob(what,id=0){
 if(changing)return;
 if(what==='start'&&!readQuery(true))return;
 if(!snap.connected&&['start','resume','refresh'].includes(what)){
  await go('settings');show('Подключите Telegram. Параметры поиска сохранены.');return
 }
 changing=true;
 try{
  const profile=what==='start'?await save(f):f;
  await api('job',{action:what,profile,id:id||snap.job.id||0});
  if(what==='refresh')await go('search');
  if(what==='start'||what==='refresh'){lastLog=0;$('events').textContent=''}
  await poll(true)
 }finally{changing=false}
}
action('start',()=>doJob('start'));
action('jobResults',()=>go('results',snap.job.id));
action('pause',()=>doJob(snap.job.state==='running'?'pause':'resume'));
action('stop',async()=>{if(confirm('Завершить поиск? Обработанные каналы сохранятся. Для продолжения позже выберите паузу.'))await doJob('stop')});
async function poll(force=false){
 if(polling&&!force)return;
 polling=true;
 try{
  let next=await api('state?since='+lastLog);
  if(!init)return;
  const j=next.job, s=j.state, busy=['running','paused','waiting'].includes(s);
  const updated=next.revision!==snap.revision;
  const authChanged=next.connected!==snap.connected||next.saved!==snap.saved;
  if(seenJob!==j.id){$('events').textContent='';seenJob=j.id}
  snap=next;
  $('state').textContent=labels[s];$('state').dataset.state=s;
  $('checked').textContent=fmt(j.checked||0);$('candidates').textContent=fmt(j.added||0);$('pending').textContent=fmt(busy?j.pending||0:0);
  const progress=s==='done'?100:Math.min(100,Math.round(100*(j.checked||0)/(j.limit||1)));
  $('progress').value=progress;$('percent').textContent=progress+'%';
  $('limitInfo').textContent='Лимит проверок · '+fmt(j.limit||f.max_check);
  $('start').disabled=busy||next.wait>0;$('jobButtons').hidden=!busy;
  $('jobResults').hidden=!j.checked;
  $('pause').disabled=next.wait>0&&s!=='running';
  $('pause').textContent=s==='running'?'Пауза':'Продолжить';
  $('feedback').textContent=next.wait>0?'Пауза Telegram. Ожидание ещё '+next.wait+' с.':
   (s==='idle'?(next.connected?'Можно запускать поиск':'Доступен локальный поиск'):j.reason||'Проверяем публичные каналы');
  if(s==='idle')$('events').textContent=next.connected?'Новые каналы и прогресс будут сохранены автоматически.':'Проверьте тему в базе без подключения. Для поиска новых каналов войдите в Telegram.';
  else if(next.events.length){
   lastLog=next.events[next.events.length-1].seq;
   const box=$('events');const chunks=next.events.map(x=>new Date(x.ts*1000).toLocaleTimeString('ru-RU')+'  '+x.msg);
   box.textContent=[...box.textContent.split('\n'),...chunks].filter(Boolean).slice(-20).join('\n');box.scrollTop=box.scrollHeight
  }
  $('account').classList.toggle('on',next.connected);$('account').querySelector('span').textContent=next.connected?'Подключено':'Вход в Telegram';
  $('baseCount').textContent='Каналов в базе · '+fmt(next.counts.cards);
  $('baseDesc').textContent='Уникальных ID · '+fmt(next.counts.total)+'    /    Статусов · '+fmt(next.counts.statuses);
  $('storageInfo').innerHTML=dl([['База', 'SQLite'],['Карточек',fmt(next.counts.cards)],['ID без карточек',fmt(next.counts.total-next.counts.cards)],['Сохранено статусов',fmt(next.counts.statuses)],['Импорт',dt(init.migration?.imported)]]);
  if(authChanged&&current==='settings')authUI();
  if(updated&&isList()&&!$('drawer').open)await draw();
  $('offline').hidden=true
 }finally{polling=false}
}
function authUI(){
 const connected=snap.connected;
 $('authText').textContent=connected?'Аккаунт подключён. Можно вернуться к поиску.':
  snap.saved?'Доступен зашифрованный сеанс Windows. Подключение только по кнопке.':'Ключи приложения доступны в разделе API development tools на my.telegram.org. Новый вход не затронет прежнюю сессию.';
 $('loginForm').hidden=connected||snap.saved;
 $('credentials').hidden=loginStep!=='idle';
 $('rememberLabel').hidden=!init.windows;
 $('codeField').hidden=loginStep!=='code';
 $('passwordField').hidden=loginStep!=='password';
 $('loginButton').textContent=loginStep==='idle'?'Войти':'Подтвердить';
 $('again').hidden=loginStep==='idle';$('restore').hidden=connected||!snap.saved;
 $('disconnect').hidden=!connected;$('forget').hidden=!snap.saved;
}
async function auth(type){
 $('authMessage').textContent='Подождите…';$('loginButton').disabled=true;
 try{
  let d={action:type};
  if(type==='connect')Object.assign(d,{api_id:Number($('apiId').value),api_hash:$('apiHash').value.trim(),phone:$('phone').value.trim(),remember:$('remember').checked});
  if(type==='code')d.code=$('code').value.trim();
  if(type==='password')d.password=$('password').value;
  const r=await api('account',d);
  loginStep=r.step==='ready'?'idle':r.step;
  if(loginStep!=='idle'||r.step==='ready'){for(const k of ['apiId','apiHash','phone'])$(k).value=''}
  $('authMessage').textContent=({ready:'Вход выполнен.',code:'Введите код из Telegram.',password:'Введите пароль двухэтапной проверки.',idle:'Сеанс отключён.'})[r.step];
  await poll(true);authUI()
 }catch(e){$('authMessage').textContent=e.message}
 finally{$('code').value='';$('password').value='';$('apiHash').value='';$('loginButton').disabled=false}
}
$('loginForm').onsubmit=e=>{e.preventDefault();run(()=>auth(loginStep==='idle'?'connect':loginStep))};
action('again',()=>{loginStep='idle';$('authMessage').textContent='';authUI()});
for(const k of ['restore','disconnect','forget'])action(k,()=>{if(k!=='forget'||confirm('Удалить локальную копию нового сеанса?'))return auth(k)});
function offline(e){$('offline').textContent=e.message;$('offline').hidden=false}
async function boot(){
 try{
  init=await api('bootstrap');AtlasForm.setup(init);f=init.profile;displayProfile();
  $('statusFilter').innerHTML=options([...new Set([...statuses,...init.statuses])],'','Все статусы');
  await poll();
  const loop=async()=>{try{await poll()}catch(e){offline(e)}finally{setTimeout(loop,['running','waiting'].includes(snap.job.state)?1600:7000)}};
  setTimeout(loop,4000)
 }catch(e){offline(e)}
}
boot();
