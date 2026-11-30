from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3, uuid, random, datetime, os

app = Flask(__name__)
app.secret_key = 'ecoruta_secret_key_cambio_esto'
DB = 'ecoruta.db'

def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript('''
    CREATE TABLE IF NOT EXISTS usuarios(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT, email TEXT UNIQUE, password TEXT, rol TEXT);
    CREATE TABLE IF NOT EXISTS clientes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT, telefono TEXT, direccion TEXT);
    CREATE TABLE IF NOT EXISTS vehiculos(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        placa TEXT, tipo TEXT, capacidad INTEGER);
    CREATE TABLE IF NOT EXISTS conductores(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT, licencia TEXT, telefono TEXT);
    CREATE TABLE IF NOT EXISTS pedidos(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo TEXT UNIQUE, cliente_id INTEGER, direccion TEXT,
        tipo_carga TEXT, requiere_temperatura INTEGER DEFAULT 0,
        estado TEXT DEFAULT 'pendiente', fecha_creacion TEXT);
    CREATE TABLE IF NOT EXISTS rutas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pedido_id INTEGER, vehiculo_id INTEGER, conductor_id INTEGER,
        fecha TEXT, estado TEXT DEFAULT 'asignada');
    CREATE TABLE IF NOT EXISTS entregas(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pedido_id INTEGER, fecha_comprometida TEXT,
        fecha_real TEXT, estado TEXT DEFAULT 'pendiente');
    CREATE TABLE IF NOT EXISTS eventos_ubicacion(
        id TEXT PRIMARY KEY, pedido_id INTEGER, lat REAL, lng REAL,
        timestamp TEXT, sincronizado INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS alertas_temperatura(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        vehiculo_id INTEGER, valor REAL, rango_min REAL, rango_max REAL,
        timestamp TEXT, atendida INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS incidencias(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        pedido_id INTEGER, tipo TEXT, descripcion TEXT, timestamp TEXT);
    CREATE TABLE IF NOT EXISTS eventos_pendientes(
        id TEXT PRIMARY KEY, pedido_id INTEGER, tipo TEXT,
        datos TEXT, timestamp TEXT);
    ''')
    # Seed data if empty
    if not c.execute('SELECT COUNT(*) FROM usuarios').fetchone()[0]:
        c.executemany('INSERT INTO usuarios(nombre,email,password,rol) VALUES(?,?,?,?)',[
            ('Coordinador','coord@ecoruta.com','1234','coordinador'),
            ('Gerente','gerente@ecoruta.com','1234','gerente'),
            ('Conductor','conductor@ecoruta.com','1234','conductor'),
            ('Cliente','cliente@ecoruta.com','1234','cliente'),
            ('Resp. Mercancia','mercancia@ecoruta.com','1234','mercancia')])
        c.executemany('INSERT INTO clientes(nombre,telefono,direccion) VALUES(?,?,?)',[
            ('Comercio Andino','3001234567','Calle 10 #5-25'),
            ('Ferreteria Central','3007654321','Carrera 7 #12-30')])
        c.executemany('INSERT INTO vehiculos(placa,tipo,capacidad) VALUES(?,?,?)',[
            ('ABC-123','normal',1000),('DEF-456','normal',1000),
            ('GHI-789','especializado',800),('JKL-012','especializado',800)])
        c.executemany('INSERT INTO conductores(nombre,licencia,telefono) VALUES(?,?,?)',[
            ('Juan Perez','C1-12345','3111111111'),
            ('Maria Lopez','C2-67890','3222222222')])
    conn.commit(); conn.close()

@app.route('/')
def index():
    if 'user' in session: return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method=='POST':
        conn=get_db()
        u=conn.execute('SELECT * FROM usuarios WHERE email=? AND password=?',
            (request.form['email'],request.form['password'])).fetchone()
        conn.close()
        if u:
            session['user']=dict(u)
            return redirect(url_for('dashboard'))
        flash('Credenciales inválidas')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user',None)
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user' not in session: return redirect(url_for('login'))
    rol=session['user']['rol']
    if rol=='coordinador': return redirect(url_for('despacho'))
    if rol=='conductor': return redirect(url_for('conductor'))
    if rol=='gerente': return redirect(url_for('gerente'))
    if rol=='cliente': return redirect(url_for('cliente'))
    if rol=='mercancia': return redirect(url_for('alertas'))
    return redirect(url_for('login'))

