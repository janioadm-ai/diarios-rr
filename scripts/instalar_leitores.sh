#!/usr/bin/env bash
# Instala no GitHub os leitores gratuitos de imagem: Tesseract (rápido e preciso) e PP-OCRv6 (RapidOCR).
set -euo pipefail
sudo apt-get update -qq && sudo apt-get install -y -qq tesseract-ocr tesseract-ocr-por > /dev/null
pip install -q -r requirements.txt rapidocr==3.10.1 onnxruntime==1.29.0
mkdir -p tessdata_preciso
curl -sSfL --retry 5 -o tessdata_preciso/por.traineddata \
  https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/por.traineddata
echo "711de9dbb8052067bd42f16b9119967f30bada80d57e2ef24f65d09f531adb04  tessdata_preciso/por.traineddata" | sha256sum -c
cp /usr/share/tesseract-ocr/5/tessdata/osd.traineddata tessdata_preciso/
cp -r /usr/share/tesseract-ocr/5/tessdata/configs tessdata_preciso/
tesseract --version | head -1
