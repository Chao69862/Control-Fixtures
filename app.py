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

def es_numero(v):
    try:
        return float(str(v).replace(",", "").replace(" ", ""))
    except:
        return None

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Control Fixtures V5</title>
<style>
* { box-sizing: border-box; }
body { font-family: 'Segoe UI', Arial, sans-serif; background: #f1f5f9; margin: 0; color: #0f172a; }
.top { background: white; border-bottom: 1px solid #e2e8f0; padding: 18px; text-align: center; position: sticky; top: 0; z-index: 10; }
.top h1 { margin: 0; font-size: 24px; }
.top p { margin: 5px 0 0; color: #64748b; font-size: 13px; }
.wrap { max-width: 1150px; margin: 16px auto; padding: 0 12px 30px; }
.alerta { background: #fee2e2; border: 2px solid #dc2626; color: #991b1b; padding: 14px; border-radius: 12px; font-weight: 800; text-align: center; margin-bottom: 12px; font-size: 15px; }
.ok-msg { background: #dcfce7; border: 1px solid #22c55e; color: #166534; padding: 12px; border-radius: 12px; font-weight: 700; text-align: center; margin-bottom: 12px; }
.cards { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px; margin-bottom: 12px; }
.card { background: white; border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px; text-align: center; }
.card b { font-size: 26px; display: block; }
.card span { font-size: 11px; color: #64748b; text-transform: uppercase; letter-spacing: .5px; }
.progreso-box { background: white; border: 1px solid #e2e8f0; border-radius: 12px; padding: 14px; margin-bottom: 12px; }
.progreso-top { display: flex; justify-content: space-between; font-weight: 800; font-size: 14px; }
.progreso-fondo { background: #e2e8f0; height: 18px; border-radius: 20px; overflow: hidden; margin-top: 10px; }
.progreso { background: linear-gradient(90deg, #22c55e, #2563eb); height: 100%; transition: .3s; display: flex; align-items: center; justify-content: center; color: white; font-size: 11px; font-weight: 800; }
.barra { background: white; border: 1px solid #e2e8f0; border-radius: 12px; padding: 12px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.barra input[type="text"] { flex: 1; min-width: 180px; padding: 11px; border-radius: 10px; border: 1px solid #cbd5e1; outline: none; }
button { padding: 11px 14px; border: none; border-radius: 10px; cursor: pointer; font-weight: 700; font-size: 13px; }
.btn-azul { background: #2563eb; color: white; }
.btn-rojo { background: #dc2626; color: white; }
.tabla-wrap { background: white; border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; margin-top: 12px; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th { background: #0f172a; color: white; padding: 11px 8px; text-align: left; font-size: 12px; text-transform: uppercase; }
td { padding: 10px 8px; border-top: 1px solid #e2e8f0; font-size: 14px; }
tr.hecho { background: #dcfce7 !important; }
tr.excedido { background: #fee2e2 !important; }
tr.excedido td { color: #991b1b; font-weight: 600; }
input[type="checkbox"] { width: 22px; height: 22px; accent-color: #22c55e; cursor: pointer; }
.badge { padding: 4px 8px; border-radius: 20px; font-size: 11px; font-weight: 800; white-space: nowrap; }
.badge-ok { background: #22c55e; color: white; }
.badge-no { background: #e2e8f0; color: #334155; }
.badge-alert { background: #dc2626; color: white; }
</style>
</head>
<body>
<div class="top">
<h1>📋 CONTROL FIXTURES V5</h1>
<p>Control de activaciones • Límite 60,000</p>
</div>
<div class="wrap">

{% if excedidos > 0 %}
<div class="alerta">⚠️ ¡ALERTA! {{ excedidos }} fixture(s) EXCEDEN las 60,000 activaciones. ¡Revisa urgente!</div>
{% else %}
<div class="ok-msg">✅ Ningún fixture excede las 60,000 activaciones</div>
{% endif %}

<div class="cards">
<div class="card"><b>{{ total }}</b><span>Total</span></div>
<div class="card"><b style="color:#16a34a;">{{ hechos }}</b><span>Hechos ✔</span></div>
<div class="card"><b style="color:#dc2626;">{{ total - hechos }}</b><span>Faltan</span></div>
</div>

<div class="progreso-box">
<div class="progreso-top"><span>Avance de revisión</span><span>{{ porc }}% — {{ hechos }} de {{ total }}</span></div>
<div class="progreso-fondo"><div class="progreso" style="width: {{ porc }}%">{{ porc }}%</div></div>
</div>

<div class="barra">
<input type="text" id="buscador" placeholder="🔍 Buscar por Fix ID, Producto, Autofile..." onkeyup="filtrar()">
<form action="/upload" method="post" enctype="multipart/form-data" style="display:flex; gap:6px;">
<input type="file" name="archivo" accept=".xlsx" required style="font-size:12px; max-width:180px;">
<button class="btn-azul" type="submit">Subir Excel</button>
</form>
<form action="/limpiar" method="post" onsubmit="return confirm('¿Borrar todos los checks?')">
<button class="btn-rojo" type="submit">Limpiar</button>
</form>
</div>

{% if encabezados %}
<div class="tabla-wrap">
<table id="tabla">
<tr><th>✔</th><th>Estado</th><th>Alerta</th>{% for h in encabezados %}<th>{{ h }}</th>{% endfor %}</tr>
{% for item in datos_info %}
<tr id="fila-{{ item.idx }}" class="{% if item.hecho %}hecho{% endif %} {% if item.excedido %}excedido{% endif %}">
<td><input type="checkbox" {% if item.hecho %}checked{% endif %} onchange="cambiar({{ item.idx }}, this.checked)"></td>
<td>{% if item.hecho %}<span class="badge badge-ok">HECHO</span>{% else %}<span class="badge badge-no">PENDIENTE</span>{% endif %}</td>
<td>{% if item.excedido %}<span class="badge badge-alert">⚠️ EXCEDE 60k</span>{% else %}<span style="color:#94a3b8; font-size:12px;">—</span>{% endif %}</td>
{% for c in item.fila %}<td>{{ c }}</td>{% endfor %}
</tr>
{% endfor %}
</table>
</div>
{% else %}
<p style="text-align:center;">No hay Excel cargado. Sube tu archivo arriba.</p>
{% endif %}
</div>
<script>
function cambiar(idx, valor) {
  fetch('/toggle', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({id: idx, valor: valor}) }).then(() => location.reload());
}
function filtrar() {
  let texto = document.getElementById('buscador').value.toLowerCase();
  document.querySelectorAll('#tabla tr[id^="fila-"]').forEach(f => { f.style.display = f.innerText.toLowerCase().includes(texto) ? '' : 'none'; });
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

    # Buscar columnas Activaciones y Max_Activaciones
    idx_act = -1
    idx_max = -1
    for i, h in enumerate(encabezados):
        hl = h.lower()
        if "activaciones" in hl and "max" not in hl:
            idx_act = i
        if "max" in hl:
            idx_max = i

    datos_info = []
    excedidos = 0
    for idx, fila in enumerate(datos):
        excedido = False
        if idx_act != -1:
            act = es_numero(fila[idx_act]) if idx_act < len(fila) else None
            maxv = es_numero(fila[idx_max]) if idx_max != -1 and idx_max < len(fila) else 60000
            if act is not None and maxv is not None and act > maxv:
                excedido = True
                excedidos += 1
        datos_info.append({"idx": idx, "fila": fila, "hecho": estado.get(str(idx), False), "excedido": excedido})

    return render_template_string(HTML, encabezados=encabezados, datos_info=datos_info, estado=estado, total=total, hechos=hechos, porc=porc, excedidos=excedidos)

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
