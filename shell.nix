# Environment for working on UltraSinger on NixOS: an FHS environment, so that
# the binary wheels (PyTorch, PySide6/QtWebEngine, onnxruntime) find the
# libraries at their ordinary paths and `uv` can build what has no wheel.
#
#   nix-shell                                     # interactive, in the FHS environment
#   nix-shell --run "ultrasinger-env -c '<command>'"   # one command, e.g. the ones in CLAUDE.md
{ pkgs ? import <nixpkgs> { } }:

let
  fhs = pkgs.buildFHSEnv {
    name = "ultrasinger-env";

    targetPkgs = pkgs: with pkgs; [
      # tools
      git
      gh
      uv
      ffmpeg
      # C compiler for what is built from source (pyhyphen)
      gcc
      gnumake
      pkg-config
      # libraries the wheels load (the list of .github/workflows/tests.yml)
      stdenv.cc.cc.lib
      zlib
      libGL
      libglvnd
      glib
      fontconfig
      freetype
      libxkbcommon
      nss
      nspr
      dbus
      alsa-lib
      libdrm
      libgbm
      zstd
      systemd
      libxshmfence
      krb5
      brotli
      pcsclite
      libpulseaudio
      wayland
      libxcb-cursor
      libxcb-util
      mesa
      expat
      libsndfile
      libx11
      libxcb
      libxcomposite
      libxdamage
      libxext
      libxfixes
      libxrandr
      libxtst
      libxi
      libxcursor
      libxrender
      libxcb-image
      libxcb-keysyms
      libxcb-render-util
      libxcb-wm
      libxkbfile
      libsm
      libice
    ];

    profile = ''
      # uv's own Python 3.12 (as CI; downloaded on first use), not the system
      # one: the project does not allow the newer ones
      export UV_PYTHON=3.12
      export UV_PYTHON_PREFERENCE=only-managed
      # that Python looks for certificates where NixOS has none: a script that opens
      # an https address with urllib would fail without the program's own set-up
      # (proxy_setup.py)
      if [ -z "''${SSL_CERT_FILE:-}" ] && [ -r /etc/ssl/certs/ca-certificates.crt ]; then
        export SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
      fi
    '';

    runScript = "bash";
  };
in
pkgs.mkShell {
  packages = [ fhs ];
  # `nix-shell --run` does not hand its command to a hook, so only an
  # interactive shell enters the environment by itself
  shellHook = ''
    case $- in *i*) exec ultrasinger-env ;; esac
  '';
}
