#!/bin/sh
# Instala el lanzador "ULU" (menú de aplicaciones) con rutas de este checkout.
set -eu
dir="$(cd "$(dirname "$0")/.." && pwd)"
dest="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$dest"
cat > "$dest/ulu.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ULU
Comment=Recordatorios con ULU
Exec=$dir/scripts/mostrar-recordatorios.sh
Icon=$dir/assets/fantasmita.svg
Terminal=false
Categories=Utility;
StartupWMClass=ulu
EOF
update-desktop-database "$dest" 2>/dev/null || true
echo "Instalado: $dest/ulu.desktop"

# Al iniciar sesión: contenedores o túnel (según ULU_SERVER) y worker de las tools.
auto="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$auto"
rm -f "$auto/ulu-pendientes.desktop" "$auto/ulu-telegram.desktop"  # versión sin contenedores
cat > "$auto/ulu-servicios.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ULU servicios
Exec=$dir/scripts/ulu-api.sh
Terminal=false
EOF
echo "Instalado: $auto/ulu-servicios.desktop"

# Recordatorios: cada minuto se anuncian los vencidos, incluidos los perdidos.
state="${XDG_STATE_HOME:-$HOME/.local/state}/ulu"
mkdir -p "$state"
line="* * * * * cd '$dir' && .venv/bin/python recordar.py >>'$state/recordar.log' 2>&1 # ulu-reminder"
{ crontab -l 2>/dev/null | grep -v '# ulu-reminder$' || true; echo "$line"; } | crontab -
echo "Instalado en crontab: aviso de recordatorios"
