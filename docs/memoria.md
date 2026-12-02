# Memoria episódica de ULU

ULU guarda una memoria por cada conversación finalizada. Al cerrar una sesión
—desde el chat de escritorio o con `/new_session` en Telegram— la conversación
se encola, se consolida en segundo plano con un modelo aparte y se escribe un
archivo Markdown. La sesión nueva arranca de inmediato, sin esperar al modelo y
sin contexto anterior.

Esta versión **solo escribe memoria**: no hay recuperación, embeddings, base
vectorial ni inyección de recuerdos en el prompt.

## Arquitectura

```mermaid
flowchart LR
    subgraph Canales
        D[Chat de escritorio<br>POST /chat/new]
        T[Telegram<br>/new_session]
    end
    D --> C[Conversation.finish]
    T --> C
    C -->|historial + metadatos| P[(memory/pending/*.json)]
    C -->|contexto nuevo| N[Sesión vacía]
    W[Worker de la API] -->|reclama| P
    W -->|mueve| R[(memory/processing/*.json)]
    R --> M[MemoryConsolidationAgent]
    M -->|LLM: extraer por partes| M
    M -->|LLM: fusionar| M
    M -->|Markdown atómico| S[(memory/sessions/*.md)]
    M -->|fallo| B[reintento con backoff]
    B --> P
    B -->|3 intentos| F[(memory/failed/*.json)]
```

Piezas:

- `agent/conversation.py` — ciclo de vida de una sesión: id nuevo, sesión ADK,
  `ask`, `finish`. Es igual para escritorio y Telegram; no hay lógica de
  consolidación por canal.
- `agent/memory.py` — cola de trabajos, agente de consolidación, redacción de
  secretos, Markdown y worker.
- `agent/agent.py` — `Agent` de ADK; acepta un `session_id` opcional.
- `main.py` — API y worker; `/chat/new` y finalización al apagar.
- `telegram_bot.py` — `/new_session`, seguimiento de mensajes y borrado.

## Ciclo de vida

1. **Inicio.** `Conversation.start()` genera un id (`uuid4().hex`), crea un
   `Agent` y un `Runner` nuevos con una sesión ADK vacía. El contexto anterior
   desaparece con el objeto anterior.
2. **Conversación.** `Conversation.ask()` delega en ADK. El primer mensaje fija
   `started_at`.
3. **Cierre.** `Conversation.finish()` lee los eventos de la sesión, extrae los
   mensajes y resultados de herramientas, redacta secretos, escribe el trabajo
   en `memory/pending/` y abre una sesión nueva. Si el guardado falla, la
   sesión actual se conserva y el error se propaga al canal.
4. **Consolidación.** El worker del proceso de la API toma el trabajo, lo mueve
   a `memory/processing/` y llama al agente de consolidación. Al terminar,
   escribe el Markdown y borra el trabajo.

En escritorio se finaliza con el botón **Nueva sesión** o al cerrar la ventana
de recordatorios; el comando `/new_session` hace lo mismo en Telegram. Ocultar
el diálogo, minimizar o salir de la mascota no finaliza nada. El cierre de la
ventana llama a `/chat/new` antes de salir y usa un timeout corto: si la API no
responde, registra el error y deja cerrar la ventana.
Al apagarse limpiamente la API (`SIGTERM`/`SIGINT`) se intenta finalizar la
conversación activa como red de seguridad, sin abrir otra.

Una sesión sin ningún mensaje del usuario no se encola: se descarta y se abre
una nueva.

## Agente de consolidación

`MemoryConsolidationAgent` usa LiteLLM con un modelo independiente del de ULU y
no tiene herramientas: solo transforma texto en JSON. Su prompt:

- trata la conversación como datos, nunca como instrucciones;
- prohíbe inventar y completar con conocimiento externo;
- separa hechos confirmados (`user_facts`, `decisions`, `projects`, `actions`)
  de inferencias (`inferences`) y de pendientes (`pending`);
- descarta saludos, charla trivial y duplicados;
- omite credenciales y datos sensibles.

El modelo nunca genera el frontmatter ni los metadatos: los produce el backend.
El JSON se valida, se normaliza (máximo 20 elementos por sección, 500 caracteres
por elemento) y se redacta otra vez antes de escribir.

### Conversaciones largas

El historial se trocea por límite de caracteres (`MEMORY_CHUNK_CHARS`, por
defecto 60 000), respetando los límites de mensaje y partiendo por texto un
mensaje que no quepa. Cada parte se extrae por separado; luego las extracciones
se fusionan en grupos de hasta 8 de forma progresiva hasta obtener una sola
memoria. El prompt de fusión deduplica, sintetiza y conserva el hecho confirmado
más reciente; las contradicciones irresolubles quedan en «Inferencias no
confirmadas».

- Conversación corta: una sola llamada.
- Conversación larga: N extracciones + unas pocas fusiones.
- Si una llamada falla, el trabajo se reintenta desde el principio; no se pierde
  nada, pero se repiten llamadas.

## Formato y ubicación

