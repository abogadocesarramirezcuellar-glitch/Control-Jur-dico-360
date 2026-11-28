import os, json, hmac, base64, threading, datetime
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
USER=os.getenv("CJ360_USER","admin")
PASSWORD=os.environ["CJ360_PASSWORD"]
TOKEN=os.environ["CJ360_SYNC_TOKEN"]
if len(PASSWORD)<16 or len(TOKEN)<32 or PASSWORD==TOKEN:
    raise SystemExit("Configure claves independientes: password >=16 y token >=32 caracteres")
LIMIT=8*1024*1024
LOCK=threading.Lock()
STATE={"snapshot":None,"received":None}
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
        self.wfile.write(body)
    def user_ok(self):
        expected="Basic "+base64.b64encode((USER+":"+PASSWORD).encode()).decode()
        return cmp(self.headers.get("Authorization",""),expected)
    def do_GET(self):
        path=urlsplit(self.path).path
        if path=="/health":return self.reply(200,{"status":"ok"})
        if not self.user_ok():return self.reply(401,{"error":"Autenticacion requerida"},challenge=True)
        if path=="/":return self.reply(200,HTML,"text/html; charset=utf-8")
        if path=="/api/status":
            with LOCK:return self.reply(200,STATE)
        return self.reply(404,{"error":"No encontrado"})
    def do_POST(self):
        if urlsplit(self.path).path!="/api/sync":return self.reply(404,{"error":"No encontrado"})
        if not cmp(self.headers.get("Authorization",""),"Bearer "+TOKEN):
            return self.reply(401,{"error":"No autorizado"})
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=LIMIT:return self.reply(413,{"error":"Tamano no permitido"})
            d=json.loads(self.rfile.read(n))
            if not isinstance(d,dict) or not isinstance(d.get("cases"),list):raise ValueError()
            for k in ("runs","actuaciones","terms"):
                if not isinstance(d.get(k,[]),list):raise ValueError()
            if any(not isinstance(x,dict) for k in ("cases","runs","actuaciones","terms") for x in d.get(k,[])):raise ValueError()
            # Exclude file paths, raw documents, credentials and arbitrary fields.
            def select(rows,keys):
                return [{k:r[k] for k in keys if k in r and isinstance(r[k],(str,int,float,bool,type(None)))} for r in rows]
            snap={"corte":str(d.get("corte",""))[:80],"cases":select(d["cases"],("rad","enabled","court","status","checked","latest","deadline")),
                  "actuaciones":select(d.get("actuaciones",[]),("rad","date","title","end","discovered")),
                  "terms":select(d.get("terms",[]),("rad","due","status")),
                  "runs":[{"at":str(r.get("at",""))[:80],"kind":str(r.get("kind",""))[:40],"data":{k:v for k,v in (r.get("data") or {}).items() if k in {"carpetas","documentos","leidos","omitidos","errores","programados","consultados","fallidos","no_intentados","nuevas","base_inicial"} and type(v) is int}} for r in d.get("runs",[]) if isinstance(r.get("data"),dict)]}
        except (ValueError,TypeError,AttributeError):return self.reply(400,{"error":"Formato no valido"})
        with LOCK:
            STATE.update(snapshot=snap,received=datetime.datetime.now(datetime.timezone.utc).isoformat())
        return self.reply(200,{"received":len(snap["cases"]),"storage":"volatile"})
if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","10000"))),Handler).serve_forever()
