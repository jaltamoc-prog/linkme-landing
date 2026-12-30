"""FISCOMED v1.5 - servidor WSGI; sin almacenamiento local de datos de visitantes."""
import json, os, re, html, mimetypes, time, threading
from pathlib import Path
from collections import defaultdict, deque
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from urllib.error import URLError
from datetime import date
ROOT=Path(__file__).resolve().parent
PRIVACY_VERSION="2026-12-29-v4"
CATEGORIES={"contabilidad":"Contabilidad","impuestos":"Impuestos","asesoria":"Asesoría fiscal","otro":"Otra consulta"}
MODES={"video"}
RATE=defaultdict(deque)
LOCK=threading.Lock()
def config():
    url=os.getenv("GOOGLE_SCRIPT_URL","").strip()
    secret=os.getenv("GOOGLE_SCRIPT_SECRET","").strip()
    u=urlparse(url)
    responsible=os.getenv("PRIVACY_RESPONSIBLE","").strip()
    contact=os.getenv("PRIVACY_CONTACT","").strip()
    approved=os.getenv("PRIVACY_APPROVED","")=="1" and len(responsible)>3 and "@" in contact
    active=approved and len(secret)>=32 and u.scheme=="https" and u.hostname=="script.google.com" and u.path.endswith("/exec")
    return active,approved,url,secret,responsible,contact
def reply(start_response, status, body, mime="text/html; charset=utf-8", extra=()):
    body=body.encode("utf-8") if isinstance(body,str) else body
    headers=[("Content-Type",mime),("Content-Length",str(len(body))),("X-Content-Type-Options","nosniff"),("Referrer-Policy","strict-origin-when-cross-origin"),("X-Frame-Options","DENY"),("Permissions-Policy","camera=(), microphone=(), geolocation=()"),("Content-Security-Policy","default-src 'self'; img-src 'self' data:; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"),("Cache-Control","public, max-age=3600" if mime.startswith("image/") or mime in ("text/css","text/javascript","application/javascript") else "no-store")]
    start_response(status,headers+list(extra));return [body]
def js(start,status,obj):
    return reply(start,status,json.dumps(obj,ensure_ascii=False),"application/json; charset=utf-8")
def fail(start,msg,status="400 Bad Request",code="invalid"):
    return js(start,status,{"ok":False,"message":msg,"code":code})
def limited(key, limit=25, window=300):
    now=time.monotonic()
    with LOCK:
        if len(RATE)>3000:
            for k in list(RATE):
                if not RATE[k] or now-RATE[k][-1]>window: RATE.pop(k,None)
        times=RATE[key]
        while times and now-times[0]>window: times.popleft()
        if len(times)>=limit:return True
        times.append(now);return False
def google(action,payload=None):
    active,approved,url,secret,_,_=config()
    u=urlparse(url)
    if len(secret)<32 or u.scheme!="https" or u.hostname!="script.google.com" or not u.path.endswith("/exec"):
        return {"ok":False,"code":"disabled","message":"La conexión con Google no está configurada."}
    data={"action":action,"secret":secret}
    if payload:data.update(payload)
    req=Request(url,data=json.dumps(data).encode(),headers={"Content-Type":"application/json","Accept":"application/json","User-Agent":"FISCOMED/1.0"},method="POST")
    with urlopen(req,timeout=32) as r:
        raw=r.read(25000001 if action=="report" else 150000)
        if action=="report" and len(raw)>25000000:raise ValueError("Reporte demasiado grande")
    try:
        result=json.loads(raw)
    except json.JSONDecodeError:
        low=raw.lower()
        print("FISCO_DIAG: response_shape html="+str(b"<html" in low)+" login="+str(any(x in low for x in (b"accounts.google.com",b"servicelogin",b"sign in",b"iniciar sesi")))+" permission="+str(any(x in low for x in (b"permission",b"permisos",b"access denied")))+" script_error="+str(any(x in low for x in (b"script function not found",b"referenceerror",b"exception",b"typeerror")))+" empty="+str(len(raw)==0),flush=True)
        print("FISCO_DIAG: not_found="+str(b"script function not found" in low)+" dopost="+str(b"dopost" in low)+" doget="+str(b"doget" in low)+" reference="+str(b"referenceerror" in low)+" type="+str(b"typeerror" in low)+" exception="+str(b"exception" in low)+" syntax="+str(b"syntaxerror" in low),flush=True)
        text=raw.decode("utf-8","replace")
        text=re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>"," ",text)
        text=html.unescape(re.sub(r"(?s)<[^>]*>"," ",text))
        text=text.replace(secret,"[redacted]")
        text=re.sub(r"https?://\S+|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|[A-Za-z0-9_-]{30,}","[redacted]",text)
        print("FISCO_DIAG: google_page="+re.sub(r"\s+"," ",text).strip()[:300],flush=True)
        raise
    if not isinstance(result,dict) or "ok" not in result:raise ValueError("Respuesta inválida")
    return result
