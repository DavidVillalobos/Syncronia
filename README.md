# Govee Light Engine

Controlador modular de iluminación Govee desarrollado en Python. Diseñado para controlar dispositivos, consultar su estado, realizar diagnósticos y recopilar estadísticas desde línea de comandos.

Syncronia también incluye un primer pipeline offline de audio y simulación reactiva. El análisis se ejecuta localmente; esta versión no envía estados del motor a luces físicas.

La interfaz local incluye Home con reloj manual o Ableton Link, Launchpad para disparo inmediato y Devices para control individual.

## Requisitos

* Python 3.10+
* macOS, Linux o Windows
* Cuenta Govee
* Govee API Key
* Conexión a Internet

## Instalación

Crear el entorno virtual:

```bash
python3 -m venv .venv
```

Activarlo en macOS/Linux:

```bash
source .venv/bin/activate
```

Instalar dependencias:

```bash
pip install -r requirements.txt
```

## Configuración

Crear `.env` a partir del ejemplo:

```bash
cp .env.example .env
```

Editar `.env`:

```env
GOVEE_API_KEY=TU_API_KEY
```

> No subir `.env` a Git. El archivo ya está incluido en `.gitignore`.

### Variables de entorno

| Variable        | Requerida | Descripción                         |
| --------------- | --------- | ----------------------------------- |
| `GOVEE_API_KEY` | Sí        | API Key de Govee Developer Platform |

La captura BlackHole/CoreAudio es opcional. Instala `requirements-audio.txt` para disponer de `sounddevice`; synthetic y WAV no requieren esa dependencia.

---

# Uso

Todos los comandos utilizan:

```bash
python -m light_engine <comando>
```

## Dispositivos

### Listar dispositivos

```bash
python -m light_engine devices
```

Muestra los dispositivos disponibles, modelo y cantidad de capacidades.

### Ver capacidades

```bash
python -m light_engine capabilities "<dispositivo>"
```

Ejemplo:

```bash
python -m light_engine capabilities "Rope Cuarto David"
```

Permite conocer funciones disponibles como:

* Encendido/apagado
* Brillo
* RGB
* Temperatura de color
* Segmentos
* Escenas
* Music Mode

---

# Estado y diagnóstico

## Status

Consulta el estado actual de un dispositivo.

```bash
python -m light_engine status "<dispositivo>"
```

Ejemplo:

```bash
python -m light_engine status "Rope Cuarto David"
```

Incluye:

* Estado online/offline
* Latencia
* Encendido
* Brillo
* Estados disponibles

Para mostrar la respuesta completa de Govee:

```bash
python -m light_engine status "Rope Cuarto David" --raw
```

## Health

Realiza varias pruebas de conexión.

```bash
python -m light_engine health "<dispositivo>"
```

Por defecto realiza 3 pruebas.

Cambiar cantidad:

```bash
python -m light_engine health "Rope Cuarto David" --samples 5
```

Muestra:

* Pruebas exitosas
* Pruebas fallidas
* Porcentaje de éxito
* Estado online
* Latencia promedio
* Latencia mínima
* Latencia máxima

`--samples` acepta valores de `1` a `10`.

## Doctor

Diagnóstico general de todos los dispositivos.

```bash
python -m light_engine doctor
```

Ejemplo de resultado:

```text
OK   Rope Cuarto David      H61D5   online    170 ms
OK   Rope Cuarto David 2    H61D5   online    185 ms
FAIL Luz B1                 H61A0   offline   -
```

La prueba es **read-only** y no modifica las luces.

---

# Estadísticas

Las pruebas realizadas se almacenan localmente en:

```text
data/stats.jsonl
```

Consultar estadísticas:

```bash
python -m light_engine stats
```

Consultar un dispositivo:

```bash
python -m light_engine stats "Rope Cuarto David"
```

Incluye:

* Número de muestras
* Porcentaje de éxito
* Latencia promedio
* Latencia mínima/máxima
* Último estado online conocido

---

# Control de dispositivos

Todos los controles utilizan:

```bash
python -m light_engine action "<dispositivo>" <acción> [valores]
```

## Encender

```bash
python -m light_engine action "Rope Cuarto David" on
```

## Apagar

```bash
python -m light_engine action "Rope Cuarto David" off
```

## Brillo

```bash
python -m light_engine action "Rope Cuarto David" brightness 50
```

Rango:

```text
0 - 100
```

## Color RGB

```bash
python -m light_engine action "Rope Cuarto David" color 255 0 80
```

Formato:

```text
color <R> <G> <B>
```

Cada componente acepta:

```text
0 - 255
```

Ejemplos:

