APP_NAME = "agente_demo"
USER_ID = "usuario"
SESSION_ID = "sesion_demo"
MODEL = "openai/mimo-v2.6-flash:free"  # tiene que aceptar imágenes
# Imágenes que se pueden enviar por el chat (escritorio y Telegram).
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# Embeddings de la memoria (768 dimensiones, ver db/memory.py). Cambiarlo obliga a re-vectorizar.
EMBED_MODEL = "ollama/embeddinggemma"
