# app.py - Control Fixtures ICT Keysight V6 - Admin Bulk Delete + Import Tolerante
import os, json, re, io
from flask import Flask, render_template_string, request, redirect, url_for, session, send_file, flash

app = Flask(__name__)
app.secret_key = "keysight-ict-2026-v6"
ADMIN_PASSWORD = "admin123"  # <-- Cambia tu contraseña aquí si quieres
DATA_FILE = "fixtures.json"

# --- Persistencia ---
def load_fixtures():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []

def save_fixtures(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

fixtures = load_fixtures()

# --- Normalizar encabezados ---
def norm(s):
    if s is None: return ""
    s = str(s).strip().lower()
    s = s.replace("_", " ").replace("-", " ")
    s = re.sub(r"\s+", " ", s)
    return s

HEADER_MAP = {
    "autofile": "Autofile",
    "auto file": "Autofile",
    "fix id": "Fix ID",
    "fixid": "Fix ID",
    "fix": "Fix ID",
    "producto": "Producto",
    "product": "Producto",
    "activaciones": "Activaciones",
    "activacion": "Activaciones",
    "activación": "Activaciones",
    "activaciones actuales": "Activaciones",
    "max activaciones": "Max_Activaciones",
    "max": "Max_Activaciones",
    "maximo": "Max_Activaciones",
    "máximo": "Max_Activaciones",
    "limite": "Max_Activaciones",
    "set probes": "Set_Probes",
    "set probes ejemplo": "Set_Probes",
    "set probes ejemplo": "Set_Probes",
    "setprobes": "Set_Probes",
    "probes": "Set_Probes",
    "set": "Set_Probes",
    "linea": "Linea",
    "línea": "Linea",
    "line": "Linea",
}

def to_int(v, default=0):
    try:
        if pd.isna(v): return default
        if isinstance(v, str):
            v = v.strip().replace(",", "").replace(" ", "")
            if v == "" or v.lower() == "nan": return default
        return int(float(v))
    except:
        return default

def get_status(act, maxv):
    if maxv <= 0: return "gray"
    pct = act / maxv if maxv else 0
    if pct < 0.7: return "green"
    if pct < 0.9: return "orange"
    return "red"

HTML = """
<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Control Fixtures ICT - Keysight V6</title>
<style>
body{font-family:Arial,sans-serif;background:#f2f2f2;margin:0;padding:15px}
.header{background:#003366;color:white;padding:15px;border-radius:10px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap}
.header h1{margin:0;font-size:22px}
.cards{display:flex;gap:10px;margin:15px 0;flex-wrap:wrap}
.card{flex:1;min-width:130px;background:white;padding:12px;border-radius:10px;text-align:center;box-shadow:0 1px 4px #0002}
.card b{font-size:26px;display:block}
.btn{padding:8px 12px;border:none;border-radius:6px;cursor:pointer;text-decoration:none;font-size:14px;display:inline-block}
.btn-blue{background:#007bff;color:white}.btn-green{background:#28a745;color:white}.btn-red{background:#dc3545;color:white}.btn-gray{background:#6c757d;color:white}.btn-orange{background:#fd7e14;color:white}
table{width:100%;border-collapse:collapse;background:white;border-radius:10px;overflow:hidden}
th,td{padding:8px;border-bottom:1px solid #ddd;text-align:left;font-size:13px}
th{background:#003366;color:white}
.badge{padding:3px 8px;border-radius:12px;color:white;font-size:12px}
.green{background:#28a745}.orange{background:#fd7e14}.red{background:#dc3545}.gray{background:#999}
.toolbar{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0;align-items:center}
input,select{padding:7px;border:1px solid #ccc;border-radius:6px}
.msg{background:#d4edda;padding:10px;border-radius:6px;margin:10px 0}
.err{background:#f8d7da;padding:10px;border-radius:6px;margin:10px 0}
</style></head><body>
<div class="header"><h1>🔧 Control Fixtures ICT - Keysight V6</h1>
<div>{% if is_admin %}<b>🔐 ADMIN</b> <a class="btn btn-gray" href="/logout">Salir</a>{% else %}<a class="btn btn-orange" href="/login">🔐 Admin</a>{% endif %}</div></div>

{% with msgs=get_flashed_messages() %}{% if msgs %}{% for m in msgs %}<div class="msg">{{m}}</div>{% endfor %}{% endif %}{% endwith %}

<div class="cards">
<div class="card">Total<b>{{total}}</b></div>
<div class="card" style="color:#28a745">🟢 Verdes<b>{{green}}</b></div>
<div class="card" style="color:#fd7e14">🟠 Naranjas<b>{{orange}}</b></div>
<div class="card" style="color:#dc3545">🔴 Rojos<b>{{red}}</b></div>
</div>

<div class="toolbar">
<form method="GET" action="/"><input name="q" placeholder="Buscar Fix ID / Producto / Autofile" value="{{q or ''}}"><button class="btn btn-blue">Buscar</button></form>
<a class="btn btn-green" href="/plantilla">📄 Plantilla</a>
<a class="btn btn-blue" href="/exportar">📤 Exportar</a>
{% if is_admin %}
<form method="POST" action="/importar" enctype="multipart/form-data" style="display:inline"><input type="file" name="file" accept=".xlsx,.xls,.csv" required><button class="btn btn-blue">📥 Importar Excel/CSV</button></form>
{% endif %}
</div>

{% if is_admin %}
<form method="POST" action="/eliminar_seleccionados" onsubmit="return confirm('¿Eliminar los fixtures seleccionados? Solo Admin puede hacerlo.')">
<div class="toolbar" style="background:#fff3cd;padding:10px;border-radius:8px">
<b>Admin - Borrado Masivo:</b>
<button type="button" class="btn btn-gray" onclick="document.querySelectorAll('.chk').forEach(c=>c.checked=true)">Seleccionar todos</button>
<button type="button" class="btn btn-gray" onclick="document.querySelectorAll('.chk').forEach(c=>c.checked=false)">Quitar selección</button>
<button class="btn btn-red" type="submit">🗑️ Eliminar seleccionados</button>
</div>
{% endif %}

<table><tr>
{% if is_admin %}<th><input type="checkbox" onclick="document.querySelectorAll('.chk').forEach(c=>c.checked=this.checked)"></th>{% endif %}
<th>Autofile</th><th>Fix ID</th><th>Producto</th><th>Línea</th><th>Activaciones</th><th>Max</th><th>Set_Probes</th><th>Estado</th>{% if is_admin %}<th>Acción</th>{% endif %}
</tr>
{% for f in fixtures %}
<tr>
{% if is_admin %}<td><input type="checkbox" class="chk" name="ids" value="{{f['Fix ID']}}"></td>{% endif %}
<td>{{f.Autofile}}</td><td><b>{{f['Fix ID']}}</b></td><td>{{f.Producto}}</td><td>{{f.Linea}}</td>
<td>{{f.Activaciones}}</td><td>{{f.Max_Activaciones}}</td><td>{{f.Set_Probes}}</td>
<td><span class="badge {{f.status}}">{% if f.status=='green' %}🟢 Verde{% elif f.status=='orange' %}🟠 Naranja{% elif f.status=='red' %}🔴 Rojo{% else %}⚪ Sin Max{% endif %}</span></td>
{% if is_admin %}<td>
<form method="POST" action="/eliminar_uno" style="display:inline" onsubmit="return confirm('¿Eliminar {{f['Fix ID']}}?')"><input type="hidden" name="id" value="{{f['Fix ID']}}"><button class="btn btn-red">🗑️</button></form>
</td>{% endif %}
</tr>
{% endfor %}
</table>
{% if is_admin %}</form>{% endif %}

{% if is_admin %}
<div class="toolbar" style="margin-top:15px;background:white;padding:12px;border-radius:8px">
<b>Eliminar por Línea:</b>
<form method="POST" action="/eliminar_linea" onsubmit="return confirm('¿Eliminar TODOS los fixtures de esa línea?')" style="display:inline">
<select name="linea" required><option value="">-- Selecciona Línea --</option>{% for l in lineas %}<option value="{{l}}">{{l}}</option>{% endfor %}</select>
<button class="btn btn-red">🗑️ Eliminar toda la línea</button>
</form>
<form method="POST" action="/limpiar_todo" onsubmit="return confirm('¿Borrar TODO?')" style="display:inline"><button class="btn btn-red">⚠️ Borrar Todo</button></form>
</div>
{% else %}
<p style="color:#666;font-size:13px">* Solo el Admin puede seleccionar y borrar varios fixtures. Pide acceso a Admin para ver los checkboxes.</p>
{% endif %}
<p style="font-size:12px;color:#777">V6 - Importa con encabezados flexibles. Conserva valores en fixtures.json. Solo Admin borra.</p>
</body></html>
"""

LOGIN_HTML = """
<!DOCTYPE html><html><head><meta charset="utf-8"><title>Admin</title><style>body{font-family:Arial;display:flex;justify-content:center;padding:40px;background:#f2f2f2}.box{background:white;padding:25px;border-radius:10px;width:300px}input{width:100%;padding:10px;margin:8px 0}button{width:100%;padding:10px;background:#003366;color:white;border:none;border-radius:6px}</style></head>
<body><div class="box"><h2>🔐 Acceso Admin</h2><form method="POST"><input type="password" name="password" placeholder="Contraseña" required><button>Entrar</button></form><p><a href="/">← Volver</a></p></div></body></html>
"""

@app.route("/")
def index():
    q = request.args.get("q","").strip().lower()
    data = fixtures
    if q:
        data = [f for f in fixtures if q in str(f.get("Fix ID","")).lower() or q in str(f.get("Producto","")).lower() or q in str(f.get("Autofile","")).lower()]
    for f in data:
        f["status"] = get_status(f.get("Activaciones",0), f.get("Max_Activaciones",0))
    green = sum(1 for f in fixtures if get_status(f.get("Activaciones",0), f.get("Max_Activaciones",0))=="green")
    orange = sum(1 for f in fixtures if get_status(f.get("Activaciones",0), f.get("Max_Activaciones",0))=="orange")
    red = sum(1 for f in fixtures if get_status(f.get("Activaciones",0), f.get("Max_Activaciones",0))=="red")
    lineas = sorted(set(str(f.get("Linea","")) for f in fixtures if f.get("Linea")))
    return render_template_string(HTML, fixtures=data, total=len(fixtures), green=green, orange=orange, red=red, q=q, is_admin=session.get("admin", False), lineas=lineas)

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        if request.form.get("password")==ADMIN_PASSWORD:
            session["admin"]=True
            return redirect("/")
        flash("Contraseña incorrecta")
    return render_template_string(LOGIN_HTML)

@app.route("/logout")
def logout():
    session.pop("admin", None)
    return redirect("/")

@app.route("/plantilla")
def plantilla():
    df = pd.DataFrame([{"Autofile":"AUTO-001","Fix ID":"FIX-001","Producto":"Producto Ejemplo","Linea":"Linea 1","Activaciones":120,"Max_Activaciones":500,"Set_Probes":45}])
    bio = io.BytesIO()
    df.to_excel(bio, index=False)
    bio.seek(0)
    return send_file(bio, as_attachment=True, download_name="Plantilla_Fixtures_V6.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.route("/exportar")
def exportar():
    df = pd.DataFrame(fixtures)
    bio = io.BytesIO()
    df.to_excel(bio, index=False)
    bio.seek(0)
    return send_file(bio, as_attachment=True, download_name="Fixtures_Exportados.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.route("/importar", methods=["POST"])
def importar():
    if not session.get("admin"):
        flash("Solo Admin puede importar")
        return redirect("/")
    file = request.files.get("file")
    if not file:
        flash("No seleccionaste archivo")
        return redirect("/")
    try:
        if file.filename.endswith(".csv"):
            df = pd.read_csv(file)
        else:
        from openpyxl import load_workbook
wb = load_workbook("fixtures.xlsx")
ws = wb.active
datos = list(ws.values)
        # Normalizar encabezados
        df.columns = [c for c in df.columns]
        col_map = {}
        for c in df.columns:
            key = norm(c)
            if key in HEADER_MAP:
                col_map[c] = HEADER_MAP[key]
        df = df.rename(columns=col_map)
        # Si no tiene Fix ID, no sirve
        if "Fix ID" not in df.columns:
            flash(f"Error: No encontré columna Fix ID. Tus columnas son: {list(df.columns)} - Usa la Plantilla")
            return redirect("/")
        nuevos = []
        for _, row in df.iterrows():
            fix_id = str(row.get("Fix ID","")).strip()
            if fix_id == "" or fix_id.lower() == "nan":
                continue
            nuevos.append({
                "Autofile": str(row.get("Autofile","")).strip(),
                "Fix ID": fix_id,
                "Producto": str(row.get("Producto","")).strip(),
                "Linea": str(row.get("Linea","")).strip(),
                "Activaciones": to_int(row.get("Activaciones",0)),
                "Max_Activaciones": to_int(row.get("Max_Activaciones",0)),
                "Set_Probes": to_int(row.get("Set_Probes",0)),
            })
        # Reemplazar: si Fix ID ya existe, lo actualiza, si no, lo agrega. Así conserva valores.
        existentes = {f["Fix ID"]: f for f in fixtures}
        for n in nuevos:
            existentes[n["Fix ID"]] = n
        fixtures.clear()
        fixtures.extend(existentes.values())
        save_fixtures(fixtures)
        flash(f"Se importaron / actualizaron {len(nuevos)} fixtures. Valores conservados.")
    except Exception as e:
        flash(f"Error al importar: {e}")
    return redirect("/")

@app.route("/eliminar_seleccionados", methods=["POST"])
def eliminar_seleccionados():
    if not session.get("admin"):
        flash("Solo Admin puede borrar")
        return redirect("/")
    ids = request.form.getlist("ids")
    if not ids:
        flash("No seleccionaste ningún fixture")
        return redirect("/")
    global fixtures
    antes = len(fixtures)
    fixtures[:] = [f for f in fixtures if f["Fix ID"] not in ids]
    save_fixtures(fixtures)
    flash(f"Se eliminaron {antes - len(fixtures)} fixtures seleccionados.")
    return redirect("/")

@app.route("/eliminar_uno", methods=["POST"])
def eliminar_uno():
    if not session.get("admin"):
        flash("Solo Admin puede borrar")
        return redirect("/")
    fid = request.form.get("id")
    fixtures[:] = [f for f in fixtures if f["Fix ID"] != fid]
    save_fixtures(fixtures)
    flash(f"Se eliminó {fid}")
    return redirect("/")

@app.route("/eliminar_linea", methods=["POST"])
def eliminar_linea():
    if not session.get("admin"):
        flash("Solo Admin puede borrar")
        return redirect("/")
    linea = request.form.get("linea")
    fixtures[:] = [f for f in fixtures if str(f.get("Linea","")) != linea]
    save_fixtures(fixtures)
    flash(f"Se eliminó toda la línea {linea}")
    return redirect("/")

@app.route("/limpiar_todo", methods=["POST"])
def limpiar_todo():
    if not session.get("admin"):
        flash("Solo Admin puede borrar")
        return redirect("/")
    fixtures.clear()
    save_fixtures(fixtures)
    flash("Se borraron todos los fixtures")
    return redirect("/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