```bash
# Rojo
python -m light_engine action "Rope Cuarto David" color 255 0 0

# Verde
python -m light_engine action "Rope Cuarto David" color 0 255 0

# Azul
python -m light_engine action "Rope Cuarto David" color 0 0 255

# Blanco
python -m light_engine action "Rope Cuarto David" color 255 255 255
```

---

# Referencia rápida

| Categoría                | Comando                        |
| ------------------------ | ------------------------------ |
| Dispositivos             | `devices`                      |
| Capacidades              | `capabilities <device>`        |
| Estado                   | `status <device>`              |
| Estado completo          | `status <device> --raw`        |
| Salud                    | `health <device>`              |
| Pruebas                  | `health <device> --samples N`  |
| Diagnóstico general      | `doctor`                       |
| Estadísticas             | `stats`                        |
| Estadísticas dispositivo | `stats <device>`               |
| Encender                 | `action <device> on`           |
| Apagar                   | `action <device> off`          |
| Brillo                   | `action <device> brightness N` |
| RGB                      | `action <device> color R G B`  |

---

# Arquitectura

```text
light_engine/
├── cli.py
├── controller.py
├── device_registry.py
├── diagnostics.py
├── govee_client.py
├── models.py
├── stats.py
└── errors.py
```

### `cli.py`

Interfaz de línea de comandos.

### `controller.py`

Acciones de iluminación.

### `device_registry.py`

Descubrimiento y resolución de dispositivos.

### `diagnostics.py`

Estado, conectividad y pruebas.

### `govee_client.py`

Comunicación con Govee API.

### `models.py`

Modelos internos de datos.

### `stats.py`

Registro y procesamiento de estadísticas.

### `errors.py`

Errores específicos del sistema.

---

# Solución de problemas

### API Key no configurada

```text
ERROR: set GOVEE_API_KEY first.
```

Verificar `.env`:

```env
GOVEE_API_KEY=TU_API_KEY
```

### Dispositivo no encontrado

Ejecutar:

```bash
python -m light_engine devices
```

y utilizar el nombre mostrado.

### Nombre ambiguo

Si varios dispositivos coinciden con el texto introducido, utiliza el nombre completo.

### Revisar problemas generales

Ejecutar:

```bash
python -m light_engine doctor
```

Después comprobar específicamente el dispositivo:

```bash
python -m light_engine health "<dispositivo>" --samples 5
```

---

# Roadmap

Funciones previstas:

* Control RGB por segmentos
* Control de brillo por segmentos
* Listado y ejecución de escenas
* Escenas DIY
* Motor de efectos
* Sincronización por BPM
* Calibración de latencia de las luces con Rekordbox / Ableton Link
* Control DMX
* Aliases de dispositivos
* Caché de dispositivos y escenas
* Interfaz gráfica
* Monitoreo y recuperación automática ante fallos

---

## Motor reactivo offline

Ejecutar la fuente sintética, con dos luces simuladas y asignación configurable:

```bash
python -m light_engine reactive --source synthetic --duration 8 --roles roles.example.json
```

Reproducir un WAV PCM:

```bash
python -m light_engine reactive --source wav --wav ./musica.wav --roles roles.example.json
```

Listar entradas y capturar desde BlackHole (seleccionar el nombre o índice mostrado):

```bash
python -m light_engine audio-devices
python -m light_engine reactive --source device --input "BlackHole 2ch" --duration 30
```

Las ventanas de audio generan timestamp, RMS, energía relativa de graves/medios/agudos, onset/transitorio, beat estimado, BPM y confianza. Los roles representan características medibles: `bass` significa energía en banda baja y no afirma detectar un instrumento bajo. Los efectos iniciales son `flash`, `pulse` y `segment_chase`. Cada luz simulada tiene perfil, rol, cantidad de segmentos y parámetros propios. Los WAV se reproducen en tiempo real; usa `--quiet` para ver solo el resumen.

Pruebas offline desde la raíz del repositorio con el entorno activado.
No requieren una API key, hardware ni instalar Link. El comando devuelve
un código distinto de cero si falla una prueba.

```bash
python -m light_engine test        # Solo tests/live/
python -m light_engine test --all  # Toda la suite
python -m unittest discover -s tests -v
```

Esta etapa no controla dispositivos reales. LAN y Cloud requieren un planificador de salida y validación específica para cada dispositivo; no se usa Cloud para animación por cuadro. Color Wave y Smooth Transition están declarados como extensiones pendientes y todavía no son ejecutables.

## Home y Ableton Link en macOS

Desde la raíz del proyecto, con el entorno ya instalado y la clave Govee
en `.env`, agrega la dependencia opcional y abre la interfaz.

```bash
.venv/bin/python -m pip install aalink==0.2.3
.venv/bin/python -m light_engine launchpad
```

1. En rekordbox usa Performance, activa LINK y sincroniza el deck que
   está sonando con la sesión. Revisa la cuadrícula de beats de la pista.
   Home muestra las conexiones Link y el BPM. La FLX4 sigue manejando el audio.