def startup_agenda_diagnostic():
    try:
        r=google("availability_read")
        import admin
        if not r.get("ok"):
            code=r.get("code") if r.get("code") in ("disabled","unauthorized","invalid","unavailable") else "other"
            print("FISCO_DIAG: google_result="+str(code),flush=True)
        else:
            try:
                admin.availability_clean(r)
                print("FISCO_DIAG: availability_ok",flush=True)
            except Exception as exc:
                print("FISCO_DIAG: invalid_availability_type="+type(exc).__name__+" slot_count="+str(len(r.get("days",[{}])[0].get("slots",[])) if r.get("days") else 0),flush=True)
    except Exception as exc:
        print("FISCO_DIAG: connection_error="+type(exc).__name__+" http_status="+str(getattr(exc,"code","none")),flush=True)
if os.getenv("RENDER")=="true": startup_agenda_diagnostic()
def valid_booking(d):
    if not isinstance(d,dict) or d.get("website") or d.get("consent") is not True:return None
    fields={"name":100,"email":150,"phone":25,"category":30,"mode":20,"date":10,"time":5,"request_id":40}
    out={}
    for key,limit in fields.items():
        val=d.get(key)
        if not isinstance(val,str) or not val.strip() or len(val)>limit or any(ord(c)<32 for c in val):return None
        out[key]=val.strip()
    city=d.get("city","")
    if not isinstance(city,str) or len(city)>80 or any(ord(c)<32 for c in city):return None
    out["city"]=city.strip()
    try:
        age_raw=d.get("age","")
        age="" if age_raw in ("",None) else int(age_raw)
        date.fromisoformat(out["date"])
    except (ValueError,TypeError,OverflowError):return None
    if (age!="" and (isinstance(age_raw,bool) or isinstance(age_raw,float) or not 18<=age<=120)) or out["category"] not in CATEGORIES or out["mode"] not in MODES:return None
    if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",out["email"]) or not re.fullmatch(r"[+\d ()-]{8,25}",out["phone"]) or not 8<=len(re.sub(r"\D","",out["phone"]))<=15:return None
    if not re.fullmatch(r"(15|16):(00|30)",out["time"]) or not re.fullmatch(r"[0-9a-fA-F-]{32,36}",out["request_id"]):return None
    history=d.get("chat_history",[])
    chat_consent=d.get("chat_consent",False)
    if not isinstance(chat_consent,bool) or not isinstance(history,list) or len(history)>21:return None
    if history and not chat_consent:return None
    if chat_consent and not history:return None
    for i,m in enumerate(history):
        if not isinstance(m,dict) or m.get("role")!=("assistant" if i%2==0 else "user"):return None
        text=m.get("content")
        if not isinstance(text,str) or not text.strip() or len(text)>1000 or any(ord(c)<32 and c not in "\n\t\r" for c in text):return None
    if history and history[-1]["role"]!="assistant":return None
    if sum(len(m["content"]) for m in history)>18000:return None
    out.update(age=age,consent=True,privacy_version=PRIVACY_VERSION,chat_consent=chat_consent,chat_history=history)
    return out
def privacy_page():
    _,approved,_,_,name,contact=config()
    name=html.escape(name or "Responsable pendiente de confirmar")
    contact=html.escape(contact or "fiscomedmx@gmail.com")
    address=html.escape(os.getenv("PRIVACY_ADDRESS", "Domicilio completo pendiente de confirmar"))
    return f"""<!doctype html><html lang="es-MX"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Aviso de privacidad | FISCOMED</title><body><main style="max-width:780px;margin:40px auto;padding:20px;font-family:Arial;line-height:1.6"><a href="/">Volver</a><h1>Aviso de privacidad</h1><p>{name}, con domicilio en {address}, es responsable de los datos personales que proporcione para solicitar su cita. Contacto: {contact}.</p><p>Recabamos nombre, correo electrónico, teléfono, motivo general y horario para gestionar, confirmar y dar seguimiento a la valoración. Utilizamos proveedores de alojamiento y Google Calendar, Google Meet, correo electrónico y Google Sheets para prestar el servicio.</p><p>Puede solicitar el acceso, rectificación, cancelación u oposición al tratamiento de sus datos y revocar su consentimiento escribiendo a {contact}. Envíe su nombre, la solicitud y un medio para recibir respuesta. No envíe documentos fiscales ni contraseñas en el formulario de cita.</p><p>Las actualizaciones del aviso se publicarán en esta página.</p></main></body></html>"""
