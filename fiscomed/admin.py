"""Panel privado y exportación PDF en memoria; sin persistir datos de pacientes en Render."""
import os, secrets, hmac, hashlib, html, io, re, time
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse, urlencode
TZ=ZoneInfo("America/Mexico_City")
COOKIE="sl_admin"
SESSION_SECONDS=20*60
EXTRA=(("X-Robots-Tag","noindex, nofollow, noarchive"),("Pragma","no-cache"))
def credentials():
    user=os.getenv("ADMIN_USER","jorge").strip()
    password=os.getenv("ADMIN_PASSWORD","")
    secret=os.getenv("ADMIN_SESSION_SECRET","").strip() or os.getenv("GOOGLE_SCRIPT_SECRET","").strip()
    if not user or not password or len(secret)<32 or len(user)>80 or len(password)>500:return None
    key=hmac.new(secret.encode(),b"FISCOMED admin v1.1\0"+hashlib.sha256((user+"\0"+password).encode()).digest(),hashlib.sha256).digest()
    return user,password,key
def eq(a,b):
    return hmac.compare_digest(hashlib.sha256(a.encode()).digest(),hashlib.sha256(b.encode()).digest())
def secure(env):
    return env.get("wsgi.url_scheme")=="https" or (os.getenv("RENDER")=="true" and env.get("HTTP_X_FORWARDED_PROTO","").split(",")[-1].strip()=="https")
def loopback(env):
    return env.get("HTTP_HOST","").split(":")[0].lower() in ("localhost","127.0.0.1") and env.get("REMOTE_ADDR") in ("127.0.0.1","::1")
def origin_ok(env):
    origin=urlparse(env.get("HTTP_ORIGIN",""))
    return origin.scheme==("https" if secure(env) else "http") and origin.netloc.lower()==env.get("HTTP_HOST","").lower()
def create_token(key):
    value=f"{int(time.time())+SESSION_SECONDS}.{secrets.token_urlsafe(24)}"
    return value+"."+hmac.new(key,value.encode(),hashlib.sha256).hexdigest()
def authorized(env, key):
    try:
        cookies=SimpleCookie();cookies.load(env.get("HTTP_COOKIE",""))
        token=cookies[COOKIE].value
        expiry,nonce,mac=token.split(".")
        exp=int(expiry)
        if not int(time.time())<exp<=int(time.time())+SESSION_SECONDS or not re.fullmatch(r"[A-Za-z0-9_-]{32}",nonce):return False
        return hmac.compare_digest(mac,hmac.new(key,f"{expiry}.{nonce}".encode(),hashlib.sha256).hexdigest())
    except (KeyError,ValueError,TypeError):return False
def cookie(env, token="", expires=SESSION_SECONDS):
    return f"{COOKIE}={token}; Path=/admin; Max-Age={expires}; HttpOnly; SameSite=Strict"+("; Secure" if secure(env) else "")
def esc(s):
    return html.escape(str(s or ""),quote=True)
def layout(title,body):
    return f'<!doctype html><html lang="es-MX"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow,noarchive"><title>{esc(title)} | FISCOMED</title><link rel="icon" type="image/svg+xml" href="/static/logo.svg"><link rel="stylesheet" href="/static/admin.css?v=1.5"><script defer src="/static/admin-availability.js?v=1.5"></script></head><body><header class="bar"><a href="/admin/citas" class="brand"><img src="/static/logo.svg" alt="" width="42" height="42"><span>FISCOMED <small>Administración de citas</small></span></a></header>{body}</body></html>'
def login(message=""):
    notice=f'<p class="notice" role="alert">{esc(message)}</p>' if message else ""
    return layout("Acceso privado",f'<main class="login"><section class="card"><h1>Acceso privado</h1><p>Consulte las citas, administre horarios y genere reportes.</p>{notice}<form method="post" action="/admin/login"><label for="user">Usuario</label><input id="user" name="user" autocomplete="username" required maxlength="80"><label for="password">Contraseña</label><input id="password" name="password" type="password" required autocomplete="current-password" maxlength="500"><button type="submit">Ingresar</button></form></section></main>')
