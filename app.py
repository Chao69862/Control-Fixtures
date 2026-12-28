# ================= FCT / BST TRACKER =================
FAMILIAS = ['S219', 'F4200', 'S419']

def detectar_familia(modelo):
    m = str(modelo or '').upper()
    for fam in FAMILIAS:
        if fam in m:
            return fam
    return 'OTRA'

@app.route("/fct_bst")
def fct_bst_page():
    init_db(); con=db(); cur=con.cursor()
    familia = request.args.get("familia", "")
    where = "WHERE familia=%s" if familia else ""
    params = (familia,) if familia else ()

    # Resumen por familia / subensamble / station
    cur.execute(f"""SELECT familia, modelo, subensamble, station,
        COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        SUM(CASE WHEN test_result='PASS' THEN 1 ELSE 0 END) pasadas,
        COUNT(DISTINCT machine_id) equipos,
        MAX(test_start) ultima
        FROM fct_bst_tests {where}
        GROUP BY familia, modelo, subensamble, station
        ORDER BY familia, station""", params)
    resumen = cur.fetchall()

    # Equipos
    cur.execute(f"""SELECT familia, subensamble, station, machine_id,
        COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        MIN(test_start) primera, MAX(test_start) ultima
        FROM fct_bst_tests {where}
        GROUP BY familia, subensamble, station, machine_id
        ORDER BY falladas DESC LIMIT 100""", params)
    equipos = cur.fetchall()

    # Modos de falla
    where_fail = (where + " AND test_result='FAIL'") if where else "WHERE test_result='FAIL'"
    cur.execute(f"""SELECT familia, station, machine_id, fault_desc, fault_step,
        COUNT(*) cantidad, MAX(test_start) ultima_falla
        FROM fct_bst_tests {where_fail}
        GROUP BY familia, station, machine_id, fault_desc, fault_step
        ORDER BY cantidad DESC LIMIT 100""", params)
    fallas = cur.fetchall()

    # Historico por mes / familia / station
    cur.execute(f"""SELECT TO_CHAR(test_start,'YYYY-MM') mes, familia, station,
        COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas
        FROM fct_bst_tests {where}
        GROUP BY mes, familia, station ORDER BY mes, familia, station""", params)
    historico = cur.fetchall()

    cur.execute("SELECT COUNT(*) total, SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas FROM fct_bst_tests")
    tot = cur.fetchone()
    cur.close(); con.close()

    def yield_pct(p, f):
        return round((p-f)/p*100, 2) if p else 0

    filas_resumen = "".join([
        f"<tr><td><b>{r['familia']}</b></td><td>{r['modelo']}</td><td>{r['subensamble']}</td><td>{r['station']}</td>"
        f"<td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td><b>{yield_pct(r['probadas'], r['falladas'])}%</b></td>"
        f"<td>{r['equipos']}</td><td>{r['ultima']}</td></tr>" for r in resumen])

    filas_equipos = "".join([
        f"<tr><td>{r['familia']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td>"
        f"<td>{r['probadas']:,}</td><td>{r['falladas']:,}</td>"
        f"<td><span class='badge bg-{'success' if yield_pct(r['probadas'],r['falladas'])>=98 else 'warning text-dark' if yield_pct(r['probadas'],r['falladas'])>=95 else 'danger'}'>{yield_pct(r['probadas'],r['falladas'])}%</span></td>"
        f"<td>{r['primera']}</td><td>{r['ultima']}</td></tr>" for r in equipos])

    filas_fallas = "".join([
        f"<tr><td>{r['familia']}</td><td>{r['station']}</td><td>{r['machine_id']}</td>"
        f"<td><b>{r['fault_desc'] or '-'}</b><br><small>{r['fault_step'] or ''}</small></td>"
        f"<td>{r['cantidad']:,}</td><td>{r['ultima_falla']}</td></tr>" for r in fallas])

    filas_hist = "".join([
        f"<tr><td>{r['mes']}</td><td>{r['familia']}</td><td>{r['station']}</td>"
        f"<td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yield_pct(r['probadas'],r['falladas'])}%</td></tr>"
        for r in historico])

    importar = """<div class='card p-3 mb-3'><h5>Importar Excel FCT/BST (solo Admin)</h5>
    <small>Formato tipo All_Oct_S219.xlsx: Serial No., Station, Test Start Time, Model, Card Type, Test Result, Machine ID, Fault Step, Fault Code, Fault Desc</small>
    <input type='file' id='fFct' class='form-control mt-2'>
    <button class='btn btn-success mt-2' onclick='importarFct()'>📥 Importar FCT/BST a Neon</button>
    <small id='txtFct'></small></div>""" if es_admin() else "<div class='alert alert-warning'>Modo Operador: solo ver FCT/BST.</div>"

    admin_btn = "<a href='/logout' class='btn btn-danger btn-sm'>Salir Admin</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Entrar Admin</a>"

    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">
    <div class="d-flex justify-content-between">
      <h3>🧪 FCT / BST Tracker <span class="badge bg-success">V6.5</span></h3>
      <div><a href="/" class="btn btn-outline-secondary">← Fixtures ICT</a>
      <a href="/npi" class="btn btn-outline-primary">NPI</a> {admin_btn}</div>
    </div>
    <div class="mb-3">
      <a href="/fct_bst" class="btn btn-sm btn-dark">Todas</a>
      <a href="/fct_bst?familia=S219" class="btn btn-sm btn-outline-dark">S219</a>
      <a href="/fct_bst?familia=F4200" class="btn btn-sm btn-outline-dark">F4200</a>
      <a href="/fct_bst?familia=S419" class="btn btn-sm btn-outline-dark">S419</a>
      <span class="badge bg-secondary">Total registros: {tot['total'] or 0:,} | Falladas: {tot['falladas'] or 0:,}</span>
    </div>
    {importar}

    <h5>1. Resumen por Familia / Sub-ensamble / Station</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Modelo</th><th>Sub-ensamble</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Equipos</th><th>Última prueba</th></tr>
    {filas_resumen or '<tr><td colspan=9>Sin datos, importa un Excel</td></tr>'}</table></div>

    <h5>2. Lista de Equipos - Yield por Machine ID</h5>
    <input class="form-control mb-2" placeholder="Buscar equipo, familia, station..." onkeyup="buscar(this.value,'tablaEquipos')">
    <div class="table-responsive mb-4"><table class="table table-striped table-sm" id="tablaEquipos">
    <tr><th>Familia</th><th>Sub-ens.</th><th>Station</th><th>Machine ID</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Primera</th><th>Última</th></tr>
    {filas_equipos}</table></div>

    <h5>3. Modos de Falla por Equipo</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Station</th><th>Machine ID</th><th>Falla / Step</th><th>Cantidad</th><th>Última falla</th></tr>
    {filas_fallas}</table></div>

    <h5>4. Histórico por Mes / Familia / Station</h5>
    <div class="table-responsive"><table class="table table-striped table-sm">
    <tr><th>Mes</th><th>Familia</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th></tr>
    {filas_hist}</table></div>
    </div>
    <script>
    function buscar(q,id){{q=q.toLowerCase();document.querySelectorAll('#'+id+' tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function importarFct(){{
      let f=document.getElementById('fFct').files[0]; if(!f) return alert('Elige tu Excel');
      document.getElementById('txtFct').innerText='Importando, espera...';
      let fd=new FormData(); fd.append('file',f);
      let r=await fetch('/api/fct_bst/import',{{method:'POST',body:fd}});
      let d=await r.json(); alert(d.mensaje||d.error); location.reload();
    }}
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
        # Solo FCT y BST, ICT se queda en su seccion
        if "FCT" not in station and "BST" not in station:
            omitidos += 1
            continue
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
