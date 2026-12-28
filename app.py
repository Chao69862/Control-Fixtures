# app.py V6.5 Neon - LENOVO 2026 - Fixtures ICT + NPI + Pendientes + Docs + Fallas + FCT/BST
import os, io, json
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from flask import Flask, request, jsonify, render_template_string, send_file, session, redirect
import psycopg2
from psycopg2.extras import RealDictCursor

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cambia-esto")
DATABASE_URL = os.environ.get("DATABASE_URL")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin123")
VIDA_MAX = 60000
FAMILIAS = ['S219', 'F4200', 'S419']

def hora(): return datetime.now(ZoneInfo("America/Mexico_City"))
def db(): return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
def es_admin(): return session.get("admin") == True

def detectar_familia(modelo):
    m = str(modelo or '').upper()
    for fam in FAMILIAS:
        if fam in m:
            return fam
    return 'OTRA'

def init_db():
    con=db(); cur=con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS fixtures(
        fix_id TEXT PRIMARY KEY, mp_npi TEXT DEFAULT '', tipo TEXT DEFAULT '',
        usi_id TEXT DEFAULT '', producto TEXT DEFAULT '', asset_number TEXT DEFAULT '',
        activaciones INTEGER DEFAULT 0, max_activaciones INTEGER DEFAULT 60000,
        set_probes TEXT DEFAULT '{}')""")
    for col in ["mp_npi TEXT DEFAULT ''","tipo TEXT DEFAULT ''","usi_id TEXT DEFAULT ''","asset_number TEXT DEFAULT ''"]:
        cur.execute(f"ALTER TABLE fixtures ADD COLUMN IF NOT EXISTS {col}")
    cur.execute("""CREATE TABLE IF NOT EXISTS historial(
        id SERIAL PRIMARY KEY, fix_id TEXT, cantidad INTEGER, fecha TEXT, nota TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS npi_models(
        id SERIAL PRIMARY KEY, modelo TEXT NOT NULL, fase TEXT NOT NULL,
        build_date DATE, qty_planeada INTEGER DEFAULT 0, qty_construida INTEGER DEFAULT 0,
        fix_id TEXT DEFAULT '', asset_number TEXT DEFAULT '',
        set_validado TEXT DEFAULT 'No', programa TEXT DEFAULT '', fpy NUMERIC DEFAULT 0,
        owner TEXT DEFAULT '', riesgo TEXT DEFAULT '', fecha_compromiso DATE,
        gate_fixture TEXT DEFAULT 'Amarillo', gate_programa TEXT DEFAULT 'Amarillo',
        gate_material TEXT DEFAULT 'Amarillo', gate_documentacion TEXT DEFAULT 'Amarillo',
        gate_validacion TEXT DEFAULT 'Amarillo', UNIQUE(modelo, fase))""")
    cur.execute("""CREATE TABLE IF NOT EXISTS npi_historial(
        id SERIAL PRIMARY KEY, npi_id INTEGER, modelo TEXT, fase TEXT,
        cambio TEXT, usuario TEXT, fecha TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS pendientes(
        id SERIAL PRIMARY KEY, actividad TEXT NOT NULL, ponderacion INTEGER DEFAULT 5,
        owner TEXT DEFAULT '', fecha_compromiso DATE, estado TEXT DEFAULT 'Abierto', creado TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS npi_docs(
        id SERIAL PRIMARY KEY, npi_id INTEGER, tipo TEXT, nombre TEXT,
        realizado BOOLEAN DEFAULT FALSE, notas TEXT, archivo BYTEA, archivo_nombre TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS npi_fallas(
        id SERIAL PRIMARY KEY, npi_id INTEGER, falla TEXT, categoria TEXT,
        piezas_afectadas INTEGER DEFAULT 0, contribucion_yield NUMERIC DEFAULT 0,
        accion TEXT DEFAULT '', fecha TEXT)""")
    # ===== NUEVO FCT/BST =====
    cur.execute("""CREATE TABLE IF NOT EXISTS fct_bst_tests(
        id SERIAL PRIMARY KEY,
        serial TEXT, familia TEXT, modelo TEXT, subensamble TEXT,
        station TEXT, machine_id TEXT, test_result TEXT,
        fault_desc TEXT, fault_step TEXT, fault_code TEXT,
        test_start TIMESTAMP, log_file TEXT,
        UNIQUE(serial, station, test_start))""")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_fct_familia ON fct_bst_tests(familia, station)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_fct_machine ON fct_bst_tests(machine_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_fct_falla ON fct_bst_tests(fault_desc)")
    con.commit(); cur.close(); con.close()

def estado_fixture(act):
    if act >= 54000: return "ROJO","danger"
    if act >= 30000: return "AMARILLO","warning"
    return "VERDE","success"

def estado_npi(row, fixture_act, tiene_probes):
    gates = [row.get("gate_fixture"), row.get("gate_programa"), row.get("gate_material"), row.get("gate_documentacion"), row.get("gate_validacion")]
    if fixture_act >= 54000: gates[0] = "Rojo"
    elif fixture_act >= 30000 and gates[0] == "Verde": gates[0] = "Amarillo"
    fpy = float(row.get("fpy") or 0)
    if fixture_act >= 54000 or "Rojo" in gates or not tiene_probes or not (row.get("programa") or "").strip():
        return "ROJO", "danger", gates, "Fixture >=90% / Sin set / Sin programa / Gate en rojo"
    if fixture_act >= 30000 or "Amarillo" in gates or fpy < 95 or (row.get("set_validado") == "No"):
        return "AMARILLO", "warning", gates, "Fixture 50-89% / FPY bajo / Gate amarillo / Set no validado"
    return "VERDE", "success", gates, "Build en fecha, fixture <50%, FPY en meta"

def log_npi(npi_id, modelo, fase, cambio, usuario="Admin"):
    try:
        con=db(); cur=con.cursor()
        cur.execute("INSERT INTO npi_historial(npi_id,modelo,fase,cambio,usuario,fecha) VALUES(%s,%s,%s,%s,%s,%s)",
            (npi_id, modelo, fase, cambio, usuario, hora().strftime("%Y-%m-%d %H:%M")))
        con.commit(); cur.close(); con.close()
    except: pass

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        if request.form.get("pass")==ADMIN_PASS:
            session["admin"]=True; return redirect("/")
        return "Clave incorrecta <a href='/login'>intentar</a>"
    return "<form method='post' style='font-family:sans-serif;padding:30px'><h3>Admin</h3><input type='password' name='pass'><button>Entrar</button></form>"

@app.route("/logout")
def logout(): session.clear(); return redirect("/")

@app.route("/")
def index():
    init_db(); con=db(); cur=con.cursor()
    cur.execute("SELECT * FROM fixtures ORDER BY producto, fix_id"); rows=cur.fetchall()
    cur.execute("SELECT COALESCE(SUM(activaciones),0) s, COUNT(*) c FROM fixtures"); tot=cur.fetchone()
    cur.close(); con.close()
    rojos=[]; amarillos=[]; verdes=0
    for r in rows:
        est,_=estado_fixture(r["activaciones"])
        if est=="ROJO": rojos.append(r["fix_id"])
        elif est=="AMARILLO": amarillos.append(r["fix_id"])
        else: verdes+=1
    total_fixtures = tot['c'] or 1
    pct_general = min(100,(tot['s']/(total_fixtures*VIDA_MAX))*100)
    color_general = "danger" if rojos else ("warning" if amarillos else "success")
    if rojos:
        alerta=f"""<div class='alert alert-danger sticky-top shadow' style='top:0;z-index:1000'><b>🔴 ALERTA: {len(rojos)} FIXTURE(S) EN ROJO</b><br><small>{", ".join(rojos)}</small></div>"""
    elif amarillos:
        alerta=f"""<div class='alert alert-warning sticky-top shadow' style='top:0;z-index:1000'><b>🟡 {len(amarillos)} EN AMARILLO</b><br><small>{", ".join(amarillos)}</small></div>"""
    else:
        alerta="""<div class='alert alert-success sticky-top' style='top:0;z-index:1000'><b>✅ Sin fixtures en rojo</b></div>"""
    filas=""
    for r in rows:
        est,color=estado_fixture(r["activaciones"])
        rest=max(0,VIDA_MAX-r["activaciones"]); pct=min(100,(r["activaciones"]/VIDA_MAX)*100)
        barra=f"""<div class='progress' style='height:18px'><div class='progress-bar bg-{color}' style='width:{pct:.1f}%'>{pct:.0f}%</div></div><small>{r['activaciones']:,} / 60,000 - Restan {rest:,}</small>"""
        try: probes=json.loads(r["set_probes"] or "{}")
        except: probes={}
        if probes:
            total_pines=sum(v for v in probes.values() if isinstance(v,(int,float)))
            lista="<br>".join([f"{k}: <b>{v}</b>" for k,v in probes.items()])
            probes_html=f"<details><summary><b>{int(total_pines)} pines</b> - ver tipos</summary><small>{lista}</small></details>"
        else: probes_html="<small class='text-muted'>Sin set registrado</small>"
        btn_reset=f"<button class='btn btn-sm btn-outline-danger' onclick=\"resetPin('{r['fix_id']}')\">Reemplazo pines</button>" if es_admin() else ""
        filas+=f"""<tr><td>{r['mp_npi']}</td><td>{r['tipo']}</td><td><b>{r['fix_id']}</b><br><small>{r['usi_id']}</small></td>
        <td>{r['producto']}<br><small>Asset {r['asset_number']}</small></td><td style='min-width:190px'>{barra}</td>
        <td><span class='badge bg-{color}'>{est}</span></td><td>{probes_html}</td>
        <td><input type='number' id='c_{r['fix_id']}' value='1' style='width:70px'>
        <button class='btn btn-sm btn-primary' onclick="sumar('{r['fix_id']}')">+ Sumar</button> {btn_reset}</td></tr>"""
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir Admin</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Entrar Admin</a>"
    importar="""<div class='card p-3 mb-3'><h5>Importar LENOVO_2026_FIXTURE.xlsx (solo Admin)</h5>
    <input type='file' id='fExcel' class='form-control'><button class='btn btn-warning mt-2' onclick='importar()'>📥 Importar a Neon</button>
    <div class='progress mt-2' style='height:22px;display:none' id='boxBarraImport'><div id='barraImport' class='progress-bar progress-bar-striped progress-bar-animated bg-warning' style='width:0%'>0%</div></div>
    <small id='txtImport'></small></div>""" if es_admin() else "<div class='alert alert-warning'>Modo Operador: solo sumar activaciones.</div>"
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">{alerta}
    <div class="d-flex justify-content-between align-items-center"><h3>Control Fixtures Lenovo ICT <span class="badge bg-success">V6.5 Neon</span></h3>
    <div><a href="/npi" class="btn btn-primary">📋 NPI Tracker</a> <a href="/fct_bst" class="btn btn-success">🧪 FCT / BST</a> {admin}</div></div>
    <div class="card p-3 mb-3"><div class="d-flex justify-content-between"><b>Avance General de Vida</b><b>{pct_general:.1f}% consumido</b></div>
    <div class="progress" style="height:24px"><div class="progress-bar bg-{color_general}" style="width:{pct_general:.1f}%">{pct_general:.1f}%</div></div>
    <div class="mt-2 d-flex gap-2 flex-wrap"><span class="badge bg-success">🟢 VERDE: {verdes}</span><span class="badge bg-warning text-dark">🟡 AMARILLO: {len(amarillos)}</span><span class="badge bg-danger">🔴 ROJO: {len(rojos)}</span><span class="badge bg-secondary">Total: {tot['c']} | Suma Counter: {tot['s']:,}</span></div>
    <small>Vida max: 60,000 | Amarillo desde 30,000 (50%) | Rojo desde 54,000 (90%) <a href="/export" class="btn btn-outline-secondary btn-sm">📤 Exportar</a></small></div>
    {importar}
    <input class="form-control mb-2" placeholder="Buscar Fix Id, Assembly, USI..." onkeyup="buscar(this.value)">
    <table class="table table-striped table-sm" id="tabla"><tr><th>MP/NPI</th><th>Type</th><th>Fix Id</th><th>Assembly</th><th>Counter / Barra</th><th>Estado</th><th>Set de Probes</th><th>Accion</th></tr>{filas}</table></div>
    <script>
    function buscar(q){{q=q.toLowerCase();document.querySelectorAll('#tabla tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function sumar(id){{let c=document.getElementById('c_'+id).value;let r=await fetch('/api/activar',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id,cantidad:c}})}});let d=await r.json();if(d.rojo)alert('🔴 ROJO: necesita reemplazo de pines');else if(d.amarillo)alert('🟡 AMARILLO: programar reemplazo de pines');location.reload();}}
    async function resetPin(id){{if(!confirm('¿Ya se hizo reemplazo de pines en '+id+'? Counter pasara a 0'))return;await fetch('/api/reset_pines',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id}})}});location.reload();}}
    function importar(){{let f=document.getElementById('fExcel').files[0];if(!f)return alert('Elige tu Excel');let fd=new FormData();fd.append('file',f);let xhr=new XMLHttpRequest();let box=document.getElementById('boxBarraImport');let bar=document.getElementById('barraImport');let txt=document.getElementById('txtImport');box.style.display='block';xhr.upload.onprogress=function(e){{if(e.lengthComputable){{let p=Math.round(e.loaded/e.total*100);bar.style.width=p+'%';bar.innerText=p+'%';txt.innerText='Subiendo... '+p+'%';}}}};xhr.onload=function(){{let d=JSON.parse(xhr.responseText);alert(d.mensaje||d.error);location.reload();}};xhr.open('POST','/api/import',true);xhr.send(fd);}}
    </script>""")

@app.route("/npi")
def npi_page():
    init_db(); con=db(); cur=con.cursor()
    cur.execute("SELECT fix_id, producto, asset_number, activaciones, set_probes FROM fixtures ORDER BY fix_id")
    fixtures = cur.fetchall()
    fix_map = {f["fix_id"]: f for f in fixtures}
    cur.execute("SELECT * FROM npi_models ORDER BY build_date NULLS LAST, modelo, fase")
    models = cur.fetchall()
    hoy = date.today(); total = len(models)
    fpy_sum=0; fpy_n=0; ready=0; issues_viejos=0
    for m in models:
        if m["fpy"]: fpy_sum+=float(m["fpy"]); fpy_n+=1
    filas=""; rojos_npi=[]; amarillos_npi=[]
    for m in models:
        fx = fix_map.get(m["fix_id"] or "")
        act = fx["activaciones"] if fx else 0
        try: probes = json.loads(fx["set_probes"] or "{}") if fx else {}
        except: probes={}
        tiene_probes = bool(probes)
        total_pines = sum(v for v in probes.values() if isinstance(v,(int,float))) if tiene_probes else 0
        est, color, gates, motivo = estado_npi(m, act, tiene_probes)
        if est=="ROJO": rojos_npi.append(f"{m['modelo']} {m['fase']}")
        elif est=="AMARILLO": amarillos_npi.append(f"{m['modelo']} {m['fase']}")
        if est=="VERDE": ready+=1
        avance = (m["qty_construida"]/m["qty_planeada"]*100) if (m["qty_planeada"] or 0) else 0
        gates_html = " ".join([f"<span class='badge bg-{'success' if g=='Verde' else 'danger' if g=='Rojo' else 'warning text-dark'}'>{n[:3]}:{g}</span>" for n,g in zip(["Fix","Prog","Mat","Doc","Val"], gates)])
        viejo = ""
        if m["fecha_compromiso"] and m["fecha_compromiso"] < hoy - timedelta(days=7) and est!="VERDE":
            viejo = " <span class='badge bg-dark'>Issue >7 días</span>"; issues_viejos+=1
        filas+=f"""<tr><td><b>{m['modelo']}</b><br><small>{m['fase']}</small></td>
        <td>{m['build_date'] or '-'}<br><small>Comp: {m['fecha_compromiso'] or '-'}</small>{viejo}</td>
        <td>{m['qty_construida'] or 0} / {m['qty_planeada'] or 0}<br><div class='progress' style='height:14px'><div class='progress-bar bg-{color}' style='width:{avance:.0f}%'>{avance:.0f}%</div></div></td>
        <td><b>{m['fix_id'] or '-'}</b><br><small>Asset {m['asset_number'] or (fx['asset_number'] if fx else '-')}</small><br><small>Counter {act:,} - {estado_fixture(act)[0]}<br>{total_pines} pines - Validado: {m['set_validado']}</small></td>
        <td>{m['programa'] or '-'}<br><small>FPY: {m['fpy'] or 0}%</small></td>
        <td>{gates_html}<br><small>{motivo}</small></td><td>{m['owner'] or '-'}</td>
        <td><span class='badge bg-{color}'>{est}</span></td>
        <td>{m['riesgo'] or '-'}<br><small>{motivo}</small></td>
        <td><button class='btn btn-sm btn-outline-primary' onclick="editar({m['id']})">Editar</button>
        {"<button class='btn btn-sm btn-outline-danger' onclick=\"eliminar("+str(m['id'])+")\">Borrar</button>" if es_admin() else ""}</td></tr>"""
    fpy_prom = (fpy_sum/fpy_n) if fpy_n else 0
    readiness = (ready/total*100) if total else 0
    esta_semana = [m for m in models if m["build_date"] and hoy <= m["build_date"] <= hoy+timedelta(days=7)]
    siguiente = [m for m in models if m["build_date"] and hoy+timedelta(days=8) <= m["build_date"] <= hoy+timedelta(days=14)]
    opciones = "".join([f"<option value='{f['fix_id']}'>{f['fix_id']} - {f['producto']} - {f['activaciones']:,} - {estado_fixture(f['activaciones'])[0]}</option>" for f in fixtures])
    opciones_npi = "".join([f"<option value='{m['id']}'>{m['modelo']} - {m['fase']} - Build {m['build_date'] or 'sin fecha'}</option>" for m in models])
    cur.close(); con.close()
    admin_btn = "<a href='/logout' class='btn btn-danger btn-sm'>Salir Admin</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Entrar Admin</a>"
    form_npi = f"""<div class='card p-3 mb-3'><h5>Nuevo / Editar Modelo NPI</h5><form id='formNpi' class='row g-2'>
    <div class='col-md-3'><label>Modelo / Assembly *</label><input name='modelo' class='form-control' placeholder='5B11xxxx' required></div>
    <div class='col-md-2'><label>Fase *</label><select name='fase' class='form-control'><option>EVT</option><option>DVT</option><option>PVT</option><option>MPS</option></select></div>
    <div class='col-md-2'><label>Build date</label><input type='date' name='build_date' class='form-control'></div>
    <div class='col-md-2'><label>Qty planeada</label><input type='number' name='qty_planeada' class='form-control' value='0'></div>
    <div class='col-md-2'><label>Qty construida</label><input type='number' name='qty_construida' class='form-control' value='0'></div>
    <div class='col-md-3'><label>Fixture ID *</label><select name='fix_id' class='form-control' required><option value=''>Elige fixture...</option>{opciones}</select></div>
    <div class='col-md-2'><label>Set validado</label><select name='set_validado' class='form-control'><option>No</option><option>Sí</option></select></div>
    <div class='col-md-2'><label>Programa / versión</label><input name='programa' class='form-control' placeholder='v1.3'></div>
    <div class='col-md-2'><label>FPY %</label><input type='number' step='0.1' name='fpy' class='form-control' value='0'></div>
    <div class='col-md-2'><label>Owner</label><input name='owner' class='form-control' placeholder='TE / ME'></div>
    <div class='col-md-2'><label>Fecha compromiso</label><input type='date' name='fecha_compromiso' class='form-control'></div>
    <div class='col-md-12'><label>Riesgo / Bloqueo</label><input name='riesgo' class='form-control' placeholder='Faltan pines tipo X'></div>
    <div class='col-md-12'><b>Gates:</b> Fixture <select name='gate_fixture'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    Programa <select name='gate_programa'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    Material <select name='gate_material'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    Documentación <select name='gate_documentacion'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    Validación <select name='gate_validacion'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select></div>
    <div class='col-md-12'><input type='hidden' name='id' id='npi_id'><button class='btn btn-success'>💾 Guardar NPI</button> <button type='button' class='btn btn-secondary' onclick='limpiar()'>Limpiar</button></div></form></div>""" if es_admin() else "<div class='alert alert-warning'>Modo Operador: solo ver NPI. Entra como Admin para editar.</div>"
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">
    <div class="d-flex justify-content-between"><h3>📋 NPI Tracker <span class="badge bg-primary">V6.5</span></h3><div><a href="/" class="btn btn-outline-secondary">← Fixtures ICT</a> <a href="/fct_bst" class="btn btn-success">🧪 FCT / BST</a> {admin_btn}</div></div>
    <div class="alert alert-{'danger' if rojos_npi else 'warning' if amarillos_npi else 'success'}">
      <b>🔴 ROJO: {len(rojos_npi)} | 🟡 AMARILLO: {len(amarillos_npi)} | 🟢 VERDE: {ready}</b><br>
      <small>Rojo: {", ".join(rojos_npi) or "Ninguno"}<br>Amarillo: {", ".join(amarillos_npi) or "Ninguno"}</small></div>
    <div class="row mb-3">
      <div class="col"><div class="card p-3 text-center"><b>Total Builds</b><h4>{total}</h4><small>Modelo/Fase</small></div></div>
      <div class="col"><div class="card p-3 text-center"><b>FPY Promedio</b><h4>{fpy_prom:.1f}%</h4></div></div>
      <div class="col"><div class="card p-3 text-center"><b>Fixture Readiness</b><h4>{readiness:.0f}%</h4><small>En verde</small></div></div>
      <div class="col"><div class="card p-3 text-center"><b>Issues >7 días</b><h4>{issues_viejos}</h4></div></div>
      <div class="col"><div class="card p-3 text-center"><b>Esta semana</b><h4>{len(esta_semana)}</h4></div></div>
      <div class="col"><div class="card p-3 text-center"><b>Próxima semana</b><h4>{len(siguiente)}</h4></div></div>
    </div>
    <div class="card p-3 mb-3"><h5>Cadencia semanal - Junta 30 min</h5>
    <b>Esta semana:</b> {", ".join([f"{m['modelo']} {m['fase']} ({m['build_date']})" for m in esta_semana]) or "Sin builds"}<br>
    <b>Siguiente:</b> {", ".join([f"{m['modelo']} {m['fase']} ({m['build_date']})" for m in siguiente]) or "Sin builds"}<br>
    <small>Revisar: modelos en amarillo/rojo y por qué, fixtures que van a entrar en amarillo antes del próximo build, acciones con owner y fecha.</small></div>
    {form_npi}
    <div class="table-responsive"><table class="table table-striped table-sm"><tr><th>Modelo / Fase</th><th>Build / Compromiso</th><th>Qty / Avance</th><th>Fixture + Asset + Counter</th><th>Programa / FPY</th><th>Gates + Motivo</th><th>Owner</th><th>Estado</th><th>Riesgo / Bloqueo</th><th>Acción</th></tr>{filas}</table></div>
    <div class="card p-3 mb-3"><h5>📝 Pendientes Generales - Ponderación 1 a 10</h5>
    <div id="listaPend">Cargando...</div>
    <form id="formPend" class="row g-2 mt-2">
    <div class="col-md-5"><input name="actividad" class="form-control" placeholder="Actividad *" required></div>
    <div class="col-md-2"><select name="ponderacion" class="form-control"><option value="10">10 Crítico</option><option value="8">8 Alto</option><option value="5" selected>5 Medio</option><option value="3">3 Bajo</option><option value="1">1 Menor</option></select></div>
    <div class="col-md-2"><input name="owner" class="form-control" placeholder="Owner"></div>
    <div class="col-md-2"><input type="date" name="fecha_compromiso" class="form-control"></div>
    <div class="col-md-1"><button class="btn btn-success">Agregar</button></div></form>
    <small>1 = menor, 10 = crítico. Se ordena solo, lo más crítico arriba.</small></div>
    <div class="card p-3 mb-3"><h5>📁 Documentación y Fallas por Modelo - Bajo Yield</h5>
    <label>Elige NPI:</label> <select id="selNpiDoc" class="form-control" style="max-width:500px" onchange="cargarDocsFallas()"><option value="">Elige modelo/fase...</option>{opciones_npi}</select>
    <div class="row mt-2"><div class="col-md-6"><h6>Checklist / Archivos</h6><div id="listaDocs">Elige un NPI arriba</div>
    <form id="formDoc" enctype="multipart/form-data" class="border p-2 mt-2">
    <select name="tipo" class="form-control mb-1"><option>MOI</option><option>Programa</option><option>Debug</option><option>SOP</option><option>Golden Sample</option><option>GR&R</option><option>Otro</option></select>
    <input name="nombre" class="form-control mb-1" placeholder="Nombre / versión">
    <input type="file" name="archivo" class="form-control mb-1">
    <input name="notas" class="form-control mb-1" placeholder="Notas">
    <label><input type="checkbox" name="realizado"> Ya realizado / liberado</label><br>
    <button class="btn btn-primary btn-sm mt-1">Subir / Palomear</button></form></div>
    <div class="col-md-6"><h6>🔴 Fallas principales - Contribución al bajo yield</h6><div id="listaFallas">Elige un NPI arriba</div>
    <form id="formFalla" class="border p-2 mt-2 row g-1">
    <div class="col-12"><input name="falla" class="form-control" placeholder="Falla * ej: Open en pin P12" required></div>
    <div class="col-6"><input name="categoria" class="form-control" placeholder="Categoría ej: Pines / Programa"></div>
    <div class="col-3"><input type="number" name="piezas_afectadas" class="form-control" placeholder="Pzas"></div>
    <div class="col-3"><input type="number" step="0.1" name="contribucion_yield" class="form-control" placeholder="% yield"></div>
    <div class="col-12"><input name="accion" class="form-control" placeholder="Acción correctiva"></div>
    <div class="col-12"><button class="btn btn-danger btn-sm">Agregar falla</button></div></form>
    <small>Se ordena por % de contribución. Así ves qué te tumba el FPY.</small></div></div></div>
    <div class="card p-3 mt-3"><h6>Historial NPI - Quién cambió, cuándo y por qué</h6><div id="histNpi">Cargando...</div></div>
    </div>
    <script>
    async function cargarHist(){{let r=await fetch('/api/npi/historial');let d=await r.json();document.getElementById('histNpi').innerHTML=d.map(h=>`<div><small>${{h.fecha}} - <b>${{h.modelo}} ${{h.fase}}</b> - ${{h.cambio}} - por ${{h.usuario}}</small></div>`).join('')||'Sin cambios aún';}}
    cargarHist();
    function limpiar(){{document.getElementById('formNpi').reset();document.getElementById('npi_id').value='';}}
    async function editar(id){{let r=await fetch('/api/npi/'+id);let d=await r.json();let f=document.getElementById('formNpi');for(let k in d){{if(f[k])f[k].value=d[k]||'';}}document.getElementById('npi_id').value=d.id;window.scrollTo(0,0);}}
    async function eliminar(id){{if(!confirm('¿Borrar este modelo NPI?'))return;await fetch('/api/npi/'+id,{{method:'DELETE'}});location.reload();}}
    document.getElementById('formNpi')?.addEventListener('submit',async e=>{{e.preventDefault();let fd=new FormData(e.target);let o={{}};fd.forEach((v,k)=>o[k]=v);let r=await fetch('/api/npi',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});let d=await r.json();alert(d.mensaje||d.error);if(d.ok)location.reload();}});
    async function cargarPend(){{let r=await fetch('/api/pendientes');let d=await r.json();
    document.getElementById('listaPend').innerHTML=d.map(p=>`<div class="d-flex justify-content-between border-bottom py-1"><span><span class="badge bg-${{p.ponderacion>=8?'danger':p.ponderacion>=5?'warning text-dark':'success'}}">${{p.ponderacion}}</span> <b>${{p.actividad}}</b> - ${{p.owner||'-'}} - ${{p.fecha_compromiso||'sin fecha'}} - <i>${{p.estado}}</i></span><span>${{p.estado!='Cerrado'?`<button class="btn btn-sm btn-outline-success" onclick="cerrarPend(${{p.id}})">Cerrar</button>`:''}} <button class="btn btn-sm btn-outline-danger" onclick="borrarPend(${{p.id}})">X</button></span></div>`).join('')||'Sin pendientes';}}
    async function cerrarPend(id){{let r=await fetch('/api/pendientes');let d=await r.json();let p=d.find(x=>x.id==id);if(p){{p.estado='Cerrado';await fetch('/api/pendientes/'+id,{{method:'PUT',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(p)}});}}cargarPend();}}
    async function borrarPend(id){{if(!confirm('¿Borrar?'))return;await fetch('/api/pendientes/'+id,{{method:'DELETE'}});cargarPend();}}
    document.getElementById('formPend')?.addEventListener('submit',async e=>{{e.preventDefault();let o={{}};new FormData(e.target).forEach((v,k)=>o[k]=v);await fetch('/api/pendientes',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});e.target.reset();cargarPend();}});
    cargarPend();
    async function cargarDocsFallas(){{let nid=document.getElementById('selNpiDoc').value;if(!nid)return;
    let rd=await fetch('/api/npi/'+nid+'/docs');let docs=await rd.json();
    document.getElementById('listaDocs').innerHTML=docs.map(x=>`<div class="border-bottom py-1"><input type="checkbox" ${{x.realizado?'checked':''}} onchange="toggleDoc(${{x.id}})"> <b>${{x.tipo}}</b> - ${{x.nombre}} ${{x.archivo_nombre?`<a href="/api/npi/docs/${{x.id}}/archivo">📎 ${{x.archivo_nombre}}</a>`:''}}<br><small>${{x.notas||''}}</small></div>`).join('')||'Sin docs';
    let rf=await fetch('/api/npi/'+nid+'/fallas');let fallas=await rf.json();
    let total=fallas.reduce((s,f)=>s+parseFloat(f.contribucion_yield||0),0);
    document.getElementById('listaFallas').innerHTML=`<b>Total impacto: ${{total.toFixed(1)}}% de yield perdido</b>`+fallas.map(f=>`<div class="border-bottom py-1"><b>${{f.falla}}</b> (${{f.categoria}}) - ${{f.piezas_afectadas}} pzas - <span class="badge bg-danger">-${{f.contribucion_yield}}%</span><br><small>Acción: ${{f.accion||'-'}}</small></div>`).join('')||'Sin fallas';}}
    async function toggleDoc(id){{await fetch('/api/npi/docs/'+id+'/toggle',{{method:'POST'}});cargarDocsFallas();}}
    document.getElementById('formDoc')?.addEventListener('submit',async e=>{{e.preventDefault();let nid=document.getElementById('selNpiDoc').value;if(!nid)return alert('Elige NPI');await fetch('/api/npi/'+nid+'/docs',{{method:'POST',body:new FormData(e.target)}});e.target.reset();cargarDocsFallas();}});
    document.getElementById('formFalla')?.addEventListener('submit',async e=>{{e.preventDefault();let nid=document.getElementById('selNpiDoc').value;if(!nid)return alert('Elige NPI');let o={{}};new FormData(e.target).forEach((v,k)=>o[k]=v);await fetch('/api/npi/'+nid+'/fallas',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});e.target.reset();cargarDocsFallas();}});
    </script>""")

# ================= FCT / BST TRACKER =================
@app.route("/fct_bst")
def fct_bst_page():
    init_db(); con=db(); cur=con.cursor()
    familia = request.args.get("familia", "")
    where = "WHERE familia=%s" if familia else ""
    params = (familia,) if familia else ()
    cur.execute(f"""SELECT familia, modelo, subensamble, station, COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        SUM(CASE WHEN test_result='PASS' THEN 1 ELSE 0 END) pasadas,
        COUNT(DISTINCT machine_id) equipos, MAX(test_start) ultima
        FROM fct_bst_tests {where} GROUP BY familia, modelo, subensamble, station ORDER BY familia, station""", params)
    resumen = cur.fetchall()
    cur.execute(f"""SELECT familia, subensamble, station, machine_id, COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        MIN(test_start) primera, MAX(test_start) ultima
        FROM fct_bst_tests {where} GROUP BY familia, subensamble, station, machine_id
        ORDER BY falladas DESC LIMIT 100""", params)
    equipos = cur.fetchall()
    where_fail = (where + " AND test_result='FAIL'") if where else "WHERE test_result='FAIL'"
    cur.execute(f"""SELECT familia, station, machine_id, fault_desc, fault_step,
        COUNT(*) cantidad, MAX(test_start) ultima_falla
        FROM fct_bst_tests {where_fail}
        GROUP BY familia, station, machine_id, fault_desc, fault_step
        ORDER BY cantidad DESC LIMIT 100""", params)
    fallas = cur.fetchall()
    cur.execute(f"""SELECT TO_CHAR(test_start,'YYYY-MM') mes, familia, station, COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas
        FROM fct_bst_tests {where} GROUP BY mes, familia, station ORDER BY mes, familia, station""", params)
    historico = cur.fetchall()
    cur.execute("SELECT COUNT(*) total, SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas FROM fct_bst_tests")
    tot = cur.fetchone(); cur.close(); con.close()
    def yield_pct(p, f): return round((p-f)/p*100, 2) if p else 0
    filas_resumen = "".join([f"<tr><td><b>{r['familia']}</b></td><td>{r['modelo']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td><b>{yield_pct(r['probadas'], r['falladas'])}%</b></td><td>{r['equipos']}</td><td>{r['ultima']}</td></tr>" for r in resumen])
    filas_equipos = "".join([f"<tr><td>{r['familia']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td><span class='badge bg-{'success' if yield_pct(r['probadas'],r['falladas'])>=98 else 'warning text-dark' if yield_pct(r['probadas'],r['falladas'])>=95 else 'danger'}'>{yield_pct(r['probadas'],r['falladas'])}%</span></td><td>{r['primera']}</td><td>{r['ultima']}</td></tr>" for r in equipos])
    filas_fallas = "".join([f"<tr><td>{r['familia']}</td><td>{r['station']}</td><td>{r['machine_id']}</td><td><b>{r['fault_desc'] or '-'}</b><br><small>{r['fault_step'] or ''}</small></td><td>{r['cantidad']:,}</td><td>{r['ultima_falla']}</td></tr>" for r in fallas])
    filas_hist = "".join([f"<tr><td>{r['mes']}</td><td>{r['familia']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yield_pct(r['probadas'],r['falladas'])}%</td></tr>" for r in historico])
    importar = """<div class='card p-3 mb-3'><h5>Importar Excel FCT/BST (solo Admin)</h5>
    <small>Formato tipo All_Oct_S219.xlsx: Serial No., Station, Test Start Time, Model, Card Type, Test Result, Machine ID, Fault Step, Fault Code, Fault Desc</small>
    <input type='file' id='fFct' class='form-control mt-2'>
    <button class='btn btn-success mt-2' onclick='importarFct()'>📥 Importar FCT/BST a Neon</button>
    <small id='txtFct'></small></div>""" if es_admin() else "<div class='alert alert-warning'>Modo Operador: solo ver FCT/BST.</div>"
    admin_btn = "<a href='/logout' class='btn btn-danger btn-sm'>Salir Admin</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Entrar Admin</a>"
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">
    <div class="d-flex justify-content-between"><h3>🧪 FCT / BST Tracker <span class="badge bg-success">V6.5</span></h3>
    <div><a href="/" class="btn btn-outline-secondary">← Fixtures ICT</a> <a href="/npi" class="btn btn-outline-primary">NPI</a> {admin_btn}</div></div>
    <div class="mb-3"><a href="/fct_bst" class="btn btn-sm btn-dark">Todas</a>
    <a href="/fct_bst?familia=S219" class="btn btn-sm btn-outline-dark">S219</a>
    <a href="/fct_bst?familia=F4200" class="btn btn-sm btn-outline-dark">F4200</a>
    <a href="/fct_bst?familia=S419" class="btn btn-sm btn-outline-dark">S419</a>
    <span class="badge bg-secondary">Total registros: {tot['total'] or 0:,} | Falladas: {tot['falladas'] or 0:,}</span></div>
    {importar}
    <h5>1. Resumen por Familia / Sub-ensamble / Station</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Modelo</th><th>Sub-ensamble</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Equipos</th><th>Última prueba</th></tr>
    {filas_resumen or '<tr><td colspan=9>Sin datos, importa un Excel</td></tr>'}</table></div>
    <h5>2. Lista de Equipos - Yield por Machine ID</h5>
    <input class="form-control mb-2" placeholder="Buscar equipo, familia, station..." onkeyup="buscar(this.value,'tablaEquipos')">
    <div class="table-responsive mb-4"><table class="table table-striped table-sm" id="tablaEquipos">
    <tr><th>Familia</th><th>Sub-ens.</th><th>Station</th><th>Machine ID</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Primera</th><th>Última</th></tr>{filas_equipos}</table></div>
    <h5>3. Modos de Falla por Equipo</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Station</th><th>Machine ID</th><th>Falla / Step</th><th>Cantidad</th><th>Última falla</th></tr>{filas_fallas}</table></div>
    <h5>4. Histórico por Mes / Familia / Station</h5>
    <div class="table-responsive"><table class="table table-striped table-sm">
    <tr><th>Mes</th><th>Familia</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th></tr>{filas_hist}</table></div>
    </div>
    <script>
    function buscar(q,id){{q=q.toLowerCase();document.querySelectorAll('#'+id+' tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function importarFct(){{let f=document.getElementById('fFct').files[0];if(!f)return alert('Elige tu Excel');
    document.getElementById('txtFct').innerText='Importando, espera...';
    let fd=new FormData();fd.append('file',f);
    let r=await fetch('/api/fct_bst/import',{{method:'POST',body:fd}});
    let d=await r.json();alert(d.mensaje||d.error);location.reload();}}
    </script>""")

