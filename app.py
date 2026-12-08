from flask import Flask, request, render_template_string, redirect, url_for
from openpyxl import load_workbook
import os
import json

app = Flask(__name__)

EXCEL_FILE = "fixtures.xlsx"
STATE_FILE = "estado.json"

def cargar_estado():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    else:
        return {}

def guardar_estado(estado):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(estado, f)

def cargar_datos():
    if not os.path.exists(EXCEL_FILE):
        return [], []
    wb = load_workbook(EXCEL_FILE, data_only=True)
    ws = wb.active
    filas = list(ws.values)
    if not filas:
        return [], []
    encabezados = [str(c) if c is not None else "" for c in filas[0]]
    datos = []
    for fila in filas[1:]:
        fila_limpia = ["" if c is None else c for c in fila]
        if any(str(x).strip() != "" for x in fila_limpia):
            datos.append(fila_limpia)
    return encabezados, datos

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Control Fixtures V6</title>
<style>
* { box-sizing: border-box; }
body { font-family: 'Segoe UI', Arial, sans-serif; background: #0f172a; margin: 0; padding: 0; color: #e2e8f0; }
.top { background: linear-gradient(135deg, #2563eb, #7c3aed); padding: 22px 18px 18px; text-align: center; position: sticky; top: 0; z-index: 10; }
.top h1 { margin: 0; font-size: 26px; letter-spacing: .5px; }
.top p { margin: 6px 0 0; opacity: .9; font-size: 13px; }
.wrap { max-width: 1150px; margin: 16px auto; padding: 0 12px 30px; }
.cards { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px; margin-bottom: 14px; }
.card { background: #1e293b; border-radius: 14px; padding: 14px; text-align: center; border: 1px solid #334155; }
.card b { font-size: 26px; display: block; }
.card span { font-size: 12px; color: #94a3b8; text-transform: uppercase; letter-spacing: .5px; }
.card.verde b { color: #22c55e; }
.card.rojo b { color: #f87171; }
.barra { background: #1e293b; border: 1px solid #334155; border-radius: 14px; padding: 12px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.barra input[type="text"] { flex: 1; min-width: 180px; padding: 11px; border-radius: 10px; border: 1px solid #475569; background: #0f172a; color: white; outline: none; }
button, .btn { padding: 11px 14px; border: none; border-radius: 10px; cursor: pointer; font-weight: 700; font-size: 13px; }
.btn-azul { background: #2563eb; color: white; }
.btn-rojo { background: #dc2626; color: white; }
.btn-gris { background: #334155; color: white; }
.progreso-wrap { background: #1e293b; border: 1px solid #334155; border-radius: 14px; padding: 12px 14px; margin-top: 12px; }
.progreso-fondo { background: #334155; height: 12px; border-radius: 20px; overflow: hidden; margin-top: 8px; }
.progreso { background: linear-gradient(90deg, #22c55e, #2563eb); height: 100%; transition: .3s; }
.tabla-wrap { background: #1e293b; border: 1px solid #334155; border-radius: 14px; overflow: hidden; margin-top: 12px; }
table { width: 100%; border-collapse: collapse; }
th { background: #020617; padding: 11px 8px; text-align: left; font-size: 12px; text-transform: uppercase; color: #94a3b8; }
td { padding: 10px 8px; border-top: 1px solid #334155; font-size: 14px; }
tr.hecho { background: #14532d !important; }
tr.hecho td { opacity: .75; text-decoration: line-through; }
input[type="checkbox"] { width: 22px; height: 22px; accent-color: #22c55e; cursor: pointer; }
.badge { padding: 4px 8px; border-radius: 20px; font-size: 11px; font-weight: 700; }
.badge-ok { background: #22c55e; color: #052e16; }
.badge-no { background: #334155; color: #e2e8f0; }
.oculto { display: none; }
@media (max-width: 600px) { .cards { grid-template-columns: 1fr 1fr 1fr; } .card b { font-size: 20px; } }
</style>
</head>
<body>
<div class="top">
<h1>⚡ CONTROL FIXTURES V6</h1>
<p>Control de activaciones • 51 fixtures</p>
</div>
<div class="wrap">
<div class="cards">
<div class="card"><b>{{ total }}</b><span>Total</span></div>
<div class="card verde"><b>{{ hechos }}</b><span>Hechos ✔</span></div>
<div class="card rojo"><b>{{ total - hechos }}</b><span>Faltan</span></div>
</div>

<div class="barra">
<input type="text" id="buscador" placeholder="🔍 Buscar por Fix ID, Producto, Autofile..." onkeyup="filtrar()">
<form action="/upload" method="post" enctype="multipart/form-data" style="display:flex; gap:6px;">
<input type="file" name="archivo" accept=".xlsx" required style="color:white; font-size:12px; max-width:180px;">
<button class="btn-azul" type="submit">Subir Excel</button>
</form>
<form action="/limpiar" method="post" onsubmit="return confirm('¿Borrar todos los checks?')">
<button class="btn-rojo" type="submit">Limpiar</button>
</form>
</div>

<div class="progreso-wrap">
<b>{{ porc }}% completado</b> • {{ hechos }} de {{ total }} fixtures
<div class="progreso-fondo"><div class="progreso" style="width: {{ porc }}%"></div></div>
</div>

{% if encabezados %}
<div class="tabla-wrap">
<table id="tabla">
<tr><th>✔</th><th>Estado</th>{% for h in encabezados %}<th>{{ h }}</th>{% endfor %}</tr>
{% for idx, fila in datos %}
<tr id="fila-{{ idx }}" class="{% if estado.get(idx|string) %}hecho{% endif %}">
<td><input type="checkbox" {% if estado.get(idx|string) %}checked{% endif %} onchange="cambiar({{ idx }}, this.checked)"></td>
<td>{% if estado.get(idx|string) %}<span class="badge badge-ok">HECHO</span>{% else %}<span class="badge badge-no">PENDIENTE</span>{% endif %}</td>
{% for c in fila %}<td>{{ c }}</td>{% endfor %}
</tr>
{% endfor %}
</table>
</div>
{% else %}
<p style="text-align:center; margin-top:20px;">No hay Excel cargado todavía. Sube tu archivo arriba.</p>
{% endif %}
</div>
<script>
function cambiar(idx, valor) {
  fetch('/toggle', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: idx, valor: valor}) }).then(() => location.reload());
}
function filtrar() {
  let texto = document.getElementById('buscador').value.toLowerCase();
  let filas = document.querySelectorAll('#tabla tr[id^="fila-"]');
  filas.forEach(f => { f.style.display = f.innerText.toLowerCase().includes(texto) ? '' : 'none'; });
}
</script>
</body>
</html>
"""

@app.route("/")
def index():
    encabezados, datos = cargar_datos()
    estado = cargar_estado()
    hechos = sum(1 for v in estado.values() if v)
    total = len(datos)
    porc = int((hechos / total * 100)) if total > 0 else 0
    datos_con_idx = list(enumerate(datos))
    return render_template_string(HTML, encabezados=encabezados, datos=datos_con_idx, estado=estado, total=total, hechos=hechos, porc=porc)

@app.route("/upload", methods=["POST"])
def upload():
    archivo = request.files.get("archivo")
    if archivo:
        archivo.save(EXCEL_FILE)
    return redirect(url_for("index"))

@app.route("/toggle", methods=["POST"])
def toggle():
    data = request.get_json(force=True)
    idx = str(data.get("id"))
    valor = bool(data.get("valor"))
    estado = cargar_estado()
    if valor:
        estado[idx] = True
    else:
        if idx in estado:
            del estado[idx]
    guardar_estado(estado)
    return {"ok": True}

@app.route("/limpiar", methods=["POST"])
def limpiar():
    guardar_estado({})
    return redirect(url_for("index"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
