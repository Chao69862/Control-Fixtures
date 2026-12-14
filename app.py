# app.py V6.1 Neon - LENOVO 2026 - 75 fixtures + Set de Probes
import os, io, json
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import Flask, request, jsonify, render_template_string, send_file, session, redirect
import psycopg2
from psycopg2.extras import RealDictCursor

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "cambia-esto")
DATABASE_URL = os.environ.get("DATABASE_URL")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin123")
VIDA_MAX = 60000

def hora(): return datetime.now(ZoneInfo("America/Mexico_City"))
def db(): return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
def es_admin(): return session.get("admin") == True

def init_db():
    con=db(); cur=con.cursor()
    cur.execute("""CREATE TABLE IF NOT EXISTS fixtures(
        fix_id TEXT PRIMARY KEY, mp_npi TEXT DEFAULT '', tipo TEXT DEFAULT '',
        usi_id TEXT DEFAULT '', producto TEXT DEFAULT '', asset_number TEXT DEFAULT '',
        activaciones INTEGER DEFAULT 0, max_activaciones INTEGER DEFAULT 60000,
        set_probes TEXT DEFAULT '{}')""")
    for col in ["mp_npi TEXT DEFAULT ''","tipo TEXT DEFAULT ''","usi_id TEXT DEFAULT ''","asset_number TEXT DEFAULT ''"]:
        cur.execute(f"ALTER TABLE fixtures ADD COLUMN IF NOT EXISTS {col}")
    cur.execute("""CREATE TABLE IF NOT EXISTS historial(
        id SERIAL PRIMARY KEY, fix_id TEXT, cantidad INTEGER, fecha TEXT, nota TEXT)""")
    cur.execute("""CREATE TABLE IF NOT EXISTS config(clave TEXT PRIMARY KEY, valor TEXT)""")
    con.commit(); cur.close(); con.close()

def estado(act):
    if act >= 54000: return "ROJO","danger"      # 90% o mas
    if act >= 30000: return "AMARILLO","warning" # 50% a 89%
    return "VERDE","success"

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
    filas=""
    for r in rows:
        est,color=estado(r["activaciones"])
        rest=max(0,VIDA_MAX-r["activaciones"])
        try:
            probes=json.loads(r["set_probes"] or "{}")
        except:
            probes={}
        if probes:
            total_pines=sum(v for v in probes.values() if isinstance(v,(int,float)))
            lista="<br>".join([f"{k}: <b>{v}</b>" for k,v in probes.items()])
            probes_html=f"<details><summary><b>{int(total_pines)} pines</b> - ver tipos</summary><small>{lista}</small></details>"
        else:
            probes_html="<small class='text-muted'>Sin set registrado</small>"
        btn_reset=f"<button class='btn btn-sm btn-outline-danger' onclick=\"resetPin('{r['fix_id']}')\">Reemplazo pines</button>" if es_admin() else ""
        filas+=f"""<tr><td>{r['mp_npi']}</td><td>{r['tipo']}</td><td><b>{r['fix_id']}</b><br><small>{r['usi_id']}</small></td>
        <td>{r['producto']}<br><small>Asset {r['asset_number']}</small></td>
        <td>{r['activaciones']:,} / 60,000<br><small>Restan {rest:,}</small></td>
        <td><span class='badge bg-{color}'>{est}</span></td>
        <td>{probes_html}</td>
        <td><input type='number' id='c_{r['fix_id']}' value='1' style='width:70px'>
        <button class='btn btn-sm btn-primary' onclick="sumar('{r['fix_id']}')">+ Sumar</button> {btn_reset}</td></tr>"""
    admin = "<a href='/logout' class='btn btn-danger btn-sm'>Salir Admin</a>" if es_admin() else "<a href='/login' class='btn btn-dark btn-sm'>Entrar Admin</a>"
    importar = """<div class='card p-3 mb-3'><h5>Importar LENOVO_2026_FIXTURE.xlsx (solo Admin)</h5>
    <input type='file' id='fExcel' class='form-control'><button class='btn btn-warning mt-2' onclick='importar()'>📥 Importar a Neon</button>
    <small>Lee Fixtures_Lenovo + Set de Pines. Solo se hace una vez, ya no cada arranque.</small></div>""" if es_admin() else "<div class='alert alert-warning'>Modo Operador: solo sumar activaciones.</div>"
    return render_template_string(f"""
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <div class="container-fluid p-4"><h3>Control Fixtures Lenovo <span class="badge bg-success">V6.1 Neon</span></h3>
    <p>Total Fixtures: <b>{tot['c']}</b> | Suma Counter: <b>{tot['s']:,}</b> | Vida max: 60,000 | Amarillo desde 30,000 | Rojo desde 54,000 &nbsp; {admin}
    <a href="/export" class="btn btn-outline-secondary btn-sm">📤 Exportar</a></p>{importar}
    <input class="form-control mb-2" placeholder="Buscar Fix Id, Assembly, USI..." onkeyup="buscar(this.value)">
    <table class="table table-striped table-sm" id="tabla"><tr><th>MP/NPI</th><th>Type</th><th>Fix Id</th><th>Assembly</th><th>Counter</th><th>Estado</th><th>Set de Probes</th><th>Accion</th></tr>{filas}</table></div>
    <script>
    function buscar(q){{q=q.toLowerCase();document.querySelectorAll('#tabla tr').forEach((tr,i)=>{{if(i)tr.style.display=tr.innerText.toLowerCase().includes(q)?'':'none'}})}}
    async function sumar(id){{let c=document.getElementById('c_'+id).value;let r=await fetch('/api/activar',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id,cantidad:c}})}});let d=await r.json();if(d.rojo)alert('🔴 ROJO: necesita reemplazo de pines');else if(d.amarillo)alert('🟡 AMARILLO: programar reemplazo de pines');location.reload();}}
    async function resetPin(id){{if(!confirm('¿Ya se hizo reemplazo de pines en '+id+'? Counter pasara a 0'))return;await fetch('/api/reset_pines',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{fix_id:id}})}});location.reload();}}
    async function importar(){{let f=document.getElementById('fExcel').files[0];if(!f)return alert('Elige tu Excel');let fd=new FormData();fd.append('file',f);let r=await fetch('/api/import',{{method:'POST',body:fd}});let d=await r.json();alert(d.mensaje||d.error);location.reload();}}
    </script>""")

