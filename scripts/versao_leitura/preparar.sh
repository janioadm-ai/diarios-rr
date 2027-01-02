#!/usr/bin/env bash
# Monta, uma vez por execução, a pasta "leitores": o programa llama.cpp e os três leitores de IA de código aberto.
# As outras máquinas recebem a pasta pronta. Versões travadas: com outra versão, a leitura pode mudar.
set -euo pipefail
LLAMA=v1.3.0
mkdir -p leitores/llama baixado

git clone -q --depth 1 --branch "$LLAMA" https://github.com/ggml-org/llama.cpp fonte
# um só programa para qualquer processador que o GitHub der: cada máquina escolhe a variante dela ao ligar
cmake -S fonte -B fonte/build -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF \
  -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON > cmake.log 2>&1 || { tail -40 cmake.log; exit 1; }
cmake --build fonte/build -j "$(nproc)" --target llama-server >> cmake.log 2>&1 || { tail -40 cmake.log; exit 1; }
cp -a fonte/build/bin/* leitores/llama/
ls -la leitores/llama

pip install -q "huggingface_hub>=0.30"
pip install -q torch --index-url https://download.pytorch.org/whl/cpu
pip install -q transformers sentencepiece safetensors ./fonte/gguf-py
python - <<'PY'
import shutil
from huggingface_hub import HfApi, hf_hub_download, snapshot_download
for nome, repo, versao, modelo, olho in (
        ("L2", "ggml-org/LightOnOCR-2-1B-GGUF", "7d4daf70c2856a155b1413def00f4ae59843a9cf", "LightOnOCR-2-1B-Q8_0.gguf", "mmproj-LightOnOCR-2-1B-Q8_0.gguf"),
        ("GLM", "ggml-org/GLM-OCR-GGUF", "65a42de1148dbed2297e922b5dbc7d9b70c36578", "GLM-OCR-Q8_0.gguf", "mmproj-GLM-OCR-Q8_0.gguf")):
    for arquivo, destino in ((modelo, f"leitores/{nome}.gguf"), (olho, f"leitores/{nome}-olho.gguf")):
        shutil.copy(hf_hub_download(repo, arquivo, revision=versao, local_dir="baixado"), destino)
info = HfApi().repo_info("lightonai/LightOnOCR-3-1B")
print("LightOnOCR-3-1B", info.sha, info.last_modified)
snapshot_download("lightonai/LightOnOCR-3-1B", revision=info.sha, local_dir="original")
PY
python fonte/convert_hf_to_gguf.py original --outfile leitores/L3.gguf --outtype q8_0 > converte.log 2>&1 || { tail -40 converte.log; exit 1; }
python fonte/convert_hf_to_gguf.py original --mmproj --outfile leitores/L3-olho.gguf --outtype f16 > converte.log 2>&1 || { tail -40 converte.log; exit 1; }
ls -la leitores
