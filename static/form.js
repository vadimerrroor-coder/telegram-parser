/* Inline feedback for both the search screen and the filter drawer.
   The server validates the same values independently. */
const AtlasForm = (() => {
  const node = id => document.getElementById(id);
  const search = ['keywords','phrases','seeds'];
  const exclusions = ['stopwords','stopwords_head'];
  const input = k => node(({stopwords:'sw',stopwords_head:'swh'})[k] || (search.includes(k)?k:'n_'+k));
  // Existing open v5 sessions can serve the new static files before the next restart.
  const legacy = {
    keywords:{maxItems:50}, phrases:{maxItems:35}, seeds:{maxItems:30},
    stopwords:{maxItems:200}, stopwords_head:{maxItems:200},
    subs_min:[0,500000000], subs_max:[1,500000000], min_reach:[0,500000000],
    min_er:[0,10000],max_er:[0,10000],min_personal:[0,100],max_inactive_days:[1,3650],
    min_week:[0,30],max_ad_share:[0,100],min_score:[0,100],want:[1,1000],max_check:[1,2000]
  };
  let limits=legacy, maxLength=120;
  const cleaned = value => value.trim().replace(/\s+/g,' ');
  const normalized = value => value.toLowerCase().replace(/ё/g,'е');

  function dedupeKeywords(event){
    // A word being typed may still be a prefix of a different word.
    if(event.isComposing)return;
    if(event.type==='input' && !['insertFromPaste','insertFromDrop','insertLineBreak','insertParagraph'].includes(event.inputType)
        && !/[,;\r\n]/.test(event.data||''))return;
    const el=event.currentTarget, seen=new Set(), source=el.value;
    const {selectionStart:start,selectionEnd:end,selectionDirection,scrollTop}=el;
    let left=start,right=end;
    // Keep the first spelling, separators and cursor position, even for a paste in the middle.
    const result=source.replace(/([,;\n]*)([^,;\n]*)/g,(part,separator,word,offset)=>{
      const key=normalized(cleaned(word));
      if(!key)return part;
      if(!seen.has(key)){seen.add(key);return part}
      left-=Math.min(part.length,Math.max(0,start-offset));
      right-=Math.min(part.length,Math.max(0,end-offset));
      return '';
    });
    if(result===source)return;
    el.value=result;
    el.setSelectionRange(left,right,selectionDirection);
    el.scrollTop=scrollTop;
    if(event.type==='blur')list('keywords');
  }

  function attach(field){
    const el=input(field);
    if(!el || node(el.id+'-error'))return;
    if(el.tagName==='TEXTAREA'){
      const label=el.closest('label');
      const caption=document.createElement('span');
      caption.className='fieldCaption';
      const count=document.createElement('span');
      count.id=el.id+'-count';
      count.className='entryCount';
      count.setAttribute('aria-hidden','true');
      caption.append(label.firstChild,count);
      label.prepend(caption);
    }
    const error=document.createElement('span');
    error.className='fieldError';
    error.id=el.id+'-error';
    error.setAttribute('aria-live','polite');
    error.hidden=true;
    el.setAttribute('aria-describedby',error.id);
    el.after(error);
  }
  function mark(field, message=''){
    const el=input(field);
    if(!el)return;
    const hint=node(el.id+'-error');
    if(!hint)return;
    el.setAttribute('aria-invalid',message?'true':'false');
    hint.textContent=message;
    hint.hidden=!message;
  }
  function list(field){
    const el=input(field);
    const entries=el.value.split(/[,;\r\n]+/).map(cleaned).filter(Boolean);
    const distinct=new Map();
    const max=limits[field].maxItems;
    let message='';
    for(const [index,text] of entries.entries()){
      let value=text;
      if(Array.from(text).length>maxLength){
        message ||= 'Значение №'+(index+1)+' длиннее '+maxLength+' символов.';
      }else if(text==='*'||text.slice(0,-1).includes('*')){
        message ||= 'В значении №'+(index+1)+' звёздочку можно ставить только в конце слова.';
      }else if(field==='seeds'){
        const m=text.match(/^(?:(?:https?:\/\/)?t\.me\/|@)?([a-z][a-z0-9_]{3,31})\/?$/i);
        if(m)value=m[1].toLowerCase();
        else message ||= 'Для значения №'+(index+1)+' укажите публичный адрес @channel или t.me/channel.';
      }
      const key=normalized(value);
      if(!distinct.has(key))distinct.set(key,value);
    }
    if(field==='keywords'&&max<200&&distinct.size>max)
      message ||= 'Запущена прежняя версия. Скопируйте список и перезапустите парсер через ярлык для лимита 200.';
    if(distinct.size>max)message ||= 'Уникальных значений — '+distinct.size+'. Допустимо не больше '+max+'.';
    const counter=node(el.id+'-count');
    const repeats=entries.length-distinct.size;
    counter.textContent=distinct.size+' / '+max+(repeats?' · повторов '+repeats:'');
    mark(field,message);
    return [...distinct.values()];
  }
  function invalid(keys, focus){
    const bad=keys.map(input).find(el=>el?.getAttribute('aria-invalid')==='true');
    if(bad&&focus){
      bad.focus({preventScroll:true});
      bad.scrollIntoView({block:'center'});
    }
    return Boolean(bad);
  }
  function readSearch(focus=false){
    const data={match_all:node('match_all').checked};
    for(const key of search)data[key]=list(key);
    return invalid(search,focus)?null:data;
  }
  function readFilters(focus=false){
    const nums=Object.keys(limits).filter(k=>!limits[k].maxItems);
    const data={};
    for(const key of exclusions)data[key]=list(key);
    for(const key of nums){
      const el=input(key);
      const spec=limits[key];
      const min=spec.minimum??spec[0], max=spec.maximum??spec[1];
      const value=el.valueAsNumber;
      const isInteger=!key.endsWith('_er');
      let msg='';
      if(!Number.isFinite(value)||value<min||value>max)msg='Введите число от '+min+' до '+max+'.';
      else if(isInteger&&!Number.isInteger(value))msg='Нужно целое число.';
      mark(key,msg);
      data[key]=value;
    }
    if(data.subs_max<data.subs_min&&input('subs_max').getAttribute('aria-invalid')==='false')
      mark('subs_max','Максимум подписчиков меньше минимума.');
    if(data.max_er&&data.max_er<data.min_er&&input('max_er').getAttribute('aria-invalid')==='false')
      mark('max_er','Максимальный ER меньше минимального. Ноль отключает верхний предел.');
    return invalid([...nums,...exclusions],focus)?null:data;
  }
  function setup(initial){
    limits=initial.limits||legacy;
    maxLength=initial.entry_length||120;
    search.forEach(attach);
    // Run before the main input handler counts, validates and schedules autosave.
    node('keywords').addEventListener('input',dedupeKeywords,true);
    node('keywords').addEventListener('blur',dedupeKeywords);
  }
  function drawer(){
    const form=node('filterForm');
    form.noValidate=true;
    for(const [key,spec] of Object.entries(limits)){
      if(search.includes(key))continue;
      attach(key);
      if(!spec.maxItems){
        input(key).min=spec.minimum??spec[0];
        input(key).max=spec.maximum??spec[1];
      }
    }
    readFilters();
    form.addEventListener('input',()=>{
      node('dialogMessage').textContent='';
      readFilters();
    });
  }
  function serverErrors(fields){
    for(const [key,message] of Object.entries(fields||{})){
      if(Object.hasOwn(limits,key))mark(key,message);
    }
  }
  return {setup,drawer,readSearch,readFilters,serverErrors};
})();
