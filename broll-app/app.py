#!/usr/bin/env python3
"""B-roll: app local para ver, buscar y organizar los clips por cliente.

Uso: python3 app.py [carpeta]        (por defecto ~/B-roll)
Se abre en esta computadora y, con una clave, en celulares del mismo Wi-Fi.
Nada se sube a internet.
"""
import hmac, json, mimetypes, os, re, secrets, shutil, socket, subprocess, sys, threading, unicodedata, webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from catalogar import EXT, candado, catalogar, guardar_json, leer_catalogo

AQUI = Path(__file__).resolve().parent
args = [a for a in sys.argv[1:] if not a.startswith('--')]
RAIZ = Path(os.path.abspath(Path(args[0] if args else '~/B-roll').expanduser()))
PUERTO = int(os.environ.get('BROLL_PUERTO', 4780))
CLAVE = ''   # se llena al arrancar
MEDIOS = EXT | {'.jpg'}
EDITABLES = {'titulo': str, 'descripcion': str, 'tipo': str, 'notas': str, 'uso': list, 'etiquetas': list}
# nombres bien escritos para carpetas que ya existían (los nuevos se guardan en config.json)
NOMBRES = {'ff-systems': 'FF Systems', 'torre-indigo': 'Torre Índigo', 'via-cordillera': 'Vía Cordillera',
           'dirigido-por-banderas': 'Dirigido Por Banderas'}
trabajo = {'activo': False, 'clip': '', 'errores': [], 'otra': False}


class Malo(Exception):
    """Error que se le muestra a la persona."""


def slug(s):
    s = unicodedata.normalize('NFD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')


def config():
    p = RAIZ / 'config.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}


def leer_clave():
    """Clave para entrar desde el celular. Se guarda fuera del banco de clips por si esa carpeta se comparte."""
    p = Path(os.environ.get('BROLL_CLAVE') or '~/.broll-clave').expanduser()
    if p.exists() and len(p.read_text().strip()) >= 20: return p.read_text().strip()
    clave = secrets.token_urlsafe(18)
    with open(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f: f.write(clave)
    return clave


def ligas():
    """Direcciones para el celular: primero la que no cambia (nombre de la Mac), luego la numérica."""
    hosts = []
    if sys.platform == 'darwin':
        n = subprocess.run(['scutil', '--get', 'LocalHostName'], capture_output=True, text=True).stdout.strip()
        if n: hosts.append(f'{n}.local')
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1)); ip = s.getsockname()[0]   # no manda nada; solo dice qué IP usaría
        if not ip.startswith('127.'): hosts.append(ip)
    except OSError: pass
    return [f'http://{h}:{PUERTO}/?k={CLAVE}' for h in hosts]


def carpetas(p):
    return sorted(d for d in p.iterdir() if d.is_dir() and d.name[0] not in '._')


def proyectos(cliente):
    return [d for d in carpetas(cliente) if (d / 'clips').is_dir() or (d / 'catalogo.json').exists()]


def crear(cliente, proyecto):
    """Crea la carpeta y guarda el nombre bonito (con acentos) en config.json."""
    cs, ps = slug(cliente), slug(proyecto)
    if not cs or not ps: raise Malo('Escribe un nombre.')
    if (RAIZ / cs / ps).exists(): raise Malo('Ya existe uno con ese nombre.')
    (RAIZ / cs / ps / 'clips').mkdir(parents=True)
    with candado:
        c = config(); n = c.setdefault('nombres', {})
        n.setdefault(cs, cliente.strip()); n[f'{cs}/{ps}'] = proyecto.strip()
        guardar_json(RAIZ / 'config.json', c)
    return {'cliente': cs, 'proyecto': ps}


def datos():
    nombres = config().get('nombres', {})
    nombre = lambda k: nombres.get(k) or NOMBRES.get(k.split('/')[-1]) or k.split('/')[-1].replace('-', ' ').title()
    clientes, clips = [], []
    for cli in carpetas(RAIZ):
        ps = proyectos(cli)
        if not ps: continue
        clientes.append({'slug': cli.name, 'nombre': nombre(cli.name),
                         'proyectos': [{'slug': d.name, 'nombre': nombre(f'{cli.name}/{d.name}')} for d in ps]})
        for d in ps:
            with candado: cat = leer_catalogo(d)
            url = lambda r: '/archivo/' + quote(f'{cli.name}/{d.name}/{r}') if r else ''
            for c in cat['clips']:
                clips.append({**c, 'cliente': cli.name, 'proyecto': d.name, 'original': url(c['archivo']),
                              'mini': url(c.get('miniatura')), 'prev': url(c.get('preview')),
                              'falta': not (d / c['archivo']).exists()})
    return {'raiz': str(RAIZ), 'clientes': clientes, 'clips': clips, 'trabajo': trabajo}


