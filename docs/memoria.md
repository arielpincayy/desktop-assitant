# Memoria de ULU

Dos cosas independientes: la transcripción en Markdown de cada sesión y la memoria
A-MEM (arXiv 2502.12110) en Postgres. Sin cola ni worker.

## Transcripciones

- Código: `agent/conversation.py` (`Conversation.ask`).
- Carpeta: `memory/sessions/` (cambia la raíz con `MEMORY_DIR`; en Docker debe
  ser un volumen). El contenido no se versiona.
- Archivo: `AAAA-MM-DD_HH-MM-SS_<canal>_<session_id>.md`, creado con el primer
  mensaje (las sesiones vacías no dejan archivo).
- Nueva sesión (`/chat/new` o `/new_session`): `session_id` y archivo nuevos.
- Se guarda solo el texto del usuario y la respuesta de ULU; no tool calls.
  Las respuestas de tools en segundo plano también pasan por `ask` y se registran.
- Si no se puede escribir, se loguea en stderr y la respuesta se entrega igual.

Formato:

```markdown
# Sesión telegram · 2026-12-17 10:00:00

session_id: <id>

---

### Usuario · 10:00:05

texto

### ULU

respuesta

---
```

## Memoria A-MEM

- Código: `agent/memory.py` (lógica), `db/memory.py` (tabla `facts`, pgvector).
- Antes de responder, `recall` busca las 10 notas más parecidas y sus enlaces y las
  antepone al mensaje como datos, no instrucciones. Cada nota entra una vez por sesión.
  Límite de 10 s.
- Después de responder, `remember` corre en segundo plano: keywords, tags y
  descripción (LLM), embedding, enlaces y evolución de las vecinas (LLM). Son 2
  llamadas al LLM por mensaje.
- Si fallan Ollama, Postgres o el LLM, se avisa en stderr y ULU responde sin memoria.
  Cerrar el proceso puede perder la nota que se estaba guardando (queda en el `.md`).
- Embeddings: `CONFIG.EMBED_MODEL` (768 dimensiones). Cambiar de modelo obliga a
  re-vectorizar la tabla.
- No hay borrado de notas; para quitar una: `DELETE FROM facts WHERE id = …`.
- Los recordatorios con `action='agent'` no usan memoria.

Requisitos: imagen `pgvector/pgvector:pg17` (en `docker-compose.yml`) y
`ollama pull embeddinggemma`.
