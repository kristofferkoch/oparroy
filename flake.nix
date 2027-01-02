{
  description = "oparroy dev shell — every non-Python tool, pinned (DESIGN.md §8)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs, ... }:
    let
      # klee and aflplusplus are x86_64-linux only in nixpkgs; they are
      # included in the devShell on x86_64-linux only.
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      hasKlee = system: system == "x86_64-linux";
      forAllSystems = nixpkgs.lib.genAttrs systems;
      pkgsFor = system: import nixpkgs { inherit system; };
    in
    {
      packages = forAllSystems (system: {
        minichlink = (pkgsFor system).callPackage ./nix/minichlink.nix { };
        kicad =
          let
            pkgs = pkgsFor system;
          in
          if system == "aarch64-linux" then
            # Clipper2 rounds zone intersections differently with fused multiply-add.
            # Override the base where nixpkgs constructs it so the CLI wrappers and
            # Python extension use the same binary.
            pkgs.kicad.override {
              callPackage =
                path: args:
                let
                  pkg = pkgs.callPackage path args;
                in
                if pkg.pname or "" == "kicad-base" then
                  pkg.overrideAttrs (old: {
                    env = (old.env or { }) // { NIX_CFLAGS_COMPILE = "-ffp-contract=off"; };
                  })
                else
                  pkg;
            }
          else
            pkgs.kicad;
      });

      devShells = forAllSystems (
        system:
        let
          pkgs = pkgsFor system;
          inherit (self.packages.${system}) kicad;
          # Must match the LLVM that nixpkgs' klee is built against, or
          # klee rejects our bitcode (verified: klee 3.3 → LLVM 19).
          llvmPkgs = pkgs.llvmPackages_19;
          riscvGcc = pkgs.pkgsCross.riscv64-embedded.buildPackages.gcc;
          riscvGxxBareMetal = pkgs.writeShellScriptBin "riscv64-none-elf-g++-bare-metal" ''
            # Bare-metal RISC-V ld rejects the wrapper's default -z relro
            # and -z now flags. Host builds keep the default hardening.
            export NIX_HARDENING_ENABLE=
            exec ${riscvGcc}/bin/riscv64-none-elf-g++ "$@"
          '';
          # mdformat + GFM plugin as one tool env. A packaged tool, not a
          # project Python dependency — uv's lane (project packages) is
          # untouched (DESIGN.md §8).
          mdformatGfm = pkgs.python3.withPackages (ps: [
            ps.mdformat
            ps.mdformat-gfm
          ]);
        in
        {
          default = pkgs.mkShell {
            PICO_SDK_PATH = (pkgs.pico-sdk.override { withSubmodules = true; }).src;
            picotool_DIR = "${pkgs.picotool}/lib/cmake/picotool";
            LIBUSB_PATH = "${pkgs.libusb1}/lib/libusb-1.0.so";
            packages = [
              # Node toolchain (CH32V003, RV32EC) — smoke-tested with
              # -march=rv32ec -mabi=ilp32e.
              riscvGcc
              riscvGxxBareMetal
              # WCH-LinkE programmer for the node's SWIO debug port
              # (PD1) — flashing per DESIGN.md §6.
              self.packages.${system}.minichlink
              # Supervisor toolchain (RP2040).
              pkgs.gcc-arm-embedded
              pkgs.cmake
              pkgs.picotool
              pkgs.libusb1
              # Host bitcode build (KLEE input) + static analysis +
              # libFuzzer (-fsanitize=fuzzer).
              llvmPkgs.clang
              llvmPkgs.clang-tools
              # llvm-ar: pinned archiver for the host build
              # (meson/native/clang.ini) — host /usr/bin/ar would leak
              # tool provenance into artifacts (reproducibility, §8).
              llvmPkgs.bintools
              # Firmware build system (DESIGN.md §8).
              pkgs.meson
              pkgs.ninja
              # Subcircuit simulation unit tests (DESIGN.md §7).
              pkgs.ngspice
              # KiCad: symbol/footprint libraries — the DSL validates
              # part references against these (DESIGN.md §7 DSL shape) —
              # plus the application itself for layout (DESIGN.md §7).
              kicad
              kicad.libraries.symbols
              kicad.libraries.footprints
              # Headless Specctra autorouting for the CI board.
              pkgs.freerouting
              # Python side is uv's alone; nix only supplies uv itself.
              pkgs.uv
              # Native build inputs for the optional thermal rasterizer.
              pkgs.pkg-config
              pkgs.cairo.dev
              # Pre-commit hooks — the framework plus every tool the
              # hooks call, all nix-pinned so `.pre-commit-config.yaml` can
              # use `language: system` instead of downloading its own.
              pkgs.pre-commit
              mdformatGfm
              pkgs.markdownlint-cli2
              pkgs.lychee
            ]
            ++ pkgs.lib.optionals (hasKlee system) [
              pkgs.klee
              pkgs.aflplusplus
            ];
            shellHook = ''
              # Pin discovery as well as the check: nixpkgs' python3 alias
              # may move independently of the Python built for pcbnew.
              export UV_PYTHON=${pkgs.python314}/bin/python3.14
              # uv preserves an existing venv while requires-python accepts
              # its interpreter. An older Nix Python may already have loaded
              # another glibc, so reject it before exposing the new pcbnew.
              bash ${./nix/check-venv-interpreter.sh} "$UV_PYTHON" || exit 1
              # clang-tidy (unwrapped) needs libc++'s freestanding headers
              # pointed out; see scripts/pre-commit/clang-tidy-changed.
              export OPARROY_LIBCXX_INCLUDE=${llvmPkgs.libcxx.dev}/include/c++/v1
              # Where the DSL finds KiCad's libraries (DESIGN.md §7).
              export OPARROY_KICAD_SYMBOL_DIR=${kicad.libraries.symbols}/share/kicad/symbols
              export OPARROY_KICAD_FOOTPRINT_DIR=${kicad.libraries.footprints}/share/kicad/footprints
              export OPARROY_KICAD_MODEL_DIR=${kicad.libraries.packages3d}/share/kicad/3dmodels
              # Project-owned footprints (boards/lib/) resolve alongside
              # KiCad's; searched after the nix-store roots.
              export OPARROY_PROJECT_FOOTPRINT_DIR="$PWD/boards/lib"
              # pcbnew's SWIG module (src/oparroy/dsl/pcb_merge.py): nixpkgs
              # builds it for Python 3.14, the same 3.14 the project pins —
              # uv receives nix's interpreter through UV_PYTHON, so exporting
              # pcbnew's site-packages makes `import pcbnew` work in the venv
              # (verified against KiCad 10.0.9). The
              # python314 pin must track kicad's build.
              export PYTHONPATH=${kicad.base}/lib/python${pkgs.python314.pythonVersion}/site-packages''${PYTHONPATH:+:$PYTHONPATH}
              echo "== oparroy dev shell =="
              riscv64-none-elf-gcc --version | head -1
              minichlink -h 2>&1 | head -1
              arm-none-eabi-gcc --version | head -1
              clang --version | head -1
              clang-tidy --version | grep -E 'LLVM version' | head -1
              llvm-ar --version | grep -E 'LLVM version' | head -1
              meson --version
              ninja --version
              ${pkgs.lib.optionalString (hasKlee system) "klee --version | head -2\nafl-cc --version | head -1"}
              ngspice --version | grep -i ngspice | head -1
              JAVA_TOOL_OPTIONS=-Djava.awt.headless=true DISPLAY= WAYLAND_DISPLAY= freerouting --gui.enabled=false --help 2>&1 | grep -E 'Freerouting v' | head -1
              uv --version
              pre-commit --version
              lychee --version
            '';
          };
        }
      );
    };
}
