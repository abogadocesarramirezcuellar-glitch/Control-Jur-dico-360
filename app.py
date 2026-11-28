import os, json, hmac, base64, threading, datetime, hashlib, time, re
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
USER=os.getenv("CJ360_USER","admin")
PASSWORD=os.getenv("CJ360_PASSWORD","")
TOKEN=os.getenv("CJ360_SYNC_TOKEN","")
READY=bool(USER and ":" not in USER and len(PASSWORD)>=16 and len(TOKEN)>=32 and PASSWORD!=TOKEN)
if not READY:
    print("CJ360: modo instalacion. Portal publico sin datos; API bloqueada hasta configurar credenciales independientes.",flush=True)
SETUP_HTML="""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Control Jurídico 360</title><style>body{font:16px system-ui;background:#f1f5f9;color:#19364d;margin:0}header{background:#19364d;color:white;padding:26px}main{max-width:850px;margin:36px auto;padding:25px;background:white;border-radius:12px}h1{margin:0}small{color:#52697b}</style><header><h1>Control Jurídico 360</h1>Portal de vigilancia judicial</header><main><h2>Servidor en funcionamiento</h2><p>El portal está en modo de instalación. La información judicial y la sincronización permanecen bloqueadas hasta completar la configuración privada de seguridad en Render.</p><h3>Estado</h3><p>Servidor web: operativo.</p><p>Acceso a expedientes: deshabilitado.</p><p>Sincronización: deshabilitada.</p><small>No se muestran datos de clientes ni cifras de prueba.</small></main></html>""".encode("utf-8")
LIMIT=8*1024*1024
LOCK=threading.Lock()
STATE={"snapshot":None,"received":None,"revision":None}
STAGES={}
BLOCK=256*1024
TTL=1200
def cleanup():
    now=time.monotonic()
    for key in list(STAGES):
        if now-STAGES[key]["t"]>TTL:del STAGES[key]
def metadata():
    snap=STATE["snapshot"]
    return {"revision":STATE["revision"],"received_at":STATE["received"],"cases":len(snap["cases"]) if snap is not None else None,"actuaciones":len(snap["actuaciones"]) if snap is not None else None,"terms":len(snap["terms"]) if snap is not None else None,"storage":"volatile","protocol":2}
def clean_snapshot(d):
    if not isinstance(d,dict) or not isinstance(d.get("cases"),list):raise ValueError()
    for k in ("runs","actuaciones","terms"):
        if not isinstance(d.get(k,[]),list):raise ValueError()
    if any(not isinstance(x,dict) for k in ("cases","runs","actuaciones","terms") for x in d.get(k,[])):raise ValueError()
    def select(rows,keys):
        return [{k:r[k] for k in keys if k in r and isinstance(r[k],(str,int,float,bool,type(None)))} for r in rows]
    return {"corte":str(d.get("corte",""))[:80],"cases":select(d["cases"],("rad","enabled","court","status","checked","latest","deadline")),
        "actuaciones":select(d.get("actuaciones",[]),("rad","date","title","end","discovered")),
        "terms":select(d.get("terms",[]),("rad","due","status")),
        "runs":[{"at":str(r.get("at",""))[:80],"kind":str(r.get("kind",""))[:40],"data":{k:v for k,v in (r.get("data") or {}).items() if k in {"carpetas","documentos","leidos","omitidos","errores","programados","consultados","fallidos","no_intentados","nuevas","base_inicial"} and type(v) is int}} for r in d.get("runs",[]) if isinstance(r.get("data"),dict)]}
def publish(raw, revision):
    snap=clean_snapshot(json.loads(raw))
    snap["source"]="conector"
    old=STATE["snapshot"]
    if old and old["cases"] and not snap["cases"]:raise ValueError("Corte vacio no puede sustituir inventario")
    STATE.update(snapshot=snap,received=datetime.datetime.now(datetime.timezone.utc).isoformat(),revision=revision)
    return {"received":len(snap["cases"]),"revision":revision,"storage":"volatile"}

def inventory_snapshot(d):
    if not isinstance(d,dict) or not isinstance(d.get("procesos"),list):raise ValueError()
    corte=d.get("corte")
    if not isinstance(corte,str):raise ValueError()
    dt=datetime.datetime.fromisoformat(corte)
    if dt.tzinfo is None:raise ValueError()
    data={}
    for key,source in (("carpetas","carpetas_revisadas"),("documentos","documentos_identificados"),("errores","errores_recorrido"),("omitidos","entradas_omitidas")):
        v=d.get(source)
        if type(v) is int and v>=0:data[key]=v
    seen=set()
    cases=[]
    excluded=0
    for item in d["procesos"]:
        rad=item.get("radicado") if isinstance(item,dict) else None
        if not isinstance(rad,str) or not re.fullmatch(r"[0-9]{23}",rad) or not 1900<=int(rad[12:16])<=datetime.datetime.now(datetime.timezone.utc).year or rad in seen:
            excluded+=1
            continue
        seen.add(rad)
        cases.append({"rad":rad,"status":"Pendiente de verificacion judicial"})
    if not cases:raise ValueError("Sin radicados candidatos")
    return {"corte":corte,"source":"inventario_importado","cases":cases,"actuaciones":[],"terms":[],"runs":[{"at":corte,"kind":"inventario","data":data}]},excluded


