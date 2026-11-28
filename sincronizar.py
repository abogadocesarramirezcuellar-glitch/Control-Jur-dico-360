"""CJ360: enviar un corte de SQLite local a Render, sin documentos originales."""
import argparse, datetime, getpass, json, os, sqlite3, urllib.request, urllib.parse
from pathlib import Path
def main():
    p=argparse.ArgumentParser();p.add_argument("--url");p.add_argument("--db");a=p.parse_args()
    url=(a.url or os.getenv("CJ360_URL") or input("URL HTTPS asignada por Render: ")).rstrip("/")
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!="https" or not parsed.hostname or not parsed.hostname.endswith(".onrender.com") or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password or parsed.port:
        raise SystemExit("Use la URL HTTPS del servicio Render, sin rutas.")
    token=os.getenv("CJ360_SYNC_TOKEN") or getpass.getpass("Token de sincronizacion: ")
    if len(token)<32:raise SystemExit("Token no valido")
    db=Path(a.db) if a.db else Path(os.getenv("LOCALAPPDATA",str(Path.home())))/"CJ360"/"control.sqlite3"
    if not db.is_file():raise SystemExit("Base local no encontrada. Ejecute CJ360 V3 primero.")
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as c:
        c.row_factory=sqlite3.Row
        def rows(sql):return [dict(x) for x in c.execute(sql)]
        runs=rows("SELECT at,kind,data FROM runs ORDER BY id DESC LIMIT 100")
        for r in runs:
            raw=json.loads(r["data"])
            r["data"]={k:v for k,v in raw.items() if k in {"carpetas","documentos","leidos","omitidos","errores","programados","consultados","fallidos","no_intentados","nuevas","base_inicial"} and type(v) is int}
        data={"corte":datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-5))).isoformat(),
              "cases":rows("SELECT rad,enabled,court,status,checked,latest,deadline FROM cases"),
              "actuaciones":rows("SELECT rad,date,title,end,discovered FROM acts ORDER BY discovered DESC,date DESC LIMIT 500"),
              "terms":rows("SELECT rad,due,status FROM terms ORDER BY due"),"runs":runs}
    payload=json.dumps(data,ensure_ascii=False).encode()
    if len(payload)>8*1024*1024:raise SystemExit("Corte demasiado grande")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kw):return None
    req=urllib.request.Request(url+"/api/sync",data=payload,headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},method="POST")
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=120) as r:
        print("Sincronizado:",r.read().decode())
if __name__=="__main__":main()
