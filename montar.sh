# Gera o Stream Hub e o instalador:  bash montar.sh
# PYTHON aponta para um Python com requirements.txt instalado. Os perfis em
# programa/StreamHub/dados são preservados e nunca entram no instalador.
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python}"
R="$(pwd -W)"
B="$R/build"
mkdir -p "$B"
if [ -d programa/StreamHub/dados ]; then
  rm -rf "$B/dados-guardados"; mkdir -p "$B/dados-guardados"
  cp -r programa/StreamHub/dados/*.json "$B/dados-guardados/"
  [ -d programa/StreamHub/dados/imagens ] && cp -r programa/StreamHub/dados/imagens "$B/dados-guardados/"
fi
"$PY" prototipo/info_exe.py "$B"
# leitor de temperatura (C#, compilador que já vem no Windows)
"$(cygpath -u "$WINDIR")/Microsoft.NET/Framework64/v4.0.30319/csc.exe" -nologo -platform:x64 -target:winexe -optimize+ -codepage:65001 \
  -out:"$(cygpath -w "$B/StreamHubTemp.exe")" "$(cygpath -w "$R/sensor/StreamHubTemp.cs")"
"$B/StreamHubTemp.exe" testar
"$PY" -m PyInstaller --noconfirm --clean --noupx --windowed --version-file "$B/StreamHub.versao" --name StreamHub --icon "$R/prototipo/deck.ico" \
  --hidden-import _cffi_backend --paths "$R/prototipo" --paths "$R/d6-teste" --add-data "$R/prototipo/index.html;." \
  --add-data "$R/prototipo/tokens.css;." --add-data "$R/prototipo/letras;letras" \
  --add-data "$R/prototipo/assistente.html;." --add-data "$R/prototipo/versao.json;." \
  --add-data "$B/StreamHubTemp.exe;." --add-data "$R/prototipo/deck.ico;." --distpath "$R/programa" --workpath "$B/app" --specpath "$B/app" --log-level ERROR prototipo/app.py
cp -r prototipo/icones programa/StreamHub/
# o pacote do instalador é feito antes de devolver os perfis: nada pessoal vai nele
"$PY" -c "
import zipfile,pathlib,sys
raiz=pathlib.Path('programa/StreamHub')
with zipfile.ZipFile(sys.argv[1],'w',zipfile.ZIP_DEFLATED) as z:
    for a in raiz.rglob('*'):
        r=a.relative_to(raiz)
        if a.is_file() and r.parts[0]!='dados': z.write(a,r.as_posix())
" "$B/app.zip"
if [ -d "$B/dados-guardados" ]; then
  mkdir -p programa/StreamHub/dados; cp -r "$B/dados-guardados"/. programa/StreamHub/dados/
fi
"$PY" -m PyInstaller --noconfirm --clean --noupx --onefile --windowed --version-file "$B/StreamHub-Instalar.versao" --name StreamHub-Instalar --icon "$R/prototipo/deck.ico" \
  --add-data "$B/app.zip;." --add-data "$R/prototipo/deck.ico;." --add-data "$R/prototipo/termos.txt;." \
  --add-data "$R/prototipo/versao.json;." --add-data "$R/prototipo/icones/CREDITOS.md;." \
  --distpath "$R/instalador" --workpath "$B/inst" --specpath "$B/inst" --log-level ERROR prototipo/instalador.py
ls -lh instalador
