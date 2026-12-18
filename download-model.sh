#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p models
curl -fL --retry 2 -o models/base.bin.part 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin'
echo '60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe  models/base.bin.part' | sha256sum -c -
chmod 755 models
chmod 644 models/base.bin.part
mv models/base.bin.part models/base.bin