def range_values(env):
    today=datetime.now(TZ).date()
    q=parse_qs(env.get("QUERY_STRING",""),keep_blank_values=True,max_num_fields=15)
    a=q.get("desde",[today.isoformat()])[0]
    b=q.get("hasta",[(today+timedelta(days=30)).isoformat()])[0]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",a) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",b):raise ValueError()
    first,last=date.fromisoformat(a),date.fromisoformat(b)
    if last<first or (last-first).days>365:raise ValueError()
    return a,b
def clean_rows(r):
    if not isinstance(r,dict) or not r.get("ok") or not isinstance(r.get("rows"),list):
        raise RuntimeError("too_many" if isinstance(r,dict) and r.get("code")=="too_many" else "unavailable")
    keys={"id":80,"registered":50,"date":10,"time":5,"name":100,"age":10,"city":80,"email":150,"phone":25,"category":120,"regimen":120,"tema":500,"mode":60,"consent":30,"privacy":32,"status":30,"storage":30}
    records=[]
    for item in r["rows"]:
        if not isinstance(item,dict):raise RuntimeError("unavailable")
        row={k:str(item.get(k,"") or "")[:limit] for k,limit in keys.items()}
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",row["date"]) or not re.fullmatch(r"\d{2}:\d{2}",row["time"]):raise RuntimeError("unavailable")
        if row["status"] not in ("Reservada","Provisional"):raise RuntimeError("unavailable")
        history=item.get("chat_history",[]); chat_status=item.get("chat_status","none")
        if chat_status not in ("none","available","pending") or not isinstance(history,list) or len(history)>21:raise RuntimeError("unavailable")
        if any(not isinstance(m,dict) or m.get("role") not in ("assistant","user") or not isinstance(m.get("content"),str) or len(m["content"])>1000 for m in history):raise RuntimeError("unavailable")
        row["chat_history"]=history;row["chat_status"]=chat_status
        records.append(row)
    if len(records)>1000:raise RuntimeError("too_many")
    return sorted(records,key=lambda x:(x["date"],x["time"],x["id"]))
def pretty_date(s):
    try:return date.fromisoformat(s).strftime("%d/%m/%Y")
    except ValueError:return s
def admin_nav(current):
    return '<nav class="admin-nav" aria-label="Administración"><a href="/admin/citas"'+(' aria-current="page"' if current=="citas" else '')+'>Citas y PDF</a><a href="/admin/disponibilidad"'+(' aria-current="page"' if current=="disponibilidad" else '')+'>Disponibilidad de agenda</a></nav>'
def dashboard(a,b,rows=None,error=""):
    table=""
    if rows is not None:
        if rows:
            table='<div class="tablewrap"><table><thead><tr><th>Fecha y hora (CDMX)</th><th>Nombre / edad</th><th>Ciudad</th><th>Contacto</th><th>Régimen / tema / modalidad</th><th>Estado</th><th>PDF</th></tr></thead><tbody>'
            for r in rows:
                table+=f'<tr><td><strong>{esc(pretty_date(r["date"]))}</strong><small>{esc(r["time"])} h</small></td><td><strong>{esc(r["name"])}</strong><small>{esc(r["age"])+" años" if r["age"] else "Edad no indicada"}</small></td><td>{esc(r["city"])}</td><td>{esc(r["phone"])}<small>{esc(r["email"])}</small></td><td>{esc(r["regimen"] or r["category"])}<small>{esc(r["tema"])}</small><small>{esc(r["mode"])}</small></td><td><span class="pill">{esc(r["status"])}</span>'+('<small>Registro pendiente en Sheets</small>' if r["storage"]!="Sheets" else "")+'</td><td><a class="btn secondary" href="/admin/citas.pdf?'+esc(urlencode({"desde":r["date"],"hasta":r["date"],"id":r["id"]}))+'">Descargar PDF</a></td></tr>'
            table+='</tbody></table></div>'
        else:table='<div class="empty">No hay citas vigentes en el periodo seleccionado.</div>'
    count=f'<span class="count">{len(rows)} citas</span>' if rows is not None else ""
    pdf=""
    alert=f'<p class="notice" role="alert">{esc(error)}</p>' if error else ""
    return layout("Citas",f'<main class="wrap"><div class="heading"><div><h1>Registro de citas</h1><p>Consulte por fecha de la cita programada, en horario de Ciudad de México.</p></div><form method="post" action="/admin/logout"><button class="logout" type="submit">Cerrar sesión</button></form></div>{admin_nav("citas")}<section class="card control"><form class="filters" action="/admin/citas" method="get"><div><label for="desde">Desde</label><input id="desde" type="date" name="desde" value="{esc(a)}" required></div><div><label for="hasta">Hasta</label><input id="hasta" type="date" name="hasta" value="{esc(b)}" required></div><button type="submit">Consultar</button>{pdf}</form></section>{alert}<section class="card records"><div class="records-head"><h2>Citas vigentes</h2>{count}</div>{table}<p class="smallprint">Información confidencial. El listado muestra los horarios al momento de la consulta en Google Calendar; excluye citas canceladas. No comparta el reporte fuera del despacho.</p></section></main>')
