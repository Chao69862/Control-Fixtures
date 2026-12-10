# app.py - Control Fixtures ICT Keysight V5 - MODIFICADO
# CAMBIOS: 1) Sin columna Autofile en pantalla principal 2) Test Probe Set solo con boton Ver Set 3) Boton Salvar Cambios para Admin y Operador
import sqlite3, csv, io, os, json
from datetime import datetime
from flask import Flask, request, jsonify, render_template_string, send_file, session
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "fixtures-secret-123")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

DB = "ControlFixtures.db"
VIDA_DEFAULT = 60000
CARPETA_RESPALDOS = "Respaldos"
os.makedirs(CARPETA_RESPALDOS, exist_ok=True)

def get_db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = get_db()
    cur = con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS fixtures (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        autofile TEXT NOT NULL,
        fix_id TEXT UNIQUE NOT NULL,
        producto TEXT NOT NULL,
        activaciones INTEGER DEFAULT 0,
        max_activaciones INTEGER DEFAULT 60000,
        set_probes TEXT DEFAULT '[]',
        fecha_alta TEXT)""")
    for col in ["tipo TEXT DEFAULT ''", "assembly TEXT DEFAULT ''"]:
        try:
            cur.execute(f"ALTER TABLE fixtures ADD COLUMN {col}")
        except:
            pass
    cur.execute("""CREATE TABLE IF NOT EXISTS historial (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fix_id TEXT NOT NULL,
        cantidad INTEGER NOT NULL,
        fecha TEXT NOT NULL,
        nota TEXT)""")
    con.commit()
    con.close()

init_db()

def status(act, max_act):
    if not max_act:
        max_act = 60000
    restante = (1 - act / max_act) * 100
    if restante < 0:
        restante = 0
    if restante > 50:
        return "VERDE", restante
    if restante > 20:
        return "NARANJA", restante
    return "ROJO", restante

def contar_pines(set_probes_json):
    try:
        probes = json.loads(set_probes_json or "[]")
        total = sum(int(p.get("cantidad", 0)) for p in probes)
        return total, probes
    except:
        return 0, []

def guardar_respaldo(motivo="activaciones"):
    try:
        import openpyxl
        con = get_db()
        cur = con.cursor()
        cur.execute("SELECT * FROM fixtures ORDER BY fix_id")
        rows = cur.fetchall()
        cur.execute("SELECT fix_id,cantidad,fecha,nota FROM historial ORDER BY id DESC LIMIT 200")
        hist = cur.fetchall()
        con.close()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Fixtures"
        ws.append([f"RESPALDO AUTOMATICO - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - Motivo: {motivo}"])
        ws.append(["Autofile", "Fix ID", "Type", "Assembly", "Producto", "Activaciones", "Max_Activaciones", "Vida Restante %", "Estado", "Total Pines", "Set Probes"])
        for r in rows:
            est, rest = status(r["activaciones"], r["max_activaciones"])
            total, probes = contar_pines(r["set_probes"])
            txt = " | ".join([f"{p['tipo']}:{p['cantidad']}" for p in probes])
            tipo = r["tipo"] if "tipo" in r.keys() else ""
            assembly = r["assembly"] if "assembly" in r.keys() else ""
            ws.append([r["autofile"], r["fix_id"], tipo, assembly, r["producto"], r["activaciones"], r["max_activaciones"], round(rest, 1), est, total, txt])
        ws2 = wb.create_sheet("Historial")
        ws2.append(["Fix ID", "Cantidad", "Fecha", "Nota"])
        for h in hist:
            ws2.append([h["fix_id"], h["cantidad"], h["fecha"], h["nota"]])
        nombre = f"ControlFixtures_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.xlsx"
        ruta = os.path.join(CARPETA_RESPALDOS, nombre)
        wb.save(ruta)
        return nombre
    except Exception as e:
        print(f"Error al guardar respaldo: {e}")
        return None

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("is_admin"):
            return jsonify({"error": "Solo el administrador puede hacer esto. Inicia sesion como Admin."}), 403
        return f(*args, **kwargs)
    return decorated

HTML = """
<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Control Fixtures ICT Keysight - V5</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
<style>body{background:#f2f4f7} .verde{background:#d4edda} .naranja{background:#ffe8b3} .rojo{background:#f8d7da} .progress{height:10px} .alerta{animation: blink 1s infinite} @keyframes blink{50%{opacity:.5}} .probes-cell{max-width:220px;font-size:12px;white-space:normal}</style></head>
<body>
<div class="container-fluid p-3">
<h3 class="fw-bold">🔧 Control Fixtures ICT Keysight <span class="badge bg-primary">V5</span> <span class="badge bg-success">En línea</span></h3>
<div class="alert alert-info py-2 mb-2 d-flex justify-content-between align-items-center flex-wrap gap-2">
  <span id="fixtureHeader">📌 <b>Fixture seleccionado:</b> <span class="text-muted">Ninguno - haz clic en ✏️ para ver su nombre aquí</span></span>
  <span><small>Último respaldo:</small> <span id="respaldoStatus" class="badge bg-secondary">Sin respaldo aún</span> <a id="btnUltimoRespaldo" href="/ultimo_respaldo" class="btn btn-sm btn-outline-primary" style="display:none">📥 Descargar último respaldo</a></span>
</div>
<div class="row g-2 my-2" id="kpis"></div>
<div id="alertaBox"></div>
<div class="card p-3 mb-3"><div class="row g-2">
<div class="col-md-3"><input id="buscar" class="form-control" placeholder="🔍 Buscar Fix ID, Type, Assembly..." oninput="cargar()"></div>
<div class="col-md-9 d-flex gap-2 flex-wrap align-items-center">
<button class="btn btn-success admin-only" data-bs-toggle="modal" data-bs-target="#modalAlta">➕ Alta Fixture</button>
<!-- NUEVO: Salvar Cambios para AMBOS usuarios, sin clase admin-only -->
<button class="btn btn-primary" onclick="salvarCambios()">💾 Salvar Cambios</button>
<button class="btn btn-outline-primary admin-only" onclick="document.getElementById('fileImport').click()">📥 Importar Excel/CSV</button>
<input type="file" id="fileImport" hidden accept=".xlsx,.csv" onchange="importar(this)">
<a href="/export" class="btn btn-outline-secondary">📤 Exportar</a>
<a href="/plantilla" class="btn btn-outline-info">📄 Plantilla</a>
<button class="btn btn-outline-dark" onclick="cargar()">🔄 Actualizar</button>
<button class="btn btn-outline-danger admin-only" onclick="borrarSeleccionados()">🗑️ Borrar Seleccionados</button>
<button class="btn btn-danger admin-only" onclick="borrarTodos()">🗑️ Borrar TODO el listado</button>
<button id="btnAdmin" class="btn btn-dark" onclick="loginAdmin()">🔐 Admin</button>
<span id="adminStatus" class="badge bg-secondary">Modo: Operador</span>
</div></div>
<p class="text-muted small mt-2 mb-0">Operador puede: ver, descargar probes, sumar activaciones y salvar cambios. Solo Admin puede: dar de alta, editar kit, importar y eliminar. Cada cambio de activaciones guarda un respaldo automático en Respaldos/.</p>
</div>
<div class="card p-3"><div class="table-responsive"><table class="table table-hover align-middle">
<!-- NUEVO: Sin Autofile en pantalla principal -->
<thead class="table-dark"><tr><th><input type="checkbox" id="checkTodos" onclick="toggleTodos(this.checked)"></th><th>Fix ID</th><th>Type</th><th>Assembly</th><th>Counter</th><th>% Restante</th><th>Estado</th><th>Test Probe Set</th><th>Vida</th><th>Acción</th></tr></thead>
<tbody id="tabla"></tbody></table></div></div>
<div class="card p-3 mt-3"><h5>📋 Historial</h5><div id="historial" style="max-height:250px;overflow:auto"></div></div>
</div>
<div class="modal fade" id="modalAlta"><div class="modal-dialog modal-lg"><div class="modal-content"><div class="modal-header"><h5>Alta de Fixture - Solo Admin</h5><button class="btn-close" data-bs-dismiss="modal"></button></div>
<div class="modal-body d-grid gap-2">
<input id="f_autofile" class="form-control" placeholder="Autofile * ej. AUTO_1234">
<input id="f_fix" class="form-control" placeholder="Fix ID * ej. FIX-001">
<input id="f_tipo" class="form-control" placeholder="Type * ej. ICT Fixture">
<input id="f_assembly" class="form-control" placeholder="Assembly * ej. C2184 SCM">
<input id="f_prod" class="form-control" placeholder="Producto * ej. ICT Fixture - C2184 SCM">
<input id="f_act" type="number" class="form-control" placeholder="Activaciones actuales / Counter" value="0">
<input id="f_max" type="number" class="form-control" placeholder="Max Activaciones" value="60000">
<label class="fw-bold mt-2">Set de Test Probes - Uno por linea: Tipo, Cantidad Ej: B02-02-13-M000991, 10</label>
<textarea id="f_probes" class="form-control" rows="4" placeholder="B02-02-13-M000991, 10\\nB02-02-13-M002161, 10\\n050-PRP2509H-S, 10"></textarea>
<button class="btn btn-success" onclick="alta()">Guardar</button></div></div></div></div>
<div class="modal fade" id="modalEdit"><div class="modal-dialog modal-lg"><div class="modal-content"><div class="modal-header"><h5 id="editTitle">Editar / Sumar Activaciones</h5><button class="btn-close" data-bs-dismiss="modal"></button></div>
<div class="modal-body d-grid gap-2">
<input type="hidden" id="e_old_fix"><input id="e_autofile" class="form-control" placeholder="Autofile"><input id="e_fix" class="form-control" placeholder="Fix ID">
<input id="e_tipo" class="form-control" placeholder="Type"><input id="e_assembly" class="form-control" placeholder="Assembly">
<input id="e_prod" class="form-control" placeholder="Producto"><input id="e_act" type="number" class="form-control" placeholder="Activaciones / Counter"><input id="e_max" type="number" class="form-control" placeholder="Max">
<div class="card p-2 bg-light"><b>Para todos (Operador y Admin): Sumar Activaciones</b>
<input id="e_sumar" type="number" class="form-control mt-1" placeholder="➕ Sumar activaciones (ej. 150)"><input id="e_nota" class="form-control mt-1" placeholder="Nota (ej. Turno 1)">
<button class="btn btn-warning mt-2" onclick="sumar()">🔄 Sumar Activaciones</button><small class="text-muted">Al sumar, se guarda automáticamente un respaldo Excel en Respaldos/ y se descarga.</small></div>
<div class="card p-2 border-danger admin-section"><b class="text-danger">Solo Admin: Editar Kit / Datos del Fixture</b>
<label class="fw-bold mt-1">Set de Test Probes (PN, Cantidad por linea - desde columna D en adelante)</label>
<textarea id="e_probes" class="form-control" rows="4"></textarea>
<div class="d-flex gap-2 mt-2"><button class="btn btn-primary flex-fill" onclick="guardarEdicion()">💾 Guardar Edición del Kit</button>
<button class="btn btn-danger" onclick="eliminar()">🗑️ Eliminar Fixture</button></div></div>
<!-- NUEVO: Salvar Cambios tambien dentro del modal, para ambos usuarios -->
<div class="d-grid"><button class="btn btn-success" onclick="salvarCambios()">💾 Salvar Cambios</button><small class="text-muted text-center">Guarda todo el listado actual en Excel, en Respaldos/ y lo descarga.</small></div>
</div></div></div></div>
<div class="modal fade" id="modalProbes"><div class="modal-dialog modal-lg"><div class="modal-content"><div class="modal-header"><h5 id="probesTitle">Set de Test Probes</h5><button class="btn-close" data-bs-dismiss="modal"></button></div>
<div class="modal-body"><div id="probesBody"></div><div class="d-flex gap-2 mt-3"><button class="btn btn-outline-primary" onclick="descargarProbes()">📥 Descargar Archivo Probes CSV</button><button class="btn btn-secondary" onclick="copiarProbes()">📋 Copiar</button></div></div></div></div>
<script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
<script>
let fixtures=[], currentProbesFix=null, isAdmin=false;
function parseProbesText(text){
  return text.split('\\n').map(l=>l.trim()).filter(l=>l).map(l=>{
    let parts=l.split(','); return {tipo: parts[0]?.trim()||'', cantidad: parseInt(parts[1]?.trim()||0)};
  }).filter(p=>p.tipo);
}
function probesToText(probes){ return (probes||[]).map(p=>p.tipo+', '+p.cantidad).join('\\n'); }
async function checkAdmin(){
  let r = await fetch('/api/me'); let d = await r.json(); isAdmin = d.is_admin;
  document.getElementById('adminStatus').innerText = isAdmin ? 'Modo: ADMINISTRADOR ✅' : 'Modo: Operador';
  document.getElementById('adminStatus').className = isAdmin ? 'badge bg-success' : 'badge bg-secondary';
  document.getElementById('btnAdmin').innerText = isAdmin ? '🔓 Salir Admin' : '🔐 Admin';
  document.querySelectorAll('.admin-only').forEach(b => b.style.display = isAdmin ? '' : 'none');
  document.querySelectorAll('.admin-section').forEach(b => b.style.display = isAdmin ? '' : 'none');
}
async function loginAdmin(){
  if(isAdmin){ await fetch('/api/logout',{method:'POST'}); checkAdmin(); return; }
  let pass = prompt('Contraseña de Administrador:');
  if(!pass) return;
  let r = await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:pass})});
  let d = await r.json();
  if(d.ok){ alert('Bienvenido Administrador'); checkAdmin(); } else alert('Contraseña incorrecta');
}
// NUEVO: Salvar Cambios - para Admin y Operador, sin login de Admin
async function salvarCambios(){
  let r = await fetch('/guardar_cambios', {method:'POST'});
  let d = await r.json();
  if(d.error){ alert(d.error); return; }
  document.getElementById('respaldoStatus').innerText = d.respaldo;
  document.getElementById('respaldoStatus').className = 'badge bg-success';
  document.getElementById('btnUltimoRespaldo').style.display = '';
  // Descarga el Excel que acaba de guardarse
  let a = document.createElement('a'); a.href = '/respaldo/' + encodeURIComponent(d.respaldo); a.download = d.respaldo; document.body.appendChild(a); a.click(); a.remove();
  alert('✅ Cambios salvados en Excel: ' + d.respaldo + '\\nGuardado en carpeta Respaldos/');
}
async function cargar(){
  let q=document.getElementById('buscar').value;
  let r=await fetch('/api/fixtures?q='+encodeURIComponent(q)); let d=await r.json(); fixtures=d.fixtures;
  document.getElementById('kpis').innerHTML=`
    <div class="col-6 col-md-3"><div class="card p-3 text-center"><h6>Total</h6><h3>${d.kpis.total} / 30</h3></div></div>
    <div class="col-6 col-md-3"><div class="card p-3 text-center bg-success text-white"><h6>🟢 Verdes</h6><h3>${d.kpis.verde}</h3></div></div>
    <div class="col-6 col-md-3"><div class="card p-3 text-center bg-warning"><h6>🟠 Naranjas</h6><h3>${d.kpis.naranja}</h3></div></div>
    <div class="col-6 col-md-3"><div class="card p-3 text-center bg-danger text-white"><h6>🔴 Rojos</h6><h3>${d.kpis.rojo}</h3></div></div>`;
  document.getElementById('alertaBox').innerHTML = d.kpis.rojo>0 ? `<div class="alert alert-danger alerta fw-bold">⚠️ ALERTA: ${d.kpis.rojo} fixture(s) en ROJO: ${d.rojos.join(', ')}</div>` : `<div class="alert alert-success">✅ Sin alertas</div>`;
  // NUEVO: Sin Autofile, y Test Probe Set SOLO con boton Ver Set, sin lista en la tabla
  document.getElementById('tabla').innerHTML = fixtures.map(f=>`
<tr class="${f.estado.toLowerCase()}"><td><input type="checkbox" class="check-fix" value="${f.fix_id}"></td><td><b>${f.fix_id}</b></td><td>${f.tipo||''}</td><td>${f.assembly||''}</td>
    <td><b>${f.activaciones}</b> / ${f.max_activaciones}</td><td>${f.restante.toFixed(1)}%</td>
    <td><span class="badge ${f.estado=='VERDE'?'bg-success':f.estado=='NARANJA'?'bg-warning text-dark':'bg-danger'}">${f.estado}</span></td>
    <td class="probes-cell"><button class="btn btn-sm btn-info" onclick='verProbes("${f.fix_id}")'>📌 Ver Set de Pines (${f.total_pines} pines)</button></td>
    <td><div class="progress"><div class="progress-bar ${f.estado=='VERDE'?'bg-success':f.estado=='NARANJA'?'bg-warning':'bg-danger'}" style="width:${f.restante}%"></div></div><small>${f.restante.toFixed(0)}% restante</small></td>
    <td><button class="btn btn-sm btn-primary" onclick='editar(${JSON.stringify(f)})'>✏️</button></td></tr>`).join('');
  let h=await (await fetch('/api/historial')).json();
  document.getElementById('historial').innerHTML = h.map(x=>`<div class="border-bottom py-1"><small>${x.fecha} | <b>${x.fix_id}</b> | +${x.cantidad} | ${x.nota}</small></div>`).join('') || '<small>Sin historial</small>';
  try{ let rb=await (await fetch('/api/ultimo_respaldo')).json(); if(rb.archivo){ document.getElementById('respaldoStatus').innerText=rb.archivo; document.getElementById('respaldoStatus').className='badge bg-success'; document.getElementById('btnUltimoRespaldo').style.display=''; } }catch(e){}
}
async function alta(){
  if(!isAdmin) return alert('Solo el Administrador puede dar de alta. Dale clic a 🔐 Admin');
  let body={autofile:f_autofile.value, fix_id:f_fix.value, tipo:f_tipo.value, assembly:f_assembly.value, producto:f_prod.value|| (f_tipo.value+' - '+f_assembly.value), activaciones:parseInt(f_act.value||0), max_activaciones:parseInt(f_max.value||60000), set_probes: parseProbesText(f_probes.value)};
  let r=await fetch('/api/fixtures',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  let d=await r.json(); if(d.error) alert(d.error); else location.reload();
}
function editar(f){
  document.getElementById('editTitle').innerText = `Editar - ${f.fix_id} | ${f.tipo||''} | ${f.assembly||''} | ${f.autofile}`;
  document.getElementById('fixtureHeader').innerHTML = `📌 <b>Fixture seleccionado:</b> <b>${f.fix_id}</b> | Type: <b>${f.tipo||''}</b> | Assembly: <b>${f.assembly||''}</b> | Autofile: <b>${f.autofile}</b> | Counter: <b>${f.activaciones} / ${f.max_activaciones}</b> | Estado: <b>${f.estado}</b>`;
  e_old_fix.value=f.fix_id; e_autofile.value=f.autofile; e_fix.value=f.fix_id; e_tipo.value=f.tipo||''; e_assembly.value=f.assembly||''; e_prod.value=f.producto; e_act.value=f.activaciones; e_max.value=f.max_activaciones; e_probes.value=probesToText(f.set_probes); e_sumar.value=''; e_nota.value='';
  new bootstrap.Modal(document.getElementById('modalEdit')).show();
}
async function guardarEdicion(){
  if(!isAdmin) return alert('Solo Admin puede editar el Kit');
  let body={autofile:e_autofile.value, fix_id:e_fix.value, tipo:e_tipo.value, assembly:e_assembly.value, producto:e_prod.value, activaciones:parseInt(e_act.value), max_activaciones:parseInt(e_max.value), set_probes: parseProbesText(e_probes.value)};
  let r=await fetch('/api/fixtures/'+encodeURIComponent(e_old_fix.value),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  let d=await r.json(); if(d.error) alert(d.error); else { if(d.respaldo) alert('✅ Respaldo guardado: '+d.respaldo); location.reload(); }
}
async function sumar(){
  let cant=parseInt(e_sumar.value||0); if(!cant) return alert('Pon cuantas activaciones sumas');
  let r=await fetch('/api/activar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({fix_id:e_old_fix.value,cantidad:cant,nota:e_nota.value||'Actualizacion web'})});
  let d=await r.json(); if(d.alerta_rojo) alert('⚠️ ALERTA: Este fixture ya quedo en ROJO.');
  if(d.respaldo){
    document.getElementById('respaldoStatus').innerText = d.respaldo;
    let a=document.createElement('a'); a.href='/respaldo/'+encodeURIComponent(d.respaldo); a.download=d.respaldo; document.body.appendChild(a); a.click(); a.remove();
  }
  location.reload();
}
async function eliminar(){ if(!isAdmin) return alert('Solo Admin puede eliminar'); if(!confirm('¿Eliminar '+e_old_fix.value+'?')) return; await fetch('/api/fixtures/'+encodeURIComponent(e_old_fix.value),{method:'DELETE'}); location.reload(); }
function verProbes(fix_id){
  let f=fixtures.find(x=>x.fix_id==fix_id); if(!f) return; currentProbesFix=f;
  document.getElementById('probesTitle').innerText=`Set de Test Probes - ${f.fix_id} | ${f.tipo||''} | ${f.assembly||''} | Autofile: ${f.autofile}`;
  document.getElementById('fixtureHeader').innerHTML = `📌 <b>Fixture seleccionado:</b> <b>${f.fix_id}</b> | Type: <b>${f.tipo||''}</b> | Assembly: <b>${f.assembly||''}</b> | Autofile: <b>${f.autofile}</b>`;
  let rows=(f.set_probes||[]).map(p=>`<tr><td>${p.tipo}</td><td><b>${p.cantidad}</b></td></tr>`).join('') || '<tr><td colspan=2>Sin probes capturados. El Admin debe cargarlos.</td></tr>';
  document.getElementById('probesBody').innerHTML=`<div class="alert alert-info"><b>Fix ID: ${f.fix_id}</b> | Type: ${f.tipo||''} | Assembly: ${f.assembly||''} | <b>Total de pines: ${f.total_pines}</b> | Total tipos: ${(f.set_probes||[]).length}</div><table class="table table-striped"><thead><tr><th>PN / Tipo de Probe (Col. D en adelante)</th><th>Cantidad</th></tr></thead><tbody>${rows}</tbody></table>`;
  new bootstrap.Modal(document.getElementById('modalProbes')).show();
}
function descargarProbes(){ if(currentProbesFix) window.location.href='/probes/'+encodeURIComponent(currentProbesFix.fix_id)+'/csv'; }
function copiarProbes(){ let t=probesToText(currentProbesFix?.set_probes||[]); navigator.clipboard.writeText(t); alert('Copiado'); }
async function importar(input){
  if(!isAdmin) return alert('Solo Admin puede importar');
  let fd=new FormData(); fd.append('file', input.files[0]);
  let r=await fetch('/import',{method:'POST',body:fd}); let d=await r.json(); alert(d.mensaje || d.error); cargar();
}
function toggleTodos(checked){
  document.querySelectorAll('.check-fix').forEach(c => c.checked = checked);
}
async function borrarSeleccionados(){
  if(!isAdmin) return alert('Solo Admin puede borrar');
  let ids = [...document.querySelectorAll('.check-fix:checked')].map(c => c.value);
  if(ids.length === 0) return alert('Selecciona al menos 1 fixture con el cuadrito de la izquierda');
  if(!confirm('¿Borrar ' + ids.length + ' fixture(s) seleccionados? ' + ids.join(', '))) return;
  let r = await fetch('/api/fixtures/borrar_seleccionados',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:ids})});
  let d = await r.json(); if(d.error) alert(d.error); else cargar();
}
async function borrarTodos(){
  if(!isAdmin) return alert('Solo Admin puede borrar');
  if(!confirm('¿SEGURO? Vas a borrar TODO el listado completo. No se puede deshacer.')) return;
  let conf = prompt('Escribe BORRAR TODO para confirmar:');
  if(conf !== 'BORRAR TODO') return alert('No se borró nada, no escribiste BORRAR TODO');
  let r = await fetch('/api/fixtures/borrar_todos',{method:'POST'});
  let d = await r.json(); if(d.error) alert(d.error); else cargar();
}
cargar(); checkAdmin(); setInterval(cargar, 60000);
</script></body></html>
"""

@app.route("/")
def index():
    return render_template_string(HTML)

@app.route("/api/me")
def me():
    return jsonify({"is_admin": bool(session.get("is_admin"))})

@app.route("/api/login", methods=["POST"])
def login():
    d = request.json or {}
    if d.get("password") == ADMIN_PASSWORD:
        session["is_admin"] = True
        return jsonify({"ok": True})
    return jsonify({"error": "Contraseña incorrecta"}), 401

@app.route("/api/logout", methods=["POST"])
def logout():
    session.pop("is_admin", None)
    return jsonify({"ok": True})

@app.route("/api/fixtures")
def api_fixtures():
    q = request.args.get("q", "")
    con = get_db()
    cur = con.cursor()
    if q:
        like = f"%{q}%"
        cur.execute("SELECT * FROM fixtures WHERE autofile LIKE ? OR fix_id LIKE ? OR producto LIKE ? OR tipo LIKE ? OR assembly LIKE ? ORDER BY fix_id", (like, like, like, like, like))
    else:
        cur.execute("SELECT * FROM fixtures ORDER BY fix_id")
    rows = cur.fetchall()
    con.close()
    out = []
    verde = naranja = rojo = 0
    rojos = []
    for r in rows:
        est, rest = status(r["activaciones"], r["max_activaciones"])
        total_pines, probes = contar_pines(r["set_probes"])
        if est == "VERDE":
            verde += 1
        elif est == "NARANJA":
            naranja += 1
        else:
            rojo += 1
            rojos.append(r["fix_id"])
        out.append({"autofile": r["autofile"], "fix_id": r["fix_id"], "tipo": r["tipo"] if "tipo" in r.keys() else "", "assembly": r["assembly"] if "assembly" in r.keys() else "", "producto": r["producto"], "activaciones": r["activaciones"], "max_activaciones": r["max_activaciones"], "estado": est, "restante": rest, "set_probes": probes, "total_pines": total_pines})
    return jsonify({"fixtures": out, "kpis": {"total": len(out), "verde": verde, "naranja": naranja, "rojo": rojo}, "rojos": rojos})

@app.route("/api/fixtures", methods=["POST"])
@admin_required
def api_add():
    d = request.json or {}
    if not d.get("autofile") or not d.get("fix_id") or not d.get("producto"):
        return jsonify({"error": "Autofile, Fix ID y Producto obligatorios"}), 400
    con = get_db()
    cur = con.cursor()
    try:
        cur.execute("INSERT INTO fixtures (autofile,fix_id,producto,activaciones,max_activaciones,set_probes,fecha_alta,tipo,assembly) VALUES (?,?,?,?,?,?,?,?,?)",
                    (d["autofile"], d["fix_id"], d["producto"], d.get("activaciones", 0), d.get("max_activaciones", VIDA_DEFAULT), json.dumps(d.get("set_probes", [])), datetime.now().strftime("%Y-%m-%d %H:%M"), d.get("tipo",""), d.get("assembly","")))
        con.commit()
    except sqlite3.IntegrityError:
        return jsonify({"error": "Fix ID ya existe"}), 400
    finally:
        con.close()
    return jsonify({"ok": True})

@app.route("/api/fixtures/<fix_id>", methods=["PUT", "DELETE"])
@admin_required
def api_edit(fix_id):
    con = get_db()
    cur = con.cursor()
    if request.method == "PUT":
        d = request.json or {}
        cur.execute("UPDATE fixtures SET autofile=?,fix_id=?,producto=?,activaciones=?,max_activaciones=?,set_probes=?,tipo=?,assembly=? WHERE fix_id=?",
                    (d["autofile"], d["fix_id"], d["producto"], d["activaciones"], d["max_activaciones"], json.dumps(d.get("set_probes", [])), d.get("tipo",""), d.get("assembly",""), fix_id))
        con.commit()
        con.close()
        respaldo = guardar_respaldo(motivo=f"Edicion activaciones {fix_id}")
        return jsonify({"ok": True, "respaldo": respaldo})
    else:
        cur.execute("DELETE FROM fixtures WHERE fix_id=?", (fix_id,))
    con.commit()
    con.close()
    return jsonify({"ok": True})

@app.route("/api/activar", methods=["POST"])
def api_activar():
    d = request.json or {}
    fix_id = d["fix_id"]
    cant = int(d["cantidad"])
    con = get_db()
    cur = con.cursor()
    cur.execute("UPDATE fixtures SET activaciones=activaciones+? WHERE fix_id=?", (cant, fix_id))
    cur.execute("INSERT INTO historial (fix_id,cantidad,fecha,nota) VALUES (?,?,?,?)", (fix_id, cant, datetime.now().strftime("%Y-%m-%d %H:%M"), d.get("nota", "Web")))
    cur.execute("SELECT activaciones,max_activaciones FROM fixtures WHERE fix_id=?", (fix_id,))
    row = cur.fetchone()
    con.commit()
    con.close()
    est, _ = status(row["activaciones"], row["max_activaciones"]) if row else ("", 0)
    respaldo = guardar_respaldo(motivo=f"Sumar {cant} a {fix_id}")
    return jsonify({"ok": True, "alerta_rojo": est == "ROJO", "respaldo": respaldo})

# --- NUEVO: Salvar Cambios - SIN admin_required, para Admin y Operador ---
@app.route("/guardar_cambios", methods=["POST"])
def guardar_cambios():
    respaldo = guardar_respaldo(motivo="Salvar Cambios manual - Admin/Operador")
    if not respaldo:
        return jsonify({"error": "No se pudo guardar el respaldo"}), 500
    return jsonify({"ok": True, "respaldo": respaldo})

@app.route("/api/ultimo_respaldo")
def ultimo_respaldo_info():
    archivos = sorted([f for f in os.listdir(CARPETA_RESPALDOS) if f.endswith(".xlsx")])
    if not archivos:
        return jsonify({"archivo": None})
    return jsonify({"archivo": archivos[-1]})

@app.route("/respaldo/<nombre>")
def descargar_respaldo(nombre):
    nombre = os.path.basename(nombre)
    ruta = os.path.join(CARPETA_RESPALDOS, nombre)
    if not os.path.exists(ruta):
        return "Respaldo no encontrado", 404
    return send_file(ruta, as_attachment=True, download_name=nombre)

@app.route("/ultimo_respaldo")
def ultimo_respaldo():
    archivos = sorted([f for f in os.listdir(CARPETA_RESPALDOS) if f.endswith(".xlsx")])
    if not archivos:
        return "Aun no hay respaldos", 404
    return send_file(os.path.join(CARPETA_RESPALDOS, archivos[-1]), as_attachment=True, download_name=archivos[-1])

@app.route("/api/historial")
def api_hist():
    con = get_db()
    cur = con.cursor()
    cur.execute("SELECT fix_id,cantidad,fecha,nota FROM historial ORDER BY id DESC LIMIT 100")
    rows = [dict(r) for r in cur.fetchall()]
    con.close()
    return jsonify(rows)

@app.route("/probes/<fix_id>/csv")
def probes_csv(fix_id):
    con = get_db()
    cur = con.cursor()
    cur.execute("SELECT * FROM fixtures WHERE fix_id=?", (fix_id,))
    r = cur.fetchone()
    con.close()
    if not r:
        return "No encontrado", 404
    total, probes = contar_pines(r["set_probes"])
    bio = io.StringIO()
    w = csv.writer(bio)
    w.writerow(["Fix ID", fix_id])
    w.writerow(["Type", r["tipo"] if "tipo" in r.keys() else ""])
    w.writerow(["Assembly", r["assembly"] if "assembly" in r.keys() else ""])
    w.writerow(["Producto", r["producto"]])
    w.writerow(["Autofile", r["autofile"]])
    w.writerow(["Total Pines", total])
    w.writerow([])
    w.writerow(["PN / Tipo de Probe (Col. D en adelante)", "Cantidad"])
    for p in probes:
        w.writerow([p["tipo"], p["cantidad"]])
    bio.seek(0)
    return send_file(io.BytesIO(bio.getvalue().encode()), download_name=f"Set_Probes_{fix_id}.csv", as_attachment=True)

@app.route("/plantilla")
def plantilla():
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Fixtures"
        ws.append(["Autofile", "Fix ID", "Type", "Assembly", "Producto", "Activaciones", "Max_Activaciones", "Set_Probes_Ejemplo"])
        for i in range(1, 31):
            ws.append([f"AUTO-{1000+i}", f"FIX-{i:03d}", "ICT Fixture", f"Producto {i}", f"ICT Fixture - Producto {i}", 0, VIDA_DEFAULT, "B02-02-13-M000991, 10 | B02-02-13-M002161, 10 | 050-PRP2509H-S, 10"])
        bio = io.BytesIO()
        wb.save(bio)
        bio.seek(0)
        return send_file(bio, download_name="Plantilla_Fixtures_V5.xlsx", as_attachment=True)
    except Exception:
        bio = io.StringIO()
        w = csv.writer(bio)
        w.writerow(["Autofile", "Fix ID", "Type", "Assembly", "Producto", "Activaciones", "Max_Activaciones"])
        for i in range(1, 31):
            w.writerow([f"AUTO-{1000+i}", f"FIX-{i:03d}", "ICT Fixture", f"Producto {i}", f"ICT Fixture - Producto {i}", 0, VIDA_DEFAULT])
        bio.seek(0)
        return send_file(io.BytesIO(bio.getvalue().encode()), download_name="Plantilla_Fixtures_V5.csv", as_attachment=True)

@app.route("/export")
def export():
    con = get_db()
    cur = con.cursor()
    cur.execute("SELECT * FROM fixtures ORDER BY fix_id")
    rows = cur.fetchall()
    con.close()
    try:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Autofile", "Fix ID", "Type", "Assembly", "Producto", "Activaciones", "Max_Activaciones", "Vida Restante %", "Estado", "Total Pines", "Set Probes"])
        for r in rows:
            est, rest = status(r["activaciones"], r["max_activaciones"])
            total, probes = contar_pines(r["set_probes"])
            txt = " | ".join([f"{p['tipo']}:{p['cantidad']}" for p in probes])
            tipo = r["tipo"] if "tipo" in r.keys() else ""
            assembly = r["assembly"] if "assembly" in r.keys() else ""
            ws.append([r["autofile"], r["fix_id"], tipo, assembly, r["producto"], r["activaciones"], r["max_activaciones"], round(rest, 1), est, total, txt])
        bio = io.BytesIO()
        wb.save(bio)
        bio.seek(0)
        return send_file(bio, download_name="ControlFixtures_V5.xlsx", as_attachment=True)
    except Exception as e:
        return str(e), 500

def leer_set_pines_lenovo(wb):
    if "Set de Pines" not in wb.sheetnames:
        return {}
    ws = wb["Set de Pines"]
    filas = list(ws.values)
    if len(filas) < 3:
        return {}
    headers = filas[1]
    pns = []
    for idx in range(3, len(headers)):
        pn = str(headers[idx] or "").strip()
        if pn and pn.lower() != "none":
            pns.append((idx, pn))
    probes_por_fix = {}
    for row in filas[2:]:
        if len(row) < 3 or not row[2]:
            continue
        fix_id = str(row[2]).strip()
        lista = []
        for idx, pn in pns:
            if idx >= len(row):
                continue
            val = row[idx]
            if val is None or str(val).strip() == "":
                continue
            try:
                cant = int(float(val))
            except:
                continue
            if cant > 0:
                lista.append({"tipo": pn, "cantidad": cant})
        if lista:
            probes_por_fix[fix_id] = lista
    return probes_por_fix

@app.route("/import", methods=["POST"])
@admin_required
def do_import():
    f = request.files.get("file")
    if not f:
        return jsonify({"mensaje": "No se subio archivo"})
    con = get_db()
    cur = con.cursor()
    count = 0
    try:
        if f.filename.endswith(".xlsx"):
            import openpyxl
            wb = openpyxl.load_workbook(f)
            if "Fixtures_Lenovo" in wb.sheetnames:
                probes_por_fix = leer_set_pines_lenovo(wb)
                ws = wb["Fixtures_Lenovo"]
                for row in list(ws.values)[1:]:
                    if len(row) < 9 or not row[4] or not row[3]:
                        continue
                    tipo = str(row[3]).strip()
                    if "Tester" in tipo:
                        continue
                    fix_id = str(row[4]).strip()
                    autofile = str(row[5] or "").strip()
                    assembly = str(row[6] or "").strip()
                    producto = f"{tipo} - {assembly}".strip()
                    try:
                        activaciones = int(row[8] or 0)
                    except:
                        activaciones = 0
                    probes = probes_por_fix.get(fix_id, [])
                    cur.execute("INSERT OR REPLACE INTO fixtures (autofile,fix_id,producto,activaciones,max_activaciones,set_probes,fecha_alta,tipo,assembly) VALUES (?,?,?,?,?,?,?,?,?)",
                                (autofile, fix_id, producto, activaciones, VIDA_DEFAULT, json.dumps(probes), datetime.now().strftime("%Y-%m-%d %H:%M"), tipo, assembly))
                    count += 1
            else:
                ws = wb.active
                for row in list(ws.values)[1:]:
                    if not row[0] or not row[1]:
                        continue
                    probes = []
                    tipo = str(row[2] or "") if len(row) > 2 else ""
                    assembly = str(row[3] or "") if len(row) > 3 else ""
                    producto = str(row[4] or "") if len(row) > 4 else f"{tipo} - {assembly}"
                    activaciones = int(row[5] or 0) if len(row) > 5 else int(row[3] or 0)
                    max_act = int(row[6] or VIDA_DEFAULT) if len(row) > 6 else VIDA_DEFAULT
                    set_col = row[7] if len(row) > 7 else ""
                    if set_col and isinstance(set_col, str) and "|" in set_col:
                        for part in str(set_col).split("|"):
                            if "," in part:
                                t, c = part.split(",", 1)
                                probes.append({"tipo": t.strip(), "cantidad": int(c.strip())})
                    cur.execute("INSERT OR REPLACE INTO fixtures (autofile,fix_id,producto,activaciones,max_activaciones,set_probes,fecha_alta,tipo,assembly) VALUES (?,?,?,?,?,?,?,?,?)",
                                (str(row[0]), str(row[1]), producto, activaciones, max_act, json.dumps(probes), datetime.now().strftime("%Y-%m-%d %H:%M"), tipo, assembly))
                    count += 1
        else:
            text = f.read().decode()
            reader = csv.DictReader(io.StringIO(text))
            for row in reader:
                cur.execute("INSERT OR REPLACE INTO fixtures (autofile,fix_id,producto,activaciones,max_activaciones,set_probes,fecha_alta,tipo,assembly) VALUES (?,?,?,?,?,?,?,?,?)",
                            (row["Autofile"], row["Fix ID"], row.get("Producto", ""), int(row.get("Activaciones") or 0), int(row.get("Max_Activaciones") or VIDA_DEFAULT), "[]", datetime.now().strftime("%Y-%m-%d %H:%M"), row.get("Type",""), row.get("Assembly","")))
                count += 1
        con.commit()
    except Exception as e:
        return jsonify({"mensaje": f"Error: {e}"})
    finally:
        con.close()
    return jsonify({"mensaje": f"Importados {count} fixtures"})

@app.route("/api/fixtures/borrar_seleccionados", methods=["POST"])
@admin_required
def borrar_seleccionados():
    d = request.json or {}
    ids = d.get("ids", [])
    if not ids:
        return jsonify({"error": "No seleccionaste ninguno"}), 400
    con = get_db()
    cur = con.cursor()
    for fix_id in ids:
        cur.execute("DELETE FROM fixtures WHERE fix_id=?", (fix_id,))
        cur.execute("DELETE FROM historial WHERE fix_id=?", (fix_id,))
    con.commit()
    con.close()
    return jsonify({"ok": True, "borrados": len(ids)})

@app.route("/api/fixtures/borrar_todos", methods=["POST"])
@admin_required
def borrar_todos():
    con = get_db()
    cur = con.cursor()
    cur.execute("DELETE FROM fixtures")
    cur.execute("DELETE FROM historial")
    con.commit()
    con.close()
    return jsonify({"ok": True})
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
