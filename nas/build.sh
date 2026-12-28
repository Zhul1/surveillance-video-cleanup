#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
model=${1:?provide local MediaPipe ONNX model}
test "$(shasum -a 256 "$model" | cut -d' ' -f1)" = 47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f
mkdir -p build/nas/wheels
python=${PYTHON:-.venv/bin/python}
"$python" -m pip download --disable-pip-version-check --only-binary=:all: --no-deps --require-hashes --python-version 311 --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 --abi cp311 --dest build/nas/wheels -r nas/deps.lock
ctx=$(mktemp -d build/nas/context.XXXXXXXX)
trap 'rm -rf "$ctx"' EXIT
mkdir -p "$ctx"/surveillance/chronocam "$ctx"/surveillance/safety "$ctx"/vision "$ctx"/wheels
cp nas/Dockerfile nas/deps.lock "$ctx/"
cp build/nas/wheels/*.whl "$ctx/wheels/"
cp "$model" "$ctx/person.onnx"
cp vision/mp_persondet.py vision/LICENSE-MediaPipe-PersonDet.txt "$ctx/vision/"
for name in nas review_panel sources highlights storage adaptive; do
  cp "surveillance/chronocam/$name.py" "$ctx/surveillance/chronocam/"
done
cp surveillance/safety/paths.py surveillance/safety/policy.py "$ctx/surveillance/safety/"
chmod -R a+rX "$ctx/surveillance" "$ctx/vision" "$ctx/person.onnx"
docker build --network=none --platform linux/amd64 -t chronocam-nas:1.1 "$ctx"
docker run --rm --platform linux/amd64 --network none --read-only --cap-drop=ALL --security-opt no-new-privileges chronocam-nas:1.1 check
docker save chronocam-nas:1.1 -o build/nas/chronocam-nas.tar
(cd build/nas && shasum -a 256 chronocam-nas.tar > SHA256SUMS)
mkdir -p build/nas/demo-clips
ffmpeg -y -v error -f lavfi -i 'testsrc2=s=320x180:d=6:r=10' -c:v libx264 -g 10 build/nas/demo-clips/20230101_123000.mp4
ffmpeg -y -v error -f lavfi -i 'color=black:s=320x180:d=3:r=10' -c:v libx265 -x265-params log-level=error -g 10 build/nas/demo-clips/20230101_123006.mp4
cp nas/chronocam.sh build/nas/
(cd build/nas && shasum -a 256 chronocam-nas.tar demo-clips/20230101_123000.mp4 demo-clips/20230101_123006.mp4 > SHA256SUMS)
sh nas/package.sh
