# Memoria de ULU

Cada par mensaje → respuesta se anexa al Markdown de la sesión actual. Sin
resumidor, cola ni worker.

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

No hay recuperación ni inyección de memoria en el prompt.
