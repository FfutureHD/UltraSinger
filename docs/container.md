# Containerized (Docker or Podman)

## 📦 Containerized (Docker or Podman)

Run UltraSinger in a container — no local Python install required.

```bash
# Create the input and output folders (once, in the project root)
mkdir input
mkdir output

# Build the image (once)
docker compose -f container/compose-cpu.yml build

# Convert a video URL (CPU)
docker compose -f container/compose-cpu.yml run --rm ultrasinger \
    python3.12 /app/UltraSinger/src/UltraSinger.py \
    -i "https://www.youtube.com/watch?v=XXXXX" -o /app/UltraSinger/output/

# With NVIDIA GPU
docker compose -f container/compose-gpu.yml run --rm ultrasinger \
    python3.12 /app/UltraSinger/src/UltraSinger.py \
    -i "https://www.youtube.com/watch?v=XXXXX" -o /app/UltraSinger/output/
```

The image contains the conversion pipeline (CLI) with FFmpeg and PyTorch, but not the GUI, the game-score engine or the PO-token provider for full-quality video downloads. The models are downloaded on first use and kept between runs. For detailed setup (volumes, cookies, Podman), see [container/README.md](../container/README.md)