def carpeta(cli, pro):
    if slug(cli or '') != cli or slug(pro or '') != pro:   # carpetas hechas a mano pueden traer acentos
        if any(x in ('', '.', '..') or '/' in x or '\\' in x for x in (cli or '', pro or '')): raise Malo('Carpeta no válida.')
    d = RAIZ / cli / pro
    if not d.is_dir(): raise Malo('Esa carpeta ya no existe.')
    return d


def revisar():
    """Busca clips nuevos en segundo plano. Si ya está corriendo, da otra vuelta al terminar."""
    with candado:
        if trabajo['activo']: trabajo['otra'] = True; return
        trabajo.update(activo=True, clip='', errores=[])

    def correr():
        while True:
            errores = []
            try:
                if not (shutil.which('ffmpeg') and shutil.which('ffprobe')):
                    errores.append('Falta instalar ffmpeg. En la Terminal: brew install ffmpeg')
                else:
                    for cli in carpetas(RAIZ):
                        for d in proyectos(cli):
                            errores += catalogar(d, lambda n: trabajo.update(clip=n))[1]
            except Exception as e:
                errores.append(f'Se detuvo la revisión: {e}')
            with candado:
                trabajo.update(errores=errores, clip='')
                if not trabajo['otra']: trabajo['activo'] = False; return
                trabajo['otra'] = False
    threading.Thread(target=correr, daemon=True).start()


def editar(b):
    d = carpeta(b.get('cliente'), b.get('proyecto'))
    with candado:
        cat = leer_catalogo(d)
        c = next((c for c in cat['clips'] if c['id'] == b.get('id')), None)
        if not c: raise Malo('Ese clip ya no está en el catálogo.')
        for k, v in (b.get('cambios') or {}).items():
            if k not in EDITABLES or not isinstance(v, EDITABLES[k]): raise Malo(f'Campo no válido: {k}')
            c[k] = [str(x) for x in v] if isinstance(v, list) else v
        if c['titulo']: c['estado'] = 'listo'
        if b.get('usado'):
            if b['usado'] not in c['usado_en']: c['usado_en'].append(str(b['usado']))
        if b.get('quitar_uso') in c['usado_en']: c['usado_en'].remove(b['quitar_uso'])
        guardar_json(d / 'catalogo.json', cat)
    return {}


def finder(b):
    d = carpeta(b.get('cliente'), b.get('proyecto')); p = d / 'clips'
    if b.get('id'):
        c = next((c for c in leer_catalogo(d)['clips'] if c['id'] == b['id']), None)
        if c: p = d / c['archivo']
    if sys.platform == 'darwin': subprocess.run(['open', '-R', str(p)] if p.is_file() else ['open', str(p)])
    return {}


def crear_proyecto(b):
    cli = str(b.get('cliente', ''))
    return crear(cli, str(b.get('proyecto') or 'General'))


ACCIONES = {'/api/crear': crear_proyecto, '/api/clip': editar, '/api/finder': finder,
            '/api/revisar': lambda b: revisar() or {}}


SIN_CLAVE = """<!DOCTYPE html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>B-roll</title><body style="font:17px/1.5 system-ui;padding:15vh 24px;max-width:460px;margin:auto">
<h1 style="font-size:22px">Escanea el código para entrar</h1>
<p>En tu computadora abre B-roll, toca Celular y escanea el código con la cámara.</p>"""


