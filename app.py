# app.py V6.5 Neon - LENOVO 2026 - ICT + NPI + FCT/BST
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
        if fam in m: return fam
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
    cur.execute("CREATE TABLE IF NOT EXISTS historial(id SERIAL PRIMARY KEY, fix_id TEXT, cantidad INTEGER, fecha TEXT, nota TEXT)")
    cur.execute("""CREATE TABLE IF NOT EXISTS npi_models(
        id SERIAL PRIMARY KEY, modelo TEXT NOT NULL, fase TEXT NOT NULL,
        build_date DATE, qty_planeada INTEGER DEFAULT 0, qty_construida INTEGER DEFAULT 0,
        fix_id TEXT DEFAULT '', asset_number TEXT DEFAULT '',
        set_validado TEXT DEFAULT 'No', programa TEXT DEFAULT '', fpy NUMERIC DEFAULT 0,
        owner TEXT DEFAULT '', riesgo TEXT DEFAULT '', fecha_compromiso DATE,
        gate_fixture TEXT DEFAULT 'Amarillo', gate_programa TEXT DEFAULT 'Amarillo',
        gate_material TEXT DEFAULT 'Amarillo', gate_documentacion TEXT DEFAULT 'Amarillo',
        gate_validacion TEXT DEFAULT 'Amarillo', UNIQUE(modelo, fase))""")
    cur.execute("CREATE TABLE IF NOT EXISTS npi_historial(id SERIAL PRIMARY KEY, npi_id INTEGER, modelo TEXT, fase TEXT, cambio TEXT, usuario TEXT, fecha TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS pendientes(id SERIAL PRIMARY KEY, actividad TEXT NOT NULL, ponderacion INTEGER DEFAULT 5, owner TEXT DEFAULT '', fecha_compromiso DATE, estado TEXT DEFAULT 'Abierto', creado TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS npi_docs(id SERIAL PRIMARY KEY, npi_id INTEGER, tipo TEXT, nombre TEXT, realizado BOOLEAN DEFAULT FALSE, notas TEXT, archivo BYTEA, archivo_nombre TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS npi_fallas(id SERIAL PRIMARY KEY, npi_id INTEGER, falla TEXT, categoria TEXT, piezas_afectadas INTEGER DEFAULT 0, contribucion_yield NUMERIC DEFAULT 0, accion TEXT DEFAULT '', fecha TEXT)")
    cur.execute("""CREATE TABLE IF NOT EXISTS fct_bst_tests(
        id SERIAL PRIMARY KEY, serial TEXT, familia TEXT, modelo TEXT, subensamble TEXT,
        station TEXT, machine_id TEXT, test_result TEXT, fault_desc TEXT, fault_step TEXT,
        fault_code TEXT, test_start TIMESTAMP, log_file TEXT,
        UNIQUE(serial, station, test_start))""")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_fct_familia ON fct_bst_tests(familia, station)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_fct_machine ON fct_bst_tests(machine_id)")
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
    pct_general = min(100,(tot['s']/((tot['c'] or 1)*VIDA_MAX))*100)
    color_general = "danger" if rojos else ("warning" if amarillos else "success")
    alerta = f"<div class='alert alert-danger'><b>🔴 {len(rojos)} EN ROJO:</b> {', '.join(rojos)}</div>" if rojos else f"<div class='alert alert-warning'><b>🟡 {len(amarillos)} EN AMARILLO:</b> {', '.join(amarillos)}</div>" if amarillos else "<div class='alert alert-success'><b>✅ Sin fixtures en rojo</b></div>"
    filas=""
    for r in rows:
        est,color=estado_fixture(r["activaciones"])
        rest=max(0,VIDA_MAX-r["activaciones"]); pct=min(100,(r["activaciones"]/VIDA_MAX)*100)
        barra=f"<div class='progress' style='height:18px'><div class='progress-bar bg-{color}' style='width:{pct:.1f}%'>{pct:.0f}%</div></div><small>{r['activaciones']:,} / 60,000 - Restan {rest:,}</small>"
        try: probes=json.loads(r["set_probes"] or "{}")
        except: probes={}
        if probes:
            total_pines=sum(v for v in probes.values() if isinstance(v,(int,float)))
            lista="<br>".join([f"{k}: <b>{v}</b>" for k,v in probes.items()])
            probes_html=f"<details><summary><b>{int(total_pines)} pines</b></summary><small>{lista}</small></details>"
        else: probes_html="<small class='text-muted'>Sin set registrado</small>"
        btn_reset=f"<button class='btn btn-sm btn-outline-danger' onclick=\"resetPin('{r['fix_id']}')\">Reemplazo pines</button>" if es_admin() else ""
        filas+=f"<tr><td>{r['mp_npi']}</td><td>{r['tipo']}</td><td><b>{r['fix_id']}</b><br><small>{r['usi_id']}</small></td><td>{r['producto']}<br><small>Asset {r['asset_number']}</small></td><td style='min-width:190px'>{barra}</td><td><span class='badge bg-{color}'>{est}</span></td><td>{probes_html}</td><td><input type='number' id='c_{r['fix_id']}' value='1' style='width:70px'> <button class='btn btn-sm btn-primary' onclick=\"sumar('{r['fix_id']}')\">+ Sumar</button> {btn_reset}</td></tr>"
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir Admin</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Entrar Admin</a>"
    importar="""<div class='card p-3 mb-3'><h5>Importar LENOVO_2026_FIXTURE.xlsx (solo Admin)</h5><input type='file' id='fExcel' class='form-control'><button class='btn btn-warning mt-2' onclick='importar()'>📥 Importar a Neon</button><small id='txtImport'></small></div>""" if es_admin() else "<div class='alert alert-warning'>Modo Operador: solo sumar activaciones.</div>"
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">{alerta}
    <div class="d-flex justify-content-between"><h3>Control Fixtures Lenovo ICT <span class="badge bg-success">V6.5</span></h3>
    <div><a href="/npi" class="btn btn-primary">📋 NPI Tracker</a> <a href="/fct_bst" class="btn btn-success">🧪 FCT / BST</a> {admin}</div></div>
    <div class="card p-3 mb-3"><b>Avance General: {pct_general:.1f}%</b>
    <div class="progress" style="height:24px"><div class="progress-bar bg-{color_general}" style="width:{pct_general:.1f}%">{pct_general:.1f}%</div></div>
    <span class="badge bg-success">VERDE {verdes}</span> <span class="badge bg-warning text-dark">AMARILLO {len(amarillos)}</span> <span class="badge bg-danger">ROJO {len(rojos)}</span>
    <a href="/export" class="btn btn-outline-secondary btn-sm">📤 Exportar</a></div>
    {importar}
    <input class="form-control mb-2" placeholder="Buscar..." onkeyup="buscar(this.value)">
    <table class="table table-striped table-sm" id="tabla"><tr><th>MP/NPI</th><th>Type</th><th>Fix Id</th><th>Assembly</th><th>Counter</th><th>Estado</th><th>Probes</th><th>Accion</th></tr>{filas}</table></div>
    <script>
    function buscar(q){{q=q.toLowerCase();document.querySelectorAll('#tabla tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function sumar(id){{let c=document.getElementById('c_'+id).value;let r=await fetch('/api/activar',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id,cantidad:c}})}});let d=await r.json();if(d.rojo)alert('🔴 ROJO');else if(d.amarillo)alert('🟡 AMARILLO');location.reload();}}
    async function resetPin(id){{if(!confirm('¿Reemplazo de pines en '+id+'?'))return;await fetch('/api/reset_pines',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id}})}});location.reload();}}
    async function importar(){{let f=document.getElementById('fExcel').files[0];if(!f)return alert('Elige Excel');let fd=new FormData();fd.append('file',f);let r=await fetch('/api/import',{{method:'POST',body:fd}});let d=await r.json();alert(d.mensaje||d.error);location.reload();}}
    </script>""")

@app.route("/npi")
def npi_page():
    init_db(); con=db(); cur=con.cursor()
    cur.execute("SELECT fix_id, producto, asset_number, activaciones, set_probes FROM fixtures ORDER BY fix_id"); fixtures=cur.fetchall()
    fix_map={f["fix_id"]:f for f in fixtures}
    cur.execute("SELECT * FROM npi_models ORDER BY build_date NULLS LAST, modelo, fase"); models=cur.fetchall()
    hoy=date.today(); total=len(models); ready=0; rojos=[]; amarillos=[]
    filas=""
    for m in models:
        fx=fix_map.get(m["fix_id"] or ""); act=fx["activaciones"] if fx else 0
        try: probes=json.loads(fx["set_probes"] or "{}") if fx else {}
        except: probes={}
        est,color,gates,motivo=estado_npi(m,act,bool(probes))
        if est=="ROJO": rojos.append(f"{m['modelo']} {m['fase']}")
        elif est=="AMARILLO": amarillos.append(f"{m['modelo']} {m['fase']}")
        else: ready+=1
        avance=(m["qty_construida"]/m["qty_planeada"]*100) if m["qty_planeada"] else 0
        filas+=f"<tr><td><b>{m['modelo']}</b><br>{m['fase']}</td><td>{m['build_date'] or '-'}</td><td>{m['qty_construida']}/{m['qty_planeada']} ({avance:.0f}%)</td><td>{m['fix_id']}<br><small>{act:,}</small></td><td>{m['programa'] or '-'}<br>FPY {m['fpy']}%</td><td>{m['owner'] or '-'}</td><td><span class='badge bg-{color}'>{est}</span><br><small>{motivo}</small></td><td>{m['riesgo'] or '-'}</td></tr>"
    opciones="".join([f"<option value='{f['fix_id']}'>{f['fix_id']} - {f['producto']}</option>" for f in fixtures])
    opciones_npi="".join([f"<option value='{m['id']}'>{m['modelo']} - {m['fase']}</option>" for m in models])
    cur.close(); con.close()
    admin_btn="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    form=f"""<div class='card p-3 mb-3'><h5>Nuevo / Editar NPI</h5><form id='formNpi' class='row g-2'>
    <div class='col-md-3'><input name='modelo' class='form-control' placeholder='Modelo *' required></div>
    <div class='col-md-2'><select name='fase' class='form-control'><option>EVT</option><option>DVT</option><option>PVT</option><option>MPS</option></select></div>
    <div class='col-md-2'><input type='date' name='build_date' class='form-control'></div>
    <div class='col-md-2'><input type='number' name='qty_planeada' class='form-control' placeholder='Qty plan'></div>
    <div class='col-md-2'><input type='number' name='qty_construida' class='form-control' placeholder='Qty const'></div>
    <div class='col-md-3'><select name='fix_id' class='form-control' required><option value=''>Fixture...</option>{opciones}</select></div>
    <div class='col-md-2'><select name='set_validado' class='form-control'><option>No</option><option>Sí</option></select></div>
    <div class='col-md-2'><input name='programa' class='form-control' placeholder='Programa'></div>
    <div class='col-md-2'><input type='number' step='0.1' name='fpy' class='form-control' placeholder='FPY %'></div>
    <div class='col-md-2'><input name='owner' class='form-control' placeholder='Owner'></div>
    <div class='col-md-2'><input type='date' name='fecha_compromiso' class='form-control'></div>
    <div class='col-md-12'><input name='riesgo' class='form-control' placeholder='Riesgo / bloqueo'></div>
    <div class='col-md-12'>Gates: <select name='gate_fixture'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    <select name='gate_programa'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    <select name='gate_material'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    <select name='gate_documentacion'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    <select name='gate_validacion'><option>Verde</option><option selected>Amarillo</option><option>Rojo</option></select>
    <input type='hidden' name='id' id='npi_id'> <button class='btn btn-success'>💾 Guardar</button></div></form></div>""" if es_admin() else "<div class='alert alert-warning'>Modo Operador</div>"
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">
    <div class="d-flex justify-content-between"><h3>📋 NPI Tracker</h3><div><a href="/" class="btn btn-outline-secondary">← ICT</a> <a href="/fct_bst" class="btn btn-success">🧪 FCT/BST</a> {admin_btn}</div></div>
    <div class="alert alert-info"><b>Total {total} | ROJO {len(rojos)} | AMARILLO {len(amarillos)} | VERDE {ready}</b></div>
    {form}
    <table class="table table-striped table-sm"><tr><th>Modelo</th><th>Build</th><th>Qty</th><th>Fixture</th><th>Programa/FPY</th><th>Owner</th><th>Estado</th><th>Riesgo</th></tr>{filas}</table>
    <div class="card p-3 mb-3"><h5>📝 Pendientes</h5><div id="listaPend"></div>
    <form id="formPend" class="row g-2 mt-2"><div class="col-md-5"><input name="actividad" class="form-control" placeholder="Actividad" required></div>
    <div class="col-md-2"><select name="ponderacion" class="form-control"><option value="10">10</option><option value="8">8</option><option value="5" selected>5</option><option value="3">3</option><option value="1">1</option></select></div>
    <div class="col-md-2"><input name="owner" class="form-control" placeholder="Owner"></div>
    <div class="col-md-2"><input type="date" name="fecha_compromiso" class="form-control"></div>
    <div class="col-md-1"><button class="btn btn-success">+</button></div></form></div>
    <div class="card p-3"><h5>📁 Docs y Fallas por NPI</h5>
    <select id="selNpiDoc" class="form-control" onchange="cargarDocsFallas()"><option value="">Elige NPI...</option>{opciones_npi}</select>
    <div class="row mt-2"><div class="col-md-6"><div id="listaDocs"></div>
    <form id="formDoc" enctype="multipart/form-data" class="border p-2 mt-2">
    <select name="tipo" class="form-control mb-1"><option>MOI</option><option>Programa</option><option>Debug</option><option>SOP</option><option>Golden Sample</option><option>GR&R</option><option>Otro</option></select>
    <input name="nombre" class="form-control mb-1" placeholder="Nombre"><input type="file" name="archivo" class="form-control mb-1">
    <input name="notas" class="form-control mb-1" placeholder="Notas"><label><input type="checkbox" name="realizado"> Realizado</label><br>
    <button class="btn btn-primary btn-sm">Subir</button></form></div>
    <div class="col-md-6"><div id="listaFallas"></div>
    <form id="formFalla" class="border p-2 mt-2"><input name="falla" class="form-control mb-1" placeholder="Falla" required>
    <input name="categoria" class="form-control mb-1" placeholder="Categoría">
    <input type="number" name="piezas_afectadas" class="form-control mb-1" placeholder="Pzas">
    <input type="number" step="0.1" name="contribucion_yield" class="form-control mb-1" placeholder="% yield">
    <input name="accion" class="form-control mb-1" placeholder="Acción"><button class="btn btn-danger btn-sm">Agregar falla</button></form></div></div></div>
    <div class="card p-3 mt-3"><h6>Historial NPI</h6><div id="histNpi"></div></div></div>
    <script>
    async function cargarHist(){{let r=await fetch('/api/npi/historial');let d=await r.json();document.getElementById('histNpi').innerHTML=d.map(h=>`<div><small>${{h.fecha}} - <b>${{h.modelo}} ${{h.fase}}</b> - ${{h.cambio}}</small></div>`).join('');}} cargarHist();
    document.getElementById('formNpi')?.addEventListener('submit',async e=>{{e.preventDefault();let o={{}};new FormData(e.target).forEach((v,k)=>o[k]=v);let r=await fetch('/api/npi',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});let d=await r.json();alert(d.mensaje||d.error);if(d.ok)location.reload();}});
    async function cargarPend(){{let r=await fetch('/api/pendientes');let d=await r.json();document.getElementById('listaPend').innerHTML=d.map(p=>`<div><span class="badge bg-danger">${{p.ponderacion}}</span> <b>${{p.actividad}}</b> - ${{p.owner||'-'}} - ${{p.estado}} <button class="btn btn-sm btn-outline-danger" onclick="borrarPend(${{p.id}})">X</button></div>`).join('');}}
    async function borrarPend(id){{await fetch('/api/pendientes/'+id,{{method:'DELETE'}});cargarPend();}}
    document.getElementById('formPend')?.addEventListener('submit',async e=>{{e.preventDefault();let o={{}};new FormData(e.target).forEach((v,k)=>o[k]=v);await fetch('/api/pendientes',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});cargarPend();}}); cargarPend();
    async function cargarDocsFallas(){{let nid=document.getElementById('selNpiDoc').value;if(!nid)return;
    let docs=await (await fetch('/api/npi/'+nid+'/docs')).json();
    document.getElementById('listaDocs').innerHTML=docs.map(x=>`<div><b>${{x.tipo}}</b> ${{x.nombre}} ${{x.archivo_nombre?`<a href="/api/npi/docs/${{x.id}}/archivo">📎</a>`:''}}</div>`).join('');
    let fallas=await (await fetch('/api/npi/'+nid+'/fallas')).json();
    document.getElementById('listaFallas').innerHTML=fallas.map(f=>`<div><b>${{f.falla}}</b> -${{f.contribucion_yield}}%</div>`).join('');}}
    document.getElementById('formDoc')?.addEventListener('submit',async e=>{{e.preventDefault();let nid=document.getElementById('selNpiDoc').value;if(!nid)return alert('Elige NPI');await fetch('/api/npi/'+nid+'/docs',{{method:'POST',body:new FormData(e.target)}});cargarDocsFallas();}});
    document.getElementById('formFalla')?.addEventListener('submit',async e=>{{e.preventDefault();let nid=document.getElementById('selNpiDoc').value;if(!nid)return alert('Elige NPI');let o={{}};new FormData(e.target).forEach((v,k)=>o[k]=v);await fetch('/api/npi/'+nid+'/fallas',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});cargarDocsFallas();}});
    </script>""")

