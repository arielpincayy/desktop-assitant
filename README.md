# Mascota virtual para COSMIC

Prototipo en Python GTK3 + WebKitGTK 4.1. El personaje y su animación siguen en
HTML/CSS/JavaScript; `gtk-layer-shell` crea una superficie Wayland anclada,
transparente y sin barra de título.

## Ejecutar

```sh
./scripts/mostrar-mascota.sh
```

Para pasar un mensaje propio, usa `--mensaje`:

```sh
./scripts/mostrar-mascota.sh --mensaje "¡Hola, Ariel! Ya es hora de una pausa ☕"
```

Cada ejecución muestra el fantasmita azul, que salta y dice el mensaje. Se queda
visible hasta pulsar el botón ×. El resto de la superficie deja pasar los clics.
Sin argumento, muestra «¡Hola caracola! 👋».

## Ventana de recordatorios

Ventana normal GTK + WebKit (`ui/recordatorios.py`, UI en `assets/recordatorios/`) para
listar, crear, editar, completar y borrar recordatorios. Requiere la API en marcha
(`REMINDERS_API_URL`, por defecto `http://localhost:8001`).

```sh
./scripts/mostrar-recordatorios.sh
```

## Un equipo o con servidor

API, agente, bot de Telegram, Postgres, Redis, SearXNG y Ollama corren en contenedores
(`docker-compose.yml`). En tu PC quedan las tools (worker de Celery), la ventana, la
mascota y el aviso de recordatorios. Dónde están los contenedores lo decide `ULU_SERVER`
en el `.env` del PC:

- `localhost` (por defecto): todo en este equipo.
- IP, `usuario@ip` o alias SSH: en ese servidor. El PC abre un túnel SSH (clave sin
  contraseña interactiva) que reenvía 8001, 5434, 6380 y 8888, así que la configuración
  sigue apuntando a `localhost`. La API y Redis no tienen autenticación: no publiques
  esos puertos en otra interfaz.

Para cambiar de modo, edita la variable y ejecuta `./scripts/reiniciar-ulu.sh`. Cada
equipo tiene su propia base de datos: cambiar la variable no copia nada.

Primera instalación, con el `.env` listo (ver `.env.example`):

```sh
./scripts/instalar-ulu.sh   # lanzador, autostart y línea de cron
./scripts/reiniciar-ulu.sh  # construye y arranca (descarga embeddinggemma la primera vez)
```

### Preparar el servidor

1. En el PC, con el bot y la API parados (`docker compose stop api telegram`), vuelca la base:
   `docker compose exec -T db pg_dump -U reminders -Fc reminders > ulu.dump`
   (usa tu `POSTGRES_USER` y `POSTGRES_DB` si los cambiaste).
2. Copia el repo, `.env` (`chmod 600`) y `ulu.dump` al servidor. Allí:

   ```sh
   docker compose up -d --wait db
   docker compose exec -T db pg_restore -U reminders -d reminders --clean --if-exists < ulu.dump
   docker compose up -d --build
   docker compose exec ollama ollama pull embeddinggemma
   ```

3. En el PC: `ULU_SERVER=usuario@ip` y `./scripts/reiniciar-ulu.sh`.

Los cambios de código del servidor se aplican allí con `docker compose up -d --build`.
Con el PC apagado siguen funcionando el chat de Telegram, la memoria, los recordatorios
(consultar y editar) y la búsqueda web; las tools del PC avisan que no está conectado.

## Reiniciar tras cambios

`./scripts/reiniciar-ulu.sh` reinicia el worker de Celery y, en modo local, reconstruye y
reinicia los contenedores sin borrar los volúmenes. Cierra y reabre la ventana de
recordatorios para cargar cambios de UI.

## Cronjobs

`./scripts/instalar-ulu.sh` añade al `crontab` del usuario una línea (marcada
`# ulu-reminder`) que ejecuta `recordar.py` cada minuto. Muestra la mascota con los
recordatorios vencidos, incluidos los que se perdieron con el PC apagado; un recurrente
perdido varias veces se anuncia una sola vez. Si hay varios, las mascotas salen una tras otra, al cerrar la anterior. Sin sesión gráfica no marca nada. El log
está en `~/.local/state/ulu/recordar.log`. Los avisos de Telegram también salen del PC,
así que con él apagado llegan al encenderlo.