2. Sin participantes, el reloj local arranca a 120 BPM o conserva el último
   tempo. **Aplicar BPM** fija el tempo local. **Marcar 1** reinicia el compás
   en modo manual al BPM actual. **Auto · Link** vuelve a seguir la sesión.
   Syncronia no escribe el tempo de rekordbox. Link puede seguir pulsando en pausa.
3. Marca luces y elige una escena de Ambiente, Groove, Build o Drop.
   Si la columna está vacía, usa **Configurar**. Home comparte los pads de Launchpad.
4. Pulsa el efecto para programar su envío al siguiente beat o límite de
   4, 16 o 32 beats. Se asume 4/4. Los bloques largos se cuentan desde el
   origen del reloj, sin detectar frases ni drops en el audio.
   El servidor conserva los destinos y la escena al pulsar. Cambiar de
   pantalla no cancela la entrada. Otro efecto de Home la reemplaza.
   Puedes cancelar antes del envío. Un cambio de referencia o pérdida de Link
   cancela la entrada pendiente.

## Launchpad DIY en macOS

Con el entorno del proyecto instalado en `.venv` y `GOVEE_API_KEY` en
`.env`, abre [Launchpad.command](./Launchpad.command) con doble clic o ejecuta
`.venv/bin/python -m light_engine launchpad`. Mantén la terminal abierta;
Control+C detiene el servidor local.

1. Abre **Launchpad** y marca las luces arriba. **Ajustes** importa entradas de la cuenta Govee
   (pueden incluir grupos y equipos sin DIY), o permite añadir y editar
   nombre local, SKU e ID. Importar conserva las ediciones locales.
2. Pulsa **Shift · Editar** y un pad, o mantén Shift al tocarlo. Escribe
   un nombre (por ejemplo, Flashing B) y elige un único DIY para el pad. Guardar no
   dispara el efecto. Actualizar DIY consulta de nuevo los catálogos.
3. Toca el pad o usa las filas **1234 / QWER / ASDF / ZXCV** con la ventana
   activa. Cada fila sigue el orden Ambiente, Groove, Build, Drop.
   El pad envía el mismo DIY a todas las luces marcadas en ese momento.
   El indicador confirma la respuesta de la API, no el estado físico.

Los nombres y efectos se guardan en `data/launchpad.json`. La selección de
luces empieza vacía al recargar. Usa una ventana a la vez. Los comandos pasan
por la nube Govee en paralelo (hasta 16 luces a la vez). La latencia puede
variar entre dispositivos. Home sincroniza el envío. La respuesta física
puede llegar después del beat. Launchpad dispara de inmediato.

### Snapshots por nombre

En Govee Home guarda un snapshot con el mismo nombre exacto en cada luz.
En Shift + pad selecciona **Snapshot por nombre** y elige el nombre una vez.
El filtro de catálogo no cambia los destinos. El editor muestra la cobertura
de las luces marcadas (o de todas si no hay selección). El pad guarda solo
el nombre y resuelve el ID de cada dispositivo antes del envío en paralelo.
Si falta el nombre o está duplicado, omite esa luz y avisa. Tras editar
snapshots en Govee Home, abre el editor de snapshots y pulsa **Actualizar**.

### Light Studio — escucha y ambientación

Abre `python -m light_engine launchpad` y elige **Light Studio** en la barra lateral. No necesitas Rekordbox ni una conexión Ableton Link.

- Selecciona una luz para consultar sus capacidades; puedes aplicar color/brillo, gradientes por segmentos, escenas nativas, DIY, snapshots o modos musicales cuando Govee los anuncie.
- Music Mode utiliza la reacción sonora nativa del dispositivo. Selecciona el modo, sensibilidad y color si el dispositivo ofrece esos parámetros.
- Guarda una configuración por dispositivo en una zona (Ambiental, Dinámica, Decorativa o una personalizada). Guardar no activa las luces. Activa una zona o todas para combinar sus comportamientos. Una luz puede estar en una sola zona a la vez.
- Las zonas se guardan en el archivo local existente `data/launchpad.json` y se validan de nuevo al aplicar. Los comandos se envían en paralelo entre dispositivos, respetando el orden dentro de cada luz. No se confirma el estado físico.
- Al enviar controles de Light Studio se cancela una entrada DJ pendiente para evitar que sobrescriba la configuración; si un envío DJ ya está en curso, espera a que termine.

Los modos disponibles dependen de la API oficial y de cada modelo. En particular, los DIY nativos se crean en Govee Home y se consultan y activan desde Syncronia; Custom permite guardar tus propias configuraciones locales. El cambio de referencia entre BPM y micrófono es manual; no se implementa detección automática de beats demasiado próximos.
