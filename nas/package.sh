#!/bin/sh
# Include only the offline runtime and two generated test clips.
set -eu
cd "$(dirname "$0")/../build/nas"
cp ../../nas/chronocam.sh .
cp ../../docs/guides/nas.md 使用说明.md
cp ../../vision/LICENSE-MediaPipe-PersonDet.txt .
python=${PYTHON:-../../.venv/bin/python}
"$python" - <<'PY'
import zipfile
files = ("chronocam-nas.tar","SHA256SUMS","chronocam.sh","使用说明.md",
         "LICENSE-MediaPipe-PersonDet.txt","demo-clips/20230101_123000.mp4","demo-clips/20230101_123006.mp4")
with zipfile.ZipFile("ChronoCam-NAS-1.1.zip","w") as z:
    for file in files:
        z.write(file)
with zipfile.ZipFile("ChronoCam-NAS-1.1.zip") as z:
    assert z.testzip() is None
PY
