# Memoria de ULU

Dos cosas en el mismo Postgres: la transcripción de las conversaciones (tabla
`messages`) y la memoria A-MEM (arXiv 2502.12110, tabla `facts`). Sin cola ni worker.

## Transcripciones

- Código: `agent/conversation.py` (`Conversation.ask`) y `db/memory.py`.
- Una fila por intercambio: `session_id`, `source`, `time`, `user_text`, `reply`.
- Nueva sesión (`/chat/new` o `/new_session`): `session_id` nuevo.
- Se guarda solo el texto del usuario y la respuesta de ULU; no tool calls.
  Las respuestas de tools en segundo plano también pasan por `ask` y se registran.
- Si Postgres falla, el intercambio se añade a `~/.local/state/ulu/pendientes.jsonl`
  y la respuesta se entrega igual. Ese archivo
  no se importa solo.
- Para leer una sesión:
  `SELECT time, user_text, reply FROM messages WHERE session_id = '…' ORDER BY id;`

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
  Cerrar el proceso puede perder la nota que se estaba guardando (queda en `messages`).
- Cada hecho apunta a su mensaje (`message_id`) y repite su `session_id` y `time`.
  En los hechos antiguos el mensaje se dedujo por coincidencia de texto u hora.
- Citas: `get_conversation(fact_ids, request, context)`, solo cuando ULU la pide.
  Lee los mensajes de esos hechos (y de los que reemplazaron), los parte en oraciones
  y líneas numeradas y una llamada al LLM elige números. El código corta el texto y
  sustituye las marcas `[[citaN]]` de la respuesta (`insert_quotes`); las que ULU
  omita van al final. El texto es exacto; qué fragmento se elige lo decide el LLM.
  La memoria a largo plazo recibe la respuesta sin las citas. No busca texto: a un
  intercambio sin hechos no se llega por aquí.
- Embeddings: `CONFIG.EMBED_MODEL` (768 dimensiones). Cambiar de modelo obliga a
  re-vectorizar la tabla.
- Olvidar: «olvida X» usa `find_memories` y `forget_memories`, con confirmación.
  Borra la nota y sus versiones anteriores, y ese turno no se memoriza. No toca
  las conversaciones (`messages`), los backups, el historial de la sesión abierta
  (`/new_session` lo limpia) ni lo que la evolución haya copiado a la descripción
  o tags de otras notas.
- Los recordatorios con `action='agent'` no usan memoria.

Requisitos: los servicios `db` (pgvector) y `ollama` de `docker-compose.yml`, con el modelo
`embeddinggemma` descargado. `pendientes.jsonl` queda en el volumen `app_state`.
