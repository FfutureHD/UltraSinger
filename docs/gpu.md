# Use the GPU

## 📟 Use GPU

With a GPU you can speed up the process. Also the quality of the transcription and pitching is better.

You need an NVIDIA CUDA device for this to work. Sorry, there is no CUDA device for macOS.

For GPU support on Windows and Linux, the installation script automatically installs PyTorch with CUDA support (CUDA 12.8).

It is optional (but recommended) to install the CUDA driver for your GPU: see [CUDA driver](https://developer.nvidia.com/cuda-downloads).
Also check your GPU CUDA support. See [CUDA support](https://gist.github.com/standaloneSA/99788f30466516dbcc00338b36ad5acf)
The CUDA build needs a GPU with compute capability 7.0 or newer on Linux (6.1 or newer on Windows) and a driver that supports CUDA 12 (`nvidia-smi` shows the supported CUDA version). `auto_install` checks both and installs the CPU build otherwise.

For a manual installation, do what the CUDA install script does: in `pyproject.toml`, change the URL of the `pytorch` index from `https://download.pytorch.org/whl/cpu` to `https://download.pytorch.org/whl/cu128`, then run:
```bash
uv lock
uv sync --extra gui --extra scoring --extra potoken
```

### Crashes due to low VRAM

At full batch size (16) the default Whisper model (`large-v2`) needs roughly
8 GB of VRAM. UltraSinger scales the batch size to the detected GPU memory
automatically (16 on ~8 GB and larger, 8 on 5-7 GB, 4 on smaller cards), so
most GPUs fit as-is. If it still runs out of memory, there are two independent
levers, in order of preference:

1. **Lower the batch size further** (`--whisper_batch_size 2`, or 1). This
   processes fewer audio segments in parallel: it is slower, but the
   transcription is **unchanged** — so this is the safe lever, try it first.
2. **Switch to int8** (`--whisper_compute_type int8`). This halves the model's
   memory at a small accuracy cost — add it only if lowering the batch size
   alone is not enough.

You can also offload transcription to the cloud with `--remote_stt --remote_stt_provider openai-compatible` (frees the
GPU entirely; see [Remote Speech-to-Text](experimental-features.md#remote-speech-to-text---remote_stt)),
use a smaller Whisper model, or force CPU with `--force_cpu`.

A computer without a capable GPU can also leave the whole conversion to another PC that has one: see
[Convert on another PC](remote-conversion.md).