def app(env,start):
    path=env.get("PATH_INFO","/");method=env.get("REQUEST_METHOD","GET")
    if path=="/healthz":return js(start,"200 OK",{"ok":True,"version":"3.0"})
    if path=="/robots.txt" and method=="GET":return reply(start,"200 OK","User-agent: *\nDisallow: /api/\nDisallow: /admin/\nSitemap: https://www.fiscomed.converte.uno/sitemap.xml\n","text/plain; charset=utf-8")
    if path=="/sitemap.xml" and method=="GET":return reply(start,"200 OK",'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://www.fiscomed.converte.uno/</loc></url></urlset>',"application/xml; charset=utf-8")
    if path=="/" and method in ("GET","HEAD"):
        _,approved,_,_,responsible,contact=config()
        short=(f"{html.escape(responsible)} usa sus datos para gestionar la cita. Contacto: {html.escape(contact)}." if approved else "Agenda pendiente de configuración.")
        return reply(start,"200 OK",(ROOT/"index.html").read_text(encoding="utf-8").replace("{{privacy_short}}",short))
    if path=="/privacidad" and method=="GET":return reply(start,"200 OK",privacy_page())
    if path.startswith("/static/") and method=="GET":
        file=(ROOT/path.lstrip("/")).resolve()
        if not file.is_relative_to(ROOT/"static") or not file.is_file():return reply(start,"404 Not Found","No encontrado")
        return reply(start,"200 OK",file.read_bytes(),mimetypes.guess_type(file.name)[0] or "application/octet-stream")
    ip=env.get("REMOTE_ADDR","unknown")
    # Render's reverse proxy provides the client address in the final forwarded entry.
    if os.getenv("RENDER")=="true":
        forwarded=env.get("HTTP_X_FORWARDED_FOR","").split(",")[-1].strip()
        if forwarded:ip=forwarded
    if path=="/admin" or path.startswith("/admin/"):
        import admin
        return admin.handle(env,start,reply,google,limited,ip)
    if path=="/api/slots" and method=="GET":
        if not config()[0]:return fail(start,"La agenda aún no está habilitada.","503 Service Unavailable","disabled")
        if limited("slots:"+ip,80):return fail(start,"Demasiadas solicitudes. Intente más tarde.","429 Too Many Requests")
        try:
            r=google("slots")
            if not r.get("ok") or r.get("policy")!="manual-v14":return fail(start,"La agenda no está disponible en este momento.","503 Service Unavailable","agenda_upgrade")
            return js(start,"200 OK",{"ok":True,"slots":r.get("slots",{})})
        except Exception:return fail(start,"No se pudo consultar la agenda.","503 Service Unavailable")
    if path=="/api/book" and method=="POST":
        if not config()[0]:return fail(start,"La agenda aún no está habilitada.","503 Service Unavailable")
        origin=urlparse(env.get("HTTP_ORIGIN",""))
        if origin.scheme not in ("http","https") or origin.netloc.lower()!=env.get("HTTP_HOST","").lower():return fail(start,"Solicitud no autorizada.","403 Forbidden")
        if limited("book:"+ip,8):return fail(start,"Demasiados intentos. Intente más tarde.","429 Too Many Requests")
        try:
            length=int(env.get("CONTENT_LENGTH","0"))
            if length<1 or length>120000 or not env.get("CONTENT_TYPE","").startswith("application/json"):raise ValueError()
            d=valid_booking(json.loads(env["wsgi.input"].read(length)))
        except (ValueError,TypeError,UnicodeError):d=None
        if d is None:return fail(start,"Revise sus datos, consentimiento y horario.")
        try:
            r=google("book_v14",d)
            if r.get("ok"):
                return js(start,"200 OK",{"ok":True,"date":d["date"],"time":d["time"]})
            if r.get("code")=="busy":return fail(start,"El horario dejó de estar disponible.","409 Conflict","busy")
            if r.get("code")=="invalid":return fail(start,"No se pudo confirmar. Verifique que la agenda de Google esté actualizada y reintente con los mismos datos.","503 Service Unavailable","agenda_upgrade")
            return fail(start,"No se pudo confirmar la cita. Intente nuevamente más tarde.","503 Service Unavailable","unconfirmed")
        except Exception:return fail(start,"No fue posible verificar la reservación. Reintente con los mismos datos.","503 Service Unavailable","unconfirmed")
    if path in ("/api/book","/api/slots"):return fail(start,"Método no permitido.","405 Method Not Allowed")
    return reply(start,"404 Not Found","Página no encontrada")
if __name__=="__main__":
    from wsgiref.simple_server import make_server
    port=int(os.getenv("PORT","8000"))
    print(f"FISCOMED en http://127.0.0.1:{port}")
    make_server("0.0.0.0",port,app).serve_forever()