HOURS=("15:00","15:30","16:00","16:30")
WEEKDAYS=("Lunes","Martes","Miércoles","Jueves","Viernes","Sábado","Domingo")
MONTHS=("enero","febrero","marzo","abril","mayo","junio","julio","agosto","septiembre","octubre","noviembre","diciembre")
def availability_clean(r):
    if not isinstance(r,dict) or r.get("ok") is not True or r.get("policy")!="manual-v14":raise RuntimeError("availability_unavailable")
    revision=r.get("revision","")
    if not isinstance(revision,str) or not re.fullmatch(r"[a-f0-9]{64}",revision):raise RuntimeError("availability_unavailable")
    earliest=date.fromisoformat(r["earliest"]);last=date.fromisoformat(r["last"])
    if last<earliest or (last-earliest).days>31 or earliest.weekday()>4:raise RuntimeError("availability_unavailable")
    days=r.get("days")
    if not isinstance(days,list) or len(days)>30:raise RuntimeError("availability_unavailable")
    parsed=[];seen=set()
    for row in days:
        day=date.fromisoformat(row["date"])
        if day in seen or not earliest<=day<=last or day.weekday()>4:raise RuntimeError("availability_unavailable")
        seen.add(day);slots=row["slots"]
        if not isinstance(slots,list) or len(slots)!=len(HOURS):raise RuntimeError("availability_unavailable")
        times=[]
        for slot in slots:
            hour=slot["time"]
            if hour not in HOURS or type(slot["enabled"]) is not bool or type(slot["busy"]) is not bool:raise RuntimeError("availability_unavailable")
            times.append({"time":hour,"enabled":slot["enabled"],"busy":slot["busy"]})
        if tuple(x["time"] for x in times)!=HOURS:raise RuntimeError("availability_unavailable")
        parsed.append((day,times))
    return {"revision":revision,"earliest":earliest,"last":last,"days":sorted(parsed)}
def availability_week_label(start):
    end=start+timedelta(days=4)
    left=f"{start.day} {MONTHS[start.month-1][:3]}" if start.month!=end.month else str(start.day)
    return f"{left} – {end.day} {MONTHS[end.month-1][:3]} {end.year}"
