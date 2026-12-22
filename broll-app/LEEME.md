# B-roll

App local para ver, buscar y organizar tus clips por cliente. Usa la carpeta `~/B-roll` y el mismo
catálogo que la skill `b-roll-bank`. También se abre en el celular por el mismo Wi-Fi. Nada se sube a internet y los clips originales no se modifican.

## Abrirla (Mac)
1. Una sola vez, en la Terminal: `brew install ffmpeg`
2. Doble clic en **Abrir B-roll.command**. Se abre en el navegador.
   - Si Mac la bloquea: Ajustes del Sistema → Privacidad y seguridad → "Abrir de todos modos".
3. Para cerrarla, cierra la ventana de Terminal.

Para usar otra carpeta: `python3 app.py /ruta/a/la/carpeta`

## En el celular
1. Con la app abierta en la compu, toca **Celular** y escanea el código (los dos en el mismo Wi-Fi).
2. Si Mac pregunta si Python puede recibir conexiones, elige **Permitir**.
3. En el celular: Compartir → Agregar a pantalla de inicio.

La compu debe estar prendida y con la app abierta. Úsala en un Wi-Fi de confianza: la conexión no va cifrada.
Para cambiar la clave y sacar a todos los celulares, borra `~/.broll-clave` y vuelve a abrir la app.

`qr.js` es qrcode-generator de Kazuhiko Arase (licencia MIT).

## Atajos
- `0` a `9`: cambiar de cliente (0 = Todo)
- `/`: buscar
