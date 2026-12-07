#python# app.py - Control Fixtures ICT Keysight V3 WEB
# pip install flask openpyxl
import sqlite3, csv, io, os
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string, send_file, redirect

app = Flask(__name__)
DB = "ControlFixtures.db"
VIDA_DEFAULT = 10000

def get_db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = get_db(); cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS fixtures (
        id INTEGER PRIMARY KEY AUTOINCREMENT, pn TEXT NOT NULL, sn TEXT UNIQUE NOT NULL,
        linea TEXT NOT NULL, descripcion TEXT, activaciones INTEGER DEFAULT 0,
        max_activaciones INTEGER DEFAULT 10000, fecha_alta TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS historial (
        id INTEGER PRIMARY KEY AUTOINCREMENT, sn TEXT NOT NULL,
        cantidad INTEGER NOT NULL, fecha TEXT NOT NULL, nota TEXT)""")
    con.commit(); con.close()
init_db()

def status(act, max_act):
    restante = 100 - (act/max_act*100 if max_act else 0)
    if restante > 50: return "VERDE", restante
    if restante > 20: return "NARANJA", restante
    return "ROJO", restante

HTML = """
<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Control Fixtures ICT Keysight - V3 Web</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
<style>
body{background:#f2f4f7} .card-kpi{border-radius:12px} .verde{background:#d4edda} .naranja{background:#ffe8b3} .rojo{background:#f8d7da}
.progress{height:10px} .alerta{animation: blink 1s infinite} @keyframes blink{50%{opacity:.5}}
</style></head>
<body>
<div class="container-fluid p-3">
<h3 class="fw-bold">🔧 Control Fixtures ICT Keysight <span class="badge bg-primary">V3 WEB</span> <span class="badge bg-success">En línea</span></h3>

<!-- KPIs -->
<div class="row g-2 my-2" id="kpis"></div>
<div id="alertaBox"></div>

<!-- Toolbar -->
<div class="card p-3 mb-3">
<div class="row g-2">
<div class="col-md-3"><input id="buscar" class="form-control" placeholder="🔍 Buscar PN, SN, Línea..." oninput="cargar()"></div>
<div class="col-md-9 d-flex gap-2 flex-wrap">
<button class="btn btn-success" data-bs-toggle="modal" data-bs-target="#modalAlta">➕ Alta Fixture</button>
<button class="btn btn-outline-primary" onclick="document.getElementById('fileImport').click()">📥 Importar Excel/CSV</button>
<input type="file" id="fileImport" hidden accept=".xlsx,.csv" onchange="importar(this)">
<a href="/export" class="btn btn-outline-secondary">📤 Exportar</a>
<a href="/plantilla" class="btn btn-outline-info">📄 Plantilla 30</a>
<button class="btn btn-outline-dark" onclick="cargar()">🔄 Actualizar</button>
</div></div></div>

<!-- Tabla -->
<div class="card p-3">
<div class="table-responsive"><table class="table table-hover align-middle">
<thead class="table-dark"><tr><th>PN</th><th>SN</th><th>Línea</th><th>Descripción</th><th>Activaciones</th><th>Vida Restante</th><th>Estado</th><th>Progreso</th><th>Acciones</th></tr></thead>
<tbody id="tabla"></tbody></table></div>
<p class="text-muted small">Tip: Clic en ✏️ para editar, en ➕ para sumar activaciones. Los cambios los ven todos en tiempo real.</p>
</div>

<!-- Historial -->
<div class="card p-3 mt-3"><h5>📋 Historial de Activaciones</h5><div id="historial" style="max-height:250px;overflow:auto"></div></div>
</div>

<!-- Modal Alta -->
<div class="modal fade" id="modalAlta"><div class="modal-dialog"><div class="modal-content"><div class="modal-header"><h5>Alta de Fixture</h5><button class="btn-close" data-bs-dismiss="modal"></button></div>
<div class="modal-body d-grid gap-2">
<input id="f_pn" class="form-control" placeholder="PN *"><input id="f_sn" class="form-control" placeholder="SN *">
<input id="f_linea" class="form-control" placeholder="Línea *"><input id="f_desc" class="form-control" placeholder="Descripción">
<input id="f_act" type="number" class="form-control" placeholder="Activaciones actuales" value="0">
<input id="f_max" type="number" class="form-control" placeholder="Max Activaciones" value="10000">
<button class="btn btn-success" onclick="alta()">Guardar</button></div></div></div></div>

<!-- Modal Editar / Sumar -->
<div class="modal fade" id="modalEdit"><div class="modal-dialog"><div class="modal-content"><div class="modal-header"><h5>Editar / Sumar Activaciones</h5><button class="btn-close" data-bs-dismiss="modal"></button></div>
<div class="modal-body d-grid gap-2">
<input type="hidden" id="e_old_sn"><input id="e_pn" class="form-control" placeholder="PN"><input id="e_sn" class="form-control" placeholder="SN">
<input id="e_linea" class="form-control" placeholder="Línea"><input id="e_desc" class="form-control" placeholder="Descripción">
<input id="e_act" type="number" class="form-control" placeholder="Activaciones"><input id="e_max" type="number" class="form-control" placeholder="Max">
<input id="e_sumar" type="number" class="form-control" placeholder="➕ Sumar activaciones (ej. 150)"><input id="e_nota" class="form-control" placeholder="Nota (ej. Turno 1)">
<div class="d-flex gap-2"><button class="btn btn-primary flex-fill" onclick="guardarEdicion()">💾 Guardar Edición</button>
<button class="btn btn-warning flex-fill" onclick="sumar()">🔄 Sumar Activaciones</button></div>
<button class="btn btn-danger" onclick="eliminar()">🗑️ Eliminar Fixture</button></div></div></div></div>

<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
<script>
let fixtures=[];
async function cargar(){
  let q=document.getElementById('buscar').value;
  let r=await fetch('/api/fixtures?q='+encodeURIComponent(q)); let d=await r.json(); fixtures=d.fixtures;
  let v=d.kpis.verde, n=d.kpis.naranja, ro=d.kpis.rojo, tot=d.kpis.total;
  document.getElementById('kpis').innerHTML=`
    <div class="col-6 col-md-3"><div class="card card-kpi p-3 text-center"><h6>Total</h6><h3>${tot} / 30</h3></div></div>
    <div class="col-6 col-md-3"><div class="card card-kpi p-3 text-center bg-success text-white"><h6>🟢 Verdes</h6><h3>${v}</h3></div></div>
    <div class="col-6 col-md-3"><div class="card card-kpi p-3 text-center bg-warning"><h6>🟠 Naranjas</h6><h3>${n}</h3></div></div>
    <div class="col-6 col-md-3"><div class="card card-kpi p-3 text-center bg-danger text-white"><h6>🔴 Rojos</h6><h3>${ro}</h3></div></div>`;
  document.getElementById('alertaBox').innerHTML = ro>0 ? `<div class="alert alert-danger alerta fw-bold">⚠️ ALERTA: ${ro} fixture(s) en ROJO: ${d.rojos.join(', ')} - Programa mantenimiento / reemplazo</div>` : `<div class="alert alert-success">✅ Sin alertas - Todos los fixtures en buen estado</div>`;
  document.getElementById('tabla').innerHTML = fixtures.map(f=>`
    <tr class="${f.estado.toLowerCase()}"><td>${f.pn}</td><td><b>${f.sn}</b></td><td>${f.linea}</td><td>${f.descripcion}</td>
    <td>${f.activaciones} / ${f.max_activaciones}</td><td>${f.restante.toFixed(1)}%</td>
    <td><span class="badge ${f.estado=='VERDE'?'bg-success':f.estado=='NARANJA'?'bg-warning text-dark':'bg-danger'}">${f.estado}</span></td>
    <td><div class="progress"><div class="progress-bar ${f.estado=='VERDE'?'bg-success':f.estado=='NARANJA'?'bg-warning':'bg-danger'}" style="width:${f.restante}%"></div></div><small>${f.restante.toFixed(0)}% restante</small></td>
    <td><button class="btn btn-sm btn-primary" onclick='editar(${JSON.stringify(f)})'>✏️</button></td></tr>`).join('');
  let h=await (await fetch('/api/historial')).json();
  document.getElementById('historial').innerHTML = h.map(x=>`<div class="border-bottom py-1"><small>${x.fecha} | <b>${x.sn}</b> | +${x.cantidad} | ${x.nota}</small></div>`).join('') || '<small>Sin historial</small>';
}
async function alta(){
  let body={pn:f_pn.value, sn:f_sn.value, linea:f_linea.value, descripcion:f_desc.value, activaciones:parseInt(f_act.value||0), max_activaciones:parseInt(f_max.value||10000)};
  let r=await fetch('/api/fixtures',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  let d=await r.json(); if(d.error) alert(d.error); else {location.reload();}
}
function editar(f){
  e_old_sn.value=f.sn; e_pn.value=f.pn; e_sn.value=f.sn; e_linea.value=f.linea; e_desc.value=f.descripcion; e_act.value=f.activaciones; e_max.value=f.max_activaciones; e_sumar.value=''; e_nota.value='';
  new bootstrap.Modal(document.getElementById('modalEdit')).show();
}
async function guardarEdicion(){
  let body={pn:e_pn.value, sn:e_sn.value, linea:e_linea.value, descripcion:e_desc.value, activaciones:parseInt(e_act.value), max_activaciones:parseInt(e_max.value)};
  await fetch('/api/fixtures/'+encodeURIComponent(e_old_sn.value),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  location.reload();
}
async function sumar(){
  let cant=parseInt(e_sumar.value||0); if(!cant) return alert('Pon cuantas activaciones sumas');
  let r=await fetch('/api/activar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sn:e_old_sn.value,cantidad:cant,nota:e_nota.value||'Actualizacion web'})});
  let d=await r.json(); if(d.alerta_rojo) alert('⚠️ ALERTA: Este fixture ya quedo en ROJO. Programa mantenimiento.');
  location.reload();
}
async function eliminar(){ if(!confirm('¿Eliminar '+e_old_sn.value+'?')) return; await fetch('/api/fixtures/'+encodeURIComponent(e_old_sn.value),{method:'DELETE'}); location.reload(); }
async function importar(input){
  let fd=new FormData(); fd.append('file', input.files[0]);
  let r=await fetch('/import',{method:'POST',body:fd}); let d=await r.json(); alert(d.mensaje); cargar();
}
cargar(); setInterval(cargar, 10000); // auto-actualiza cada 10 seg para todos
</script></body></html>
"""

@app.route("/")
def index(): return render_template_string(HTML)

@app.route("/api/fixtures")
def api_fixtures():
    q = request.args.get("q","")
    con = get_db(); cur = con.cursor()
    if q:
        like = f"%{q}%"
        cur.execute("SELECT * FROM fixtures WHERE pn LIKE ? OR sn LIKE ? OR linea LIKE ? ORDER BY linea, sn", (like,like,like))
    else:
        cur.execute("SELECT * FROM fixtures ORDER BY linea, sn")
    rows = cur.fetchall(); con.close()
    out=[]; verde=naranja=rojo=0; rojos=[]
    for r in rows:
        est, rest = status(r["activaciones"], r["max_activaciones"])
        if est=="VERDE": verde+=1
        elif est=="NARANJA": naranja+=1
        else: rojo+=1; rojos.append(r["sn"])
        out.append({"pn":r["pn"],"sn":r["sn"],"linea":r["linea"],"descripcion":r["descripcion"] or "","activaciones":r["activaciones"],"max_activaciones":r["max_activaciones"],"estado":est,"restante":rest})
    return jsonify({"fixtures":out,"kpis":{"total":len(out),"verde":verde,"naranja":naranja,"rojo":rojo},"rojos":rojos})

@app.route("/api/fixtures", methods=["POST"])
def api_add():
    d=request.json
    if not d.get("pn") or not d.get("sn") or not d.get("linea"): return jsonify({"error":"PN, SN y Linea obligatorios"}),400
    con=get_db(); cur=con.cursor()
    try:
        cur.execute("INSERT INTO fixtures (pn,sn,linea,descripcion,activaciones,max_activaciones,fecha_alta) VALUES (?,?,?,?,?,?,?)",
                    (d["pn"],d["sn"],d["linea"],d.get("descripcion",""),d.get("activaciones",0),d.get("max_activaciones",VIDA_DEFAULT),datetime.now().strftime("%Y-%m-%d %H:%M")))
        con.commit()
    except sqlite3.IntegrityError: return jsonify({"error":"SN ya existe"}),400
    finally: con.close()
    return jsonify({"ok":True})

@app.route("/api/fixtures/<sn>", methods=["PUT","DELETE"])
def api_edit(sn):
    con=get_db(); cur=con.cursor()
    if request.method=="PUT":
        d=request.json
        cur.execute("UPDATE fixtures SET pn=?,sn=?,linea=?,descripcion=?,activaciones=?,max_activaciones=? WHERE sn=?",
                    (d["pn"],d["sn"],d["linea"],d.get("descripcion",""),d["activaciones"],d["max_activaciones"],sn))
    else:
        cur.execute("DELETE FROM fixtures WHERE sn=?", (sn,))
    con.commit(); con.close(); return jsonify({"ok":True})

@app.route("/api/activar", methods=["POST"])
def api_activar():
    d=request.json; sn=d["sn"]; cant=int(d["cantidad"])
    con=get_db(); cur=con.cursor()
    cur.execute("UPDATE fixtures SET activaciones=activaciones+? WHERE sn=?", (cant,sn))
    cur.execute("INSERT INTO historial (sn,cantidad,fecha,nota) VALUES (?,?,?,?)", (sn,cant,datetime.now().strftime("%Y-%m-%d %H:%M"),d.get("nota","Web")))
    cur.execute("SELECT activaciones,max_activaciones FROM fixtures WHERE sn=?", (sn,))
    row=cur.fetchone(); con.commit(); con.close()
    est,_=status(row["activaciones"],row["max_activaciones"]) if row else ("",0)
    return jsonify({"ok":True,"alerta_rojo": est=="ROJO"})

@app.route("/api/historial")
def api_hist():
    con=get_db(); cur=con.cursor()
    cur.execute("SELECT sn,cantidad,fecha,nota FROM historial ORDER BY id DESC LIMIT 100")
    rows=[dict(r) for r in cur.fetchall()]; con.close(); return jsonify(rows)

@app.route("/plantilla")
def plantilla():
    try:
        import openpyxl
        wb=openpyxl.Workbook(); ws=wb.active; ws.title="Fixtures"
        ws.append(["PN","SN","Linea","Descripcion","Activaciones","Max_Activaciones"])
        for i in range(1,31): ws.append([f"PN-ICT-{i:02d}",f"SN-KEY-{1000+i}",f"L{i%3+1}",f"Fixture ICT Keysight {i}",0,VIDA_DEFAULT])
        bio=io.BytesIO(); wb.save(bio); bio.seek(0)
        return send_file(bio, download_name="Plantilla_30_Fixtures.xlsx", as_attachment=True)
    except:
        bio=io.StringIO(); w=csv.writer(bio); w.writerow(["PN","SN","Linea","Descripcion","Activaciones","Max_Activaciones"])
        for i in range(1,31): w.writerow([f"PN-ICT-{i:02d}",f"SN-KEY-{1000+i}",f"L{i%3+1}",f"Fixture ICT Keysight {i}",0,VIDA_DEFAULT])
        bio.seek(0); return send_file(io.BytesIO(bio.getvalue().encode()), download_name="Plantilla_30_Fixtures.csv", as_attachment=True)

@app.route("/export")
def export():
    con=get_db(); cur=con.cursor(); cur.execute("SELECT * FROM fixtures ORDER BY linea, sn"); rows=cur.fetchall(); con.close()
    try:
        import openpyxl
        wb=openpyxl.Workbook(); ws=wb.active; ws.append(["PN","SN","Linea","Descripcion","Activaciones","Max_Activaciones","Vida Restante %","Estado"])
        for r in rows:
            est,rest=status(r["activaciones"],r["max_activaciones"]); ws.append([r["pn"],r["sn"],r["linea"],r["descripcion"],r["activaciones"],r["max_activaciones"],round(rest,1),est])
        bio=io.BytesIO(); wb.save(bio); bio.seek(0); return send_file(bio, download_name="ControlFixtures.xlsx", as_attachment=True)
    except:
        bio=io.StringIO(); w=csv.writer(bio); w.writerow(["PN","SN","Linea","Descripcion","Activaciones","Max_Activaciones"])
        for r in rows: w.writerow([r["pn"],r["sn"],r["linea"],r["descripcion"],r["activaciones"],r["max_activaciones"]])
        bio.seek(0); return send_file(io.BytesIO(bio.getvalue().encode()), download_name="ControlFixtures.csv", as_attachment=True)

@app.route("/import", methods=["POST"])
def do_import():
    f=request.files.get("file")
    if not f: return jsonify({"mensaje":"No se subio archivo"})
    count=0; con=get_db(); cur=con.cursor()
    try:
        if f.filename.endswith(".xlsx"):
            import openpyxl; wb=openpyxl.load_workbook(f); ws=wb.active
            for row in list(ws.values)[1:]:
                if not row[0] or not row[1]: continue
                cur.execute("INSERT OR IGNORE INTO fixtures (pn,sn,linea,descripcion,activaciones,max_activaciones,fecha_alta) VALUES (?,?,?,?,?,?,?)",
                            (str(row[0]),str(row[1]),str(row[2] or ""),str(row[3] or ""),int(row[4] or 0),int(row[5] or VIDA_DEFAULT),datetime.now().strftime("%Y-%m-%d %H:%M"))); count+=1
        else:
            text=f.read().decode(); reader=csv.DictReader(io.StringIO(text))
            for row in reader:
                cur.execute("INSERT OR IGNORE INTO fixtures (pn,sn,linea,descripcion,activaciones,max_activaciones,fecha_alta) VALUES (?,?,?,?,?,?,?)",
                            (row["PN"],row["SN"],row["Linea"],row.get("Descripcion",""),int(row.get("Activaciones") or 0),int(row.get("Max_Activaciones") or VIDA_DEFAULT),datetime.now().strftime("%Y-%m-%d %H:%M"))); count+=1
        con.commit()
    except Exception as e: return jsonify({"mensaje":f"Error: {e}"})
    finally: con.close()
    return jsonify({"mensaje":f"Se importaron {count} fixtures"})

if __name__=="__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
