#!/bin/sh
: "${LLAMA_DIR:=$HOME/.tandem/llamacpp/b12811-ubuntu-cuda-13.5-x64}"
: "${READER_MODEL:=$HOME/llm/Qwen3.5-9B-GGUF/Qwen3.5-9B-Q4_K_M.gguf}"
export LD_LIBRARY_PATH="$LLAMA_DIR/cudart-llama-b12811-bin-ubuntu-cuda-13.5-x64"
exec "$LLAMA_DIR/llama-b12811/llama-server" -m "$READER_MODEL" --host 127.0.0.1 --port 8089 -np 3 -c 24576 -ngl 99 --reasoning-budget 0