class App(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, *a): pass

    def permitido(self):
        """Esta computadora entra directo; los demás aparatos, con la clave del QR.
        Nunca acepta pedidos de otra página web abierta en el navegador."""
        host, o = self.headers.get('Host', ''), self.headers.get('Origin')
        self.local = self.client_address[0] == '127.0.0.1' and host in (f'localhost:{PUERTO}', f'127.0.0.1:{PUERTO}')
        self.galleta = False
        if not o or urlsplit(o).netloc == host:
            if self.local: return True
            u = urlsplit(self.path); igual = lambda k: hmac.compare_digest(k.encode(), CLAVE.encode())
            if self.command == 'GET' and u.path == '/' and igual(parse_qs(u.query).get('k', [''])[0]):
                self.galleta = True; return True
            try: g = SimpleCookie(self.headers.get('Cookie', '')).get('broll')
            except Exception: g = None
            if g and igual(g.value): return True
        self.close_connection = True
        if self.command == 'GET' and urlsplit(self.path).path == '/':
            self.responder(SIN_CLAVE.encode(), 403, 'text/html; charset=utf-8'); return False
        self.responder({'error': 'No permitido'}, 403)

    def responder(self, cuerpo, codigo=200, tipo='application/json; charset=utf-8'):
        if not isinstance(cuerpo, bytes): cuerpo = json.dumps(cuerpo, ensure_ascii=False).encode()
        self.send_response(codigo); self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(cuerpo))); self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        if getattr(self, 'galleta', False):
            self.send_header('Set-Cookie', f'broll={CLAVE}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax')
        self.end_headers(); self.wfile.write(cuerpo)

    def do_GET(self):
        if not self.permitido(): return
        ruta = unquote(urlsplit(self.path).path)
        try:
            if ruta == '/': self.responder((AQUI / 'index.html').read_bytes(), tipo='text/html; charset=utf-8')
            elif ruta == '/qr.js': self.responder((AQUI / 'qr.js').read_bytes(), tipo='text/javascript; charset=utf-8')
            elif ruta == '/api/datos':
                self.responder({**datos(), 'local': self.local, 'mac': self.local and sys.platform == 'darwin'})
            elif ruta == '/api/celular' and self.local: self.responder({'ligas': ligas()})
            elif ruta.startswith('/archivo/'): self.archivo(ruta[9:])
            else: self.responder({'error': 'No existe'}, 404)
        except (BrokenPipeError, ConnectionResetError): self.close_connection = True
        except Exception as e: self.responder({'error': f'No se pudo leer: {e}'}, 500)

    def archivo(self, rel):
        p = Path(os.path.normpath(RAIZ / rel))
        if RAIZ not in p.parents or p.suffix.lower() not in MEDIOS or not p.is_file():
            return self.responder({'error': 'No existe'}, 404)
        total = p.stat().st_size; a, z, codigo = 0, total - 1, 200
        m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        if m and any(m.groups()):   # el navegador pide pedazos para poder adelantar el video
            if m[1]: a, z = int(m[1]), min(int(m[2] or z), z)
            else: a = max(0, total - int(m[2]))
            if a > z:
                self.send_response(416); self.send_header('Content-Range', f'bytes */{total}')
                self.send_header('Content-Length', '0'); self.end_headers(); return
            codigo = 206
        self.send_response(codigo)
        self.send_header('Content-Type', mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
        self.send_header('Accept-Ranges', 'bytes'); self.send_header('Content-Length', str(z - a + 1))
        if codigo == 206: self.send_header('Content-Range', f'bytes {a}-{z}/{total}')
        self.end_headers()
        with open(p, 'rb') as f:
            f.seek(a); falta = z - a + 1
            while falta > 0:
                b = f.read(min(1 << 18, falta))
                if not b: break
                self.wfile.write(b); falta -= len(b)

    def do_POST(self):
        if not self.permitido(): return
        try:
            b = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            f = ACCIONES.get(self.path)
            self.responder(f(b) if f else {'error': 'No existe'}, 200 if f else 404)
        except Malo as e: self.responder({'error': str(e)}, 400)
        except Exception as e: self.responder({'error': f'Algo falló: {e}'}, 500)

    def do_PUT(self):
        """Recibe un clip arrastrado y lo copia a la carpeta clips/ (nunca reemplaza uno que ya esté)."""
        if not self.permitido(): return
        tmp = None
        try:
            q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            nombre = os.path.basename(q.get('nombre', '').replace('\\', '/')).lstrip('.')
            if Path(nombre).suffix.lower() not in EXT: raise Malo(f'{nombre}: no es un video compatible.')
            destino = carpeta(q.get('cliente'), q.get('proyecto')) / 'clips'; destino.mkdir(exist_ok=True)
            tmp = destino / f'.subiendo-{threading.get_ident()}'
            falta = int(self.headers.get('Content-Length') or 0)
            with open(tmp, 'wb') as f:
                while falta > 0:
                    b = self.rfile.read(min(1 << 20, falta))
                    if not b: raise Malo(f'{nombre}: se cortó la copia.')
                    f.write(b); falta -= len(b)
            with candado:
                final, i = destino / nombre, 2
                while final.exists():
                    final = destino / f'{Path(nombre).stem} {i}{Path(nombre).suffix}'; i += 1
                os.rename(tmp, final)
            self.responder({})
        except Exception as e:
            if tmp and tmp.exists(): tmp.unlink()
            self.close_connection = True
            self.responder({'error': str(e)}, 400)


def main():
    global CLAVE
    CLAVE = leer_clave()
    url = f'http://localhost:{PUERTO}'
    try: srv = ThreadingHTTPServer(('0.0.0.0', PUERTO), App)
    except OSError:
        print('La app ya estaba abierta:', url); webbrowser.open(url); return
    RAIZ.mkdir(parents=True, exist_ok=True)
    if not any(proyectos(c) for c in carpetas(RAIZ)):
        crear('Delta', 'Torre Índigo'); crear('Delta', 'Torre Azuria')
    revisar()
    print(f'B-roll abierta en {url}\nCarpeta: {RAIZ}\nPara cerrarla, cierra esta ventana.')
    if '--sin-navegador' not in sys.argv: webbrowser.open(url)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass


if __name__ == '__main__':
    main()