@app.route("/api/activar",methods=["POST"])
def activar():
    d=request.json or {}; con=db(); cur=con.cursor()
    cur.execute("UPDATE fixtures SET activaciones=activaciones+%s WHERE fix_id=%s",(int(d["cantidad"]),d["fix_id"]))
    cur.execute("INSERT INTO historial(fix_id,cantidad,fecha,nota) VALUES(%s,%s,%s,'Web')",(d["fix_id"],int(d["cantidad"]),hora().strftime("%Y-%m-%d %H:%M")))
    cur.execute("SELECT activaciones FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); row=cur.fetchone()
    con.commit(); cur.close(); con.close()
    act=row["activaciones"] if row else 0
    return jsonify({"ok":True,"rojo":act>=54000,"amarillo":30000<=act<54000})

@app.route("/api/reset_pines",methods=["POST"])
def reset_pines():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    d=request.json or {}; con=db(); cur=con.cursor()
    cur.execute("SELECT activaciones FROM fixtures WHERE fix_id=%s",(d["fix_id"],)); antes=cur.fetchone()["activaciones"]
    cur.execute("UPDATE fixtures SET activaciones=0 WHERE fix_id=%s",(d["fix_id"],))
    cur.execute("INSERT INTO historial(fix_id,cantidad,fecha,nota) VALUES(%s,%s,%s,%s)",
        (d["fix_id"],-antes,hora().strftime("%Y-%m-%d %H:%M"),f"Reemplazo de pines, counter anterior {antes}"))
    con.commit(); cur.close(); con.close(); return jsonify({"ok":True})

@app.route("/api/import",methods=["POST"])
def importar():
    if not es_admin(): return jsonify({"error":"Solo Admin"}),403
    import openpyxl
    f=request.files.get("file"); wb=openpyxl.load_workbook(f,data_only=True)
    if "Fixtures_Lenovo" not in wb.sheetnames:
        return jsonify({"error":f"Hoja Fixtures_Lenovo no encontrada. Hojas: {wb.sheetnames}"}),400
    pines={}
    if "Set de Pines" in wb.sheetnames:
        ws=wb["Set de Pines"]; headers=[c.value for c in ws[2]]
        for row in ws.iter_rows(min_row=3,values_only=True):
            if not row[2]: continue
            s={}
            for i in range(3,len(headers)):
                if headers[i] and row[i]:
                    s[str(headers[i]).replace(chr(10)," ")]=row[i]
            pines[str(row[2]).strip()]=s
    ws=wb["Fixtures_Lenovo"]; con=db(); cur=con.cursor(); n=0; suma=0
    for row in ws.iter_rows(min_row=2,values_only=True):
        if not row[4]: continue
        fix_id=str(row[4]).strip(); counter=int(row[8] or 0); suma+=counter
        cur.execute("""INSERT INTO fixtures(fix_id,mp_npi,tipo,usi_id,producto,asset_number,activaciones,max_activaciones,set_probes)
            VALUES(%s,%s,%s,%s,%s,%s,%s,60000,%s)
            ON CONFLICT(fix_id) DO UPDATE SET mp_npi=EXCLUDED.mp_npi,tipo=EXCLUDED.tipo,usi_id=EXCLUDED.usi_id,
            producto=EXCLUDED.producto,asset_number=EXCLUDED.asset_number,activaciones=EXCLUDED.activaciones,set_probes=EXCLUDED.set_probes""",
            (fix_id,str(row[1] or ""),str(row[3] or ""),str(row[5] or ""),str(row[6] or ""),
             str(int(row[7])) if isinstance(row[7],(int,float)) else str(row[7] or ""),counter,
             json.dumps(pines.get(fix_id,{}),ensure_ascii=False))); n+=1
    con.commit(); cur.close(); con.close()
    return jsonify({"mensaje":f"Importados {n} fixtures a Neon ✅ Suma Counter {suma:,}"})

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
