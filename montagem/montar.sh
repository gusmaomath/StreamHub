# Gera o StreamHub e o instalador:  bash montagem/montar.sh
# PYTHON aponta para um Python com requirements.txt instalado. Os perfis em
# build/programa/StreamHub/dados são preservados e nunca entram no instalador.
set -e
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
R="$(pwd -W)"
B="$R/build"
mkdir -p "$B"
if [ -d build/programa/StreamHub/dados ]; then
  rm -rf "$B/dados-guardados"; mkdir -p "$B/dados-guardados"
  cp -r build/programa/StreamHub/dados/*.json "$B/dados-guardados/"
  [ -d build/programa/StreamHub/dados/imagens ] && cp -r build/programa/StreamHub/dados/imagens "$B/dados-guardados/"
fi
"$PY" montagem/info_exe.py "$B"
# leitor de temperatura (C#, compilador que já vem no Windows)
"$(cygpath -u "$WINDIR")/Microsoft.NET/Framework64/v4.0.30319/csc.exe" -nologo -platform:x64 -target:winexe -optimize+ -codepage:65001 \
  -out:"$(cygpath -w "$B/StreamHubTemp.exe")" "$(cygpath -w "$R/montagem/StreamHubTemp.cs")"
"$B/StreamHubTemp.exe" testar
"$PY" -m PyInstaller --noconfirm --clean --noupx --windowed --version-file "$B/StreamHub.versao" --name StreamHub --icon "$R/app/deck.ico" \
  --hidden-import _cffi_backend --paths "$R/app" --add-data "$R/app/interface/index.html;." \
  --add-data "$R/app/interface/tokens.css;." --add-data "$R/app/interface/letras;letras" \
  --add-data "$R/app/interface/assistente.html;." --add-data "$R/app/versao.json;." \
  --add-data "$R/app/idiomas.txt;." --add-data "$R/app/interface/idioma.js;." \
  --add-data "$B/StreamHubTemp.exe;." --add-data "$R/app/deck.ico;." --distpath "$R/build/programa" --workpath "$B/app" --specpath "$B/app" --log-level ERROR app/app.py
cp -r app/icones build/programa/StreamHub/
# o pacote do instalador é feito antes de devolver os perfis: nada pessoal vai nele
"$PY" -c "
import zipfile,pathlib,sys
raiz=pathlib.Path('build/programa/StreamHub')
with zipfile.ZipFile(sys.argv[1],'w',zipfile.ZIP_DEFLATED) as z:
    for a in raiz.rglob('*'):
        r=a.relative_to(raiz)
        if a.is_file() and r.parts[0]!='dados': z.write(a,r.as_posix())
" "$B/app.zip"
if [ -d "$B/dados-guardados" ]; then
  mkdir -p build/programa/StreamHub/dados; cp -r "$B/dados-guardados"/. build/programa/StreamHub/dados/
fi
"$PY" -m PyInstaller --noconfirm --clean --noupx --onefile --windowed --version-file "$B/StreamHub-Instalar.versao" --name StreamHub-Instalar --icon "$R/app/deck.ico" \
  --add-data "$B/app.zip;." --add-data "$R/app/deck.ico;." --add-data "$R/montagem/termos.txt;." \
  --add-data "$R/app/versao.json;." --add-data "$R/app/icones/CREDITOS.md;." \
  --add-data "$R/app/idiomas.txt;." --paths "$R/app" \
  --distpath "$R/build/instalador" --workpath "$B/inst" --specpath "$B/inst" --log-level ERROR montagem/instalador.py
ls -lh build/instalador
