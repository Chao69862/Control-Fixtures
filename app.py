# app.py V6.6 Neon - ICT + NPI + FCT/BST - Import rapido por lotes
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
        return "ROJO","danger",gates,"Fixture >=90% / Sin set / Sin programa / Gate rojo"
    if fixture_act>=30000 or "Amarillo" in gates or fpy<95 or row.get("set_validado")=="No":
        return "AMARILLO","warning",gates,"Fixture 50-89% / FPY bajo / Gate amarillo"
    return "VERDE","success",gates,"OK"

def log_npi(nid,modelo,fase,cambio):
    try:
        con=db();cur=con.cursor()
        cur.execute("INSERT INTO npi_historial(npi_id,modelo,fase,cambio,usuario,fecha) VALUES(%s,%s,%s,%s,'Admin',%s)",(nid,modelo,fase,cambio,hora().strftime("%Y-%m-%d %H:%M")))
        con.commit();cur.close();con.close()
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
    rojos=[r["fix_id"] for r in rows if estado_fixture(r["activaciones"])[0]=="ROJO"]
    amarillos=[r["fix_id"] for r in rows if estado_fixture(r["activaciones"])[0]=="AMARILLO"]
    verdes=len(rows)-len(rojos)-len(amarillos)
    pct=min(100,(tot['s']/((tot['c'] or 1)*VIDA_MAX))*100)
    filas=""
    for r in rows:
        est,color=estado_fixture(r["activaciones"]); p=min(100,r["activaciones"]/VIDA_MAX*100)
        try: probes=json.loads(r["set_probes"] or "{}")
        except: probes={}
        probes_html=f"<b>{int(sum(v for v in probes.values() if isinstance(v,(int,float))))} pines</b>" if probes else "Sin set"
        filas+=f"<tr><td>{r['mp_npi']}</td><td>{r['tipo']}</td><td><b>{r['fix_id']}</b><br><small>{r['usi_id']}</small></td><td>{r['producto']}<br><small>Asset {r['asset_number']}</small></td><td><div class='progress'><div class='progress-bar bg-{color}' style='width:{p:.1f}%'>{p:.0f}%</div></div><small>{r['activaciones']:,}/60,000</small></td><td><span class='badge bg-{color}'>{est}</span></td><td>{probes_html}</td><td><input type='number' id='c_{r['fix_id']}' value='1' style='width:70px'> <button class='btn btn-sm btn-primary' onclick=\"sumar('{r['fix_id']}')\">+ Sumar</button></td></tr>"
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    importar="""<div class='card p-3 mb-3'><h5>Importar Fixtures ICT</h5><input type='file' id='fExcel' class='form-control'><button class='btn btn-warning mt-2' onclick='importar()'>📥 Importar</button></div>""" if es_admin() else ""
    return render_template_string(f"""<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4"><div class="d-flex justify-content-between"><h3>Fixtures ICT <span class="badge bg-success">V6.6</span></h3>
    <div><a href="/npi" class="btn btn-primary">📋 NPI</a> <a href="/fct_bst" class="btn btn-success">🧪 FCT/BST</a> {admin}</div></div>
    <div class="alert alert-info">VERDE {verdes} | AMARILLO {len(amarillos)} | ROJO {len(rojos)} | Avance {pct:.1f}% <a href="/export">Exportar</a></div>
    {importar}<input class="form-control mb-2" placeholder="Buscar..." onkeyup="buscar(this.value)">
    <table class="table table-striped table-sm" id="tabla"><tr><th>MP/NPI</th><th>Type</th><th>Fix Id</th><th>Assembly</th><th>Counter</th><th>Estado</th><th>Probes</th><th>Accion</th></tr>{filas}</table></div>
    <script>
    function buscar(q){{q=q.toLowerCase();document.querySelectorAll('#tabla tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function sumar(id){{let c=document.getElementById('c_'+id).value;await fetch('/api/activar',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id,cantidad:c}})}});location.reload();}}
    async function importar(){{let f=document.getElementById('fExcel').files[0];if(!f)return alert('Elige Excel');let fd=new FormData();fd.append('file',f);try{{let r=await fetch('/api/import',{{method:'POST',body:fd}});let t=await r.text();alert(t);location.reload();}}catch(e){{alert('Error: '+e)}}}}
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
        filas+=f"<tr><td><b>{m['modelo']}</b><br>{m['fase']}</td><td>{m['build_date'] or '-'}</td><td>{m['qty_construida']}/{m['qty_planeada']}</td><td>{m['fix_id']}<br>{act:,}</td><td>{m['programa'] or '-'} FPY {m['fpy']}%</td><td>{m['owner'] or '-'}</td><td><span class='badge bg-{color}'>{est}</span><br><small>{motivo}</small></td><td>{m['riesgo'] or '-'}</td></tr>"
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
    return render_template_string(f"""<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4"><div class="d-flex justify-content-between"><h3>📋 NPI Tracker</h3>
    <div><a href="/" class="btn btn-outline-secondary">ICT</a> <a href="/fct_bst" class="btn btn-success">FCT/BST</a> {admin}</div></div>
    {form}<table class="table table-striped table-sm"><tr><th>Modelo</th><th>Build</th><th>Qty</th><th>Fixture</th><th>Programa</th><th>Owner</th><th>Estado</th><th>Riesgo</th></tr>{filas}</table></div>
    <script>document.getElementById('formNpi')?.addEventListener('submit',async e=>{{e.preventDefault();let o={{}};new FormData(e.target).forEach((v,k)=>o[k]=v);let r=await fetch('/api/npi',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(o)}});alert(await r.text());location.reload();}});</script>""")

@app.route("/fct_bst")
def fct_bst_page():
    init_db(); con=db(); cur=con.cursor()
    familia=request.args.get("familia","")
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
        filas_fallas+=f"<tr><td>{r['familia']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td><td><b>{r['fault_desc'] or '-'}</b><br><small>{r['fault_step'] or ''}</small></td><td>{r['cantidad']:,}</td><td>{pct}%</td><td>{r['ultima_falla']}</td></tr>"
    cur.execute(f"SELECT familia,subensamble,station,machine_id,COUNT(*) probadas,SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,MIN(test_start) primera,MAX(test_start) ultima FROM fct_bst_tests {where} GROUP BY familia,subensamble,station,machine_id ORDER BY falladas DESC LIMIT 100",params)
    def yp(p,f): return round((p-f)/p*100,2) if p else 0
    filas_equipos="".join([f"<tr><td>{r['familia']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yp(r['probadas'],r['falladas'])}%</td><td>{r['primera']}</td><td>{r['ultima']}</td></tr>" for r in cur.fetchall()])
    cur.execute(f"SELECT familia,modelo,subensamble,station,COUNT(*) probadas,SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,COUNT(DISTINCT machine_id) equipos,MAX(test_start) ultima FROM fct_bst_tests {where} GROUP BY familia,modelo,subensamble,station ORDER BY familia,station",params)
    filas_resumen="".join([f"<tr><td><b>{r['familia']}</b></td><td>{r['modelo']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yp(r['probadas'],r['falladas'])}%</td><td>{r['equipos']}</td><td>{r['ultima']}</td></tr>" for r in cur.fetchall()])
    cur.execute(f"SELECT TO_CHAR(test_start,'YYYY-MM') mes,familia,station,COUNT(*) probadas,SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas FROM fct_bst_tests {where} GROUP BY mes,familia,station ORDER BY mes",params)
    filas_hist="".join([f"<tr><td>{r['mes']}</td><td>{r['familia']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yp(r['probadas'],r['falladas'])}%</td></tr>" for r in cur.fetchall()])
    cur.close(); con.close()
    titulo=familia if familia else "TODAS LAS FAMILIAS"
    importar="""<div class='card p-3 mb-3'><h5>Importar Excel FCT/BST</h5><input type='file' id='fFct' class='form-control'><button class='btn btn-success mt-2' id='btnImport' onclick='importarFct()'>📥 Importar</button><div id='txtFct' class='mt-2'></div></div>""" if es_admin() else "<div class='alert alert-warning'>Entra como Admin para importar</div>"
    admin="<a href='/logout' class='btn btn-danger btn-sm'>Salir</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Admin</a>"
    return render_template_string(f"""<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4"><div class="d-flex justify-content-between"><h3>🧪 FCT / BST <span class="badge bg-success">V6.6</span></h3>
    <div><a href="/" class="btn btn-outline-secondary">ICT</a> <a href="/npi" class="btn btn-outline-primary">NPI</a> {admin}</div></div>
    <div class="mb-3"><a href="/fct_bst" class="btn btn-sm btn-dark">Todas</a> <a href="/fct_bst?familia=S219" class="btn btn-sm btn-outline-dark">S219</a> <a href="/fct_bst?familia=F4200" class="btn btn-sm btn-outline-dark">F4200</a> <a href="/fct_bst?familia=S419" class="btn btn-sm btn-outline-dark">S419</a></div>
    {importar}<h4>Familia: {titulo}</h4>
    <div class="row mb-4">
    <div class="col"><div class="card p-3 text-center"><small>PROBADAS</small><h2>{probadas:,}</h2></div></div>
    <div class="col"><div class="card p-3 text-center"><small>FALLADAS</small><h2 class="text-danger">{falladas:,}</h2><small>{fail_pct}%</small></div></div>
    <div class="col"><div class="card p-3 text-center"><small>PASADAS</small><h2 class="text-success">{pasadas:,}</h2></div></div>
    <div class="col"><div class="card p-3 text-center bg-{color_yield}"><small>YIELD</small><h2>{yield_fam}%</h2></div></div>
    <div class="col"><div class="card p-3 text-center"><small>EQUIPOS</small><h2>{total['equipos'] or 0}</h2></div></div>
    <div class="col"><div class="card p-3 text-center"><small>ÚLTIMA</small><h6>{total['ultima'] or '-'}</h6></div></div></div>
    <h5>1. Fallas Principales</h5><table class="table table-striped table-sm"><tr><th>Familia</th><th>Station</th><th>Machine</th><th>Falla</th><th>Cant</th><th>%</th><th>Última</th></tr>{filas_fallas or '<tr><td colspan=7>Sin datos</td></tr>'}</table>
    <h5>2. Lista de Equipos</h5><table class="table table-striped table-sm"><tr><th>Familia</th><th>Sub</th><th>Station</th><th>Machine</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Primera</th><th>Última</th></tr>{filas_equipos}</table>
    <h5>3. Resumen Sub-ensamble</h5><table class="table table-striped table-sm"><tr><th>Familia</th><th>Modelo</th><th>Sub</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Equipos</th><th>Última</th></tr>{filas_resumen}</table>
    <h5>4. Histórico Mes</h5><table class="table table-striped table-sm"><tr><th>Mes</th><th>Familia</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th></tr>{filas_hist}</table></div>
    <script>
    async function importarFct(){{
      let f=document.getElementById('fFct').files[0];
      let txt=document.getElementById('txtFct'); let btn=document.getElementById('btnImport');
      if(!f){{alert('Primero elige el archivo Excel'); return;}}
      btn.disabled=true; btn.innerText='Importando... no cierres';
      txt.innerHTML='<div class="alert alert-info">Subiendo '+f.name+' ('+Math.round(f.size/1024)+' KB)... espera 30-60 seg</div>';
      let fd=new FormData(); fd.append('file',f);
      try{{
        let r=await fetch('/api/fct_bst/import',{{method:'POST',body:fd}});
        let t=await r.text();
        txt.innerHTML='<div class="alert alert-warning">Respuesta servidor ('+r.status+'): '+t+'</div>';
        alert(t);
        if(r.ok) location.reload();
      }}catch(e){{
        txt.innerHTML='<div class="alert alert-danger">Error de red / timeout: '+e+'</div>';
        alert('Error: '+e);
      }}
      btn.disabled=false; btn.innerText='📥 Importar';
    }}
    </script>""")

@app.route("/api/fct_bst/import", methods=["POST"])
def fct_bst_import():
    if not es_admin():
        return jsonify({"error":"Solo Admin, vuelve a entrar en /login"}),403
    try:
        import pandas as pd
        f = request.files.get("file")
        if not f:
            return jsonify({"error":"Sin archivo"}),400

        # Lee la primera hoja que tenga Serial No.
        xls = pd.ExcelFile(f)
        df = None
        for hoja in xls.sheet_names:
            tmp = pd.read_excel(xls, sheet_name=hoja, nrows=5)
            cols = [str(c).strip() for c in tmp.columns]
            if "Serial No." in cols:
                df = pd.read_excel(xls, sheet_name=hoja)
                break
        if df is None:
            return jsonify({"error": f"No encontre hoja con Serial No. Hojas: {xls.sheet_names}"}),400

        df.columns = [str(c).strip() for c in df.columns]
        df = df.dropna(subset=["Serial No."])

        # Solo FCT / BST
        df["Station"] = df["Station"].astype(str).str.strip().str.upper()
        df_fct = df[df["Station"].str.contains("FCT|BST", na=False)].copy()
        omitidos = len(df) - len(df_fct)

        if len(df_fct) == 0:
            return jsonify({"error": f"Si lei el archivo ({len(df)} filas) pero 0 son FCT/BST. Stations encontradas: {df['Station'].unique().tolist()}"}),400

        # Fechas a datetime real, si viene texto lo convierte
        df_fct["Test Start Time"] = pd.to_datetime(df_fct["Test Start Time"], errors="coerce")

        datos = []
        for _, r in df_fct.iterrows():
            modelo = str(r.get("Model") or "").strip()
            fecha = r.get("Test Start Time")
            if pd.isna(fecha):
                continue
            datos.append((
                str(r.get("Serial No.") or ""),
                detectar_familia(modelo),
                modelo,
                str(r.get("Card Type") or "").strip().upper(),
                str(r.get("Station") or "").strip().upper(),
                str(r.get("Machine ID") or "").strip(),
                str(r.get("Test Result") or "").strip().upper(),
                str(r.get("Fault Desc") or "") if str(r.get("Fault Desc")) != "nan" else None,
                str(r.get("Fault Step") or "") if str(r.get("Fault Step")) != "nan" else None,
                str(r.get("Fault Code") or "") if str(r.get("Fault Code")) != "nan" else None,
                fecha.to_pydatetime() if hasattr(fecha, "to_pydatetime") else fecha,
                str(r.get("Log File") or "")[:200]
            ))

        con = db(); cur = con.cursor()
        execute_values(cur, """INSERT INTO fct_bst_tests
            (serial,familia,modelo,subensamble,station,machine_id,test_result,fault_desc,fault_step,fault_code,test_start,log_file)
            VALUES %s ON CONFLICT(serial,station,test_start) DO NOTHING""",
            datos, page_size=1000)
        con.commit(); cur.close(); con.close()
        return jsonify({"mensaje": f"Importados {len(datos):,} registros FCT/BST ✅ Omitidos ICT: {omitidos:,}"})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 500


@app.route("/api/fct_bst/debug")
def fct_debug():
    con=db();cur=con.cursor()
    cur.execute("SELECT familia,station,COUNT(*) total FROM fct_bst_tests GROUP BY familia,station ORDER BY familia,station")
    rows=[dict(r) for r in cur.fetchall()];cur.close();con.close()
    return jsonify(rows)

@app.route("/api/npi",methods=["POST"])
def npi_guardar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    d=request.json or {}; con=db();cur=con.cursor()
    cur.execute("""INSERT INTO npi_models(modelo,fase,build_date,qty_planeada,qty_construida,fix_id,set_validado,programa,fpy,owner,riesgo,gate_fixture,gate_programa,gate_material,gate_documentacion,gate_validacion)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(modelo,fase) DO UPDATE SET build_date=EXCLUDED.build_date,qty_planeada=EXCLUDED.qty_planeada,qty_construida=EXCLUDED.qty_construida,fix_id=EXCLUDED.fix_id,programa=EXCLUDED.programa,fpy=EXCLUDED.fpy,owner=EXCLUDED.owner,riesgo=EXCLUDED.riesgo""",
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
    ws=wb["Fixtures_Lenovo"];con=db();cur=con.cursor();n=0
    for row in ws.iter_rows(min_row=2,values_only=True):
        if not row[4]: continue
        cur.execute("""INSERT INTO fixtures(fix_id,mp_npi,tipo,usi_id,producto,asset_number,activaciones) VALUES(%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(fix_id) DO UPDATE SET activaciones=EXCLUDED.activaciones,producto=EXCLUDED.producto""",
            (str(row[4]).strip(),str(row[1] or ""),str(row[3] or ""),str(row[5] or ""),str(row[6] or ""),str(row[7] or ""),int(row[8] or 0)));n+=1
    con.commit();cur.close();con.close(); return jsonify({"mensaje":f"Importados {n} fixtures"})

@app.route("/export")
def export():
    import openpyxl
    con=db();cur=con.cursor();cur.execute("SELECT * FROM fixtures ORDER BY fix_id");rows=cur.fetchall();cur.close();con.close()
    wb=openpyxl.Workbook();ws=wb.active;ws.title="Fixtures_Lenovo"
    ws.append([None,"MP/NPI","No","Type","Fix Id","USI Id","Assembly","Asset Number","Counter"])
    for i,r in enumerate(rows,1): ws.append([None,r["mp_npi"],i,r["tipo"],r["fix_id"],r["usi_id"],r["producto"],r["asset_number"],r["activaciones"]])
    buf=io.BytesIO();wb.save(buf);buf.seek(0)
    return send_file(buf,as_attachment=True,download_name="LENOVO_2026_FIXTURE_NEON.xlsx")

if __name__=="__main__":
    init_db(); app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