HTML=Path(__file__).with_name("index.html").read_bytes()
def cmp(a,b):
    return hmac.compare_digest(a.encode("utf-8"),b.encode("utf-8"))
class Handler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):
        pass
    def reply(self,code,data,mime="application/json; charset=utf-8",challenge=False):
        body=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        if challenge:self.send_header("WWW-Authenticate",'Basic realm="CJ360", charset="UTF-8"')
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(body)
    def user_ok(self):
        if not READY:return False
        expected="Basic "+base64.b64encode((USER+":"+PASSWORD).encode()).decode()
        return cmp(self.headers.get("Authorization",""),expected)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=="/health":return self.reply(200,{"status":"ok","mode":"active" if READY else "setup"})
        if not READY:
            if path=="/":return self.reply(200,SETUP_HTML,"text/html; charset=utf-8")
            return self.reply(503,{"error":"Portal en instalacion; acceso privado deshabilitado"})
        if path=="/api/sync/status":
            if not cmp(self.headers.get("Authorization",""),"Bearer "+TOKEN):return self.reply(401,{"error":"No autorizado"})
            with LOCK:result=metadata()
            return self.reply(200,result)
        if not self.user_ok():return self.reply(401,{"error":"Autenticacion requerida"},challenge=True)
        if path=="/":return self.reply(200,HTML,"text/html; charset=utf-8")
        if path=="/api/status":
            with LOCK:return self.reply(200,STATE)
        return self.reply(404,{"error":"No encontrado"})
    def do_HEAD(self):
        self.do_GET()
    def do_POST(self):
        path=urlsplit(self.path).path
        if path not in ("/api/sync","/api/sync/block","/api/sync/commit","/api/import-inventory"):return self.reply(404,{"error":"No encontrado"})
        if not READY:return self.reply(503,{"error":"Sincronizacion deshabilitada hasta configurar seguridad"})
        if path=="/api/import-inventory":
            if not self.user_ok():return self.reply(401,{"error":"Autenticacion requerida"},challenge=True)
            if self.headers.get("Origin")!="https://control-jur-dico-360.onrender.com" or self.headers.get("X-CJ360-Import")!="1" or self.headers.get("Content-Type","").split(";")[0]!="application/json":
                return self.reply(403,{"error":"Importacion solo desde el portal autenticado"})
        elif not cmp(self.headers.get("Authorization",""),"Bearer "+TOKEN):return self.reply(401,{"error":"No autorizado"})
        try:
            n=int(self.headers.get("Content-Length","0"))
            max_body=LIMIT if path in ("/api/sync","/api/import-inventory") else 400000
            if not 0<n<=max_body:return self.reply(413,{"error":"Tamano no permitido"})
            self.connection.settimeout(30)
            raw=self.rfile.read(n)
            if len(raw)!=n:raise ValueError()
            if path=="/api/import-inventory":
                snap,excluded=inventory_snapshot(json.loads(raw))
                with LOCK:
                    if STATE["snapshot"] is not None and STATE["snapshot"]["cases"]:
                        return self.reply(409,{"error":"Ya existe un corte con expedientes; no se reemplaza por inventario preliminar"})
                    STATE.update(snapshot=snap,received=datetime.datetime.now(datetime.timezone.utc).isoformat(),revision=hashlib.sha256(raw).hexdigest())
                    result={"received":len(snap["cases"]),"excluded":excluded,"source":"inventario_importado"}
                return self.reply(200,result)
            if path=="/api/sync":
                with LOCK:result=publish(raw,hashlib.sha256(raw).hexdigest())
                return self.reply(200,result)
            d=json.loads(raw)
            rev=d.get("revision")
            if not isinstance(rev,str) or not re.fullmatch(r"[0-9a-f]{64}",rev):raise ValueError()
            with LOCK:
                cleanup()
                if STATE["revision"]==rev:
                    return self.reply(200,{"complete":True,**metadata()})
                if path=="/api/sync/block":
                    i,total=d.get("index"),d.get("total")
                    if type(i) is not int or type(total) is not int or not 1<=total<=32 or not 0<=i<total:raise ValueError()
                    chunk=base64.b64decode(d.get("data",""),validate=True)
                    if not 0<len(chunk)<=BLOCK or (i<total-1 and len(chunk)!=BLOCK):raise ValueError()
                    if rev not in STAGES:
                        if len(STAGES)>=2:return self.reply(409,{"error":"Dos transferencias en curso; reintente"})
                        STAGES[rev]={"total":total,"parts":{},"t":time.monotonic()}
                    st=STAGES[rev]
                    if st["total"]!=total or (i in st["parts"] and st["parts"][i]!=chunk):raise ValueError()
                    st["parts"][i]=chunk
                    st["t"]=time.monotonic()
                    result={"accepted":i,"received_blocks":len(st["parts"]),"total":total}
                else:
                    st=STAGES.get(rev)
                    if not st or len(st["parts"])!=st["total"]:return self.reply(409,{"error":"Bloques incompletos; reintente desde el inicio"})
                    payload=b"".join(st["parts"][i] for i in range(st["total"]))
                    if len(payload)>LIMIT or hashlib.sha256(payload).hexdigest()!=rev:raise ValueError()
                    result=publish(payload,rev)
                    del STAGES[rev]
            return self.reply(200,result)
        except (ValueError,TypeError,AttributeError,KeyError,TimeoutError):
            return self.reply(400,{"error":"Formato no valido"})
if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","10000"))),Handler).serve_forever()