# ---- Coordinador ----
@app.route('/despacho')
def despacho():
    if session.get('user',{}).get('rol')!='coordinador': return redirect(url_for('login'))
    conn=get_db()
    pedidos=conn.execute('SELECT p.*, c.nombre as cliente FROM pedidos p JOIN clientes c ON p.cliente_id=c.id').fetchall()
    vehiculos=conn.execute('SELECT * FROM vehiculos').fetchall()
    conductores=conn.execute('SELECT * FROM conductores').fetchall()
    rutas=conn.execute('SELECT r.*, p.codigo, v.placa, cd.nombre as conductor FROM rutas r JOIN pedidos p ON r.pedido_id=p.id JOIN vehiculos v ON r.vehiculo_id=v.id JOIN conductores cd ON r.conductor_id=cd.id').fetchall()
    conn.close()
    return render_template('despacho.html',pedidos=pedidos,vehiculos=vehiculos,conductores=conductores,rutas=rutas)

@app.route('/despacho/pedido/nuevo',methods=['POST'])
def nuevo_pedido():
    conn=get_db()
    codigo='ECO-'+datetime.datetime.now().strftime('%Y%m%d%H%M%S')
    conn.execute('INSERT INTO pedidos(codigo,cliente_id,direccion,tipo_carga,requiere_temperatura,fecha_creacion) VALUES(?,?,?,?,?,?)',
        (codigo,request.form['cliente_id'],request.form['direccion'],request.form['tipo_carga'],
         1 if request.form.get('requiere_temperatura') else 0,datetime.datetime.now().isoformat()))
    conn.commit(); conn.close()
    flash(f'Pedido creado: {codigo}')
    return redirect(url_for('despacho'))

@app.route('/despacho/asignar/<int:pedido_id>',methods=['POST'])
def asignar(pedido_id):
    conn=get_db()
    conn.execute('INSERT INTO rutas(pedido_id,vehiculo_id,conductor_id,fecha) VALUES(?,?,?,?)',
        (pedido_id,request.form['vehiculo_id'],request.form['conductor_id'],datetime.datetime.now().isoformat()))
    conn.execute("UPDATE pedidos SET estado='en_ruta' WHERE id=?",(pedido_id,))
    conn.execute('INSERT INTO entregas(pedido_id,fecha_comprometida) VALUES(?,?)',
        (pedido_id,request.form['fecha_comprometida']))
    conn.commit(); conn.close()
    flash('Ruta asignada')
    return redirect(url_for('despacho'))

# ---- Conductor ----
@app.route('/conductor')
def conductor():
    if session.get('user',{}).get('rol')!='conductor': return redirect(url_for('login'))
    conn=get_db()
    rutas=conn.execute('SELECT r.*, p.codigo, p.direccion, p.tipo_carga, p.estado as estado_pedido FROM rutas r JOIN pedidos p ON r.pedido_id=p.id WHERE r.estado!="finalizada"').fetchall()
    pendientes=conn.execute('SELECT * FROM eventos_pendientes').fetchall()
    conn.close()
    return render_template('conductor.html',rutas=rutas,pendientes=pendientes)

@app.route('/conductor/actualizar/<int:pedido_id>',methods=['POST'])
def actualizar(pedido_id):
    nuevo_estado=request.form['estado']
    conn=get_db()
    if request.form.get('offline'):
        eid=str(uuid.uuid4())
        conn.execute('INSERT INTO eventos_pendientes(id,pedido_id,tipo,datos,timestamp) VALUES(?,?,?,?,?)',
            (eid,pedido_id,'cambio_estado',nuevo_estado,datetime.datetime.now().isoformat()))
        flash('Sin señal: evento guardado localmente')
    else:
        conn.execute('UPDATE pedidos SET estado=? WHERE id=?',(nuevo_estado,pedido_id))
        if nuevo_estado=='entregado':
            conn.execute("UPDATE entregas SET estado='entregado', fecha_real=? WHERE pedido_id=?",
                (datetime.datetime.now().isoformat(),pedido_id))
        flash('Estado actualizado')
    conn.commit(); conn.close()
    return redirect(url_for('conductor'))

