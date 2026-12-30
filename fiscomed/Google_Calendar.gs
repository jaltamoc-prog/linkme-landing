/*
 * FISCOMED v3.1 | Google Apps Script / Sheets.
 * Ejecutar como propietario del calendario. Requiere servicio avanzado Calendar API.
 * Configurar en Propiedades de la secuencia de comandos:
 * SECRET (>=32 caracteres), CALENDAR_ID (calendario dedicado),
 * NOTIFY_EMAIL (privado; avisos), SHEET_ID (crear con initializeSheet),
 * BLOCK_CALENDAR_IDS (opcional, CSV).
 * Zona horaria del proyecto: America/Mexico_City.
 */
const TZ = 'America/Mexico_City';
const DAYS = 30;
const LEAD_BUSINESS_DAYS = 2;
const AVAIL_KEY = 'AVAILABILITY_V14';
const HOURS = ['15:00','15:30','16:00','16:30'];
const DURATION_MS = 30 * 60 * 1000;
const HOUR_MS = 60 * 60 * 1000;
const ADDRESS = 'Av. Universidad 1134, colonia Xoco, Benito Juárez, Ciudad de México';
const CATEGORIES = {contabilidad:'Contabilidad',impuestos:'Impuestos',asesoria:'Asesoría fiscal',otro:'Otra consulta'};
const REGIMENES = {"pf_resico": "Persona física · RESICO", "pf_empresarial_profesional": "Persona física · Actividades empresariales y profesionales", "pf_salarios": "Persona física · Sueldos y salarios / asimilados", "pf_arrendamiento": "Persona física · Arrendamiento", "pf_plataformas": "Persona física · Plataformas tecnológicas", "pf_otro": "Otro régimen de persona física", "pm_general": "Persona moral · Régimen general", "pm_resico": "Persona moral · RESICO", "pm_no_lucrativa": "Persona moral · Fines no lucrativos", "pm_otro": "Otro régimen de persona moral", "varios": "Más de un régimen", "no_se": "No sé cuál es mi régimen", "sin_registro": "Aún no estoy inscrito en el RFC"};
function json_(x){ return ContentService.createTextOutput(JSON.stringify(x)).setMimeType(ContentService.MimeType.JSON); }
function config_(){
  const p=PropertiesService.getScriptProperties();
  return {secret:p.getProperty('SECRET')||'',cal:p.getProperty('CALENDAR_ID')||'',notify:p.getProperty('NOTIFY_EMAIL')||'',sheet:p.getProperty('SHEET_ID')||'',block:(p.getProperty('BLOCK_CALENDAR_IDS')||'').split(',').map(x=>x.trim()).filter(Boolean)};
}
function equal_(a,b){if(typeof a!=='string'||typeof b!=='string'||a.length!==b.length)return false;let v=0;for(let i=0;i<a.length;i++)v|=a.charCodeAt(i)^b.charCodeAt(i);return v===0;}
function formatDay_(d){return Utilities.formatDate(d,TZ,'yyyy-MM-dd');}
function local_(day,h){return Utilities.parseDate(day+' '+h,TZ,'yyyy-MM-dd HH:mm');}
// Operar con fechas civiles de CDMX, no con 48 horas ni con hora del servidor.
function addDay_(day,n){const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);}
function weekday_(day){const n=new Date(day+'T12:00:00Z').getUTCDay();return n>=1&&n<=5;}
function earliestDay_(now){
 let day=formatDay_(now),n=0;
 while(n<LEAD_BUSINESS_DAYS){day=addDay_(day,1);if(weekday_(day))n++;}
 return day;
}
function selectableDays_(now){
 const today=formatDay_(now),first=earliestDay_(now),last=addDay_(today,DAYS),out=[];
 for(let day=first;day<=last;day=addDay_(day,1))if(weekday_(day))out.push(day);
 return out;
}
function key_(day,hour){return day+'|'+hour;}
function readAvailability_(){
 const raw=PropertiesService.getScriptProperties().getProperty(AVAIL_KEY)||'[]';
 const values=JSON.parse(raw);
 if(!Array.isArray(values)||values.length>300||values.some(x=>typeof x!=='string'||!/^\d{4}-\d{2}-\d{2}\|(15|16):(00|30)$/.test(x)))throw Error('invalid_availability');
 return {raw,selected:new Set(values),revision:digest_(raw)};
}
function getBusy_(cfg,from,to){
 const ids=[...new Set([cfg.cal,...cfg.block])];
 const data=Calendar.Freebusy.query({timeMin:from.toISOString(),timeMax:to.toISOString(),timeZone:TZ,items:ids.map(id=>({id}))});
 let busy=[];
 for(const id of ids){const c=data.calendars && data.calendars[id];if(!c||c.errors&&c.errors.length)throw Error('calendar_unavailable');for(const v of c.busy||[])busy.push([new Date(v.start).getTime(),new Date(v.end).getTime()]);}
 return busy;
}
function isFree_(busy,s,e){return !busy.some(x=>x[0]<e.getTime() && x[1]>s.getTime());}
function candidates_(now,selected){
 const candidates=[];
 for(const day of selectableDays_(now)){
  for(const hour of HOURS){
   if(selected&&!selected.has(key_(day,hour)))continue;
   const start=local_(day,hour),end=new Date(start.getTime()+DURATION_MS);
   candidates.push({day,hour,start,end});
  }
 }
 return candidates;
}
function slots_(cfg){
 const policy=readAvailability_();
 const cand=candidates_(new Date(),policy.selected);
 if(!cand.length)return {ok:true,slots:{},policy:'manual-v14',form_version:31};
 const busy=getBusy_(cfg,cand[0].start,cand[cand.length-1].end);
 const slots={};
 for(const c of cand){if(isFree_(busy,c.start,c.end)){(slots[c.day]||(slots[c.day]=[])).push(c.hour);}}
 return {ok:true,slots,policy:'manual-v14',form_version:31};
}
// Privado: solamente vía POST autenticado desde Render y sesión administrativa.
function availabilityRead_(cfg){
 const policy=readAvailability_(),now=new Date(),days=selectableDays_(now),cand=candidates_(now);
 const busy=cand.length?getBusy_(cfg,cand[0].start,cand[cand.length-1].end):[];
 const available=new Set(cand.filter(c=>isFree_(busy,c.start,c.end)).map(c=>key_(c.day,c.hour)));
 const rows=days.map(day=>({date:day,slots:HOURS.map(hour=>({time:hour,enabled:policy.selected.has(key_(day,hour)),busy:!available.has(key_(day,hour))}))}));
 return {ok:true,policy:'manual-v14',revision:policy.revision,earliest:earliestDay_(now),last:addDay_(formatDay_(now),DAYS),days:rows};
}
function availabilitySave_(q){
 if(typeof q.revision!=='string'||!/^([a-f0-9]{64})$/.test(q.revision)||!Array.isArray(q.slots)||q.slots.length>300)return {ok:false,code:'invalid'};
 const lock=LockService.getScriptLock();if(!lock.tryLock(12000))return {ok:false,code:'retry'};
 try{
  const previous=readAvailability_();
  if(!equal_(previous.revision,q.revision))return {ok:false,code:'conflict'};
  const allowed=new Set(candidates_(new Date()).map(c=>key_(c.day,c.hour)));
  // Si cambia el día mientras está abierto el formulario, no guardar un estado desfasado.
  if(q.slots.some(x=>typeof x!=='string'||!allowed.has(x)))return {ok:false,code:'range_changed'};
  const selected=[...new Set(q.slots)].sort();
  // Escritura atómica bajo el mismo bloqueo que utiliza book_. Sin alterar eventos.
  PropertiesService.getScriptProperties().setProperty(AVAIL_KEY,JSON.stringify(selected));
  return {ok:true,count:selected.length,policy:'manual-v14'};
 }finally{lock.releaseLock();}
}
function checked_(d){
 const max={name:100,email:150,phone:25,category:30,mode:20,date:10,time:5,request_id:40,privacy_version:32};
 if(d.consent!==true||!['2026-12-28-v2','2026-12-28-v3','2026-12-29-v4','2026-12-30-v5'].includes(d.privacy_version))return false;
 if(d.action==='book_v31'&&(d.privacy_version!=='2026-12-30-v5'||!Object.prototype.hasOwnProperty.call(REGIMENES,d.regimen)||typeof d.tema!=='string'||!d.tema.trim()||d.tema.length>500||/[\x00-\x1f]/.test(d.tema)))return false;
 for(const k of Object.keys(max))if(typeof d[k]!=='string'||!d[k].trim()||d[k].length>max[k]||/[\x00-\x1f]/.test(d[k]))return false;
 if(typeof d.city!=='string'||d.city.length>80||/[\x00-\x1f]/.test(d.city))return false;
 return (d.age===''||(Number.isInteger(d.age)&&d.age>=18&&d.age<=120))&&Object.prototype.hasOwnProperty.call(CATEGORIES,d.category)&&['video','presencial'].includes(d.mode)&&/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(d.email)&&/^[+\d ()-]{8,25}$/.test(d.phone)&&d.phone.replace(/\D/g,'').length>=8&&d.phone.replace(/\D/g,'').length<=15&&/^\d{4}-\d{2}-\d{2}$/.test(d.date)&&/^(15|16):(00|30)$/.test(d.time)&&/^[0-9A-Fa-f-]{32,36}$/.test(d.request_id);
}
function digest_(value){return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,value,Utilities.Charset.UTF_8).map(b=>('0'+((b+256)%256).toString(16)).slice(-2)).join('');}
function existing_(cfg,id){
 try{return Calendar.Events.get(cfg.cal,id);}catch(e){if(/not found|404/i.test(String(e)))return null;throw e;}
}
const HEADERS=['ID cita','Registro (CDMX)','Fecha original','Hora original','Nombre','Edad','Ciudad / estado','Correo','Teléfono','Motivo','Modalidad','Consentimiento','Versión de aviso','Régimen fiscal','Breve explicación del tema'];
function sheet_(cfg,createTab){
 if(!cfg.sheet)throw Error('sheet_not_configured');
 const doc=SpreadsheetApp.openById(cfg.sheet);
 let sh=doc.getSheetByName('Citas');
 if(!sh&&createTab){sh=doc.insertSheet('Citas');}
 if(!sh)throw Error('sheet_tab_missing');
 if(sh.getLastRow()===0&&createTab){sh.getRange(1,1,1,HEADERS.length).setValues([HEADERS]);sh.setFrozenRows(1);sh.getRange(1,1,1,HEADERS.length).setFontWeight('bold').setBackground('#29485f').setFontColor('#ffffff');}
 if(sh.getLastRow()===0||sh.getRange(1,1,1,HEADERS.length).getDisplayValues()[0].join('|')!==HEADERS.join('|'))throw Error('sheet_header_mismatch');
 return sh;
}
// Migración explícita, idempotente: nunca borra registros ni modifica las primeras 13 columnas.
function migrateFiscomedV31(){
 const lock=LockService.getScriptLock();lock.waitLock(15000);
 try{
  const cfg=config_(),sh=SpreadsheetApp.openById(cfg.sheet).getSheetByName('Citas');
  if(!sh||sh.getLastRow()<1)throw Error('sheet_tab_missing');
  if(sh.getRange(1,1,1,13).getDisplayValues()[0].join('|')!==HEADERS.slice(0,13).join('|'))throw Error('sheet_header_mismatch');
  if(sh.getMaxColumns()<15)sh.insertColumnsAfter(sh.getMaxColumns(),15-sh.getMaxColumns());
  const range=sh.getRange(1,14,sh.getLastRow(),2);
  const values=range.getDisplayValues(),formulas=range.getFormulas();
  if(values[0].join('|')===HEADERS.slice(13).join('|')){console.log('Migración ya realizada.');return;}
  if(values.some(row=>row.some(v=>v!==''))||formulas.some(row=>row.some(v=>v!=='')))throw Error('columns_14_15_not_empty');
  sh.getRange(1,14,1,2).setValues([HEADERS.slice(13)]).setFontWeight('bold').setBackground('#29485f').setFontColor('#ffffff');
  SpreadsheetApp.flush();console.log('Migración FISCOMED 3.1 realizada. Citas anteriores conservadas.');
 }finally{lock.releaseLock();}
}
function initializeSheet(){
 const props=PropertiesService.getScriptProperties(),lock=LockService.getScriptLock();
 lock.waitLock(12000);
 try{
   let id=props.getProperty('SHEET_ID');
   if(!id){let doc=SpreadsheetApp.create('FISCOMED - Registro privado de citas');id=doc.getId();props.setProperty('SHEET_ID',id);doc.setSpreadsheetTimeZone(TZ);doc.getSheets()[0].setName('Citas');}
   const sh=sheet_(config_(),true);console.log('Hoja privada configurada. Pestaña: '+sh.getName());
 }finally{lock.releaseLock();}
}
function safeCell_(v){const text=String(v==null?'':v);return /^[=+\-@']/.test(text)?"'"+text:text;}
function eventRecord_(e){
 const p=e.extendedProperties&&e.extendedProperties.private||{};
 if(p.source!=='fiscomed.converte.uno'||!e.start||!e.start.dateTime)return null;
 const start=new Date(e.start.dateTime),registered=p.consentAt?new Date(p.consentAt):new Date(e.created||e.start.dateTime);
 const a=(e.attendees||[]).find(x=>!x.organizer&&x.email);
 const mode=p.mode||(e.location?'presencial':'video');
 return {id:e.id,registered:Utilities.formatDate(registered,TZ,'yyyy-MM-dd HH:mm:ss'),date:formatDay_(start),time:Utilities.formatDate(start,TZ,'HH:mm'),name:p.contactName||'',age:p.contactAge||'',city:p.contactCity||'',email:a?a.email:'',phone:p.contactPhone||'',category:CATEGORIES[p.category]||p.category||'',mode:mode==='presencial'?'Presencial':'Google Meet',consent:p.consent==='express'?'Expreso':'No registrado',privacy:p.privacyVersion||'',regimen:REGIMENES[p.regimen]||p.regimen||'',tema:p.tema||''};
}
function recordValues_(r){return [r.id,r.registered,r.date,r.time,r.name,r.age,r.city,r.email,r.phone,r.category,r.mode,r.consent,r.privacy,r.regimen,r.tema].map(safeCell_);}
function writeBooking_(sh,event){
 const r=eventRecord_(event);if(!r)throw Error('booking_metadata_missing');
 if(sh.getLastRow()>1){const found=sh.getRange(2,1,sh.getLastRow()-1,1).createTextFinder(r.id).matchEntireCell(true).findNext();if(found)return;}
 const next=sh.getLastRow()+1;
 sh.getRange(next,1,1,HEADERS.length).setNumberFormat('@').setValues([recordValues_(r)]);
 SpreadsheetApp.flush();
}
function savedRows_(sh){
 const out={};
 if(sh.getLastRow()<2)return out;
 const values=sh.getRange(2,1,sh.getLastRow()-1,HEADERS.length).getDisplayValues();
 for(const x of values){if(!x[0])continue;out[x[0]]={id:x[0],registered:x[1],date:x[2],time:x[3],name:x[4],age:x[5],city:x[6],email:x[7],phone:x[8],category:x[9],mode:x[10],consent:x[11],privacy:x[12],regimen:x[13]||'',tema:x[14]||''};}
 return out;
}
function historySheet_(cfg,create){
 const doc=SpreadsheetApp.openById(cfg.sheet); let sh=doc.getSheetByName('Historial Sofia');
 if(!sh&&create){sh=doc.insertSheet('Historial Sofia');sh.getRange(1,1,1,2).setValues([['ID cita','Historial JSON']]);sh.setFrozenRows(1);}
 if(sh&&sh.getRange(1,1,1,2).getDisplayValues()[0].join('|')!=='ID cita|Historial JSON')throw Error('history_header_mismatch');
 return sh;
}
function checkHistory_(d){
 if(typeof d.chat_consent!=='boolean'||!Array.isArray(d.chat_history)||d.chat_history.length>21)return false;
 if(d.chat_consent!==Boolean(d.chat_history.length))return false;
 let length=0;
 for(let i=0;i<d.chat_history.length;i++){const m=d.chat_history[i];if(!m||m.role!==(i%2?'user':'assistant')||typeof m.content!=='string'||!m.content.trim()||m.content.length>1000||/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(m.content))return false;length+=m.content.length;}
 return length<=18000&&(!d.chat_history.length||d.chat_history[d.chat_history.length-1].role==='assistant');
}
function saveHistory_(cfg,id,history){
 if(!history.length)return;
 const sh=historySheet_(cfg,true),row=sh.getLastRow()>1?sh.getRange(2,1,sh.getLastRow()-1,1).createTextFinder(id).matchEntireCell(true).findNext():null;
 const content=JSON.stringify(history);
 if(row){if(sh.getRange(row.getRow(),2).getValue()!==content)throw Error('history_conflict');return;}
 sh.getRange(sh.getLastRow()+1,1,1,2).setNumberFormat('@').setValues([[id,content]]);SpreadsheetApp.flush();
}
function histories_(cfg){
 const sh=historySheet_(cfg,false),out={};if(!sh||sh.getLastRow()<2)return out;
 for(const row of sh.getRange(2,1,sh.getLastRow()-1,2).getValues())if(row[0]){try{const v=JSON.parse(row[1]);if(Array.isArray(v))out[row[0]]=v;}catch(e){out[row[0]]=null;}}
 return out;
}
function report_(cfg,q){
 if(typeof q.from!=='string'||typeof q.to!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(q.from)||!/^\d{4}-\d{2}-\d{2}$/.test(q.to))return {ok:false,code:'invalid'};
 const lo=local_(q.from,'00:00'),hi=local_(q.to,'00:00');
 if(formatDay_(lo)!==q.from||formatDay_(hi)!==q.to||hi<lo||hi-lo>365*24*HOUR_MS)return {ok:false,code:'invalid'};
 const max=new Date(local_(q.to,'12:00').getTime()+24*HOUR_MS);
 const upper=local_(formatDay_(max),'00:00');
 const saved=savedRows_(sheet_(cfg,false)),history=histories_(cfg),rows=[];
 let token;
 do{
   const opts={timeMin:lo.toISOString(),timeMax:upper.toISOString(),singleEvents:true,orderBy:'startTime',showDeleted:false,timeZone:TZ,privateExtendedProperty:'source=fiscomed.converte.uno',maxResults:250};
   if(token)opts.pageToken=token;
   const result=Calendar.Events.list(cfg.cal,opts);
   for(const event of (result.items||[])){
     if(event.status==='cancelled')continue;
     const live=eventRecord_(event);if(!live||live.date<q.from||live.date>q.to)continue;
     const stored=saved[live.id];const r=stored?Object.assign({},live,stored,{date:live.date,time:live.time}):live;
     r.status=event.status==='tentative'?'Provisional':'Reservada';r.storage=stored?'Sheets':'Calendar';const expected=event.extendedProperties&&event.extendedProperties.private&&event.extendedProperties.private.chatShared==='yes';r.chat_history=history[live.id]||[];r.chat_status=expected?(history[live.id]?'available':'pending'):'none';rows.push(r);
     if(rows.length>1000)return {ok:false,code:'too_many'};
   }
   token=result.nextPageToken;
 }while(token);
 rows.sort((a,b)=>(a.date+' '+a.time).localeCompare(b.date+' '+b.time)||a.id.localeCompare(b.id));
 return {ok:true,rows};
}
function book_(cfg,d){
 if(d.action==='book_v20'&&!checkHistory_(d))return {ok:false,code:'invalid'};
 if(!checked_(d))return {ok:false,code:'invalid'};
 const lock=LockService.getScriptLock();
 if(!lock.tryLock(12000))return {ok:false,code:'retry'};
 try{
  const id=digest_('fiscomed:'+d.request_id.toLowerCase()), fingerprint=digest_([d.email,d.date,d.time,d.mode,d.category].join('|')+(d.action==='book_v20'?'|'+JSON.stringify(d.chat_history):'')+(d.action==='book_v31'?'|'+JSON.stringify([d.regimen,d.tema]):''));
  const sh=sheet_(cfg,false); // Verificar almacenamiento antes de crear la cita.
  const prior=existing_(cfg,id);
  if(prior){
   if(prior.status==='cancelled'||!prior.extendedProperties||!prior.extendedProperties.private||prior.extendedProperties.private.fingerprint!==fingerprint)return {ok:false,code:'invalid'};
   writeBooking_(sh,prior); // Repara registros pendientes si el evento ya se creó.
   if(d.action==='book_v20')saveHistory_(cfg,id,d.chat_history);
   return {ok:true};
  }
  const c=candidates_(new Date(),readAvailability_().selected).find(x=>x.day===d.date&&x.hour===d.time);
  if(!c)return {ok:false,code:'busy'};
  if(!isFree_(getBusy_(cfg,c.start,c.end),c.start,c.end))return {ok:false,code:'busy'};
  const resource={id,summary:'FISCOMED | Valoración fiscal',visibility:'private',start:{dateTime:c.start.toISOString(),timeZone:TZ},end:{dateTime:c.end.toISOString(),timeZone:TZ},description:'Primera valoración fiscal sin costo. Duración: 30 minutos.',attendees:[{email:d.email}],guestsCanInviteOthers:false,guestsCanSeeOtherGuests:false,extendedProperties:{private:{fingerprint,privacyVersion:d.privacy_version,consent:'express',consentAt:new Date().toISOString(),source:'fiscomed.converte.uno',contactName:d.name,contactAge:String(d.age),contactCity:d.city,contactPhone:d.phone,category:d.category,mode:d.mode,...(d.action==='book_v31'?{regimen:d.regimen,tema:d.tema}:{}),chatShared:d.action==='book_v20'&&d.chat_consent?'yes':'no'}}};
  if(d.mode==='presencial')resource.location=ADDRESS;
  if(d.mode==='video')resource.conferenceData={createRequest:{requestId:id,conferenceSolutionKey:{type:'hangoutsMeet'}}};
  let event=Calendar.Events.insert(resource,cfg.cal,{conferenceDataVersion:1,sendUpdates:'all'});
  writeBooking_(sh,event);
  if(d.action==='book_v20')saveHistory_(cfg,id,d.chat_history);
  // Google puede generar los datos de Meet de manera asíncrona. La invitación del
  // calendario se actualiza cuando la conferencia se crea; el servicio no promete un enlace inmediato.
  try{
   if(cfg.notify&&MailApp.getRemainingDailyQuota()>0)MailApp.sendEmail(cfg.notify,'Nueva cita | FISCOMED','Se reservó una cita en el calendario de FISCOMED.\n\nNombre: '+d.name+'\nEdad: '+d.age+'\nCiudad: '+d.city+'\nCorreo: '+d.email+'\nTeléfono: '+d.phone+'\n'+(d.action==='book_v31'?'Régimen fiscal: '+REGIMENES[d.regimen]+'\nTema: '+d.tema:'Motivo general: '+CATEGORIES[d.category])+'\nModalidad: '+d.mode+'\nFecha: '+d.date+' '+d.time+' (CDMX)\nConsentimiento expreso: '+d.privacy_version+'\nReferencia: '+event.id+'\n\nNo reenvíe datos personales fuera del despacho.');
  }catch(e){ console.warn('No fue posible enviar aviso interno; la cita existe en Calendar.'); }
  return {ok:true};
 }finally{lock.releaseLock();}
}
function doPost(e){
 try{
  const q=JSON.parse(e.postData.contents),cfg=config_();
  if(cfg.secret.length<32||!cfg.cal||!equal_(q.secret,cfg.secret))return json_({ok:false,code:'unauthorized'});
  if(q.action==='slots'){sheet_(cfg,false);return json_(slots_(cfg));}
  if(q.action==='book'||q.action==='book_v14'||q.action==='book_v20'||q.action==='book_v31')return json_(book_(cfg,q));
  if(q.action==='report')return json_(report_(cfg,q));
  if(q.action==='availability_policy')return json_({ok:true,policy:'manual-v14'});
  if(q.action==='availability_read')return json_(availabilityRead_(cfg));
  if(q.action==='availability_save')return json_(availabilitySave_(q));
  return json_({ok:false,code:'invalid'});
 }catch(err){console.error('Error de integración de agenda');return json_({ok:false,code:'unavailable'});}
}
function testConfiguration(){
 const cfg=config_();
 if(cfg.secret.length<32||!cfg.cal||!cfg.notify||!cfg.sheet)throw Error('Faltan propiedades SECRET, CALENDAR_ID, NOTIFY_EMAIL o SHEET_ID. Ejecute initializeSheet.');
 sheet_(cfg,false);
 const c=Calendar.Calendars.get(cfg.cal);
 if (!c.conferenceProperties || !(c.conferenceProperties.allowedConferenceSolutionTypes||[]).includes('hangoutsMeet')) throw Error('El calendario no confirma compatibilidad con Google Meet; revise la cuenta y use un calendario compatible.');
 const result=slots_(cfg);
 console.log('Configuración válida. Días disponibles: '+Object.keys(result.slots).length);
 // Sin crear citas ni enviar correos a visitantes.
 console.log('Cuota de correo restante: '+MailApp.getRemainingDailyQuota());
}

/**
 * Ejecutar manualmente una vez desde el editor de Apps Script, con el Gmail
 * temporal autorizado. No iniciar sesión en una cuenta distinta por error.
 * No registra SECRET en el historial de ejecución.
 */
function setupFiscomed(){
 const p=PropertiesService.getScriptProperties();
 const owner=(p.getProperty('OWNER_EMAIL')||'fiscomedmx@gmail.com').trim().toLowerCase();
 const actual=String(Session.getEffectiveUser().getEmail()||'').toLowerCase();
 if(!actual||actual!==owner)throw new Error('La cuenta activa no coincide con OWNER_EMAIL. Use la cuenta autorizada para el calendario de FISCOMED.');
 const lock=LockService.getScriptLock(); lock.waitLock(12000);
 try{
   if(!p.getProperty('CALENDAR_ID')){
     const matches=CalendarApp.getOwnedCalendarsByName('FISCOMED');
     if(matches.length>1)throw new Error('Hay varios calendarios de FISCOMED. Indique el CALENDAR_ID correcto en Propiedades de secuencia de comandos.');
     const cal=matches.length===1?matches[0]:CalendarApp.createCalendar('FISCOMED',{timeZone:TZ,description:'Agenda privada de valoraciones de FISCOMED'});
     p.setProperty('CALENDAR_ID',cal.getId());
   }
   if(!p.getProperty('NOTIFY_EMAIL'))p.setProperty('NOTIFY_EMAIL',actual);
   if(!p.getProperty('OWNER_EMAIL'))p.setProperty('OWNER_EMAIL',owner);
   if(!p.getProperty('SECRET'))p.setProperty('SECRET',(Utilities.getUuid()+Utilities.getUuid()).replace(/-/g,''));
   if(p.getProperty('SECRET').length<32)throw new Error('SECRET debe tener al menos 32 caracteres.');
 }finally{lock.releaseLock();}
 initializeSheet();
 testConfiguration();
 console.log('Agenda preparada. Copie SECRET desde Configuración del proyecto > Propiedades de la secuencia de comandos. Manténgalo privado. Después publique la aplicación web y configure Render.');
}

