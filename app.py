from flask import Flask, request, render_template_string, redirect, url_for
from openpyxl import load_workbook
import os
import json

app = Flask(__name__)

EXCEL_FILE = "fixtures.xlsx"
STATE_FILE = "estado.json"

# Si no existe estado, lo creamos vacio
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
    for i, fila in enumerate(filas[1:]):
        fila_limpia = ["" if c is None else c for c in fila]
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
body { font-family: Arial, sans-serif; background: #f2f2f2; margin: 0; padding: 15px; }
h1 { text-align: center; }
.caja { background: white; padding: 15px; border-radius: 10px; max-width: 1100px; margin: auto; }
table { width: 100%; border-collapse: collapse; margin-top: 15px; }
th, td { border: 1px solid #ddd; padding: 8px; text-align: left; font-size: 14px; }
th { background: #111; color: white; }
tr.hecho { background: #d4edda; }
button { padding: 8px 14px; border: none; border-radius: 6px; cursor: pointer; background: #111; color: white; }
input[type="checkbox"] { width: 20px; height: 20px; }
.barra { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
</style>
</head>
<body>
<div class="caja">
<h1>Control Fixtures V6</h1>
<div class="barra">
<form action="/upload" method="post" enctype="multipart/form-data">
<input type="file" name="archivo" accept=".xlsx" required>
<button type="submit">Subir Excel</button>
</form>
<form action="/limpiar" method="post" onsubmit="return confirm('¿Borrar todos los checks?')">
<button type="submit" style="background:#dc3545;">Limpiar Checks</button>
</form>
</div>
<p><b>Total:</b> {{ total }} | <b>Hechos:</b> {{ hechos }} | <b>Faltan:</b> {{ total - hechos }}</p>
{% if encabezados %}
<table>
<tr>
<th>✔</th>
{% for h in encabezados %}
<th>{{ h }}</th>
{% endfor %}
</tr>
{% for idx, fila in datos %}
<tr class="{% if estado.get(idx|string) %}hecho{% endif %}">
<td>
<input type="checkbox" {% if estado.get(idx|string) %}checked{% endif %} onchange="cambiar({{ idx }}, this.checked)">
</td>
{% for c in fila %}
<td>{{ c }}</td>
{% endfor %}
</tr>
{% endfor %}
</table>
{% else %}
<p>No hay Excel cargado todavía. Sube tu archivo <b>fixtures.xlsx</b> arriba.</p>
{% endif %}
</div>
<script>
function cambiar(idx, valor) {
  fetch('/toggle', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id: idx, valor: valor})
  }).then(() => location.reload());
}
</script>
</body>
</html>
"""

@app.route("/")
def index():
    encabezados, datos = cargar_datos()
    estado = cargar_estado()
    hechos = 0
    for k, v in estado.items():
        if v:
            hechos += 1
    datos_con_idx = list(enumerate(datos))
    return render_template_string(
        HTML,
        encabezados=encabezados,
        datos=datos_con_idx,
        estado=estado,
        total=len(datos),
        hechos=hechos
    )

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
