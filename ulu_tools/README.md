# ulu_tools/

Tools personalizadas de ULU. Cada tool es un script `.sh` en esta carpeta, registrado en la
base de datos (tabla `tools`) con un nombre y una descripción. ULU **no escribe ni revisa el
código**: supone que el script existe y usa la descripción para decidir cuándo ejecutarlo.

Puedes escribir el script tú o pedirle a Codex, Claude u OpenCode que lo haga.

## Requisitos del script

- Archivo `<nombre>.sh` **directamente** en `ulu_tools/` (sin subcarpetas). Solo letras, números,
  `_`, `-` y `.`. Puede llamar a Python, C o lo que sea, esté donde esté.
- Primera línea con shebang (`#!/usr/bin/env bash`) y permiso de ejecución: `chmod +x ulu_tools/<nombre>.sh`.
- **Entrada:** argumentos posicionales (`$1`, `$2`, …) y, opcionalmente, texto por stdin.
- **Salida:** el resultado por stdout (texto, Markdown o JSON). Los errores van a stderr.
  Código de salida `0` = éxito; cualquier otro = fallo (ULU recibe el stderr).
- **No interactivo:** no puede pedir datos al usuario.
- Se ejecuta con `ulu_tools/` como directorio actual, sin shell intermedio (los argumentos no se interpretan).
- Límites: 1800 s de ejecución; la salida que ULU recibe se recorta a 8000 caracteres.

## Registro

Desde la interfaz gráfica (botón **🧰 Tools**) o pidiéndoselo a ULU por chat o Telegram
(crear, editar y borrar). Se guarda:

| Campo | Qué poner |
|---|---|
| Nombre | Identificador corto: minúsculas, números, `_` o `-` (p. ej. `espacio_disco`). |
| Descripción | Qué hace, **qué argumentos recibe y en qué orden**, si usa stdin, qué devuelve y **en qué casos usarla**. ULU solo ve esto. |
| Script | Nombre del archivo `.sh` (p. ej. `espacio_disco.sh`). |

Borrar el registro no borra el script.

## Ejemplo

`ulu_tools/espacio_disco.sh`:

```bash
#!/usr/bin/env bash
# $1 = punto de montaje (por defecto /)
df -h "${1:-/}" | tail -1
```

Descripción: *Muestra el espacio usado y libre de un disco. Argumento 1 opcional: punto de
montaje (por defecto `/`). Devuelve una línea de `df -h`. Úsala cuando el usuario pregunte por
el espacio en disco.*
