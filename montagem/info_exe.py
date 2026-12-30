"""Gera os dados de identificação (Propriedades > Detalhes) dos executáveis.  Uso: info_exe.py pasta"""
import json
import sys
from pathlib import Path

versao = json.loads((Path(__file__).parent.parent / "app" / "versao.json").read_text(encoding="utf-8"))["versao"]
numeros = tuple(([int(n) for n in versao.split(".") if n.isdigit()] + [0, 0, 0, 0])[:4])

for arquivo, descricao in (("StreamHub", "StreamHub"), ("StreamHub-Instalar", "Instalador do StreamHub")):
    campos = {"CompanyName": "Projeto StreamHub", "FileDescription": descricao, "FileVersion": versao,
              "InternalName": arquivo, "OriginalFilename": arquivo + ".exe", "ProductName": "StreamHub",
              "ProductVersion": versao}
    textos = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in campos.items())
    Path(sys.argv[1], arquivo + ".versao").write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numeros}, prodvers={numeros}),\n"
        f"  kids=[StringFileInfo([StringTable('041604B0', [{textos}])]),\n"
        f"        VarFileInfo([VarStruct('Translation', [0x0416, 1200])])])\n", encoding="utf-8")
