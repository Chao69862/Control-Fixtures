# app.py V6.9.0 Neon - ICT + Set Pines + NPI + FCT/BST + Last CA + Equipos/Spare Parts
import os, io, json
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from flask import Flask, request, jsonify, render_template_string, send_file, session, redirect
import psycopg2
from psycopg2.extras import RealDictCursor, execute_values

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cambia-esto")
DATABASE_URL = os.environ.get("DATABASE_URL")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin123")
VIDA_MAX = 60000
FAMILIAS = ['S219', 'F4200', 'S419']

CSS = """
<style>
@keyframes parpadeoRojo { 0%{background:#dc3545;color:#fff} 50%{background:#fff;color:#dc3545;border:2px solid #dc3545} 100%{background:#dc3545;color:#fff} }
.blink-red { animation: parpadeoRojo 1s infinite; font-weight:bold; }
tr.fila-roja td { animation: parpadeoRojo 1.2s infinite; }
.alerta-roja { animation: parpadeoRojo 1s infinite; }
</style>
"""

def hora(): return datetime.now(ZoneInfo("America/Mexico_City"))
def db(): return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
def es_admin(): return session.get("admin") == True
def detectar_familia(modelo):
    m = str(modelo or '').upper()
    for fam in FAMILIAS:
        if fam in m: return fam
    return 'OTRA'

@app.errorhandler(500)
def error_500(e):
    import traceback; traceback.print_exc()
    return jsonify({"error": f"500: {e}"}), 500