@app.route("/api/fct_bst/import", methods=["POST"])
def fct_bst_import():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    import openpyxl
    f = request.files.get("file")
    if not f: return jsonify({"error":"Sin archivo"}),400
    wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
    ws = wb.active
    rows = ws.iter_rows(values_only=True)
    headers = [str(h).strip() if h else "" for h in next(rows)]
    idx = {h:i for i,h in enumerate(headers)}
    requeridas = ["Serial No.","Station","Model","Test Result","Machine ID"]
    faltan = [c for c in requeridas if c not in idx]
    if faltan:
        return jsonify({"error":f"Faltan columnas: {faltan}. Columnas encontradas: {headers}"}),400
    def val(row, col):
        i = idx.get(col)
        return row[i] if i is not None and i < len(row) else None
    con=db(); cur=con.cursor(); n=0; omitidos=0
    for row in rows:
        station = str(val(row,"Station") or "").strip().upper()
        if "FCT" not in station and "BST" not in station:
            omitidos += 1; continue
        modelo = str(val(row,"Model") or "").strip()
        cur.execute("""INSERT INTO fct_bst_tests
            (serial,familia,modelo,subensamble,station,machine_id,test_result,fault_desc,fault_step,fault_code,test_start,log_file)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(serial,station,test_start) DO NOTHING""",
            (str(val(row,"Serial No.") or ""), detectar_familia(modelo), modelo,
             str(val(row,"Card Type") or "").strip().upper(), station,
             str(val(row,"Machine ID") or "").strip(),
             str(val(row,"Test Result") or "").strip().upper(),
             str(val(row,"Fault Desc") or "") or None,
             str(val(row,"Fault Step") or "") or None,
             str(val(row,"Fault Code") or "") or None,
             val(row,"Test Start Time"),
             str(val(row,"Log File") or "")[:500]))
        if cur.rowcount: n += 1
    con.commit(); cur.close(); con.close()
    return jsonify({"mensaje":f"FCT/BST importados {n:,} registros nuevos ✅ Omitidos ICT/otros: {omitidos:,}"})