def availability_page(data=None,error="",saved=False,week_index=0):
    notice='<p class="notice av-message" role="alert">'+esc(error)+'</p>' if error else ""
    if saved:notice+='<p class="av-success av-message" role="status">Disponibilidad guardada.</p>'
    form=""
    if data is not None:
        count=sum(slot["enabled"] and not slot["busy"] for _,slots in data["days"] for slot in slots)
        selected=sum(slot["enabled"] for _,slots in data["days"] for slot in slots)
        dates={day:{slot["time"]:slot for slot in slots} for day,slots in data["days"]}
        start=data["earliest"]-timedelta(days=data["earliest"].weekday())
        weeks=[]
        while start<=data["last"]:
            week=[start+timedelta(days=i) for i in range(5)]
            if any(day in dates for day in week):weeks.append((start,week))
            start+=timedelta(days=7)
        sections=[];options=[]
        week_index=min(max(week_index,0),max(0,len(weeks)-1))
        for index,(start,week) in enumerate(weeks):
            label=availability_week_label(start)
            options.append(f'<option value="{index}"'+(' selected' if index==week_index else '')+f'>{esc(label)}</option>')
            headers=[]
            for day in week:
                enabled=day in dates
                day_id=day.isoformat()
                toggle=f'<button type="button" class="av-day-toggle" data-toggle-day="{day_id}" aria-label="Seleccionar o limpiar el {esc(pretty_date(day_id))}" title="Seleccionar o limpiar todo el día">Todo</button>' if enabled else '<span class="av-day-closed">No disp.</span>'
                headers.append(f'<th scope="col" class="av-date'+(' av-outside' if not enabled else '')+f'"><span>{WEEKDAYS[day.weekday()][:3]}</span><strong>{day.day:02d}<small>/{day.month:02d}</small></strong>{toggle}</th>')
            rows=[]
            for hour in HOURS:
                cells=[]
                for day in week:
                    slot=dates.get(day,{}).get(hour)
                    if slot is None:
                        cells.append('<td><span class="av-blocked" title="Fuera del periodo permitido">—</span></td>');continue
                    value=day.isoformat()+"|"+hour
                    checked=" checked" if slot["enabled"] else ""
                    busy=" av-busy" if slot["busy"] else ""
                    desc=f"{WEEKDAYS[day.weekday()]} {pretty_date(day.isoformat())}, {hour}"+(", ocupado en Google Calendar" if slot["busy"] else "")
                    cells.append(f'<td><label class="av-slot{busy}" title="{esc(desc)}"><input type="checkbox" name="slot" data-day="{day.isoformat()}" value="{esc(value)}" aria-label="{esc(desc)}"{checked}><span class="av-indicator" aria-hidden="true"></span><span class="av-state" aria-hidden="true">'+('Ocupado' if slot["busy"] else ('Abierto' if slot["enabled"] else 'Cerrado'))+'</span></label></td>')
                rows.append(f'<tr><th scope="row" class="av-time">{hour}</th>{"".join(cells)}</tr>')
            sections.append(f'<section class="av-week" data-week="{index}" aria-label="{esc(label)}"><h2 class="av-fallback-title">{esc(label)}</h2><table class="av-table"><thead><tr><th scope="col" class="av-time-head">Hora</th>{"".join(headers)}</tr></thead><tbody>{"".join(rows)}</tbody></table></section>')
        first=pretty_date(data["earliest"].isoformat());last=pretty_date(data["last"].isoformat())
        if sections:
            form=f'<form id="availability-form" action="/admin/disponibilidad" method="post"><input type="hidden" name="revision" value="{esc(data["revision"])}"><div class="av-board"><div class="av-toolbar"><div class="av-pagination"><button type="button" id="av-prev" class="av-arrow" aria-label="Semana anterior">‹</button><select id="av-week-select" aria-label="Elegir semana">{"".join(options)}</select><button type="button" id="av-next" class="av-arrow" aria-label="Semana siguiente">›</button></div><div class="av-legend"><span><i class="av-key av-key-enabled"></i>Habilitado</span><span><i class="av-key"></i>Cerrado</span><span><i class="av-key av-key-busy"></i>Ocupado</span></div></div>{"".join(sections)}<div class="av-meta"><span>Hora CDMX · Citas de 30 min</span><span id="av-week-count" aria-live="polite"></span></div><div class="av-footer"><div><strong><span id="av-count">{count}</span> horarios libres habilitados</strong><small><span id="av-selected">{selected}</span> seleccionados en todo el periodo <span id="av-dirty">· Sin cambios</span></small></div><button type="submit" class="av-save">Guardar horarios</button></div></div><p class="av-help">Las citas existentes se conservan, aunque cierres un horario. Los horarios ocupados nunca se ofrecen.</p></form>'
        else:form='<p class="notice">No hay fechas configurables en este periodo.</p>'
        meta=f'<p class="av-period">Desde <strong>{first}</strong> hasta <strong>{last}</strong> · Anticipación mínima: 2 días hábiles</p>'
    else:meta='<p class="av-period">Anticipación mínima: 2 días hábiles</p>'
    return layout("Disponibilidad de agenda",f'<main class="wrap av-wrap"><div class="av-heading"><div><h1>Disponibilidad de agenda</h1>{meta}</div><form method="post" action="/admin/logout"><button class="logout" type="submit">Cerrar sesión</button></form></div>{admin_nav("disponibilidad")}{notice}{form}</main>')