def init_db():
    con=db(); cur=con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS fixtures(fix_id TEXT PRIMARY KEY, mp_npi TEXT DEFAULT '', tipo TEXT DEFAULT '', usi_id TEXT DEFAULT '', producto TEXT DEFAULT '', asset_number TEXT DEFAULT '', activaciones INTEGER DEFAULT 0, max_activaciones INTEGER DEFAULT 60000, set_probes TEXT DEFAULT '{}')""")
    for col in ["mp_npi TEXT DEFAULT ''","tipo TEXT DEFAULT ''","usi_id TEXT DEFAULT ''","asset_number TEXT DEFAULT ''"]:
        cur.execute(f"ALTER TABLE fixtures ADD COLUMN IF NOT EXISTS {col}")
    cur.execute("CREATE TABLE IF NOT EXISTS historial(id SERIAL PRIMARY KEY, fix_id TEXT, cantidad INTEGER, fecha TEXT, nota TEXT)")
    cur.execute("""CREATE TABLE IF NOT EXISTS npi_models(id SERIAL PRIMARY KEY, modelo TEXT NOT NULL, fase TEXT NOT NULL, build_date DATE, qty_planeada INTEGER DEFAULT 0, qty_construida INTEGER DEFAULT 0, fix_id TEXT DEFAULT '', asset_number TEXT DEFAULT '', set_validado TEXT DEFAULT 'No', programa TEXT DEFAULT '', fpy NUMERIC DEFAULT 0, owner TEXT DEFAULT '', riesgo TEXT DEFAULT '', fecha_compromiso DATE, gate_fixture TEXT DEFAULT 'Amarillo', gate_programa TEXT DEFAULT 'Amarillo', gate_material TEXT DEFAULT 'Amarillo', gate_documentacion TEXT DEFAULT 'Amarillo', gate_validacion TEXT DEFAULT 'Amarillo', UNIQUE(modelo, fase))""")
    cur.execute("CREATE TABLE IF NOT EXISTS npi_historial(id SERIAL PRIMARY KEY, npi_id INTEGER, modelo TEXT, fase TEXT, cambio TEXT, usuario TEXT, fecha TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS pendientes(id SERIAL PRIMARY KEY, actividad TEXT NOT NULL, ponderacion INTEGER DEFAULT 5, owner TEXT DEFAULT '', fecha_compromiso DATE, estado TEXT DEFAULT 'Abierto', creado TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS npi_docs(id SERIAL PRIMARY KEY, npi_id INTEGER, tipo TEXT, nombre TEXT, realizado BOOLEAN DEFAULT FALSE, notas TEXT, archivo BYTEA, archivo_nombre TEXT)")
    cur.execute("CREATE TABLE IF NOT EXISTS npi_fallas(id SERIAL PRIMARY KEY, npi_id INTEGER, falla TEXT, categoria TEXT, piezas_afectadas INTEGER DEFAULT 0, contribucion_yield NUMERIC DEFAULT 0, accion TEXT DEFAULT '', fecha TEXT)")
    cur.execute("""CREATE TABLE IF NOT EXISTS fct_bst_tests(id SERIAL PRIMARY KEY, serial TEXT, familia TEXT, modelo TEXT, subensamble TEXT, station TEXT, machine_id TEXT, test_result TEXT, fault_desc TEXT, fault_step TEXT, fault_code TEXT, test_start TIMESTAMP, log_file TEXT, UNIQUE(serial, station, test_start))""")
    cur.execute("""CREATE TABLE IF NOT EXISTS fct_bst_ca(id SERIAL PRIMARY KEY, familia TEXT, station TEXT, machine_id TEXT, fault_desc TEXT, fault_step TEXT, accion TEXT, fecha DATE, owner TEXT DEFAULT '', archivo BYTEA, archivo_nombre TEXT, creado TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS fct_bst_equipos(machine_id TEXT PRIMARY KEY, familia TEXT DEFAULT '', station TEXT DEFAULT '', foto_equipo BYTEA, foto_equipo_nombre TEXT, foto_criticas BYTEA, foto_criticas_nombre TEXT, notas TEXT DEFAULT '')""")
    cur.execute("""CREATE TABLE IF NOT EXISTS fct_bst_spares(id SERIAL PRIMARY KEY, machine_id TEXT, parte TEXT, numero_parte TEXT, descripcion TEXT DEFAULT '', cantidad INTEGER DEFAULT 1, ubicacion TEXT DEFAULT '', critica BOOLEAN DEFAULT FALSE, foto BYTEA, foto_nombre TEXT)""")
    con.commit(); cur.close(); con.close()

def estado_fixture(act):
    if act >= 54000: return "ROJO","danger"
    if act >= 30000: return "AMARILLO","warning"
    return "VERDE","success"

def estado_npi(row, fixture_act, tiene_probes):
    gates=[row.get("gate_fixture"),row.get("gate_programa"),row.get("gate_material"),row.get("gate_documentacion"),row.get("gate_validacion")]
    if fixture_act>=54000: gates[0]="Rojo"
    elif fixture_act>=30000 and gates[0]=="Verde": gates[0]="Amarillo"
    fpy=float(row.get("fpy") or 0)
    if fixture_act>=54000 or "Rojo" in gates or not tiene_probes or not (row.get("programa") or "").strip():
        return "ROJO","danger",gates,"Fixture >=90% / Sin set / Sin programa"
    if fixture_act>=30000 or "Amarillo" in gates or fpy<95 or row.get("set_validado")=="No":
        return "AMARILLO","warning",gates,"Fixture 50-89% / FPY bajo"
    return "VERDE","success",gates,"OK"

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
    cur.execute("SELECT * FROM fixtures ORDER BY activaciones DESC, producto, fix_id"); rows=cur.fetchall()
    cur.execute("SELECT COALESCE(SUM(activaciones),0) s, COUNT(*) c FROM fixtures"); tot=cur.fetchone()
    cur.close(); con.close()
    rojos=[r["fix_id"] for r in rows if estado_fixture(r["activaciones"])[0]=="ROJO"]
    amarillos=[r["fix_id"] for r in rows if estado_fixture(r["activaciones"])[0]=="AMARILLO"]
    verdes=len(rows)-len(rojos)-len(amarillos)
    pct=min(100,(tot['s']/((tot['c'] or 1)*VIDA_MAX))*100)
    alerta = f"<div class='alert alerta-roja'><b>🔴 ALERTA: {len(rojos)} FIXTURE(S) EN ROJO - REQUIERE CAMBIO DE PINES:</b> {', '.join(rojos)}</div>" if rojos else "<div class='alert alert-success'>✅ Sin fixtures en rojo</div>"
    filas=""
    for r in rows:
        est,color=estado_fixture(r["activaciones"]); p=min(100,r["activaciones"]/VIDA_MAX*100)
        clase_fila = "fila-roja" if est=="ROJO" else ""
        badge = f"<span class='badge blink-red'>🔴 ROJO - CAMBIO PINES</span>" if est=="ROJO" else f"<span class='badge bg-{color}'>{est}</span>"
        try: probes=json.loads(r["set_probes"] or "{}")
        except: probes={}
        if probes:
            total_pines=int(sum(v for v in probes.values() if isinstance(v,(int,float))))
            lista="<br>".join([f"{k}: <b>{v}</b>" for k,v in probes.items()])
            probes_html=f"<details><summary><b>{total_pines} pines</b> - ver tipos</summary><small>{lista}</small></details>"
        else:
            probes_html="<small class='text-muted'>Sin set registrado</small>"
        filas+=f"<tr class='{clase_fila}'><td>{r['mp_npi']}</td><td>{r['tipo']}</td><td><b>{r['fix_id']}</b><br><small>{r['usi_id']}</small></td><td>{r['producto']}<br><small>Asset {r['asset_number']}</small></td><td><div class='progress'><div class='progress-bar bg-{color}' style='width:{p:.1f}%'>{p:.0f}%</div></div><small>{r['activaciones']:,}/60,000</small></td><td>{badge}</td><td>{probes_html}</td><td><input type='number' id='c_{r['fix_id']}' value='1' style='width:70px'> <button class='btn btn-sm btn-primary' onclick=\"sumar('{r['fix_id']}')\">+ Sumar</button></td></tr>"
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    importar="""<div class='card p-3 mb-3'><h5>Importar Fixtures ICT</h5><input type='file' id='fExcel' class='form-control'><button class='btn btn-warning mt-2' onclick='importar()'>📥 Importar</button></div>""" if es_admin() else ""
    return render_template_string(f"""<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">{CSS}
    <div class="container-fluid p-4">{alerta}
    <div class="d-flex justify-content-between"><h3>Fixtures ICT <span class="badge bg-success">V6.9.0</span></h3>
    <div><a href="/npi" class="btn btn-primary">📋 NPI</a> <a href="/fct_bst" class="btn btn-success">🧪 FCT/BST</a> {admin}</div></div>
    <div class="alert alert-info">VERDE {verdes} | AMARILLO {len(amarillos)} | <span class="blink-red px-2">ROJO {len(rojos)}</span> | Avance {pct:.1f}% <a href="/export">Exportar</a></div>
    {importar}<input class="form-control mb-2" placeholder="Buscar..." onkeyup="buscar(this.value)">
    <table class="table table-striped table-sm" id="tabla"><tr><th>MP/NPI</th><th>Type</th><th>Fix Id</th><th>Assembly</th><th>Counter</th><th>Estado</th><th>Set de Pines</th><th>Accion</th></tr>{filas}</table></div>
    <script>
    function buscar(q){{q=q.toLowerCase();document.querySelectorAll('#tabla tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function sumar(id){{let c=document.getElementById('c_'+id).value;await fetch('/api/activar',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id,cantidad:c}})}});location.reload();}}
    async function importar(){{let f=document.getElementById('fExcel').files[0];if(!f)return alert('Elige Excel');let fd=new FormData();fd.append('file',f);let r=await fetch('/api/import',{{method:'POST',body:fd}});alert(await r.text());location.reload();}}
    </script>""")

@app.route("/npi")
def npi_page():
    init_db(); con=db(); cur=con.cursor()
    cur.execute("SELECT * FROM fixtures ORDER BY fix_id"); fixtures=cur.fetchall()
    cur.execute("SELECT * FROM npi_models ORDER BY build_date NULLS LAST"); models=cur.fetchall()
    cur.close(); con.close()
    fix_map={f["fix_id"]:f for f in fixtures}; filas=""
    for m in models:
        fx=fix_map.get(m["fix_id"] or ""); act=fx["activaciones"] if fx else 0
        try: probes=json.loads(fx["set_probes"] or "{}") if fx else {}
        except: probes={}
        est,color,gates,motivo=estado_npi(m,act,bool(probes))
        badge=f"<span class='badge blink-red'>ROJO</span>" if est=="ROJO" else f"<span class='badge bg-{color}'>{est}</span>"
        filas+=f"<tr><td><b>{m['modelo']}</b><br>{m['fase']}</td><td>{m['build_date'] or '-'}</td><td>{m['qty_construida']}/{m['qty_planeada']}</td><td>{m['fix_id']}<br>{act:,}</td><td>{m['programa'] or '-'} FPY {m['fpy']}%</td><td>{m['owner'] or '-'}</td><td>{badge}<br><small>{motivo}</small></td><td>{m['riesgo'] or '-'}</td></tr>"
    opciones="".join([f"<option value='{f['fix_id']}'>{f['fix_id']}</option>" for f in fixtures])
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    form=f"""<div class='card p-3 mb-3'><form id='formNpi' class='row g-2'>
    <div class='col-md-3'><input name='modelo' class='form-control' placeholder='Modelo' required></div>
    <div class='col-md-2'><select name='fase' class='form-control'><option>EVT</option><option>DVT</option><option>PVT</option><option>MPS</option></select></div>
    <div class='col-md-2'><input type='date' name='build_date' class='form-control'></div>
    <div class='col-md-2'><input type='number' name='qty_planeada' class='form-control' placeholder='Qty plan'></div>
    <div class='col-md-2'><input type='number' name='qty_construida' class='form-control' placeholder='Qty const'></div>
    <div class='col-md-3'><select name='fix_id' class='form-control' required><option value=''>Fixture</option>{opciones}</select></div>
    <div class='col-md-2'><select name='set_validado' class='form-control'><option>No</option><option>Sí</option></select></div>
    <div class='col-md-2'><input name='programa' class='form-control' placeholder='Programa'></div>
    <div class='col-md-2'><input type='number' step='0.1' name='fpy' class='form-control' placeholder='FPY'></div>
    <div class='col-md-2'><input name='owner' class='form-control' placeholder='Owner'></div>
    <div class='col-md-12'><input name='riesgo' class='form-control' placeholder='Riesgo'></div>
    <input type='hidden' name='gate_fixture' value='Amarillo'><input type='hidden' name='gate_programa' value='Amarillo'>
    <input type='hidden' name='gate_material' value='Amarillo'><input type='hidden' name='gate_documentacion' value='Amarillo'>
    <input type='hidden' name='gate_validacion' value='Amarillo'>
    <div class='col-12'><button class='btn btn-success'>Guardar NPI</button></div></form></div>""" if es_admin() else ""
    return render_template_string(f"""<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">{CSS}
    <div class="container-fluid p-4"><div class="d-flex justify-content-between"><h3>📋 NPI Tracker</h3>
    <div><a href="/" class="btn btn-outline-secondary">ICT</a> <a href="/fct_bst" class="btn btn-success">FCT/BST</a> {admin}</div></div>
    {form}<table class="table table-striped table-sm"><tr><th>Modelo</th><th>Build</th><th>Qty</th><th>Fixture</th><th>Programa</th><th>Owner</th><th>Estado</th><th>Riesgo</th></tr>{filas}</table></div>
    <script>document.getElementById('formNpi')?.addEventListener('submit',async e=>{{e.preventDefault();let o={{}};new FormData(e.target).forEach((v,k)=>o[k]=v);let r=await fetch('/api/npi',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});alert(await r.text());location.reload();}});</script>""")

@app.route("/fct_bst")
def fct_bst_page():
    init_db()
    familia = request.args.get("familia")
    if familia is None:
        familia = session.get("familia_fct", "")
    else:
        session["familia_fct"] = familia
    con=db(); cur=con.cursor()
    where="WHERE familia=%s" if familia else ""; params=(familia,) if familia else ()
    cur.execute(f"SELECT COUNT(*) probadas, SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas, SUM(CASE WHEN test_result='PASS' THEN 1 ELSE 0 END) pasadas, COUNT(DISTINCT machine_id) equipos, COUNT(DISTINCT station) stations, MAX(test_start) ultima FROM fct_bst_tests {where}",params)
    total=cur.fetchone(); probadas=total['probadas'] or 0; falladas=total['falladas'] or 0; pasadas=total['pasadas'] or 0
    yield_fam=round(pasadas/probadas*100,2) if probadas else 0; fail_pct=round(falladas/probadas*100,2) if probadas else 0
    color_yield="success" if yield_fam>=98 else "warning text-dark" if yield_fam>=95 else "danger"
    where_fail=(where+" AND test_result='FAIL'") if where else "WHERE test_result='FAIL'"
    cur.execute(f"SELECT familia,station,machine_id,fault_desc,fault_step,COUNT(*) cantidad,MAX(test_start) ultima_falla FROM fct_bst_tests {where_fail} GROUP BY familia,station,machine_id,fault_desc,fault_step ORDER BY cantidad DESC LIMIT 100",params)
    filas_fallas=""
    for r in cur.fetchall():
        pct=round(r['cantidad']/falladas*100,2) if falladas else 0
        filas_fallas+=f"<tr><td>{r['familia']}</td><td>{r['station']}</td><td><a href='/equipo/{r['machine_id']}'><b>{r['machine_id']}</b> 🔧</a></td><td><b>{r['fault_desc'] or '-'}</b><br><small>{r['fault_step'] or ''}</small></td><td>{r['cantidad']:,}</td><td>{pct}%</td><td>{r['ultima_falla']}</td><td><button class='btn btn-sm btn-outline-danger' onclick=\"llenarCA('{r['familia']}','{r['station']}','{r['machine_id']}','{str(r['fault_desc'] or '').replace(chr(39),'')}','{str(r['fault_step'] or '').replace(chr(39),'')}')\">+ Last CA</button></td></tr>"
    cur.execute(f"SELECT familia,subensamble,station,machine_id,COUNT(*) probadas,SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,MIN(test_start) primera,MAX(test_start) ultima FROM fct_bst_tests {where} GROUP BY familia,subensamble,station,machine_id ORDER BY falladas DESC LIMIT 100",params)
    def yp(p,f): return round((p-f)/p*100,2) if p else 0
    filas_equipos="".join([f"<tr><td>{r['familia']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td><a href='/equipo/{r['machine_id']}'><b>{r['machine_id']}</b> 🔧</a></td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yp(r['probadas'],r['falladas'])}%</td><td>{r['primera']}</td><td>{r['ultima']}</td></tr>" for r in cur.fetchall()])
    cur.execute(f"SELECT familia,modelo,subensamble,station,COUNT(*) probadas,SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,COUNT(DISTINCT machine_id) equipos,MAX(test_start) ultima FROM fct_bst_tests {where} GROUP BY familia,modelo,subensamble,station ORDER BY familia,station",params)
    filas_resumen="".join([f"<tr><td><b>{r['familia']}</b></td><td>{r['modelo']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yp(r['probadas'],r['falladas'])}%</td><td>{r['equipos']}</td><td>{r['ultima']}</td></tr>" for r in cur.fetchall()])
    cur.execute(f"SELECT TO_CHAR(test_start,'YYYY-MM') mes,familia,station,COUNT(*) probadas,SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas FROM fct_bst_tests {where} GROUP BY mes,familia,station ORDER BY mes",params)
    filas_hist="".join([f"<tr><td>{r['mes']}</td><td>{r['familia']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yp(r['probadas'],r['falladas'])}%</td></tr>" for r in cur.fetchall()])
    cur.execute(f"""SELECT DISTINCT ON (familia,station,fault_desc) id,familia,station,machine_id,fault_desc,fault_step,accion,fecha,owner,archivo_nombre FROM fct_bst_ca {where} ORDER BY familia,station,fault_desc,fecha DESC NULLS LAST,id DESC""",params)
    filas_ca=""
    for r in cur.fetchall():
        archivo=f"<a href='/api/fct_bst/ca/{r['id']}/archivo' target='_blank'>📎 {r['archivo_nombre']}</a>" if r['archivo_nombre'] else "-"
        btn_borrar=f"<button class='btn btn-sm btn-outline-danger' onclick=\"borrarCA({r['id']})\">🗑 Borrar</button>" if es_admin() else ""
        filas_ca+=f"<tr><td>{r['familia']}</td><td>{r['station']}</td><td>{r['machine_id'] or '-'}</td><td><b>{r['fault_desc'] or '-'}</b><br><small>{r['fault_step'] or ''}</small></td><td>{r['accion']}</td><td>{r['fecha'] or '-'}</td><td>{r['owner'] or '-'}</td><td>{archivo}</td><td>{btn_borrar}</td></tr>"
    cur.execute(f"SELECT id,familia,station,fault_desc,accion,fecha,owner,archivo_nombre FROM fct_bst_ca {where} ORDER BY id DESC LIMIT 50",params)
    filas_ca_hist=""
    for r in cur.fetchall():
        btn_borrar=f"<button class='btn btn-sm btn-outline-danger' onclick=\"borrarCA({r['id']})\">🗑</button>" if es_admin() else ""
        filas_ca_hist+=f"<tr><td>{r['fecha'] or '-'}</td><td>{r['familia']}</td><td>{r['station']}</td><td>{r['fault_desc']}</td><td>{r['accion']}</td><td>{r['owner'] or '-'}</td><td>{'<a href=/api/fct_bst/ca/'+str(r['id'])+'/archivo>📎</a>' if r['archivo_nombre'] else '-'}</td><td>{btn_borrar}</td></tr>"
    cur.close(); con.close()
    titulo=familia if familia else "TODAS LAS FAMILIAS"
    def btn_fam(fam,label):
        activa=(familia==fam); clase="btn-dark" if activa else "btn-outline-dark"
        return f"<a href='/fct_bst?familia={fam}' class='btn btn-sm {clase}'>{'● ' if activa else ''}{label}</a>"
    botones=btn_fam("","Todas")+" "+btn_fam("S219","S219")+" "+btn_fam("F4200","F4200")+" "+btn_fam("S419","S419")
    importar="""<div class='card p-3 mb-3'><h5>Importar CSV FCT/BST</h5><input type='file' id='fFct' class='form-control'><button class='btn btn-success mt-2' id='btnImport' onclick='importarFct()'>📥 Importar</button><div id='txtFct' class='mt-2'></div></div>""" if es_admin() else "<div class='alert alert-warning'>Entra como Admin para importar / Last CA</div>"
    form_ca=f"""<div class='card p-3 mb-3 border-danger'><h5>📝 Last CA - Última Acción Correctiva</h5>
    <form id='formCA' enctype='multipart/form-data' class='row g-2'>
    <div class='col-md-2'><label>Familia</label><select name='familia' id='ca_familia' class='form-control'><option>S219</option><option>F4200</option><option>S419</option></select></div>
    <div class='col-md-2'><label>Station</label><input name='station' id='ca_station' class='form-control'></div>
    <div class='col-md-2'><label>Machine ID</label><input name='machine_id' id='ca_machine' class='form-control'></div>
    <div class='col-md-3'><label>Modo de falla *</label><input name='fault_desc' id='ca_fault' class='form-control' required></div>
    <div class='col-md-3'><label>Fault Step</label><input name='fault_step' id='ca_step' class='form-control'></div>
    <div class='col-md-8'><label>Acción correctiva *</label><textarea name='accion' class='form-control' rows='2' required></textarea></div>
    <div class='col-md-2'><label>Fecha</label><input type='date' name='fecha' class='form-control'></div>
    <div class='col-md-2'><label>Owner</label><input name='owner' class='form-control'></div>
    <div class='col-md-6'><label>Imagen / Archivo</label><input type='file' name='archivo' class='form-control'></div>
    <div class='col-md-6 d-flex align-items-end'><button class='btn btn-danger'>💾 Guardar Last CA</button></div>
    </form></div>""" if es_admin() else ""
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    return render_template_string(f"""<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">{CSS}
    <div class="container-fluid p-4"><div class="d-flex justify-content-between"><h3>🧪 FCT / BST <span class="badge bg-success">V6.9.0</span></h3>
    <div><a href="/" class="btn btn-outline-secondary">ICT</a> <a href="/npi" class="btn btn-outline-primary">NPI</a> {admin}</div></div>
    <div class="mb-3">{botones} <span class="badge bg-primary">Seleccionada: {titulo}</span></div>
    {importar}<h4>Familia: {titulo}</h4>
    <div class="row mb-4">
    <div class="col"><div class="card p-3 text-center"><small>PROBADAS</small><h2>{probadas:,}</h2></div></div>
    <div class="col"><div class="card p-3 text-center"><small>FALLADAS</small><h2 class="text-danger">{falladas:,}</h2><small>{fail_pct}%</small></div></div>
    <div class="col"><div class="card p-3 text-center"><small>PASADAS</small><h2 class="text-success">{pasadas:,}</h2></div></div>
    <div class="col"><div class="card p-3 text-center bg-{color_yield}"><small>YIELD</small><h2>{yield_fam}%</h2></div></div>
    <div class="col"><div class="card p-3 text-center"><small>EQUIPOS</small><h2>{total['equipos'] or 0}</h2></div></div>
    <div class="col"><div class="card p-3 text-center"><small>ÚLTIMA</small><h6>{total['ultima'] or '-'}</h6></div></div></div>
    <div class="alert alert-info">🔧 Da click en un <b>Machine ID</b> para ver foto del equipo, partes críticas y spare parts.</div>
    <h5>1. Fallas Principales</h5><table class="table table-striped table-sm"><tr><th>Familia</th><th>Station</th><th>Machine</th><th>Falla</th><th>Cant</th><th>%</th><th>Última</th><th>Acción</th></tr>{filas_fallas or '<tr><td colspan=8>Sin datos</td></tr>'}</table>
    {form_ca}
    <h5>2. Last CA por Modo de Falla</h5><table class="table table-striped table-sm"><tr><th>Familia</th><th>Station</th><th>Machine</th><th>Falla</th><th>Last CA</th><th>Fecha</th><th>Owner</th><th>Evidencia</th><th>Borrar</th></tr>{filas_ca or '<tr><td colspan=9>Sin Last CA</td></tr>'}</table>
    <details class="mb-4"><summary>Historial CA</summary><table class="table table-sm"><tr><th>Fecha</th><th>Familia</th><th>Station</th><th>Falla</th><th>Acción</th><th>Owner</th><th>Archivo</th><th>Borrar</th></tr>{filas_ca_hist}</table></details>
    <h5>3. Lista de Equipos</h5><table class="table table-striped table-sm"><tr><th>Familia</th><th>Sub</th><th>Station</th><th>Machine</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Primera</th><th>Última</th></tr>{filas_equipos}</table>
    <h5>4. Resumen Sub-ensamble</h5><table class="table table-striped table-sm"><tr><th>Familia</th><th>Modelo</th><th>Sub</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Equipos</th><th>Última</th></tr>{filas_resumen}</table>
    <h5>5. Histórico Mes</h5><table class="table table-striped table-sm"><tr><th>Mes</th><th>Familia</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th></tr>{filas_hist}</table></div>
    <script>
    const FAMILIA_ACTUAL="{familia}";
    function llenarCA(fam,station,machine,fault,step){{document.getElementById('ca_familia').value=fam;document.getElementById('ca_station').value=station;document.getElementById('ca_machine').value=machine;document.getElementById('ca_fault').value=fault;document.getElementById('ca_step').value=step;document.getElementById('formCA').scrollIntoView({{behavior:'smooth'}});}}
    async function borrarCA(id){{if(!confirm('¿Borrar esta Last CA? No se puede deshacer'))return;let r=await fetch('/api/fct_bst/ca/'+id,{{method:'DELETE'}});alert(await r.text());if(r.ok)location.href='/fct_bst?familia='+encodeURIComponent(FAMILIA_ACTUAL);}}
    document.getElementById('formCA')?.addEventListener('submit',async e=>{{e.preventDefault();let r=await fetch('/api/fct_bst/ca',{{method:'POST',body:new FormData(e.target)}});alert(await r.text());if(r.ok)location.href='/fct_bst?familia='+encodeURIComponent(FAMILIA_ACTUAL);}});
    async function importarFct(){{let f=document.getElementById('fFct').files[0];if(!f)return alert('Elige CSV');let fd=new FormData();fd.append('file',f);let r=await fetch('/api/fct_bst/import',{{method:'POST',body:fd}});alert(await r.text());if(r.ok)location.href='/fct_bst?familia='+encodeURIComponent(FAMILIA_ACTUAL);}}
    </script>""")

@app.route("/equipo/<machine_id>")
def equipo_page(machine_id):
    init_db(); con=db(); cur=con.cursor()
    cur.execute("SELECT familia,station,COUNT(*) probadas,SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,MAX(test_start) ultima FROM fct_bst_tests WHERE machine_id=%s GROUP BY familia,station",(machine_id,))
    info=cur.fetchone()
    cur.execute("SELECT * FROM fct_bst_equipos WHERE machine_id=%s",(machine_id,)); eq=cur.fetchone()
    cur.execute("SELECT id,parte,numero_parte,descripcion,cantidad,ubicacion,critica,foto_nombre FROM fct_bst_spares WHERE machine_id=%s ORDER BY critica DESC,parte",(machine_id,))
    spares=cur.fetchall(); cur.close(); con.close()
    familia = info['familia'] if info else (eq['familia'] if eq else '')
    station = info['station'] if info else (eq['station'] if eq else '')
    foto_eq = f"<img src='/equipo/{machine_id}/foto/equipo' class='img-fluid rounded border'>" if eq and eq['foto_equipo_nombre'] else "<div class='alert alert-secondary'>Sin foto del equipo</div>"
    foto_cr = f"<img src='/equipo/{machine_id}/foto/criticas' class='img-fluid rounded border'>" if eq and eq['foto_criticas_nombre'] else "<div class='alert alert-secondary'>Sin foto de partes críticas</div>"
    filas=""
    for s in spares:
        foto=f"<a href='/api/spare/{s['id']}/foto' target='_blank'><img src='/api/spare/{s['id']}/foto' style='height:60px'></a>" if s['foto_nombre'] else "-"
        borrar=f"<button class='btn btn-sm btn-outline-danger' onclick=\"borrarSpare({s['id']})\">🗑</button>" if es_admin() else ""
        filas+=f"<tr class='{'table-danger' if s['critica'] else ''}'><td>{'🔴 ' if s['critica'] else ''}<b>{s['parte']}</b></td><td><b>{s['numero_parte']}</b></td><td>{s['descripcion'] or '-'}</td><td>{s['cantidad']}</td><td>{s['ubicacion'] or '-'}</td><td>{foto}</td><td>{borrar}</td></tr>"
    form=f"""<div class='card p-3 mb-3'><h5>Admin - Fotos del equipo</h5>
    <form id='formFoto' enctype='multipart/form-data' class='row g-2'>
    <input type='hidden' name='familia' value='{familia}'><input type='hidden' name='station' value='{station}'>
    <div class='col-md-5'><label>Foto equipo</label><input type='file' name='foto_equipo' class='form-control' accept='image/*'></div>
    <div class='col-md-5'><label>Foto partes críticas</label><input type='file' name='foto_criticas' class='form-control' accept='image/*'></div>
    <div class='col-md-2 d-flex align-items-end'><button class='btn btn-primary'>Guardar fotos</button></div></form></div>
    <div class='card p-3 mb-3 border-success'><h5>Admin - Agregar Spare Part</h5>
    <form id='formSpare' enctype='multipart/form-data' class='row g-2'>
    <div class='col-md-3'><input name='parte' class='form-control' placeholder='Parte * ej. Pogo Pin' required></div>
    <div class='col-md-3'><input name='numero_parte' class='form-control' placeholder='No. de parte *' required></div>
    <div class='col-md-3'><input name='descripcion' class='form-control' placeholder='Descripción'></div>
    <div class='col-md-1'><input type='number' name='cantidad' value='1' class='form-control'></div>
    <div class='col-md-2'><input name='ubicacion' class='form-control' placeholder='Ubicación / Rack'></div>
    <div class='col-md-3'><label><input type='checkbox' name='critica' value='1'> 🔴 Parte crítica</label></div>
    <div class='col-md-5'><input type='file' name='foto' class='form-control' accept='image/*'></div>
    <div class='col-md-4'><button class='btn btn-success'>+ Agregar spare</button></div>
    </form></div>""" if es_admin() else "<div class='alert alert-warning'>Entra como Admin para subir fotos y spares</div>"
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    return render_template_string(f"""<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">{CSS}
    <div class="container-fluid p-4"><div class="d-flex justify-content-between"><h3>🔧 {machine_id} <span class="badge bg-primary">{familia} - {station}</span></h3>
    <div><a href="/fct_bst?familia={familia}" class="btn btn-outline-secondary">← Volver a FCT/BST</a> {admin}</div></div>
    <p>Probadas: <b>{info['probadas'] if info else 0}</b> | Falladas: <b class='text-danger'>{info['falladas'] if info else 0}</b> | Última: {info['ultima'] if info else '-'}</p>
    <div class="row mb-4"><div class="col-md-6"><h5>📷 Foto del equipo</h5>{foto_eq}</div>
    <div class="col-md-6"><h5>🔴 Partes críticas</h5>{foto_cr}</div></div>
    {form}
    <h5>Lista de Spare Parts</h5>
    <table class="table table-striped table-sm"><tr><th>Parte</th><th>No. de Parte</th><th>Descripción</th><th>Cant.</th><th>Ubicación</th><th>Foto</th><th>Borrar</th></tr>{filas or '<tr><td colspan=7>Sin spares registrados</td></tr>'}</table></div>
    <script>
    document.getElementById('formFoto')?.addEventListener('submit',async e=>{{e.preventDefault();let r=await fetch('/api/equipo/{machine_id}/fotos',{{method:'POST',body:new FormData(e.target)}});alert(await r.text());location.reload();}});
    document.getElementById('formSpare')?.addEventListener('submit',async e=>{{e.preventDefault();let r=await fetch('/api/equipo/{machine_id}/spare',{{method:'POST',body:new FormData(e.target)}});alert(await r.text());location.reload();}});
    async function borrarSpare(id){{if(!confirm('¿Borrar este spare?'))return;let r=await fetch('/api/spare/'+id,{{method:'DELETE'}});alert(await r.text());location.reload();}}
    </script>""")

@app.route("/equipo/<machine_id>/foto/<tipo>")
def equipo_foto(machine_id,tipo):
    col="foto_equipo" if tipo=="equipo" else "foto_criticas"
    con=db();cur=con.cursor();cur.execute(f"SELECT {col} f,{col}_nombre n FROM fct_bst_equipos WHERE machine_id=%s",(machine_id,));r=cur.fetchone();cur.close();con.close()
    if not r or not r["f"]: return "Sin foto",404
    return send_file(io.BytesIO(bytes(r["f"])),download_name=r["n"] or "foto.jpg")

@app.route("/api/equipo/<machine_id>/fotos",methods=["POST"])
def equipo_fotos_guardar(machine_id):
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    con=db();cur=con.cursor()
    cur.execute("INSERT INTO fct_bst_equipos(machine_id,familia,station) VALUES(%s,%s,%s) ON CONFLICT(machine_id) DO NOTHING",(machine_id,request.form.get("familia",""),request.form.get("station","")))
    for campo in ["foto_equipo","foto_criticas"]:
        f=request.files.get(campo)
        if f and f.filename:
            cur.execute(f"UPDATE fct_bst_equipos SET {campo}=%s,{campo}_nombre=%s WHERE machine_id=%s",(psycopg2.Binary(f.read()),f.filename,machine_id))
    con.commit();cur.close();con.close();return jsonify({"mensaje":"Fotos guardadas ✅"})

@app.route("/api/equipo/<machine_id>/spare",methods=["POST"])
def spare_guardar(machine_id):
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    f=request.files.get("foto");data=f.read() if f and f.filename else None
    con=db();cur=con.cursor()
    cur.execute("INSERT INTO fct_bst_spares(machine_id,parte,numero_parte,descripcion,cantidad,ubicacion,critica,foto,foto_nombre) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (machine_id,request.form.get("parte"),request.form.get("numero_parte"),request.form.get("descripcion",""),int(request.form.get("cantidad") or 1),request.form.get("ubicacion",""),request.form.get("critica")=="1",psycopg2.Binary(data) if data else None,f.filename if data else None))
    con.commit();cur.close();con.close();return jsonify({"mensaje":"Spare guardado ✅"})

@app.route("/api/spare/<int:sid>",methods=["DELETE"])
def spare_borrar(sid):
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    con=db();cur=con.cursor();cur.execute("DELETE FROM fct_bst_spares WHERE id=%s",(sid,));con.commit();cur.close();con.close()
    return jsonify({"mensaje":"Spare borrado ✅"})

@app.route("/api/spare/<int:sid>/foto")
def spare_foto(sid):
    con=db();cur=con.cursor();cur.execute("SELECT foto,foto_nombre FROM fct_bst_spares WHERE id=%s",(sid,));r=cur.fetchone();cur.close();con.close()
    if not r or not r["foto"]: return "Sin foto",404
    return send_file(io.BytesIO(bytes(r["foto"])),download_name=r["foto_nombre"] or "spare.jpg")

@app.route("/api/fct_bst/ca", methods=["POST"])
def fct_bst_ca_guardar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    try:
        f=request.files.get("archivo"); data=None; fname=None
        if f and f.filename: data=f.read(); fname=f.filename
        con=db(); cur=con.cursor()
        cur.execute("""INSERT INTO fct_bst_ca(familia,station,machine_id,fault_desc,fault_step,accion,fecha,owner,archivo,archivo_nombre,creado) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (request.form.get("familia"),request.form.get("station"),request.form.get("machine_id"),request.form.get("fault_desc"),request.form.get("fault_step"),request.form.get("accion"),request.form.get("fecha") or None,request.form.get("owner",""),psycopg2.Binary(data) if data else None,fname,hora().strftime("%Y-%m-%d %H:%M")))
        con.commit(); cur.close(); con.close(); return jsonify({"mensaje":"Last CA guardada ✅"})
    except Exception as e:
        import traceback; traceback.print_exc(); return jsonify({"error":f"{type(e).__name__}: {e}"}),500

@app.route("/api/fct_bst/ca/<int:cid>", methods=["DELETE"])
def fct_bst_ca_borrar(cid):
    if not es_admin(): return jsonify({"error":"Solo Admin, vuelve a entrar en /login"}),403
    con=db(); cur=con.cursor()
    cur.execute("DELETE FROM fct_bst_ca WHERE id=%s",(cid,))
    borrados=cur.rowcount
    con.commit(); cur.close(); con.close()
    if borrados: return jsonify({"mensaje":"Last CA borrada ✅"})
    return jsonify({"error":"No se encontró esa CA"}),404

@app.route("/api/fct_bst/ca/<int:cid>/archivo")
def fct_bst_ca_archivo(cid):
    con=db(); cur=con.cursor()
    cur.execute("SELECT archivo,archivo_nombre FROM fct_bst_ca WHERE id=%s",(cid,)); r=cur.fetchone()
    cur.close(); con.close()
    if not r or not r["archivo"]: return "Sin archivo",404
    return send_file(io.BytesIO(bytes(r["archivo"])),as_attachment=False,download_name=r["archivo_nombre"] or "evidencia")

@app.route("/api/fct_bst/import", methods=["POST"])
def fct_bst_import():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    try:
        import csv
        from datetime import datetime as dt
        f=request.files.get("file")
        if not f: return jsonify({"error":"Sin archivo"}),400
        if not (f.filename or "").lower().endswith(".csv"): return jsonify({"error":"Sube el CSV delgado"}),400
        texto=f.read().decode("utf-8",errors="ignore")
        lector=csv.DictReader(io.StringIO(texto)); datos=[]; omitidos=0
        for r in lector:
            if not (r.get("Serial No.") or "").strip(): continue
            station=str(r.get("Station") or "").strip().upper()
            if "FCT" not in station and "BST" not in station: omitidos+=1; continue
            modelo=str(r.get("Model") or "").strip()
            fecha=str(r.get("Test Start Time") or "").strip(); fecha_dt=None
            for fmt in ("%Y-%m-%d %H:%M:%S","%Y-%m-%d %H:%M","%Y/%m/%d %H:%M:%S","%Y-%m-%dT%H:%M:%S"):
                try: fecha_dt=dt.strptime(fecha,fmt); break
                except: pass
            datos.append((str(r.get("Serial No.") or ""),detectar_familia(modelo),modelo,str(r.get("Card Type") or "").strip().upper(),station,str(r.get("Machine ID") or "").strip(),str(r.get("Test Result") or "").strip().upper(),str(r.get("Fault Desc") or "") or None,str(r.get("Fault Step") or "") or None,str(r.get("Fault Code") or "") or None,fecha_dt,str(r.get("Log File") or "")[:200]))
        con=db(); cur=con.cursor()
        execute_values(cur,"""INSERT INTO fct_bst_tests(serial,familia,modelo,subensamble,station,machine_id,test_result,fault_desc,fault_step,fault_code,test_start,log_file) VALUES %s ON CONFLICT(serial,station,test_start) DO NOTHING""",datos,page_size=1000)
        con.commit(); cur.close(); con.close()
        return jsonify({"mensaje":f"Importados {len(datos):,} ✅ Omitidos ICT: {omitidos:,}"})
    except Exception as e:
        import traceback; traceback.print_exc(); return jsonify({"error":f"{type(e).__name__}: {e}"}),500

@app.route("/api/fct_bst/debug")
def fct_debug():
    con=db();cur=con.cursor()
    cur.execute("SELECT familia,station,COUNT(*) total FROM fct_bst_tests GROUP BY familia,station ORDER BY familia,station")
    rows=[dict(r) for r in cur.fetchall()];cur.close();con.close(); return jsonify(rows)

@app.route("/api/npi",methods=["POST"])
def npi_guardar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    d=request.json or {}; con=db();cur=con.cursor()
    cur.execute("""INSERT INTO npi_models(modelo,fase,build_date,qty_planeada,qty_construida,fix_id,set_validado,programa,fpy,owner,riesgo,gate_fixture,gate_programa,gate_material,gate_documentacion,gate_validacion) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(modelo,fase) DO UPDATE SET build_date=EXCLUDED.build_date,qty_planeada=EXCLUDED.qty_planeada,qty_construida=EXCLUDED.qty_construida,fix_id=EXCLUDED.fix_id,programa=EXCLUDED.programa,fpy=EXCLUDED.fpy,owner=EXCLUDED.owner,riesgo=EXCLUDED.riesgo""",
        (d.get("modelo"),d.get("fase"),d.get("build_date") or None,int(d.get("qty_planeada") or 0),int(d.get("qty_construida") or 0),d.get("fix_id"),d.get("set_validado","No"),d.get("programa",""),float(d.get("fpy") or 0),d.get("owner",""),d.get("riesgo",""),d.get("gate_fixture","Amarillo"),d.get("gate_programa","Amarillo"),d.get("gate_material","Amarillo"),d.get("gate_documentacion","Amarillo"),d.get("gate_validacion","Amarillo")))
    con.commit();cur.close();con.close(); return jsonify({"ok":True,"mensaje":"NPI guardado"})

@app.route("/api/activar",methods=["POST"])
def activar():
    d=request.json or {};con=db();cur=con.cursor()
    cur.execute("UPDATE fixtures SET activaciones=activaciones+%s WHERE fix_id=%s",(int(d["cantidad"]),d["fix_id"]))
    con.commit();cur.close();con.close(); return jsonify({"ok":True})

@app.route("/api/import",methods=["POST"])
def importar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    import openpyxl
    f=request.files.get("file"); wb=openpyxl.load_workbook(f,data_only=True)
    if "Fixtures_Lenovo" not in wb.sheetnames: return jsonify({"error":f"Sin hoja Fixtures_Lenovo {wb.sheetnames}"}),400
    pines={}
    if "Set de Pines" in wb.sheetnames:
        ws_p=wb["Set de Pines"]; headers=[c.value for c in ws_p[2]]
        for row in ws_p.iter_rows(min_row=3,values_only=True):
            if not row[2]: continue
            s={}
            for i in range(3,len(headers)):
                if headers[i] and row[i]:
                    s[str(headers[i]).replace(chr(10)," ")]=row[i]
            pines[str(row[2]).strip()]=s
    ws=wb["Fixtures_Lenovo"];con=db();cur=con.cursor();n=0
    for row in ws.iter_rows(min_row=2,values_only=True):
        if not row[4]: continue
        fix_id=str(row[4]).strip()
        cur.execute("""INSERT INTO fixtures(fix_id,mp_npi,tipo,usi_id,producto,asset_number,activaciones,set_probes) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(fix_id) DO UPDATE SET mp_npi=EXCLUDED.mp_npi,tipo=EXCLUDED.tipo,usi_id=EXCLUDED.usi_id,producto=EXCLUDED.producto,asset_number=EXCLUDED.asset_number,activaciones=EXCLUDED.activaciones,set_probes=EXCLUDED.set_probes""",
            (fix_id,str(row[1] or ""),str(row[3] or ""),str(row[5] or ""),str(row[6] or ""),str(int(row[7])) if isinstance(row[7],(int,float)) else str(row[7] or ""),int(row[8] or 0),json.dumps(pines.get(fix_id,{}),ensure_ascii=False)));n+=1
    con.commit();cur.close();con.close(); return jsonify({"mensaje":f"Importados {n} fixtures con set de pines ✅"})

@app.route("/export")
def export():
    import openpyxl
    con=db();cur=con.cursor();cur.execute("SELECT * FROM fixtures ORDER BY fix_id");rows=cur.fetchall();cur.close();con.close()
    wb=openpyxl.Workbook();ws=wb.active;ws.title="Fixtures_Lenovo"
    ws.append([None,"MP/NPI","No","Type","Fix Id","USI Id","Assembly","Asset Number","Counter","Set de Pines"])
    for i,r in enumerate(rows,1): ws.append([None,r["mp_npi"],i,r["tipo"],r["fix_id"],r["usi_id"],r["producto"],r["asset_number"],r["activaciones"],r["set_probes"]])
    buf=io.BytesIO();wb.save(buf);buf.seek(0)
    return send_file(buf,as_attachment=True,download_name="LENOVO_2026_FIXTURE_NEON.xlsx")

if __name__=="__main__":
    init_db(); app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
