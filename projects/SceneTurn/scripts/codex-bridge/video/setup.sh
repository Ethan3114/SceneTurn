set -euo pipefail
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
test "$(uname -s)" = Darwin && test "$(uname -m)" = arm64
for tool in uv ffmpeg ffprobe; do
    command -v "$tool" >/dev/null || { printf '缺少 %s，请使用 Homebrew 安装 ffmpeg 和 uv。\n' "$tool" >&2; exit 1; }
done

target="$HOME/Library/Application Support/SceneTurn Codex/.intermediate/local-video-runtime"
if [ -f "$target/ready" ]; then
    printf '%s\n' '视频增强组件已安装。'
    exit 0
fi
mkdir -p "$target/cache"
cd "$target"
export TMPDIR="$target/cache"
export UV_CACHE_DIR="$target/cache"
curl --fail --location --retry 2 --output RealESRGAN_x2plus.pth +    https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth
curl --fail --location --retry 2 --output rife-metal-macos-arm64.tar.gz +    https://github.com/cinemore/rife-metal/releases/download/v0.1.8/rife-metal-macos-arm64.tar.gz
printf '%s\n' +    '49fafd45f8fd7aa8d31ab2a22d14d91b536c34494a5cfe31eb5d89c2fa266abb  RealESRGAN_x2plus.pth' +    'ebd4edc1a406b7a0e7118c57b12ed5e798667cc8ac66c236ea578c3f87045dad  rife-metal-macos-arm64.tar.gz' |
    shasum -a 256 -c -
tar -xzf rife-metal-macos-arm64.tar.gz
uv venv venv --python 3.12
uv pip install --python venv/bin/python torch==2.15.0 torchvision==0.29.2 spandrel==0.4.2 pillow==13.0.0 numpy==2.5.5
venv/bin/python -c 'import torch; assert torch.backends.mps.is_available()'
touch ready
printf '%s\n' '视频增强组件已安装。请打开 SceneTurn 连接程序。'
