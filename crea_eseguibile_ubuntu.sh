#!/usr/bin/env bash
# =============================================================================
# Crea l'eseguibile "AtlanteCeleste" per Ubuntu (da fare UNA sola volta).
# L'eseguibile finale funziona senza Python, senza JupyterLab e senza pacchetti.
#
# Uso: metti questo file nella stessa cartella di atlante_celeste.py, poi nel terminale:
#     cd <cartella con i due file>
#     bash crea_eseguibile_ubuntu.sh
# =============================================================================
set -e
cd "$(dirname "$(readlink -f "$0")")"

if [ ! -f atlante_celeste.py ] || [ ! -f openngc_compatto.csv ]; then
    echo "ERRORE: atlante_celeste.py e openngc_compatto.csv devono essere in questa cartella ($(pwd))."
    exit 1
fi

echo "=== 1/4  Strumenti di sistema (chiede la password) ==="
sudo apt update
sudo apt install -y python3-venv python3-tk

echo "=== 2/4  Ambiente Python temporaneo per la compilazione ==="
# l'ambiente viene riusato se esiste già (ricompilazioni molto più rapide)
[ -d .venv-build ] || python3 -m venv .venv-build
source .venv-build/bin/activate
python -m pip install --upgrade pip
python -m pip install numpy astropy pillow pyinstaller

echo "=== 3/4  Creazione dell'eseguibile (qualche minuto) ==="
pyinstaller --noconfirm --clean --onefile --windowed \
    --name AtlanteCeleste \
    --add-data "openngc_compatto.csv:." \
    --collect-all astropy \
    --collect-all erfa \
    --collect-data astropy_iers_data \
    --copy-metadata numpy \
    --copy-metadata astropy \
    --copy-metadata pyerfa \
    --copy-metadata astropy-iers-data \
    --copy-metadata packaging \
    --copy-metadata pyyaml \
    --copy-metadata pillow \
    --hidden-import PIL._tkinter_finder \
    --hidden-import PIL.ImageTk \
    atlante_celeste.py
deactivate

echo "=== Verifica dell'eseguibile (autotest) ==="
if ! ./dist/AtlanteCeleste --autotest > autotest.txt 2>&1; then
    cat autotest.txt
    echo
    echo "L'autotest è FALLITO: i dettagli sono in $(pwd)/autotest.txt"
    echo "L'eseguibile non è stato installato. Invia autotest.txt per la correzione."
    rm -rf build AtlanteCeleste.spec
    exit 1
fi
cat autotest.txt

echo "=== Prova dei servizi in rete per foto e cataloghi (diagnostica) ==="
./dist/AtlanteCeleste --diagnostica > diagnostica.txt 2>&1 || true
grep -E "^\[(ok|ERRORE)\]" diagnostica.txt || true
echo "(dettagli in $(pwd)/diagnostica.txt)"

echo "=== 4/4  Installazione nella home e icona nel menu ==="
DEST="$HOME/.local/bin"
mkdir -p "$DEST" "$HOME/.local/share/applications"
cp dist/AtlanteCeleste "$DEST/AtlanteCeleste"
chmod +x "$DEST/AtlanteCeleste"

cat > "$HOME/.local/share/applications/atlante-celeste.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Atlante Celeste
Comment=Oggetti del cielo profondo con foto, offline
Exec=$DEST/AtlanteCeleste
Icon=applications-science
Terminal=false
Categories=Science;Astronomy;Education;
EOF
chmod +x "$HOME/.local/share/applications/atlante-celeste.desktop"

# Copia anche sulla Scrivania (cartella Desktop o Scrivania, a seconda della lingua)
SCRIVANIA="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Scrivania")"
if [ -d "$SCRIVANIA" ]; then
    cp "$HOME/.local/share/applications/atlante-celeste.desktop" "$SCRIVANIA/"
    chmod +x "$SCRIVANIA/atlante-celeste.desktop"
    gio set "$SCRIVANIA/atlante-celeste.desktop" metadata::trusted true 2>/dev/null || true
fi

# Pulizia dei file della compilazione (l'eseguibile resta in dist/ e in ~/.local/bin)
rm -rf .venv-build build AtlanteCeleste.spec

echo
echo "FATTO."
echo "  Eseguibile:  $DEST/AtlanteCeleste   (copia anche in $(pwd)/dist/)"
echo "  Avvio:       cerca 'Atlante Celeste' nel menu delle applicazioni,"
echo "               oppure doppio clic sull'icona sulla Scrivania"
echo "               (la prima volta: tasto destro -> 'Consenti avvio')."