Los recordatorios de «una vez» pasan a `announced` al anunciarse: salen de la lista
principal (sección «Anunciados») y se borran de la DB 5 días después, al crear el
siguiente recordatorio.

## Acciones de los recordatorios

Cada recordatorio tiene un campo `action`:

- `NULL` (sin acción): la mascota muestra el título y la descripción.
- `agent`: al dispararse, ULU usa el título y la descripción como instrucción, ejecuta
  la acción con sus herramientas y muestra la respuesta.
- `command`: el comando guardado en la tabla `comandos` se ejecuta con `/bin/sh` al
  dispararse; la mascota muestra su salida (stdout y stderr). Tiene un timeout de 30 s.

Puedes elegir la acción en la ventana de recordatorios o pedírselo a ULU por chat.
Los comandos se ejecutan con los permisos del usuario y sin confirmación; se usa el
entorno de cron, así que emplea rutas absolutas si el comando no está en `PATH`.
La API escucha solo en `localhost`: no la expongas fuera de la máquina. El agente solo
crea recordatorios con `action='command'` cuando el usuario lo pide explícitamente.

La columna `action` se añade a las bases existentes al arrancar la API
(`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`), así que reinicia `main.py` tras actualizar.

## Agente de ejemplo

El directorio `agent/` contiene un agente pequeño con Google ADK y LiteLLM. Lee
`AGENT_API_KEY` desde `.env` y responde una pregunta fija declarada en
`agent/main.py`.

1. Copia `.env.example` a `.env` y coloca tu API key de TokenHarbor en
   `AGENT_API_KEY`.
2. Instala dependencias dentro del entorno virtual del proyecto:

   ```sh
   .venv/bin/python -m pip install google-adk litellm python-dotenv
   ```

3. Ejecuta el agente:

   ```sh
   .venv/bin/python -m agent.main
   ```

El modelo del agente se elige con `MODEL` en `CONFIG.py`: `openai/<modelo>`
usa la API compatible con OpenAI (`OPENAI_API_KEY` y `OPENAI_BASE_URL`) y
`gemini/<modelo>` usa la API de Gemini (`GEMINI_API_KEY` o `GOOGLE_API_KEY`).

## Memoria

ULU recuerda entre conversaciones (ver `docs/memoria.md`). Usa el servicio `ollama` con el
modelo de embeddings `embeddinggemma`.

## API de recordatorios

La API (servicio `api`, `http://localhost:8001`) crea las tablas con SQLAlchemy al
iniciar. Postgres usa el volumen `pg_data` y la red interna `172.31.255.240/28`. Define
`POSTGRES_PASSWORD` en `.env` (ver `.env.example`).

```sh
docker compose logs -f api telegram
curl http://localhost:8001/health
```

`main.py` también expone `POST /chat` (`{"message": "..."}` → `{"reply": "..."}`):
es el chat con ULU que abre el botón «Hablar con ULU» del formulario de la ventana
de recordatorios. ULU usa libremente las tools de `agent/tools.py`.

### Imágenes

En el chat del escritorio adjunta una imagen con 📎 o pégala con Ctrl+V; en
Telegram envía una foto (o la imagen como archivo), con o sin texto. Se admite
una imagen JPEG, PNG, WebP o GIF de hasta 5 MB por mensaje. `POST /chat` la
recibe en `image` como data URL (`data:image/png;base64,...`).

La imagen se envía al proveedor de `MODEL` (`CONFIG.py`), que tiene que aceptar
imágenes. No se guarda en Postgres: ULU la tiene presente hasta abrir una sesión
nueva y en la transcripción queda como `[imagen]`.

### Archivos desde ULU

La instrucción del agente incluye la ruta absoluta del proyecto, y tres tools
trabajan sobre el disco con los permisos del usuario:

- `list_dir(directory)`: lista archivos y carpetas (tipo y tamaño). Rutas relativas
  se resuelven contra el proyecto.
- `read_file(path)`: devuelve el contenido de un archivo de texto (máx. 100 000
  caracteres).
- `edit_file(path, old, new, replace_all)`: reemplaza un fragmento exacto de texto y
  devuelve cuántas veces lo cambió. No crea archivos.
