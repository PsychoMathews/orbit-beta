#!/bin/bash
# Instala a voz local da assistente (ZONOS3-Mini, da Zyphra) num Mac com Apple Silicon.
# Ocupa ~2,5 GB de disco; rodando, ~2 GB de RAM (pico de ~4 GB ao carregar). Precisa de git e uv (brew install uv).
# Depois: VOICE_ENGINE=zonos no .env dos dados do Orbit e reiniciar. Detalhes em COMO-RODAR-NO-MAC.md.
set -euo pipefail

Z="${ZONOS_DIR:-$HOME/Library/Application Support/Orbit Dev/zonos}"
VERSAO=77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74  # a versão testada com o Orbit em 14/12/2026
command -v uv >/dev/null || { echo "Falta o uv: brew install uv"; exit 1; }

if [ ! -d "$Z/.git" ]; then
    git clone --recurse-submodules https://github.com/Zyphra/ZONOS3.git "$Z"
fi
cd "$Z"
git fetch -q origin "$VERSAO" 2>/dev/null || true
git checkout -q "$VERSAO"
git submodule update -q --init --recursive
uv sync --locked --package zonos3-mlx --group phonemize

# Só os arquivos que a fala usa (o repositório inteiro do modelo tem 9 GB, a maior parte para clonar voz e editar fala).
mkdir -p servers/ggml/gguf
for f in backbone-ptq.gguf zac-keep2.gguf spk-encoder.gguf steer.gguf; do
    [ -s "servers/ggml/gguf/$f" ] || curl -L --fail -o "servers/ggml/gguf/$f" "https://huggingface.co/Zyphra/ZONOS3-Mini/resolve/main/gguf/$f"
done
echo "Zonos instalado em $Z. Ponha VOICE_ENGINE=zonos no .env dos dados do Orbit e reinicie."
