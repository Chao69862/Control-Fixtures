@app.route("/fct_bst")
def fct_bst_page():
    init_db(); con=db(); cur=con.cursor()
    familia = request.args.get("familia", "")
    where = "WHERE familia=%s" if familia else ""
    params = (familia,) if familia else ()

    # ===== 0. RESUMEN PRIMARIO DE LA FAMILIA SELECCIONADA =====
    cur.execute(f"""SELECT COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        SUM(CASE WHEN test_result='PASS' THEN 1 ELSE 0 END) pasadas,
        COUNT(DISTINCT machine_id) equipos,
        COUNT(DISTINCT station) stations,
        MAX(test_start) ultima
        FROM fct_bst_tests {where}""", params)
    total = cur.fetchone()
    probadas = total['probadas'] or 0
    falladas = total['falladas'] or 0
    pasadas = total['pasadas'] or 0
    yield_fam = round(pasadas / probadas * 100, 2) if probadas else 0
    fail_pct = round(falladas / probadas * 100, 2) if probadas else 0
    color_yield = "success" if yield_fam >= 98 else "warning text-dark" if yield_fam >= 95 else "danger"

    # Resumen por Station / Sub-ensamble (para la parte de abajo)
    cur.execute(f"""SELECT familia, modelo, subensamble, station, COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        SUM(CASE WHEN test_result='PASS' THEN 1 ELSE 0 END) pasadas,
        COUNT(DISTINCT machine_id) equipos, MAX(test_start) ultima
        FROM fct_bst_tests {where} GROUP BY familia, modelo, subensamble, station ORDER BY familia, station""", params)
    resumen = cur.fetchall()

    # ===== 1. FALLAS PRINCIPALES PRIMERO =====
    where_fail = (where + " AND test_result='FAIL'") if where else "WHERE test_result='FAIL'"
    cur.execute(f"""SELECT familia, station, machine_id, fault_desc, fault_step,
        COUNT(*) cantidad, MAX(test_start) ultima_falla
        FROM fct_bst_tests {where_fail}
        GROUP BY familia, station, machine_id, fault_desc, fault_step
        ORDER BY cantidad DESC LIMIT 100""", params)
    fallas = cur.fetchall()

    # % de cada falla sobre el total de falladas de la familia
    filas_fallas = ""
    for r in fallas:
        pct_falla = round(r['cantidad'] / falladas * 100, 2) if falladas else 0
        filas_fallas += f"""<tr><td>{r['familia']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td>
        <td><b>{r['fault_desc'] or '-'}</b><br><small>{r['fault_step'] or ''}</small></td>
        <td>{r['cantidad']:,}</td><td>{pct_falla}%</td><td>{r['ultima_falla']}</td></tr>"""

    # ===== 2. LISTA DE EQUIPOS DESPUES =====
    cur.execute(f"""SELECT familia, subensamble, station, machine_id, COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas,
        MIN(test_start) primera, MAX(test_start) ultima
        FROM fct_bst_tests {where} GROUP BY familia, subensamble, station, machine_id
        ORDER BY falladas DESC LIMIT 100""", params)
    equipos = cur.fetchall()

    def yield_pct(p, f): return round((p-f)/p*100, 2) if p else 0

    filas_equipos = "".join([f"<tr><td>{r['familia']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td><b>{r['machine_id']}</b></td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td><span class='badge bg-{'success' if yield_pct(r['probadas'],r['falladas'])>=98 else 'warning text-dark' if yield_pct(r['probadas'],r['falladas'])>=95 else 'danger'}'>{yield_pct(r['probadas'],r['falladas'])}%</span></td><td>{r['primera']}</td><td>{r['ultima']}</td></tr>" for r in equipos])

    filas_resumen = "".join([f"<tr><td><b>{r['familia']}</b></td><td>{r['modelo']}</td><td>{r['subensamble']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td><b>{yield_pct(r['probadas'],r['falladas'])}%</b></td><td>{r['equipos']}</td><td>{r['ultima']}</td></tr>" for r in resumen])

    # Historico
    cur.execute(f"""SELECT TO_CHAR(test_start,'YYYY-MM') mes, familia, station, COUNT(*) probadas,
        SUM(CASE WHEN test_result='FAIL' THEN 1 ELSE 0 END) falladas
        FROM fct_bst_tests {where} GROUP BY mes, familia, station ORDER BY mes, familia, station""", params)
    historico = cur.fetchall()
    filas_hist = "".join([f"<tr><td>{r['mes']}</td><td>{r['familia']}</td><td>{r['station']}</td><td>{r['probadas']:,}</td><td>{r['falladas']:,}</td><td>{yield_pct(r['probadas'],r['falladas'])}%</td></tr>" for r in historico])
    cur.close(); con.close()

    titulo_fam = familia if familia else "TODAS LAS FAMILIAS"
    importar = """<div class='card p-3 mb-3'><h5>Importar Excel FCT/BST (solo Admin)</h5>
    <input type='file' id='fFct' class='form-control mt-2'>
    <button class='btn btn-success mt-2' onclick='importarFct()'>📥 Importar FCT/BST a Neon</button>
    <small id='txtFct'></small></div>""" if es_admin() else ""
    admin_btn = "<a href='/logout' class='btn btn-danger btn-sm'>Salir Admin</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Entrar Admin</a>"

    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4">
    <div class="d-flex justify-content-between"><h3>🧪 FCT / BST Tracker <span class="badge bg-success">V6.5</span></h3>
    <div><a href="/" class="btn btn-outline-secondary">← Fixtures ICT</a> <a href="/npi" class="btn btn-outline-primary">NPI</a> {admin_btn}</div></div>

    <div class="mb-3"><a href="/fct_bst" class="btn btn-sm btn-dark">Todas</a>
    <a href="/fct_bst?familia=S219" class="btn btn-sm btn-outline-dark">S219</a>
    <a href="/fct_bst?familia=F4200" class="btn btn-sm btn-outline-dark">F4200</a>
    <a href="/fct_bst?familia=S419" class="btn btn-sm btn-outline-dark">S419</a></div>
    {importar}

    <h4>Familia: {titulo_fam}</h4>

    <!-- 0. INFORMACION PRIMARIA -->
    <div class="row mb-4">
      <div class="col"><div class="card p-3 text-center border-primary"><small>PROBADAS</small><h2>{probadas:,}</h2></div></div>
      <div class="col"><div class="card p-3 text-center border-danger"><small>FALLADAS</small><h2 class="text-danger">{falladas:,}</h2><small>{fail_pct}% fail</small></div></div>
      <div class="col"><div class="card p-3 text-center border-success"><small>PASADAS</small><h2 class="text-success">{pasadas:,}</h2></div></div>
      <div class="col"><div class="card p-3 text-center bg-{color_yield}"><small>YIELD</small><h2>{yield_fam}%</h2></div></div>
      <div class="col"><div class="card p-3 text-center"><small>EQUIPOS</small><h2>{total['equipos'] or 0}</h2><small>{total['stations'] or 0} stations</small></div></div>
      <div class="col"><div class="card p-3 text-center"><small>ÚLTIMA PRUEBA</small><h6 class="mt-2">{total['ultima'] or '-'}</h6></div></div>
    </div>

    <!-- 1. FALLAS PRINCIPALES -->
    <h5>1. Fallas Principales - {titulo_fam}</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Station</th><th>Machine ID</th><th>Falla / Step</th><th>Cantidad</th><th>% de las fallas</th><th>Última falla</th></tr>
    {filas_fallas or '<tr><td colspan=7>Sin fallas registradas para esta familia</td></tr>'}</table></div>

    <!-- 2. LISTA DE EQUIPOS -->
    <h5>2. Lista de Equipos - Yield por Machine ID</h5>
    <input class="form-control mb-2" placeholder="Buscar equipo, familia, station..." onkeyup="buscar(this.value,'tablaEquipos')">
    <div class="table-responsive mb-4"><table class="table table-striped table-sm" id="tablaEquipos">
    <tr><th>Familia</th><th>Sub-ens.</th><th>Station</th><th>Machine ID</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Primera</th><th>Última</th></tr>{filas_equipos}</table></div>

    <!-- 3. RESUMEN POR STATION / SUB-ENSAMBLE -->
    <h5>3. Resumen por Familia / Sub-ensamble / Station</h5>
    <div class="table-responsive mb-4"><table class="table table-striped table-sm">
    <tr><th>Familia</th><th>Modelo</th><th>Sub-ensamble</th><th>Station</th><th>Probadas</th><th>Falladas</th><th>Yield</th><th>Equipos</th><th>Última prueba</th></tr>
    {filas_resumen or '<tr><td colspan=9>Sin datos, importa un Excel</td></tr>'}</table></div>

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