# ================= FCT / BST - NUEVO ORDEN =================
@app.route("/fct_bst")
def fct_bst_page():
    init_db(); con=db(); cur=con.cursor()
    familia=request.args.get("familia","")
    where="WHERE familia=%s" if familia else ""; params=(familia,) if familia else ()
    cur.execute(f"""SELECT COUNT(*) probadas, SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        SUM(CASE WHEN test_result='PASS' THEN 1 ELSE 0 END) pasadas,
        COUNT(DISTINCT machine_id) equipos, COUNT(DISTINCT station) stations, MAX(test_start) ultima
        FROM fct_bst_tests {where}""", params)
    total=cur.fetchone(); probadas=total['probadas'] or 0; falladas=total['falladas'] or 0; pasadas=total['pasadas'] or 0
    yield_fam=round(pasadas/probadas*100,2) if probadas else 0
    fail_pct=round(falladas/probadas*100,2) if probadas else 0
    color_yield="success" if yield_fam>=98 else "warning text-dark" if yield_fam>=95 else "danger"
    where_fail=(where+" AND test_result='FAIL'") if where else "WHERE test_result='FAIL'"
    cur.execute(f"""SELECT familia,station,machine_id,fault_desc,fault_step,COUNT(*) cantidad,MAX(test_start) ultima_falla
        FROM fct_bst_tests {where_fail} GROUP BY familia,station,machine_id,fault_desc,fault_step
        ORDER BY cantidad DESC LIMIT 100""", params)
    fallas=cur.fetchall()
    filas_fallas=""
    for r in fallas:
        pct=round(r['cantidad']/falladas*100,2) if falladas else 0
        filas_fallas+=f"<tr><td>{r['familia']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td><td><b>{r['fault_desc'] or '-'}</b><br><small>{r['fault_step'] or ''}</small></td><td>{r['cantidad']:,}</td><td>{pct}%</td><td>{r['ultima_falla']}</td></tr>"
    cur.execute(f"""SELECT familia,subensamble,station,machine_id,COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,MIN(test_start) primera,MAX(test_start) ultima
        FROM fct_bst_tests {where} GROUP BY familia,subensamble,station,machine_id ORDER BY falladas DESC LIMIT 100""", params)
    equipos=cur.fetchall()
    def yp(p,f): return round((p-f)/p*100,2) if p else 0
    filas_equipos="".join([f"<tr><td>{r['familia']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td><span class='badge bg-{'success' if yp(r['probadas'],r['falladas'])>=98 else 'warning text-dark' if yp(r['probadas'],r['falladas'])>=95 else 'danger'}'>{yp(r['probadas'],r['falladas'])}%</span></td><td>{r['primera']}</td><td>{r['ultima']}</td></tr>" for r in equipos])
    cur.execute(f"""SELECT familia,modelo,subensamble,station,COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,COUNT(DISTINCT machine_id) equipos,MAX(test_start) ultima
        FROM fct_bst_tests {where} GROUP BY familia,modelo,subensamble,station ORDER BY familia,station""", params)
    resumen=cur.fetchall()
    filas_resumen="".join([f"<tr><td><b>{r['familia']}</b></td><td>{r['modelo']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td><b>{yp(r['probadas'],r['falladas'])}%</b></td><td>{r['equipos']}</td><td>{r['ultima']}</td></tr>" for r in resumen])
    cur.execute(f"""SELECT TO_CHAR(test_start,'YYYY-MM') mes,familia,station,COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas
        FROM fct_bst_tests {where} GROUP BY mes,familia,station ORDER BY mes,familia,station""", params)
    historico=cur.fetchall()
    filas_hist="".join([f"<tr><td>{r['mes']}</td><td>{r['familia']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yp(r['probadas'],r['falladas'])}%</td></tr>" for r in historico])
    cur.close(); con.close()
    titulo=familia if familia else "TODAS LAS FAMILIAS"
    importar="""<div class='card p-3 mb-3'><h5>Importar Excel FCT/BST (solo Admin)</h5><input type='file' id='fFct' class='form-control'><button class='btn btn-success mt-2' onclick='importarFct()'>📥 Importar</button><small id='txtFct'></small></div>""" if es_admin() else ""
    admin_btn="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">
    <div class="d-flex justify-content-between"><h3>🧪 FCT / BST Tracker <span class="badge bg-success">V6.5</span></h3>
    <div><a href="/" class="btn btn-outline-secondary">← ICT</a> <a href="/npi" class="btn btn-outline-primary">NPI</a> {admin_btn}</div></div>
    <div class="mb-3"><a href="/fct_bst" class="btn btn-sm btn-dark">Todas</a>
    <a href="/fct_bst?familia=S219" class="btn btn-sm btn-outline-dark">S219</a>
    <a href="/fct_bst?familia=F4200" class="btn btn-sm btn-outline-dark">F4200</a>
    <a href="/fct_bst?familia=S419" class="btn btn-sm btn-outline-dark">S419</a></div>
    {importar}
    <h4>Familia: {titulo}</h4>
    <div class="row mb-4">
      <div class="col"><div class="card p-3 text-center border-primary"><small>PROBADAS</small><h2>{probadas:,}</h2></div></div>
      <div class="col"><div class="card p-3 text-center border-danger"><small>FALLADAS</small><h2 class="text-danger">{falladas:,}</h2><small>{fail_pct}% fail</small></div></div>
      <div class="col"><div class="card p-3 text-center border-success"><small>PASADAS</small><h2 class="text-success">{pasadas:,}</h2></div></div>
      <div class="col"><div class="card p-3 text-center bg-{color_yield}"><small>YIELD</small><h2>{yield_fam}%</h2></div></div>
      <div class="col"><div class="card p-3 text-center"><small>EQUIPOS</small><h2>{total['equipos'] or 0}</h2><small>{total['stations'] or 0} stations</small></div></div>
      <div class="col"><div class="card p-3 text-center"><small>ÚLTIMA PRUEBA</small><h6 class="mt-2">{total['ultima'] or '-'}</h6></div></div>
    </div>
    <h5>1. Fallas Principales - {titulo}</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Station</th><th>Machine ID</th><th>Falla / Step</th><th>Cantidad</th><th>% fallas</th><th>Última falla</th></tr>
    {filas_fallas or '<tr><td colspan=7>Sin fallas, importa un Excel</td></tr>'}</table></div>
    <h5>2. Lista de Equipos</h5>
    <input class="form-control mb-2" placeholder="Buscar equipo..." onkeyup="buscar(this.value,'tablaEquipos')">
    <div class="table-responsive mb-4"><table class="table table-striped table-sm" id="tablaEquipos">
    <tr><th>Familia</th><th>Sub-ens.</th><th>Station</th><th>Machine ID</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Primera</th><th>Última</th></tr>{filas_equipos}</table></div>
    <h5>3. Resumen por Sub-ensamble / Station</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Modelo</th><th>Sub-ensamble</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Equipos</th><th>Última</th></tr>
    {filas_resumen or '<tr><td colspan=9>Sin datos</td></tr>'}</table></div>
    <h5>4. Histórico por Mes</h5>
    <table class="table table-striped table-sm"><tr><th>Mes</th><th>Familia</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th></tr>{filas_hist}</table>
    </div>
    <script>
    function buscar(q,id){{q=q.toLowerCase();document.querySelectorAll('#'+id+' tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function importarFct(){{let f=document.getElementById('fFct').files[0];if(!f)return alert('Elige Excel');document.getElementById('txtFct').innerText='Importando...';let fd=new FormData();fd.append('file',f);let r=await fetch('/api/fct_bst/import',{{method:'POST',body:fd}});let d=await r.json();alert(d.mensaje||d.error);location.reload();}}
    </script>""")

@app.route("/api/fct_bst/import", methods=["POST"])
def fct_bst_import():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    import openpyxl
    f=request.files.get("file")
    if not f: return jsonify({"error":"Sin archivo"}),400
    wb=openpyxl.load_workbook(f,data_only=True,read_only=True); ws=wb.active
    rows=ws.iter_rows(values_only=True)
    headers=[str(h).strip() if h else "" for h in next(rows)]; idx={h:i for i,h in enumerate(headers)}
    faltan=[c for c in ["Serial No.","Station","Model","Test Result","Machine ID"] if c not in idx]
    if faltan: return jsonify({"error":f"Faltan columnas: {faltan}"}),400
    def val(row,col):
        i=idx.get(col); return row[i] if i is not None and i<len(row) else None
    con=db(); cur=con.cursor(); n=0; omitidos=0
    for row in rows:
        station=str(val(row,"Station") or "").strip().upper()
        if "FCT" not in station and "BST" not in station:
            omitidos+=1; continue
        modelo=str(val(row,"Model") or "").strip()
        cur.execute("""INSERT INTO fct_bst_tests(serial,familia,modelo,subensamble,station,machine_id,test_result,fault_desc,fault_step,fault_code,test_start,log_file)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(serial,station,test_start) DO NOTHING""",
            (str(val(row,"Serial No.") or ""),detectar_familia(modelo),modelo,str(val(row,"Card Type") or "").strip().upper(),station,
             str(val(row,"Machine ID") or "").strip(),str(val(row,"Test Result") or "").strip().upper(),
             str(val(row,"Fault Desc") or "") or None,str(val(row,"Fault Step") or "") or None,
             str(val(row,"Fault Code") or "") or None,val(row,"Test Start Time"),str(val(row,"Log File") or "")[:500]))
        if cur.rowcount: n+=1
    con.commit(); cur.close(); con.close()
    return jsonify({"mensaje":f"FCT/BST importados {n:,} ✅ Omitidos ICT: {omitidos:,}"})

@app.route("/api/npi", methods=["POST"])
def npi_guardar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    d=request.json or {}
    if not d.get("modelo") or not d.get("fase") or not d.get("fix_id"): return jsonify({"error":"Falta Modelo/Fase/Fixture"}),400
    con=db(); cur=con.cursor()
    cur.execute("SELECT asset_number FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); fx=cur.fetchone()
    asset=fx["asset_number"] if fx else ""
    if d.get("id"):
        cur.execute("""UPDATE npi_models SET modelo=%s,fase=%s,build_date=%s,qty_planeada=%s,qty_construida=%s,fix_id=%s,asset_number=%s,set_validado=%s,programa=%s,fpy=%s,owner=%s,riesgo=%s,fecha_compromiso=%s,gate_fixture=%s,gate_programa=%s,gate_material=%s,gate_documentacion=%s,gate_validacion=%s WHERE id=%s""",
            (d["modelo"],d["fase"],d.get("build_date") or None,int(d.get("qty_planeada") or 0),int(d.get("qty_construida") or 0),d["fix_id"],asset,d.get("set_validado","No"),d.get("programa",""),float(d.get("fpy") or 0),d.get("owner",""),d.get("riesgo",""),d.get("fecha_compromiso") or None,d.get("gate_fixture","Amarillo"),d.get("gate_programa","Amarillo"),d.get("gate_material","Amarillo"),d.get("gate_documentacion","Amarillo"),d.get("gate_validacion","Amarillo"),d["id"]))
        con.commit(); cur.close(); con.close(); log_npi(d["id"],d["modelo"],d["fase"],"Actualizado")
        return jsonify({"ok":True,"mensaje":"NPI actualizado ✅"})
    cur.execute("""INSERT INTO npi_models(modelo,fase,build_date,qty_planeada,qty_construida,fix_id,asset_number,set_validado,programa,fpy,owner,riesgo,fecha_compromiso,gate_fixture,gate_programa,gate_material,gate_documentacion,gate_validacion)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (d["modelo"],d["fase"],d.get("build_date") or None,int(d.get("qty_planeada") or 0),int(d.get("qty_construida") or 0),d["fix_id"],asset,d.get("set_validado","No"),d.get("programa",""),float(d.get("fpy") or 0),d.get("owner",""),d.get("riesgo",""),d.get("fecha_compromiso") or None,d.get("gate_fixture","Amarillo"),d.get("gate_programa","Amarillo"),d.get("gate_material","Amarillo"),d.get("gate_documentacion","Amarillo"),d.get("gate_validacion","Amarillo")))
    nid=cur.fetchone()["id"]; con.commit(); cur.close(); con.close(); log_npi(nid,d["modelo"],d["fase"],"Creado")
    return jsonify({"ok":True,"mensaje":"NPI creado ✅"})

@app.route("/api/npi/<int:nid>", methods=["GET","DELETE"])
def npi_uno(nid):
    con=db(); cur=con.cursor()
    if request.method=="DELETE":
        if not es_admin(): return jsonify({"error":"Solo Admin"}),403
        cur.execute("DELETE FROM npi_models WHERE id=%s",(nid,)); con.commit(); cur.close(); con.close(); return jsonify({"ok":True})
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
        d=request.json or {}
        cur.execute("INSERT INTO pendientes(actividad,ponderacion,owner,fecha_compromiso,estado,creado) VALUES(%s,%s,%s,%s,%s,%s)",
            (d.get("actividad"),max(1,min(10,int(d.get("ponderacion") or 5))),d.get("owner",""),d.get("fecha_compromiso") or None,"Abierto",hora().strftime("%Y-%m-%d %H:%M")))
        con.commit(); cur.close(); con.close(); return jsonify({"ok":True})
    cur.execute("SELECT * FROM pendientes ORDER BY ponderacion DESC"); rows=[dict(r) for r in cur.fetchall()]
    for r in rows:
        if r.get("fecha_compromiso"): r["fecha_compromiso"]=r["fecha_compromiso"].isoformat()
    cur.close(); con.close(); return jsonify(rows)

@app.route("/api/pendientes/<int:pid>", methods=["PUT","DELETE"])
def pendiente_uno(pid):
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    con=db(); cur=con.cursor()
    if request.method=="DELETE": cur.execute("DELETE FROM pendientes WHERE id=%s",(pid,))
    else:
        d=request.json or {}
        cur.execute("UPDATE pendientes SET estado=%s WHERE id=%s",(d.get("estado","Cerrado"),pid))
    con.commit(); cur.close(); con.close(); return jsonify({"ok":True})

@app.route("/api/npi/<int:nid>/docs", methods=["GET","POST"])
def npi_docs(nid):
    con=db(); cur=con.cursor()
    if request.method=="POST":
        if not es_admin(): return jsonify({"error":"Solo Admin"}),403
        tipo=request.form.get("tipo"); nombre=request.form.get("nombre") or tipo
        f=request.files.get("archivo"); data=f.read() if f and f.filename else None; fname=f.filename if f else None
        cur.execute("INSERT INTO npi_docs(npi_id,tipo,nombre,realizado,notas,archivo,archivo_nombre) VALUES(%s,%s,%s,%s,%s,%s,%s)",
            (nid,tipo,nombre,request.form.get("realizado")=="on",request.form.get("notas",""),psycopg2.Binary(data) if data else None,fname))
        con.commit(); cur.close(); con.close(); return jsonify({"ok":True})
    cur.execute("SELECT id,tipo,nombre,realizado,notas,archivo_nombre FROM npi_docs WHERE npi_id=%s",(nid,)); rows=[dict(r) for r in cur.fetchall()]; cur.close(); con.close(); return jsonify(rows)

@app.route("/api/npi/docs/<int:did>/archivo")
def doc_archivo(did):
    con=db(); cur=con.cursor(); cur.execute("SELECT archivo,archivo_nombre FROM npi_docs WHERE id=%s",(did,)); r=cur.fetchone(); cur.close(); con.close()
    if not r or not r["archivo"]: return "Sin archivo",404
    return send_file(io.BytesIO(bytes(r["archivo"])),as_attachment=True,download_name=r["archivo_nombre"] or "doc")

@app.route("/api/npi/<int:nid>/fallas", methods=["GET","POST"])
def npi_fallas(nid):
    con=db(); cur=con.cursor()
    if request.method=="POST":
        if not es_admin(): return jsonify({"error":"Solo Admin"}),403
        d=request.json or {}
        cur.execute("INSERT INTO npi_fallas(npi_id,falla,categoria,piezas_afectadas,contribucion_yield,accion,fecha) VALUES(%s,%s,%s,%s,%s,%s,%s)",
            (nid,d.get("falla"),d.get("categoria",""),int(d.get("piezas_afectadas") or 0),float(d.get("contribucion_yield") or 0),d.get("accion",""),hora().strftime("%Y-%m-%d %H:%M")))
        con.commit(); cur.close(); con.close(); return jsonify({"ok":True})
    cur.execute("SELECT * FROM npi_fallas WHERE npi_id=%s ORDER BY contribucion_yield DESC",(nid,)); rows=[dict(r) for r in cur.fetchall()]; cur.close(); con.close(); return jsonify(rows)

@app.route("/api/activar",methods=["POST"])
def activar():
    d=request.json or {}; con=db(); cur=con.cursor()
    cur.execute("UPDATE fixtures SET activaciones=activaciones+%s WHERE fix_id=%s",(int(d["cantidad"]),d["fix_id"]))
    cur.execute("INSERT INTO historial(fix_id,cantidad,fecha,nota) VALUES(%s,%s,%s,'Web')",(d["fix_id"],int(d["cantidad"]),hora().strftime("%Y-%m-%d %H:%M")))
    cur.execute("SELECT activaciones FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); row=cur.fetchone()
    con.commit(); cur.close(); con.close(); act=row["activaciones"] if row else 0
    return jsonify({"ok":True,"rojo":act>=54000,"amarillo":30000<=act<54000})

@app.route("/api/reset_pines",methods=["POST"])
def reset_pines():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    d=request.json or {}; con=db(); cur=con.cursor()
    cur.execute("SELECT activaciones FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); antes=cur.fetchone()["activaciones"]
    cur.execute("UPDATE fixtures SET activaciones=0 WHERE fix_id=%s",(d["fix_id"],))
    cur.execute("INSERT INTO historial(fix_id,cantidad,fecha,nota) VALUES(%s,%s,%s,%s)",(d["fix_id"],-antes,hora().strftime("%Y-%m-%d %H:%M"),f"Reemplazo pines, antes {antes}"))
    con.commit(); cur.close(); con.close(); return jsonify({"ok":True})

@app.route("/api/import",methods=["POST"])
def importar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    import openpyxl
    f=request.files.get("file"); wb=openpyxl.load_workbook(f,data_only=True)
    if "Fixtures_Lenovo" not in wb.sheetnames: return jsonify({"error":f"Sin hoja Fixtures_Lenovo: {wb.sheetnames}"}),400
    pines={}
    if "Set de Pines" in wb.sheetnames:
        ws=wb["Set de Pines"]; headers=[c.value for c in ws[2]]
        for row in ws.iter_rows(min_row=3,values_only=True):
            if not row[2]: continue
            pines[str(row[2]).strip()]={str(headers[i]).replace(chr(10)," "):row[i] for i in range(3,len(headers)) if headers[i] and row[i]}
    ws=wb["Fixtures_Lenovo"]; con=db(); cur=con.cursor(); n=0; suma=0
    for row in ws.iter_rows(min_row=2,values_only=True):
        if not row[4]: continue
        fix_id=str(row[4]).strip(); counter=int(row[8] or 0); suma+=counter
        cur.execute("""INSERT INTO fixtures(fix_id,mp_npi,tipo,usi_id,producto,asset_number,activaciones,max_activaciones,set_probes)
            VALUES(%s,%s,%s,%s,%s,%s,%s,60000,%s) ON CONFLICT(fix_id) DO UPDATE SET
            mp_npi=EXCLUDED.mp_npi,tipo=EXCLUDED.tipo,usi_id=EXCLUDED.usi_id,producto=EXCLUDED.producto,
            asset_number=EXCLUDED.asset_number,activaciones=EXCLUDED.activaciones,set_probes=EXCLUDED.set_probes""",
            (fix_id,str(row[1] or ""),str(row[3] or ""),str(row[5] or ""),str(row[6] or ""),
             str(int(row[7])) if isinstance(row[7],(int,float)) else str(row[7] or ""),counter,json.dumps(pines.get(fix_id,{}),ensure_ascii=False))); n+=1
    con.commit(); cur.close(); con.close()
    return jsonify({"mensaje":f"Importados {n} fixtures ✅ Suma {suma:,}"})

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
