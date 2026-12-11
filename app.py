# app.py COMPLETO - Control Fixtures + Comparador Logs Keysight
# Servidor: 10.1.36.61  ->  http://10.1.36.61:5000
# En el mismo servidor: http://127.0.0.1:5000
import re, json, pathlib, sqlite3, shutil
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import Flask, request, jsonify, render_template_string, send_file, session, redirect

app = Flask(__name__)
app.secret_key = "cambia-esto-12345"

# ===== RUTA FIJA - YA NO SE PIERDE AUNQUE LO ABRAS DE OTRA CARPETA =====
BASE = pathlib.Path(r"C:\EUTP\Python\Comparador")
BASE.mkdir(parents=True, exist_ok=True)
DB = BASE / "ControlFixtures.db"
BACKUP_DIR = BASE / "backups"; BACKUP_DIR.mkdir(exist_ok=True)
LOG_DIR = BASE / "Logs"; LOG_DIR.mkdir(exist_ok=True)
MASTER_DIR = BASE / "Master_Log"; MASTER_DIR.mkdir(exist_ok=True)
MAESTRO_PATH = MASTER_DIR / "log_maestro.txt"
VIDA_DEFAULT = 60000

def hora_mx():
    return datetime.now(ZoneInfo("America/Mexico_City"))