- `create_file(path, content)`: crea un archivo nuevo de cualquier extensión; la carpeta
  debe existir y no sobrescribe.
- `copy_path(src, dst)` y `move_path(src, dst)`: copian o mueven archivos y carpetas;
  si `dst` es una carpeta, operan dentro de ella.
- `delete_path(path, confirm)`: borra archivo o carpeta con su contenido; exige
  `confirm=True`.
- `compress_path(source, destination)`: comprime en `.zip` o `.tar.gz` según la
  extensión del destino.
- `send_file(path)`: envía un archivo existente al usuario. En el chat del escritorio
  aparece como enlace que lo abre con su aplicación; si Telegram está configurado,
  también llega como documento (máximo 50 MB).

Ninguna sobrescribe un destino existente. `edit_file` y el resto comprueban que el
archivo o la carpeta sea escribible por tu usuario: si requiere sudo, responden con un
error y no tocan nada. `delete_path` se niega a borrar el proyecto o una carpeta que lo
contenga. Como el contenido leído acaba en el prompt del modelo, evita pedirle que abra
`.env` u otros archivos con secretos.

### OpenCode desde ULU

La tool `ask_opencode` delega una tarea al CLI de OpenCode (`opencode run`) y
devuelve su respuesta final. Sin `session_id` empieza una sesión nueva; con el
`session_id` devuelto continúa la misma conversación. Trabaja sobre este repo o el
`directory` indicado y usa `--auto`, así que puede editar archivos y ejecutar
comandos sin confirmación. El modelo es el configurado en OpenCode; se puede forzar
por llamada con `model` (`provider/model`). Timeout: 30 min (`TOOL_TIMEOUT`, igual para todas las tools).

Requiere el CLI `opencode` en el `PATH` o `OPENCODE_BIN` con la ruta al ejecutable
(útil al abrir ULU desde el lanzador de escritorio).

### Codex desde ULU

La tool `ask_codex` delega una tarea al CLI de Codex (`codex exec`) y devuelve su
respuesta final. Sin `session_id` empieza una sesión nueva; con el `session_id`
devuelto (el `thread_id` de Codex) continúa la misma conversación
(`codex exec resume`). Trabaja sobre este repo o el `directory` indicado y usa
`--dangerously-bypass-approvals-and-sandbox`, así que puede editar archivos y
ejecutar comandos sin confirmación. El modelo es el configurado en Codex; se puede
forzar por llamada con `model`. Timeout: 30 min (`TOOL_TIMEOUT`, igual para todas las tools).

Requiere el CLI `codex` en el `PATH` o `CODEX_BIN` con la ruta al ejecutable
(útil al abrir ULU desde el lanzador de escritorio).

### Claude desde ULU

La tool `ask_claude` delega una tarea al CLI de Claude Code (`claude -p`) y
devuelve su respuesta final. Sin `session_id` empieza una sesión nueva; con el
`session_id` devuelto continúa la misma conversación (`--resume`). Trabaja sobre
este repo o el `directory` indicado y usa `--dangerously-skip-permissions`, así que
puede editar archivos y ejecutar comandos sin confirmación. El modelo es el
configurado en Claude Code; se puede forzar por llamada con `model`. Timeout: 30 min (`TOOL_TIMEOUT`, igual para todas las tools).

Requiere el CLI `claude` en el `PATH` o `CLAUDE_BIN` con la ruta al ejecutable
(útil al abrir ULU desde el lanzador de escritorio).

### Tareas en segundo plano (Celery)

Las tools que tocan el PC (archivos, CLIs, scripts) pasan por un worker de Celery que corre
en el PC, con un límite de 30 min (`TOOL_TIMEOUT` en `agent/tools.py`). Las de
recordatorios, búsqueda web y registro de tools corren junto al agente
(`SERVER_TOOLS`). Si una tarea tarda más de `TOOL_BACKGROUND_AFTER` segundos (10 por
defecto), el agente avisa de que quedó en segundo plano y el resultado se entrega al chat
que la inició: Telegram responde en el mismo chat y el escritorio lo muestra al abrirse
(o mientras está abierto, con polling cada 4 s).

- Worker: `./scripts/ulu-worker.sh` (pool de hilos, concurrencia 4). `./scripts/ulu-api.sh`
  lo arranca solo; el log está en `~/.local/state/ulu/worker.log`.