@app.route("/api/npi/list")
def npi_list():
    con=db(); cur=con.cursor(); cur.execute("SELECT id,modelo,fase,build_date FROM npi_models ORDER BY modelo,fase"); rows=[dict(r) for r in cur.fetchall()]
    for r in rows:
        if r.get("build_date"): r["build_date"]=r["build_date"].isoformat()
    cur.close(); con.close(); return jsonify(rows)

@app.route("/api/npi", methods=["POST"])
def npi_guardar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    d=request.json or {}
    if not d.get("modelo") or not d.get("fase") or not d.get("fix_id"):
        return jsonify({"error":"Falta Modelo, Fase o Fixture ID"}),400
    con=db(); cur=con.cursor()
    cur.execute("SELECT asset_number FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); fx=cur.fetchone()
    asset = d.get("asset_number") or (fx["asset_number"] if fx else "")
    nid = d.get("id")
    if nid:
        cur.execute("""UPDATE npi_models SET modelo=%s,fase=%s,build_date=%s,qty_planeada=%s,qty_construida=%s,fix_id=%s,asset_number=%s,set_validado=%s,programa=%s,fpy=%s,owner=%s,riesgo=%s,fecha_compromiso=%s,gate_fixture=%s,gate_programa=%s,gate_material=%s,gate_documentacion=%s,gate_validacion=%s WHERE id=%s""",
            (d["modelo"],d["fase"],d.get("build_date") or None,int(d.get("qty_planeada") or 0),int(d.get("qty_construida") or 0),d["fix_id"],asset,d.get("set_validado","No"),d.get("programa",""),float(d.get("fpy") or 0),d.get("owner",""),d.get("riesgo",""),d.get("fecha_compromiso") or None,d.get("gate_fixture","Amarillo"),d.get("gate_programa","Amarillo"),d.get("gate_material","Amarillo"),d.get("gate_documentacion","Amarillo"),d.get("gate_validacion","Amarillo"),nid))
        con.commit(); cur.close(); con.close()
        log_npi(nid, d["modelo"], d["fase"], f"Actualizado: Qty {d.get('qty_construida')}/{d.get('qty_planeada')}, FPY {d.get('fpy')}%, Riesgo: {d.get('riesgo')}")
        return jsonify({"ok":True,"mensaje":"NPI actualizado ✅"})
    cur.execute("""INSERT INTO npi_models(modelo,fase,build_date,qty_planeada,qty_construida,fix_id,asset_number,set_validado,programa,fpy,owner,riesgo,fecha_compromiso,gate_fixture,gate_programa,gate_material,gate_documentacion,gate_validacion)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (d["modelo"],d["fase"],d.get("build_date") or None,int(d.get("qty_planeada") or 0),int(d.get("qty_construida") or 0),d["fix_id"],asset,d.get("set_validado","No"),d.get("programa",""),float(d.get("fpy") or 0),d.get("owner",""),d.get("riesgo",""),d.get("fecha_compromiso") or None,d.get("gate_fixture","Amarillo"),d.get("gate_programa","Amarillo"),d.get("gate_material","Amarillo"),d.get("gate_documentacion","Amarillo"),d.get("gate_validacion","Amarillo")))
    nid=cur.fetchone()["id"]; con.commit(); cur.close(); con.close()
    log_npi(nid, d["modelo"], d["fase"], f"Creado: Build {d.get('build_date')}, Fixture {d.get('fix_id')}, Qty {d.get('qty_planeada')}")
    return jsonify({"ok":True,"mensaje":"NPI creado ✅"})

@app.route("/api/npi/<int:nid>", methods=["GET","DELETE"])
def npi_uno(nid):
    con=db(); cur=con.cursor()
    if request.method=="DELETE":
        if not es_admin(): return jsonify({"error":"Solo Admin"}),403
        cur.execute("SELECT modelo,fase FROM npi_models WHERE id=%s",(nid,)); r=cur.fetchone()
        cur.execute("DELETE FROM npi_models WHERE id=%s",(nid,)); con.commit(); cur.close(); con.close()
        if r: log_npi(nid, r["modelo"], r["fase"], "Eliminado")
        return jsonify({"ok":True})
    cur.execute("SELECT * FROM npi_models WHERE id=%s",(nid,)); r=cur.fetchone(); cur.close(); con.close()
    if not r: return jsonify({"error":"No encontrado"}),404
    d=dict(r)
    for k in ["build_date","fecha_compromiso"]:
        if d.get(k): d[k]=d[k].isoformat()
    return jsonify(d)

@app.route("/api/npi/historial")
def npi_hist():
    con=db(); cur=con.cursor(); cur.execute("SELECT * FROM npi_historial ORDER BY id DESC LIMIT 100"); rows=[dict(x) for x in cur.fetchall()]; cur.close(); con.close(); return jsonify(rows)

@app.route("/api/pendientes", methods=["GET","POST"])
def pendientes():
    con=db(); cur=con.cursor()
    if request.method=="POST":
        if not es_admin(): return jsonify({"error":"Solo Admin"}),403
        d=request.json or {}; pond = max(1, min(10, int(d.get("ponderacion") or 5)))
        cur.execute("INSERT INTO pendientes(actividad,ponderacion,owner,fecha_compromiso,estado,creado) VALUES(%s,%s,%s,%s,%s,%s) RETURNING id",
            (d.get("actividad"), pond, d.get("owner",""), d.get("fecha_compromiso") or None, d.get("estado","Abierto"), hora().strftime("%Y-%m-%d %H:%M")))
        con.commit(); cur.close(); con.close(); return jsonify({"ok":True,"mensaje":"Pendiente guardado"})
    cur.execute("SELECT * FROM pendientes ORDER BY ponderacion DESC, fecha_compromiso NULLS LAST")
    rows=[dict(r) for r in cur.fetchall()]
    for r in rows:
        if r.get("fecha_compromiso"): r["fecha_compromiso"]=r["fecha_compromiso"].isoformat()
    cur.close(); con.close(); return jsonify(rows)

@app.route("/api/pendientes/<int:pid>", methods=["PUT","DELETE"])
def pendiente_uno(pid):
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    con=db(); cur=con.cursor()
    if request.method=="DELETE":
        cur.execute("DELETE FROM pendientes WHERE id=%s",(pid,))
    else:
        d=request.json or {}
        cur.execute("UPDATE pendientes SET actividad=%s,ponderacion=%s,owner=%s,fecha_compromiso=%s,estado=%s WHERE id=%s",
            (d.get("actividad"), max(1,min(10,int(d.get("ponderacion") or 5))), d.get("owner",""), d.get("fecha_compromiso") or None, d.get("estado","Abierto"), pid))
    con.commit(); cur.close(); con.close(); return jsonify({"ok":True})

@app.route("/api/npi/<int:nid>/docs", methods=["GET","POST"])
def npi_docs(nid):
    con=db(); cur=con.cursor()
    if request.method=="POST":
        if not es_admin(): return jsonify({"error":"Solo Admin"}),403
        if request.content_type and "multipart" in request.content_type:
            tipo=request.form.get("tipo"); nombre=request.form.get("nombre") or tipo
            realizado=request.form.get("realizado")=="on"; notas=request.form.get("notas","")
            f=request.files.get("archivo"); data=None; fname=None
            if f and f.filename: data=f.read(); fname=f.filename
            cur.execute("INSERT INTO npi_docs(npi_id,tipo,nombre,realizado,notas,archivo,archivo_nombre) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                (nid,tipo,nombre,realizado,notas,psycopg2.Binary(data) if data else None,fname))
        else:
            d=request.json or {}
            cur.execute("INSERT INTO npi_docs(npi_id,tipo,nombre,realizado,notas) VALUES(%s,%s,%s,%s,%s)",
                (nid,d.get("tipo"),d.get("nombre") or d.get("tipo"),d.get("realizado",False),d.get("notas","")))
        con.commit(); cur.close(); con.close(); return jsonify({"ok":True})
    cur.execute("SELECT id,tipo,nombre,realizado,notas,archivo_nombre FROM npi_docs WHERE npi_id=%s ORDER BY tipo",(nid,))
    rows=[dict(r) for r in cur.fetchall()]; cur.close(); con.close(); return jsonify(rows)

@app.route("/api/npi/docs/<int:did>/toggle", methods=["POST"])
def doc_toggle(did):
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    con=db(); cur=con.cursor(); cur.execute("UPDATE npi_docs SET realizado=NOT realizado WHERE id=%s",(did,))
    con.commit(); cur.close(); con.close(); return jsonify({"ok":True})

@app.route("/api/npi/docs/<int:did>/archivo")
def doc_archivo(did):
    con=db(); cur=con.cursor(); cur.execute("SELECT archivo,archivo_nombre FROM npi_docs WHERE id=%s",(did,)); r=cur.fetchone(); cur.close(); con.close()
    if not r or not r["archivo"]: return "Sin archivo",404
    return send_file(io.BytesIO(bytes(r["archivo"])), as_attachment=True, download_name=r["archivo_nombre"] or "doc")

@app.route("/api/npi/<int:nid>/fallas", methods=["GET","POST"])
def npi_fallas(nid):
    con=db(); cur=con.cursor()
    if request.method=="POST":
        if not es_admin(): return jsonify({"error":"Solo Admin"}),403
        d=request.json or {}
        cur.execute("INSERT INTO npi_fallas(npi_id,falla,categoria,piezas_afectadas,contribucion_yield,accion,fecha) VALUES(%s,%s,%s,%s,%s,%s,%s)",
            (nid,d.get("falla"),d.get("categoria",""),int(d.get("piezas_afectadas") or 0),float(d.get("contribucion_yield") or 0),d.get("accion",""),hora().strftime("%Y-%m-%d %H:%M")))
        con.commit(); cur.close(); con.close(); return jsonify({"ok":True,"mensaje":"Falla registrada"})
    cur.execute("SELECT * FROM npi_fallas WHERE npi_id=%s ORDER BY contribucion_yield DESC",(nid,))
    rows=[dict(r) for r in cur.fetchall()]; cur.close(); con.close(); return jsonify(rows)

@app.route("/api/activar",methods=["POST"])
def activar():
    d=request.json or {}; con=db(); cur=con.cursor()
    cur.execute("UPDATE fixtures SET activaciones=activaciones+%s WHERE fix_id=%s",(int(d["cantidad"]),d["fix_id"]))
    cur.execute("INSERT INTO historial(fix_id,cantidad,fecha,nota) VALUES(%s,%s,%s,'Web')",(d["fix_id"],int(d["cantidad"]),hora().strftime("%Y-%m-%d %H:%M")))
    cur.execute("SELECT activaciones FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); row=cur.fetchone()
    con.commit(); cur.close(); con.close()
    act=row["activaciones"] if row else 0
    return jsonify({"ok":True,"rojo":act>=54000,"amarillo":30000<=act<54000})

@app.route("/api/reset_pines",methods=["POST"])
def reset_pines():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    d=request.json or {}; con=db(); cur=con.cursor()
    cur.execute("SELECT activaciones FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); antes=cur.fetchone()["activaciones"]
    cur.execute("UPDATE fixtures SET activaciones=0 WHERE fix_id=%s",(d["fix_id"],))
    cur.execute("INSERT INTO historial(fix_id,cantidad,fecha,nota) VALUES(%s,%s,%s,%s)",
        (d["fix_id"],-antes,hora().strftime("%Y-%m-%d %H:%M"),f"Reemplazo de pines, counter anterior {antes}"))
    con.commit(); cur.close(); con.close(); return jsonify({"ok":True})

@app.route("/api/import",methods=["POST"])
def importar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    import openpyxl
    f=request.files.get("file"); wb=openpyxl.load_workbook(f,data_only=True)
    if "Fixtures_Lenovo" not in wb.sheetnames:
        return jsonify({"error":f"Hoja Fixtures_Lenovo no encontrada. Hojas: {wb.sheetnames}"}),400
    pines={}
    if "Set de Pines" in wb.sheetnames:
        ws=wb["Set de Pines"]; headers=[c.value for c in ws[2]]
        for row in ws.iter_rows(min_row=3,values_only=True):
            if not row[2]: continue
            s={}
            for i in range(3,len(headers)):
                if headers[i] and row[i]:
                    s[str(headers[i]).replace(chr(10)," ")]=row[i]
            pines[str(row[2]).strip()]=s
    ws=wb["Fixtures_Lenovo"]; con=db(); cur=con.cursor(); n=0; suma=0
    for row in ws.iter_rows(min_row=2,values_only=True):
        if not row[4]: continue
        fix_id=str(row[4]).strip(); counter=int(row[8] or 0); suma+=counter
        cur.execute("""INSERT INTO fixtures(fix_id,mp_npi,tipo,usi_id,producto,asset_number,activaciones,max_activaciones,set_probes)
            VALUES(%s,%s,%s,%s,%s,%s,%s,60000,%s)
            ON CONFLICT(fix_id) DO UPDATE SET mp_npi=EXCLUDED.mp_npi,tipo=EXCLUDED.tipo,usi_id=EXCLUDED.usi_id,
            producto=EXCLUDED.producto,asset_number=EXCLUDED.asset_number,activaciones=EXCLUDED.activaciones,set_probes=EXCLUDED.set_probes""",
            (fix_id,str(row[1] or ""),str(row[3] or ""),str(row[5] or ""),str(row[6] or ""),
             str(int(row[7])) if isinstance(row[7],(int,float)) else str(row[7] or ""),counter,
             json.dumps(pines.get(fix_id,{}),ensure_ascii=False))); n+=1
    con.commit(); cur.close(); con.close()
    return jsonify({"mensaje":f"Importados {n} fixtures a Neon ✅ Suma Counter {suma:,}"})

@app.route("/export")
def export():
    import openpyxl
    con=db(); cur=con.cursor(); cur.execute("SELECT * FROM fixtures ORDER BY fix_id"); rows=cur.fetchall(); cur.close(); con.close()
    wb=openpyxl.Workbook(); ws=wb.active; ws.title="Fixtures_Lenovo"
    ws.append([None,"MP/NPI","No","Type","Fix Id","USI Id","Assembly","Asset Number","Counter","TestProbes Set"])
    for i,r in enumerate(rows,1):
        ws.append([None,r["mp_npi"],i,r["tipo"],r["fix_id"],r["usi_id"],r["producto"],r["asset_number"],r["activaciones"],r["set_probes"]])
    buf=io.BytesIO(); wb.save(buf); buf.seek(0)
    return send_file(buf,as_attachment=True,download_name="LENOVO_2026_FIXTURE_NEON.xlsx")

if __name__=="__main__":
    init_db(); app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