def get_db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = get_db(); cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS fixtures(
        fix_id TEXT PRIMARY KEY, autofile TEXT, producto TEXT,
        activaciones INTEGER DEFAULT 0, max_activaciones INTEGER DEFAULT 60000,
        set_probes TEXT DEFAULT '[]')""")
    cur.execute("""CREATE TABLE IF NOT EXISTS historial(
        id INTEGER PRIMARY KEY AUTOINCREMENT, fix_id TEXT, cantidad INTEGER, fecha TEXT, nota TEXT)""")
    con.commit(); con.close()

def status(act, maximo):
    rest = 100 - (act / maximo * 100) if maximo else 100
    if rest <= 10: return "ROJO", rest
    if rest <= 25: return "AMARILLO", rest
    return "VERDE", rest

def contar_pines(txt):
    try:
        probes = json.loads(txt or "[]")
        return sum(p.get("cantidad",0) for p in probes), probes
    except:
        return 0, []

def guardar_backup_servidor():
    """Excel + copia de la DB con fecha y hora, cada cambio"""
    try:
        ts = hora_mx().strftime("%Y-%m-%d_%H-%M-%S")
        # 1. Copia de la base de datos
        shutil.copy(DB, BACKUP_DIR / f"ControlFixtures_DB_{ts}.db")
        shutil.copy(DB, BACKUP_DIR / "ControlFixtures_DB_ULTIMO.db")
        # 2. Excel
        import openpyxl
        con = get_db(); rows = con.execute("SELECT * FROM fixtures ORDER BY fix_id").fetchall(); con.close()
        wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Fixtures"
        ws.append(["Autofile","Fix ID","Producto","Activaciones","Max_Activaciones","Vida Restante %","Estado","Total Pines","Set Probes"])
        for r in rows:
            est, rest = status(r["activaciones"], r["max_activaciones"])
            total, probes = contar_pines(r["set_probes"])
            txt = " | ".join([f"{p['tipo']}:{p['cantidad']}" for p in probes])
            ws.append([r["autofile"],r["fix_id"],r["producto"],r["activaciones"],r["max_activaciones"],round(rest,1),est,total,txt])
        nombre = f"ControlFixtures_{ts}.xlsx"
        wb.save(BACKUP_DIR / nombre)
        wb.save(BACKUP_DIR / "ControlFixtures_ULTIMO.xlsx")
        print(f"✅ Backup {nombre}")
        return nombre
    except Exception as e:
        print("Error backup:", e); return None

# ===== COMPARADOR KEYSIGHT =====
def parsear_log_keysight(texto):
    info = {}
    m = re.search(r'\{@BATCH\|([^|]+)\|', texto)
    if m: info["programa"] = m.group(1)
    m = re.search(r'\{@BTEST\|([^|]+)\|', texto)
    if m: info["serial"] = m.group(1)
    pruebas = {}; orden = []; shorts = []
    for chunk in re.split(r'(?=\{@BLOCK\|)', texto):
        mb = re.search(r'\{@BLOCK\|([^|]+)\|(\d+)', chunk)
        if not mb:
            if "{@TS" in chunk and "shorts" in chunk:
                mp = re.search(r'End,\s*(\d+)\s*Problems', chunk)
                shorts.append({"problemas": mp.group(1) if mp else "?"})
            continue
        nombre = mb.group(1).strip()
        res_block = "PASS" if mb.group(2)=="00" else "FAIL"
        orden.append(nombre)
        for m in re.finditer(r'\{@A-(JUM|MEA|DIO)\|(\d+)\|([+-]?[\d\.E+]+)(?:\|([^@\{\}]+))?\{@LIM2\|([+-]?[\d\.E+]+)\|([+-]?[\d\.E+]+)', chunk):
            tipo,res,valor,sub,hi,lo = m.groups(); sub=(sub or "").strip()
            clave = f"{nombre} | {sub}" if sub else f"{nombre} | {tipo}"
            if clave in pruebas: clave += f" #{len([k for k in pruebas if k.startswith(clave)])+1}"
            pruebas[clave] = {"block":nombre,"subtest":sub,"tipo":f"A-{tipo}","resultado":"PASS" if res=="0" else "FAIL",
                "valor":float(valor),"valor_txt":valor,"lim_high":float(hi),"lim_low":float(lo),"lim_txt":f"[{lo} / {hi}]"}
        for m in re.finditer(r'\{@D-T\|(\d+)\|[^|]*\|[^|]*\|[^|]*\|([^\n\}]+)', chunk):
            res,sub = m.groups(); clave=f"{nombre} | D-T {sub.strip()}"
            if clave in pruebas: clave += f" #{len([k for k in pruebas if k.startswith(clave)])+1}"
            pruebas[clave] = {"block":nombre,"subtest":sub.strip(),"tipo":"D-T","resultado":"PASS" if res=="0" else "FAIL","valor":None,"valor_txt":"","lim_high":None,"lim_low":None,"lim_txt":""}
        for m in re.finditer(r'\{@TJET\|(\d+)\|[^|]*\|([^\n\}]+)', chunk):
            res,sub = m.groups(); clave=f"{nombre} | TJET {sub.strip()}"
            pruebas[clave] = {"block":nombre,"subtest":sub.strip(),"tipo":"TJET","resultado":"PASS" if res=="00" else "FAIL","valor":None,"valor_txt":"","lim_high":None,"lim_low":None,"lim_txt":""}
        if not any(p["block"]==nombre for p in pruebas.values()):
            pruebas[nombre] = {"block":nombre,"subtest":"","tipo":"BLOCK","resultado":res_block,"valor":None,"valor_txt":"","lim_high":None,"lim_low":None,"lim_txt":""}
    for m in re.finditer(r'\{@BS-CON\|([^|]+)\|(\d+)\|', texto):
        nombre,res = m.groups()
        pruebas[f"BS-CON | {nombre}"] = {"block":"BS-CON","subtest":nombre,"tipo":"BS-CON","resultado":"PASS" if res=="0" else "FAIL","valor":None,"valor_txt":"","lim_high":None,"lim_low":None,"lim_txt":""}
    return {"info":info,"orden":orden,"pruebas":pruebas,"shorts":shorts}

def comparar_logs_keysight(maestro, nuevo, tolerancia_pct=2.0):
    pm, pn = maestro["pruebas"], nuevo["pruebas"]
    iguales,faltantes,nuevas,alteradas,limites = [],[],[],[],[]
    for clave,d in pm.items():
        if clave not in pn:
            faltantes.append({"prueba":clave,**d}); continue
        n = pn[clave]
        if n["resultado"] != d["resultado"]:
            alteradas.append({"prueba":clave,"maestro":d,"nuevo":n,"motivo":f"RESULTADO {d['resultado']} -> {n['resultado']}"}); continue
        if d["lim_high"] is not None and (d["lim_high"]!=n["lim_high"] or d["lim_low"]!=n["lim_low"]):
            limites.append({"prueba":clave,"maestro":d,"nuevo":n,"motivo":f"LIMITE {d['lim_txt']} -> {n['lim_txt']}"}); continue
        if d["valor"] is not None and n["valor"] is not None:
            base = abs(d["valor"]) if abs(d["valor"])>1e-9 else 1
            diff = abs(d["valor"]-n["valor"])/base*100
            if diff > tolerancia_pct:
                alteradas.append({"prueba":clave,"maestro":d,"nuevo":n,"motivo":f"VALOR derivó {diff:.2f}% ({d['valor_txt']} -> {n['valor_txt']})"}); continue
        iguales.append(clave)
    for clave,d in pn.items():
        if clave not in pm: nuevas.append({"prueba":clave,**d})
    return {"coincidencia":round(len(iguales)/(len(pm) or 1)*100,1),
        "info_maestro":maestro["info"],"info_nuevo":nuevo["info"],
        "totales":{"maestro":len(pm),"nuevo":len(pn),"iguales":len(iguales)},
        "faltantes":faltantes,"nuevas":nuevas,"alteradas":alteradas,"limites_alterados":limites,
        "orden_igual":maestro["orden"]==nuevo["orden"],"orden_maestro":maestro["orden"],"orden_nuevo":nuevo["orden"]}

# ===== PAGINAS =====
@app.route("/")
def index():
    con=get_db(); rows=con.execute("SELECT * FROM fixtures ORDER BY fix_id").fetchall(); con.close()
    filas=""
    for r in rows:
        est,rest=status(r["activaciones"],r["max_activaciones"])
        color={"ROJO":"danger","AMARILLO":"warning","VERDE":"success"}[est]
        filas+=f"""<tr><td>{r['autofile'] or ''}</td><td><b>{r['fix_id']}</b></td><td>{r['producto'] or ''}</td>
        <td>{r['activaciones']} / {r['max_activaciones']}</td><td>{rest:.0f}%</td>
        <td><span class="badge bg-{color}">{est}</span></td>
        <td><input type="number" id="cant_{r['fix_id']}" value="1" style="width:70px">
        <button class="btn btn-sm btn-primary" onclick="activar('{r['fix_id']}')">+ Sumar</button></td></tr>"""
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container p-4"><h3>Control de Fixtures ICT</h3>
    <p class="text-muted">Servidor: http://10.1.36.61:5000 | Base: {DB}</p>
    <a href="/comparador" class="btn btn-outline-warning">🔍 Comparador Logs</a>
    <a href="/export" class="btn btn-outline-secondary">📤 Exportar</a>
    <a href="/backups" class="btn btn-outline-dark">📂 Respaldos</a>
    <hr><div class="card p-3 mb-3"><h5>Alta rápida</h5>
    <input id="n_fix" placeholder="Fix ID ej AF-01" class="form-control mb-2">
    <input id="n_auto" placeholder="Autofile" class="form-control mb-2">
    <input id="n_prod" placeholder="Producto" class="form-control mb-2">
    <button class="btn btn-success" onclick="alta()">Dar de alta</button></div>
    <table class="table table-striped"><tr><th>Autofile</th><th>Fix ID</th><th>Producto</th><th>Activaciones</th><th>Vida</th><th>Estado</th><th>Sumar</th></tr>{filas}</table></div>
    <script>
    async function activar(id){{
      let c=document.getElementById('cant_'+id).value;
      let r=await fetch('/api/activar',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id,cantidad:c}})}});
      let d=await r.json(); if(d.alerta_rojo) alert('🔴 Fixture en ROJO'); location.reload();
    }}
    async function alta(){{
      let r=await fetch('/api/add',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:document.getElementById('n_fix').value,autofile:document.getElementById('n_auto').value,producto:document.getElementById('n_prod').value}})}});
      location.reload();
    }}
    </script>""")