- Sin worker o sin Redis, esas tools no se ejecutan y ULU avisa que el PC no está
  conectado.
- Las sesiones de OpenCode, Codex y Claude se guardan por canal: el escritorio
  y Telegram no se pisan la conversación.
- `GET /chat/updates` entrega a la interfaz las respuestas pendientes.

Variables en `.env`: `REDIS_URL` (por defecto `redis://localhost:6380/0`)
y `TOOL_BACKGROUND_AFTER` (10).

Python puede consultar o administrar recordatorios por HTTP:

```python
import requests

response = requests.get(
    "http://localhost:8001/reminders",
    params={"user_id": "usuario", "status": "pending"},
)
print(response.json())
```

La API ofrece `GET /reminders`, `GET /reminders/{id}`, `POST /reminders`,
`PATCH /reminders/{id}` y `DELETE /reminders/{id}`. La documentación interactiva
está en `http://localhost:8001/docs`. Para borrar la base y el volumen:

```sh
docker compose down -v
```

## Telegram

Chat con ULU desde el móvil sin abrir puertos: el bot usa long polling. También
reenvía a tu chat los recordatorios que anuncia la mascota.

1. Habla con @BotFather en Telegram, crea un bot con `/newbot` y copia el token.
2. Define en `.env` `TELEGRAM_BOT_TOKEN` y `TELEGRAM_ALLOWED_USER_ID`, y protege
   el archivo con `chmod 600 .env` (contiene el token). Para obtener tu id, deja
   el id vacío, arranca el bot y mándale cualquier mensaje: responderá con tu id.
   Luego ponlo y reinicia el bot.
3. Arráncalo: es el servicio `telegram` de `docker compose` (lo levanta
   `./scripts/reiniciar-ulu.sh`). Sin token queda inactivo. Log:

   ```sh
   docker compose logs -f telegram
   ```

El bot ignora los mensajes de cualquier otro usuario. Tras cada arranque queda
bloqueado: envía `/clave <contraseña>` para usarlo; el mensaje se borra del chat.
`/salir` vuelve a bloquear el acceso, pero conserva la conversación; usa
`/new_session` para cerrarla e iniciar otra. La clave vive en
Postgres (tabla `ulu`, scrypt con sal) y por defecto es `ulu`: cámbiala desde la
ventana de recordatorios con el botón 🔑 *Clave de Telegram*. Usa una clave única:
viaja por Telegram y puede verse en una notificación antes de que el bot la borre.

Un error 409 en el log significa que hay otra instancia (por ejemplo, el PC y el
servidor a la vez) o un webhook.

Con el bot configurado, los recordatorios se envían también a tu chat; pulsa
`/start` al menos una vez para que Telegram permita escribirte. No lo compartas:
tiene las mismas herramientas que ULU, incluidas `ask_opencode` (`--auto`),
`ask_codex` (sin sandbox), `ask_claude` (sin confirmaciones) y los recordatorios
con `action=command`, que ejecutan código en tu PC con tus permisos.

## Memoria

Cada mensaje y su respuesta se guardan en Postgres (tabla `messages`).
**Nueva sesión** (escritorio) o `/new_session` (Telegram) abre una sesión nueva.
Aparte, la memoria a largo plazo guarda hechos y los recupera en cada mensaje.
Detalles en [`docs/memoria.md`](docs/memoria.md).

## Requisitos

- Pop!_OS con COSMIC y sesión Wayland.
- Sesión gráfica activa.
- Python 3, PyGObject, GTK 3, WebKitGTK 4.1 y GTK Layer Shell.

En Ubuntu/Pop!_OS 24.04 instala los bindings con:

```sh
sudo apt install gir1.2-gtklayershell-0.1 gir1.2-webkit2-4.1 python3-gi-cairo
```

Al iniciar, la app comprueba que la sesión sea Wayland y que el compositor
anuncie `wlr-layer-shell`; si no, termina con un mensaje en la terminal en vez
de abrir una ventana normal decorada.

## Archivos

- `ui/mascota.py`: ventana transparente, topmost, no enfocada y pasante a clics.
- `assets/mascota.html`: globo y ciclo de animación.
- `assets/fantasmita.svg`: personaje vectorial azul.
- `scripts/mostrar-mascota.sh`: comando de lanzamiento.