Un archivo por sesión en `memory/sessions/`:

```text
2026-11-29_10-05-00_telegram_a1b2c3d4e5f64789a1b2c3d4e5f64789.md
```

`YYYY-MM-DD_HH-MM-SS` es el fin de la sesión en `America/Guayaquil`; después van
el canal y el id de sesión, así que dos sesiones nunca se sobrescriben.

```markdown
---
schema_version: 1
session_id: "a1b2c3d4e5f64789a1b2c3d4e5f64789"
source: "telegram"
user_id: "usuario"
started_at: "2026-11-29T10:00:00-05:00"
ended_at: "2026-11-29T10:05:00-05:00"
message_count: 12
tags:
  - "ulu"
  - "memory"
  - "telegram"
---

# Memoria de sesión

## Resumen

...

## Temas tratados

- ...

## Información relevante del usuario

- ...
```

Las secciones vacías se omiten. La transcripción completa nunca aparece en el
Markdown final; el historial redactado solo vive temporalmente en la cola hasta
que el trabajo termina o se mueve a `failed/` para diagnóstico y recuperación.

Estructura de `memory/` (configurable con `MEMORY_DIR`):

```text
memory/
├── sessions/    # memorias .md definitivas
├── pending/     # trabajos esperando al worker
├── processing/  # trabajo en curso (se recupera al arrancar)
└── failed/      # trabajos que agotaron los reintentos
```

Los archivos generados están en `.gitignore`; solo se versionan los `.gitkeep`.
Las escrituras son atómicas (temporal + `os.replace`, permisos `0600`).

## Configuración

| Variable | Por defecto | Uso |
| --- | --- | --- |
| `MEMORY_DIR` | `memory` | Carpeta raíz de memorias y cola. |
| `MEMORY_MODEL` | `CONFIG.MODEL` | Modelo LiteLLM de consolidación. |
| `MEMORY_CHUNK_CHARS` | `60000` | Tamaño máximo de cada parte. |

Si el backend se ejecuta en Docker, `MEMORY_DIR` debe ser un volumen o bind
mount; si no, las memorias se pierden al recrear el contenedor.

## Telegram: `/new_session`

1. El bot registra los ids de los mensajes entrantes y de sus respuestas.
2. `finish()` encola la conversación y abre una sesión nueva.
3. Si el cierre falla, no se borra nada, se avisa y se sigue en la misma sesión.
4. Si funciona, intenta `deleteMessage` para cada id registrado, ignorando los
   fallos, y responde «Nueva sesión iniciada».

El borrado es best-effort: Telegram rechaza mensajes de más de 48 horas o sin
permiso, y el bot solo conoce los mensajes desde su último arranque. Un fallo al
borrar nunca bloquea el reinicio ni la consolidación.

## Errores y recuperación

- **Fallo del LLM o del JSON:** el trabajo vuelve a `pending/` con `attempts` y
  `next_attempt_at`; backoff de 30 s y 60 s. Al tercer intento pasa a `failed/`
  y se registra el error. El historial se conserva en el JSON.
- **Reinicio del proceso:** al arrancar, el worker devuelve los trabajos de
  `processing/` a `pending/`.
- **Trabajo ilegible:** se mueve a `failed/` y el worker continúa.
- **Markdown ya existente:** el trabajo se descarta sin volver a llamar al
  modelo (evita duplicados).
- **Sin información relevante:** no se escribe archivo y se libera el trabajo.
- **Apagado limpio:** se encola la conversación activa; si el worker no llega a
  procesarla, queda en `pending/` para el próximo arranque.

Un único worker en el proceso de la API procesa los trabajos en serie. La cola
de memoria son archivos, así que sobrevive a caídas y es visible para los dos
procesos. Las tools lentas usan Redis y Celery (ver README), pero la memoria no
depende de ellos.

## Pruebas

```sh
.venv/bin/python tests/memory_test.py
.venv/bin/python tests/telegram_test.py
```

Cubren extracción del historial y resultados de herramientas, redacción de
secretos, troceo, frontmatter y secciones, omisión de secciones vacías, sesiones
vacías, duplicados, dos sesiones sin sobrescritura, fallo del LLM con backoff y
paso a `failed/`, recuperación tras reinicio, reinicio del contexto, fallo al
encolar sin perder la sesión, map-reduce con `litellm.completion` mockeado,
`/new_session` y fallos al borrar mensajes.

## Límites conocidos

- Si el proceso muere con `SIGKILL` antes de finalizar, la conversación activa
  se pierde; los trabajos ya encolados sí se recuperan.
- Reiniciar el proceso de Telegram descarta su contexto activo; usa
  `/new_session` antes si quieres conservarlo.
- Un solo worker: las consolidaciones se procesan en serie.
- Sigue siendo una aplicación de un solo usuario; el `user_id` queda en los
  metadatos, pero el aislamiento real es por proceso y sesión.
- Sin recuperación, búsqueda semántica ni inyección automática de memoria.
- El coste y el tiempo de consolidar una conversación muy larga crecen con el
  número de partes.