@app.route("/api/activar", methods=["POST"])
def api_activar():
    d=request.json or {}; fix_id=d["fix_id"]; cant=int(d["cantidad"])
    con=get_db(); cur=con.cursor()
    cur.execute("UPDATE fixtures SET activaciones=activaciones+? WHERE fix_id=?",(cant,fix_id))
    cur.execute("INSERT INTO historial(fix_id,cantidad,fecha,nota) VALUES(?,?,?,?)",(fix_id,cant,hora_mx().strftime("%Y-%m-%d %H:%M"),d.get("nota","Web")))
    row=cur.execute("SELECT activaciones,max_activaciones FROM fixtures WHERE fix_id=?",(fix_id,)).fetchone()
    con.commit(); con.close()
    backup=guardar_backup_servidor()
    est,_=status(row["activaciones"],row["max_activaciones"]) if row else ("",0)
    return jsonify({"ok":True,"alerta_rojo":est=="ROJO","backup":backup})

@app.route("/api/add", methods=["POST"])
def api_add():
    d=request.json or {}
    con=get_db()
    con.execute("INSERT OR REPLACE INTO fixtures(fix_id,autofile,producto,activaciones,max_activaciones,set_probes) VALUES(?,?,?,?,?,?)",
        (d["fix_id"],d.get("autofile",""),d.get("producto",""),0,VIDA_DEFAULT,"[]"))
    con.commit(); con.close(); guardar_backup_servidor()
    return jsonify({"ok":True})

@app.route("/export")
def export():
    nombre=guardar_backup_servidor()
    return send_file(BACKUP_DIR/nombre, as_attachment=True)

@app.route("/backups")
def listar_backups():
    archivos=sorted(BACKUP_DIR.glob("ControlFixtures_*.xlsx"),key=lambda p:p.stat().st_mtime,reverse=True)
    lista="".join([f'<li><a href="/backups/{a.name}">{a.name}</a></li>' for a in archivos])
    return f"<h3>📂 Respaldos en servidor</h3><ul>{lista}</ul><a href='/'>← Regresar</a>"