def parse_availability_form(env):
    length=int(env.get("CONTENT_LENGTH","0"))
    if not 0<length<=24000 or not env.get("CONTENT_TYPE","").startswith("application/x-www-form-urlencoded"):raise ValueError()
    data=parse_qs(env["wsgi.input"].read(length).decode("utf-8"),max_num_fields=320,keep_blank_values=True)
    revision=data.get("revision",[""])
    if len(revision)!=1 or not re.fullmatch(r"[a-f0-9]{64}",revision[0]):raise ValueError()
    slots=data.get("slot",[])
    if len(slots)>300 or any(not re.fullmatch(r"\d{4}-\d{2}-\d{2}\|(15|16):(00|30)",slot) for slot in slots):raise ValueError()
    return {"revision":revision[0],"slots":sorted(set(slots))}
def make_pdf(a,b,rows):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
    out=io.BytesIO();navy=colors.HexColor("#274355");ink=colors.HexColor("#223745");muted=colors.HexColor("#61717C");line=colors.HexColor("#DDE4E9");bg=colors.HexColor("#F4F7F8")
    doc=SimpleDocTemplate(out,pagesize=letter,rightMargin=42,leftMargin=42,topMargin=65,bottomMargin=45,title="FISCOMED | Registro de citas",author="FISCOMED")
    styles=getSampleStyleSheet()
    title=ParagraphStyle("SLTitle",parent=styles["Heading1"],fontName="Helvetica-Bold",fontSize=21,leading=25,textColor=navy,spaceAfter=8)
    sub=ParagraphStyle("SLSub",parent=styles["Normal"],fontSize=10,leading=14,textColor=muted)
    head=ParagraphStyle("SLRowHead",parent=styles["Normal"],fontName="Helvetica-Bold",fontSize=11,leading=15,textColor=navy)
    field=ParagraphStyle("SLField",parent=styles["Normal"],fontSize=10,leading=13,textColor=ink,wordWrap="CJK")
    story=[Paragraph("Detalle de la cita",title),Paragraph(f"Fecha: {esc(pretty_date(a))} · CDMX",sub),Paragraph("Datos confidenciales para uso exclusivo del despacho. Horarios consultados en Google Calendar; no incluye citas canceladas.",sub),Spacer(1,12)]
    if not rows:story.append(Paragraph("No hay citas vigentes en este periodo.",field))
    def item(label,value):return Paragraph(f"<b>{esc(label)}:</b> {esc(value) or 'No registrado'}",field)
    for i,r in enumerate(rows,1):
        top=Paragraph(f'{i:02d} | {esc(pretty_date(r["date"]))} · {esc(r["time"])} h · {esc(r["status"])}',head)
        content=[[top,""],[item("Nombre",r["name"]),item("Edad",r["age"])],[item("Ciudad / estado",r["city"]),item("Teléfono",r["phone"])],[item("Correo",r["email"]),item("Modalidad",r["mode"])],[item("Régimen fiscal",r["regimen"] or r["category"]),item("Registro (CDMX)",r["registered"])],[item("Tema",r["tema"]),""],[item("Consentimiento",r["consent"]),item("Aviso",r["privacy"])]]
        if r["storage"]!="Sheets":content.append([Paragraph("Registro disponible en Calendar; pendiente de sincronización en Sheets.",field),""])
        width=doc.width
        table=Table(content,colWidths=[width*.57,width*.43],hAlign="LEFT")
        table.setStyle(TableStyle([("SPAN",(0,0),(1,0)),("BACKGROUND",(0,0),(-1,0),bg),("BOX",(0,0),(-1,-1),.6,line),("LINEBELOW",(0,0),(-1,0),.5,line),("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),8),("RIGHTPADDING",(0,0),(-1,-1),8),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        if r["storage"]!="Sheets":table.setStyle(TableStyle([("SPAN",(0,-1),(1,-1))]))
        story.append(table)
        story.append(Spacer(1,6))
        story.append(Paragraph("<b>Historial de Sofía te guía</b>",field))
        if r["chat_status"]=="pending":story.append(Paragraph("Historial pendiente de sincronización. No se pudo recuperar.",field))
        elif r["chat_status"]!="available" or not r["chat_history"]:story.append(Paragraph("Sin historial de chat.",field))
        else:
            for m in r["chat_history"]:
                label="Sofía" if m["role"]=="assistant" else "Visitante"
                story.append(Paragraph(f"<b>{label}:</b> {esc(m['content']).replace(chr(10),'<br/>')}",field))
                story.append(Spacer(1,4))
        story.append(Spacer(1,11))
    def page(canvas,document):
        w,h=letter;canvas.setFillColor(navy);canvas.setFont("Helvetica-Bold",12);canvas.drawString(42,h-33,"SALUD LEGAL")
        canvas.setFont("Helvetica",9);canvas.setFillColor(muted);canvas.drawRightString(w-42,h-33,"REPORTE PRIVADO")
        canvas.setStrokeColor(line);canvas.line(42,h-43,w-42,h-43);canvas.line(42,36,w-42,36)
        canvas.setFont("Helvetica",8);canvas.drawString(42,23,"Confidencial · Uso exclusivo del despacho")
        canvas.drawRightString(w-42,23,f"Página {document.page}")
    doc.build(story,onFirstPage=page,onLaterPages=page)
    return out.getvalue()
def handle(env,start,reply,google,limited,ip):
    path=env.get("PATH_INFO");method=env.get("REQUEST_METHOD","GET")
    def send(status,body,mime="text/html; charset=utf-8",extra=()):return reply(start,status,body,mime,EXTRA+tuple(extra))
    def redirect(target,headers=()):return send("303 See Other","",extra=(("Location",target),)+tuple(headers))
    if not (secure(env) or loopback(env)):return send("403 Forbidden",layout("Acceso seguro",'<main class="login"><section class="card"><h1>Acceso HTTPS requerido</h1></section></main>'))
    cfg=credentials()
    if cfg is None:return send("503 Service Unavailable",login("El acceso administrativo aún no está configurado."))
    user,password,key=cfg
    if path in ("/admin","/admin/"):return redirect("/admin/citas")
    if path=="/admin/login":
        if method=="GET":
            return redirect("/admin/citas") if authorized(env,key) else send("200 OK",login())
        if method!="POST":return send("405 Method Not Allowed","Método no permitido")
        if not origin_ok(env):return send("403 Forbidden",login("Solicitud no autorizada."))
        if limited("admin-login:"+ip,5,900) or limited("admin-login-global",30,900):return send("429 Too Many Requests",login("Demasiados intentos. Espere 15 minutos e intente de nuevo."))
        try:
            length=int(env.get("CONTENT_LENGTH","0"))
            if not 0<length<=4096 or not env.get("CONTENT_TYPE","").startswith("application/x-www-form-urlencoded"):raise ValueError()
            data=parse_qs(env["wsgi.input"].read(length).decode("utf-8"),max_num_fields=5)
            u=data.get("user",[""])[0];p=data.get("password",[""])[0]
        except (ValueError,UnicodeError):u=p=""
        if not (eq(u,user)&eq(p,password)):return send("401 Unauthorized",login("Usuario o contraseña incorrectos."))
        return redirect("/admin/citas",(("Set-Cookie",cookie(env,create_token(key))),))
    if not authorized(env,key):return redirect("/admin/login")
    if path=="/admin/logout":
        if method!="POST" or not origin_ok(env):return send("403 Forbidden","Solicitud no autorizada")
        return redirect("/admin/login",(("Set-Cookie",cookie(env,"",0)),))
    if path=="/admin/disponibilidad":
        if method not in ("GET","POST"):return send("405 Method Not Allowed","Método no permitido")
        if limited("admin-availability:"+ip,35,300):return send("429 Too Many Requests",availability_page(error="Demasiadas consultas. Intente más tarde."))
        if method=="GET":
            try:data=availability_clean(google("availability_read"))
            except Exception:return send("503 Service Unavailable",availability_page(error="No se pudo consultar la disponibilidad. Revise la conexión con la agenda de Google."))
            try:q=parse_qs(env.get("QUERY_STRING",""),max_num_fields=6);week_index=min(6,max(0,int(q.get("semana",["0"])[0])));saved=q.get("guardado")==["1"]
            except (ValueError,TypeError):week_index=0;saved=False
            return send("200 OK",availability_page(data,saved=saved,week_index=week_index))
        if not origin_ok(env):return send("403 Forbidden",availability_page(error="Solicitud no autorizada."))
        try:payload=parse_availability_form(env)
        except (ValueError,UnicodeError,TypeError):return send("400 Bad Request",availability_page(error="Selección inválida. Abra de nuevo Disponibilidad de agenda."))
        try:r=google("availability_save",payload)
        except Exception:return send("503 Service Unavailable",availability_page(error="No fue posible confirmar el guardado. Abra de nuevo Disponibilidad de agenda para verificar los cambios."))
        if isinstance(r,dict) and r.get("ok") is True and r.get("policy")=="manual-v14":
            try:q=parse_qs(env.get("QUERY_STRING",""),max_num_fields=6);week_index=min(6,max(0,int(q.get("semana",["0"])[0])))
            except (ValueError,TypeError):week_index=0
            return redirect(f"/admin/disponibilidad?guardado=1&semana={week_index}")
        code=r.get("code","") if isinstance(r,dict) else ""
        msg="La disponibilidad cambió mientras editaba. Revise y guarde nuevamente." if code in ("conflict","range_changed") else "No se pudo confirmar el guardado. Revise la configuración e intente nuevamente."
        try:data=availability_clean(google("availability_read"))
        except Exception:data=None
        return send("409 Conflict" if code in ("conflict","range_changed") else "503 Service Unavailable",availability_page(data,error=msg))
    if path not in ("/admin/citas","/admin/citas.pdf"):return send("404 Not Found","Página no encontrada")
    if method!="GET":return send("405 Method Not Allowed","Método no permitido")
    try:a,b=range_values(env)
    except (ValueError,TypeError):return send("400 Bad Request",dashboard("","",error="Seleccione un intervalo válido de hasta 366 días."))
    if limited("admin-report:"+ip,40,300):return send("429 Too Many Requests",dashboard(a,b,error="Demasiadas consultas. Intente en unos minutos."))
    try:rows=clean_rows(google("report",{"from":a,"to":b}))
    except Exception as e:
        message="El periodo contiene más de 1,000 citas. Redúzcalo." if str(e)=="too_many" else "No se pudo consultar Google Calendar y Sheets. Revise la configuración de la agenda."
        return send("503 Service Unavailable",dashboard(a,b,error=message))
    if path=="/admin/citas":return send("200 OK",dashboard(a,b,rows=rows))
    try:
        q=parse_qs(env.get("QUERY_STRING",""),max_num_fields=6)
        identifiers=q.get("id",[])
        if len(identifiers)!=1 or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",identifiers[0]):return send("400 Bad Request","Seleccione una cita para descargar su PDF.")
        selected=[row for row in rows if row["id"]==identifiers[0]]
        if len(selected)!=1:return send("404 Not Found","No se encontró la cita en este periodo.")
        pdf=make_pdf(a,b,selected)
    except Exception:return send("503 Service Unavailable",dashboard(a,b,rows=rows,error="No se pudo generar el PDF. Intente nuevamente."))
    return send("200 OK",pdf,"application/pdf",extra=(("Content-Disposition",f'attachment; filename="FISCOMED_Cita_{a}_{identifiers[0][:12]}.pdf"'),))

