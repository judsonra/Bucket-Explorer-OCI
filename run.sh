#!/usr/bin/env bash
# Inicia o Bucket Explorer OCI. Na primeira execução cria o ambiente virtual e instala as dependências.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python app.py "$@"
