#!/usr/bin/env python3
"""
build_mac.py

Gera "Conversor de Textos.app" a partir de ../main.py. O pandoc vem dentro do
pacote pypandoc_binary e a PyMuPDF cuida do PDF, entao basta ter Python e as
dependencias do app instaladas.

So funciona rodando no proprio Mac (o PyInstaller nao faz build cruzado).

Uso:
    cd mac
    pip3 install pyinstaller==6.22.3 -r ../requirements.txt
    python3 build_mac.py

O app e copiado automaticamente para a pasta Aplicativos (/Applications)
e as pastas dist/ e build/ sao apagadas depois.
"""

import os
import shutil
import sys

if sys.platform != "darwin":
    sys.exit("build_mac.py so roda no macOS. No Windows, use build_exe.py.")

import PyInstaller.__main__

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
NOME = "Conversor de Textos"

args = [
    os.path.join(RAIZ, "main.py"),
    "--noconfirm",
    "--clean",
    "--onefile",
    "--windowed",
    "--name", NOME,
    "--distpath", os.path.join(AQUI, "dist"),
    "--workpath", os.path.join(AQUI, "build"),
    "--specpath", AQUI,
    "--icon", os.path.join(RAIZ, "icone_conversor.icns"),
    "--add-data", f"{os.path.join(RAIZ, 'icone_conversor.png')}:.",
    "--collect-all", "customtkinter",
    "--collect-all", "tkinterdnd2",
    "--collect-all", "pypandoc",  # traz o pandoc embutido
    "--collect-all", "pymupdf",
]

print("Gerando o aplicativo (pode levar alguns minutos)...\n")
PyInstaller.__main__.run(args)

destino = os.path.join(AQUI, "dist", f"{NOME}.app")
if os.path.isdir(destino):
    print(f"\nPronto: {destino}")

    aplicativos = "/Applications"
    if os.path.isdir(aplicativos):
        try:
            copia = os.path.join(aplicativos, f"{NOME}.app")
            if os.path.isdir(copia):
                shutil.rmtree(copia)
            shutil.copytree(destino, copia, symlinks=True)
            print(f"Copiado para Aplicativos: {copia}")
            # Apaga dist/ e build/ para o Spotlight mostrar so a versao em Aplicativos
            shutil.rmtree(os.path.join(AQUI, "dist"), ignore_errors=True)
            shutil.rmtree(os.path.join(AQUI, "build"), ignore_errors=True)
        except Exception as e:
            print(f"Nao consegui copiar para Aplicativos automaticamente: {e}")
else:
    print("\nAlgo deu errado: o aplicativo nao foi encontrado em dist/.")
