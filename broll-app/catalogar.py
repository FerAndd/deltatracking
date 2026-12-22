"""Lee los clips nuevos de un proyecto y los agrega a su catalogo.json.

Usa el mismo formato (y la misma huella) que la skill b-roll-bank, así que los dos
pueden trabajar sobre las mismas carpetas. Los clips originales nunca se modifican.
"""
import hashlib, json, os, subprocess, threading
from pathlib import Path

EXT = {'.mp4', '.mov', '.m4v', '.mxf', '.avi', '.mkv'}
candado = threading.RLock()   # protege la lectura y escritura de los catálogos


def leer_catalogo(base):
    p = base / 'catalogo.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {'clips': []}


def guardar_json(p, datos):
    """Escribe a un temporal y lo cambia de golpe: si algo falla, no se pierde el anterior."""
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, p)


def huella(p):
    h = hashlib.sha1(); st = p.stat(); h.update(str(st.st_size).encode())
    with open(p, 'rb') as f:
        h.update(f.read(1 << 20)); f.seek(max(0, st.st_size - (1 << 20))); h.update(f.read(1 << 20))
    return h.hexdigest()[:16]


def probe(p):
    r = subprocess.run(['ffprobe', '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', str(p)],
                       capture_output=True, text=True)
    d = json.loads(r.stdout or '{}')
    v = next((s for s in d.get('streams', []) if s.get('codec_type') == 'video'), None)
    dur = float(d.get('format', {}).get('duration', 0) or 0)
    if not v or dur <= 0:
        raise ValueError('no se pudo leer como video')
    w, h, rot = int(v.get('width', 0)), int(v.get('height', 0)), 0
    for sd in v.get('side_data_list') or []:
        if 'rotation' in sd: rot = abs(int(float(sd['rotation'])))
    rot = rot or abs(int(v.get('tags', {}).get('rotate', 0) or 0))
    if rot in (90, 270): w, h = h, w
    num, den = (v.get('avg_frame_rate') or '0/1').split('/')
    return {'duracion': round(dur, 2), 'ancho': w, 'alto': h,
            'fps': round(float(num) / float(den), 2) if float(den) else 0,
            'orientacion': 'vertical' if h > w else 'horizontal' if w > h else 'cuadrado',
            'audio': any(s.get('codec_type') == 'audio' for s in d['streams'])}


def ffmpeg(*args):
    return subprocess.run(['ffmpeg', '-v', 'error', '-y', *map(str, args)], stdin=subprocess.DEVNULL,
                          capture_output=True).returncode == 0


def imagenes(p, dur, mini, cid):
    """Hoja de 6 cuadros (la que mira Claude para etiquetar), miniatura y vista previa ligera."""
    cuadros = []
    for i in range(6):
        t = dur * (i + 0.5) / 6; f = mini / f'{cid}_hoja_{i}.jpg'
        base = 'scale=360:360:force_original_aspect_ratio=decrease,pad=360:360:(ow-iw)/2:(oh-ih)/2'
        texto = f",drawtext=text='{t:.1f}s':x=6:y=6:fontsize=22:fontcolor=yellow:box=1:boxcolor=black@0.6"
        toma = lambda vf: ffmpeg('-ss', f'{t:.2f}', '-i', p, '-frames:v', 1, '-vf', vf, f)
        toma(base + texto) or toma(base)   # hay versiones de ffmpeg que no saben escribir texto
        cuadros.append(f)
    ffmpeg(*sum([['-i', c] for c in cuadros], []), '-filter_complex',
           ''.join(f'[{i}:v]' for i in range(6)) + 'xstack=inputs=6:layout=0_0|w0_0|w0+w1_0|0_h0|w0_h0|w0+w1_h0',
           mini / f'{cid}_hoja.jpg')
    for c in cuadros:
        if c.exists(): c.unlink()
    ok = ffmpeg('-ss', f'{dur * 0.4:.2f}', '-i', p, '-frames:v', 1, '-vf', 'scale=-2:480', mini / f'{cid}.jpg')
    return ffmpeg('-i', p, '-t', 6, '-an', '-vf', 'scale=-2:480,fps=24', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                  '-preset', 'veryfast', '-crf', 28, '-movflags', '+faststart', mini / f'{cid}_prev.mp4') and ok


def catalogar(base, avisar=lambda nombre: None):
    """Regresa (cuántos nuevos, [errores]). Guarda clip por clip para no pisar ediciones hechas mientras corre."""
    base = Path(base); clips = base / 'clips'; mini = base / '_miniaturas'
    if not clips.is_dir(): return 0, []
    mini.mkdir(exist_ok=True)
    nuevos, errores = 0, []
    for p in sorted(clips.rglob('*')):
        if p.suffix.lower() not in EXT or p.name.startswith('.') or not p.is_file(): continue
        try:
            hu = huella(p); ruta = p.relative_to(base).as_posix()
            with candado:
                cat = leer_catalogo(base)
                ya = next((c for c in cat['clips'] if c['huella'] == hu), None)
                if ya:
                    # lo renombraron o movieron: actualiza la ruta (si es una copia, deja la original)
                    if ya['archivo'] != ruta and not (base / ya['archivo']).exists():
                        ya['archivo'] = ruta; guardar_json(base / 'catalogo.json', cat)
                    continue
            avisar(p.name)
            info = probe(p); cid = f'{p.stem}_{hu[:6]}'
            if not imagenes(p, info['duracion'], mini, cid):
                raise ValueError('no se pudo sacar la vista previa')
            with candado:
                cat = leer_catalogo(base)
                if any(c['huella'] == hu for c in cat['clips']): continue
                cat['clips'].append({
                    'id': cid, 'archivo': ruta, 'huella': hu, **info,
                    'hoja': f'_miniaturas/{cid}_hoja.jpg', 'miniatura': f'_miniaturas/{cid}.jpg',
                    'preview': f'_miniaturas/{cid}_prev.mp4', 'titulo': '', 'descripcion': '', 'tipo': '',
                    'uso': [], 'etiquetas': [], 'mejor_tramo': [0, info['duracion']], 'notas': '',
                    'usado_en': [], 'estado': 'pendiente'})
                guardar_json(base / 'catalogo.json', cat)
            nuevos += 1
        except (ValueError, OSError) as e:
            errores.append(f'{p.name}: {e}')
    return nuevos, errores
