# Memoria de ULU

Dos cosas independientes: la transcripción en JSON de cada sesión y la memoria
A-MEM (arXiv 2502.12110) en Postgres. Sin cola ni worker.

## Transcripciones

- Código: `agent/conversation.py` (`Conversation.ask`).
- Carpeta: `memory/sessions/` (cambia la raíz con `MEMORY_DIR`; en Docker debe
  ser un volumen). El contenido no se versiona.
- Archivo: `AAAA-MM-DD_HH-MM-SS_<canal>_<session_id>.json`, creado con el primer
  mensaje (las sesiones vacías no dejan archivo).
- Nueva sesión (`/chat/new` o `/new_session`): `session_id` y archivo nuevos.
- Se guarda solo el texto del usuario y la respuesta de ULU; no tool calls.
  Las respuestas de tools en segundo plano también pasan por `ask` y se registran.
- Si no se puede escribir, se loguea en stderr y la respuesta se entrega igual.

Formato (UTF-8; se reescribe entero en cada mensaje):

```json
{
  "session_id": "<id>",
  "source": "telegram",
  "started": "2026-12-17T10:00:00-05:00",
  "messages": [
    {"time": "2026-12-17T10:00:05-05:00", "user": "texto", "ulu": "respuesta"}
  ]
}
```

## Memoria A-MEM

- Código: `agent/memory.py` (lógica), `db/memory.py` (tabla `facts`, pgvector).
- Antes de responder, `recall` busca las 10 notas más parecidas y sus enlaces y las
  antepone al mensaje como datos, no instrucciones. Cada nota entra una vez por sesión.
  Límite de 10 s.
- Después de responder, `remember` corre en segundo plano (como Mem0,
  arXiv 2504.19413): extrae de 0 a n hechos del intercambio, con los 5 anteriores
  como contexto, y para cada uno decide frente a sus 10 vecinas:
  `ADD` (se inserta), `UPDATE` (se inserta combinado y retira la anterior),
  `DELETE` (se inserta y retira la contradicha) o `NOOP` (nada). En la misma
  llamada enlaza y hace evolucionar a las vecinas. Cuesta 1 llamada al LLM por
  mensaje más 1 por hecho.
- Una nota retirada (`retired_at`, `replaced_by`) no se recupera, pero sigue en la
  tabla. Para deshacer un error del LLM:
  `UPDATE facts SET retired_at = NULL, replaced_by = NULL WHERE id = …`.
- Si fallan Ollama, Postgres o el LLM, se avisa en stderr y ULU responde sin memoria.
  Cerrar el proceso puede perder la nota que se estaba guardando (queda en el `.json`).
- Cada hecho lleva `session_id` y `time`, los del mensaje en el `.json` de la sesión.
  Los anteriores a esta columna se rellenaron por coincidencia de texto u hora.
- Palabras exactas: `get_conversation(fact_ids, context)`, solo cuando ULU la pide.
  Saca del `.json` el mensaje de cada hecho (y de los que reemplazó), no la sesión
  entera. No busca texto: a un intercambio sin hechos no se llega por aquí.
- Embeddings: `CONFIG.EMBED_MODEL` (768 dimensiones). Cambiar de modelo obliga a
  re-vectorizar la tabla.
- Olvidar: «olvida X» usa `find_memories` y `forget_memories`, con confirmación.
  Borra la nota y sus versiones anteriores, y ese turno no se memoriza. No toca
  las transcripciones `.json`, los backups, el historial de la sesión abierta
  (`/new_session` lo limpia) ni lo que la evolución haya copiado a la descripción
  o tags de otras notas.
- Los recordatorios con `action='agent'` no usan memoria.

Requisitos: imagen `pgvector/pgvector:pg17` (en `docker-compose.yml`) y
`ollama pull embeddinggemma`.