@app.route("/backups/<nombre>")
def descargar_backup(nombre):
    ruta=BACKUP_DIR/nombre
    if not ruta.exists() or ".." in nombre: return "No encontrado",404
    return send_file(ruta,as_attachment=True)

@app.route("/comparador")
def comparador():
    return render_template_string("""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container p-4"><h3>🔍 Comparador de Logs ICT</h3><a href="/" class="btn btn-secondary btn-sm mb-3">← Fixtures</a>
    <div class="alert alert-info">Maestro: <b>{{ 'SI existe ✅' if existe else 'NO hay maestro ❌' }}</b></div>
    <div class="card p-3 mb-3"><h5>1. Log Maestro</h5><input type="file" id="fMaestro" class="form-control"><button class="btn btn-primary mt-2" onclick="subirMaestro()">💾 Guardar Maestro</button></div>
    <div class="card p-3 mb-3"><h5>2. Log a Comparar</h5><input type="file" id="fNuevo" class="form-control"><label class="mt-2">Tolerancia %</label><input type="number" id="tol" class="form-control" value="2"><button class="btn btn-success mt-2" onclick="comparar()">🔍 Comparar</button></div>
    <div id="resultado"></div></div>
    <script>
    async function subirMaestro(){let f=document.getElementById('fMaestro').files[0];if(!f)return alert('Elige maestro');let fd=new FormData();fd.append('file',f);let r=await fetch('/api/logs/maestro',{method:'POST',body:fd});let d=await r.json();alert(d.mensaje||d.error);location.reload();}
    async function comparar(){let f=document.getElementById('fNuevo').files[0];if(!f)return alert('Elige log');let fd=new FormData();fd.append('file',f);fd.append('tolerancia',document.getElementById('tol').value);let r=await fetch('/api/logs/comparar',{method:'POST',body:fd});let d=await r.json();if(d.error)return alert(d.error);
    let h=`<div class="card p-3"><h4>${d.coincidencia}% ${d.coincidencia>=95?'✅ APROBADO':'🔴 REVISAR'}</h4><p>Maestro ${d.totales.maestro} | Nuevo ${d.totales.nuevo} | Iguales ${d.totales.iguales} | Faltantes ${d.faltantes.length} | Límites alterados ${d.limites_alterados.length} | Alteradas ${d.alteradas.length}</p></div>`;
    h+=`<h5 class="mt-3 text-danger">❌ Faltantes</h5>`+d.faltantes.map(x=>`<div class="border p-2">${x.prueba}</div>`).join('');
    h+=`<h5 class="mt-3 text-danger">🔴 Límites alterados</h5>`+d.limites_alterados.map(x=>`<div class="border p-2"><b>${x.prueba}</b><br>${x.motivo}</div>`).join('');
    h+=`<h5 class="mt-3 text-danger">🔴 Alteradas</h5>`+d.alteradas.map(x=>`<div class="border p-2"><b>${x.prueba}</b><br>${x.motivo}</div>`).join('');
    document.getElementById('resultado').innerHTML=h;}
    </script>""", existe=MAESTRO_PATH.exists())

@app.route("/api/logs/maestro", methods=["POST"])
def subir_maestro():
    f=request.files.get("file")
    if not f: return jsonify({"error":"No hay archivo"}),400
    f.save(MAESTRO_PATH); return jsonify({"mensaje":"Maestro guardado ✅"})

@app.route("/api/logs/comparar", methods=["POST"])
def api_comparar():
    if not MAESTRO_PATH.exists(): return jsonify({"error":"Primero sube el Maestro"}),400
    f=request.files.get("file")
    if not f: return jsonify({"error":"Sube el log"}),400
    tol=float(request.form.get("tolerancia",2))
    res=comparar_logs_keysight(parsear_log_keysight(MAESTRO_PATH.read_text(errors="ignore")),
                               parsear_log_keysight(f.read().decode(errors="ignore")),tol)
    ts=hora_mx().strftime("%Y-%m-%d_%H-%M-%S")
    (LOG_DIR/f"comparacion_{ts}.json").write_text(json.dumps(res,indent=2,ensure_ascii=False))
    return jsonify(res)

if __name__ == "__main__":
    init_db()
    print("="*60)
    print("EN ESTE SERVIDOR:  http://127.0.0.1:5000")
    print("PARA LOS DEMAS:    http://10.1.36.61:5000")
    print("Base de datos en:", DB)
    print("="*60)
    # WAITRESS - ya no se cae como el servidor de desarrollo
    from waitress import serve
    serve(app, host="0.0.0.0", port=5000, threads=8)