@app.route('/conductor/incidencia/<int:pedido_id>',methods=['POST'])
def incidencia(pedido_id):
    conn=get_db()
    conn.execute('INSERT INTO incidencias(pedido_id,tipo,descripcion,timestamp) VALUES(?,?,?,?)',
        (pedido_id,request.form['tipo'],request.form['descripcion'],datetime.datetime.now().isoformat()))
    conn.commit(); conn.close()
    flash('Incidencia registrada')
    return redirect(url_for('conductor'))

@app.route('/conductor/sincronizar')
def sincronizar():
    conn=get_db()
    pendientes=conn.execute('SELECT * FROM eventos_pendientes').fetchall()
    for e in pendientes:
        if e['tipo']=='cambio_estado':
            conn.execute('UPDATE pedidos SET estado=? WHERE id=?',(e['datos'],e['pedido_id']))
            if e['datos']=='entregado':
                conn.execute("UPDATE entregas SET estado='entregado', fecha_real=? WHERE pedido_id=?",
                    (datetime.datetime.now().isoformat(),e['pedido_id']))
        conn.execute('DELETE FROM eventos_pendientes WHERE id=?',(e['id'],))
    conn.commit(); conn.close()
    flash(f'{len(pendientes)} eventos sincronizados')
    return redirect(url_for('conductor'))

# ---- Cliente ----
@app.route('/cliente')
def cliente():
    return render_template('cliente.html',pedido=None)

@app.route('/cliente/buscar',methods=['POST'])
def buscar():
    conn=get_db()
    p=conn.execute('SELECT p.*, e.estado as estado_entrega, e.fecha_real FROM pedidos p LEFT JOIN entregas e ON p.id=e.pedido_id WHERE p.codigo=?',
        (request.form['codigo'],)).fetchone()
    conn.close()
    return render_template('cliente.html',pedido=p)

# ---- Alertas ----
@app.route('/alertas')
def alertas():
    if session.get('user',{}).get('rol') not in ['coordinador','mercancia','gerente']: return redirect(url_for('login'))
    conn=get_db()
    alertas=conn.execute('SELECT a.*, v.placa FROM alertas_temperatura a JOIN vehiculos v ON a.vehiculo_id=v.id ORDER BY a.timestamp DESC').fetchall()
    conn.close()
    return render_template('alertas.html',alertas=alertas)

@app.route('/alertas/simular',methods=['POST'])
def simular_alerta():
    conn=get_db()
    vid=request.form['vehiculo_id']
    v=conn.execute('SELECT * FROM vehiculos WHERE id=?',(vid,)).fetchone()
    valor=round(random.uniform(8.0,12.0),1) if v['tipo']=='especializado' else 0
    conn.execute('INSERT INTO alertas_temperatura(vehiculo_id,valor,rango_min,rango_max,timestamp) VALUES(?,?,?,?,?)',
        (vid,valor,2.0,8.0,datetime.datetime.now().isoformat()))
    conn.commit(); conn.close()
    flash(f'Alerta generada: {valor}°C fuera de rango')
    return redirect(url_for('alertas'))

@app.route('/alertas/atender/<int:alerta_id>')
def atender(alerta_id):
    conn=get_db()
    conn.execute('UPDATE alertas_temperatura SET atendida=1 WHERE id=?',(alerta_id,))
    conn.commit(); conn.close()
    flash('Alerta atendida')
    return redirect(url_for('alertas'))

# ---- Gerente ----
@app.route('/gerente')
def gerente():
    if session.get('user',{}).get('rol')!='gerente': return redirect(url_for('login'))
    conn=get_db()
    total=conn.execute('SELECT COUNT(*) FROM entregas').fetchone()[0]
    puntuales=conn.execute("SELECT COUNT(*) FROM entregas WHERE estado='entregado' AND fecha_real<=fecha_comprometida").fetchone()[0]
    puntual=(puntuales/total*100) if total else 0
    alertas=conn.execute('SELECT COUNT(*) FROM alertas_temperatura WHERE atendida=0').fetchone()[0]
    incidencias=conn.execute('SELECT COUNT(*) FROM incidencias').fetchone()[0]
    conn.close()
    return render_template('gerente.html',total=total,puntual=round(puntual,1),alertas=alertas,incidencias=incidencias)

if __name__=='__main__':
    init_db()
    app.run(debug=True)
