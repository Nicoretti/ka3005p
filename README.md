[![CI](https://github.com/Nicoretti/ka3005p/actions/workflows/ci.yml/badge.svg)](https://github.com/Nicoretti/ka3005p/actions/workflows/ci.yml)
[![Crates.io](https://img.shields.io/crates/v/ka3005p.svg)](https://crates.io/crates/ka3005p)
[![documentation](https://docs.rs/ka3005p/badge.svg)](https://docs.rs/ka3005p)
![Crates.io](https://img.shields.io/crates/d/ka3005p)
![GitHub](https://img.shields.io/github/license/Nicoretti/ka3005p)

# KA3005P
Command line tool to control power supplies created by Korad, Tenma, RS, Velleman, Stamos, (and other clones) via their serial interface.

<p align="center">
    <img src='TenmaPSU.jpg' width="75%" height="75%">
</p>


## Usage
Example (Getting Help):
```bash
> ka3005p -h
ka3005p 0.2.2
Controls a KA3005P bench power supply through its serial interface

USAGE:
    ka3005p [OPTIONS] <SUBCOMMAND>

FLAGS:
    -h, --help       Prints help information
    -V, --version    Prints version information

OPTIONS:
    -d, --device <device>    Manually select power supply serial device

SUBCOMMANDS:
    beep           Enable/Disable Beep
    current        Set the current of the ouput or config
    help           Prints this message or the help of the given subcommand(s)
    interactive    Read commands from stdin and execute them
    list           list possible power supply devices
    load           Loads config settings of specified no
    ocp            Enable/Disable over current protection
    ovp            Enable/Disable over voltage protection
    power          Turns on or off the ouput of the power supply
    save           Saves current pannel settings to specified config
    status         Return status inforation about the power spply
    voltage        Set the voltage of the ouput or config
```

```bash
# Get the current status of the power supply. Note the power supply is automatically detected
> ka3005p status
Voltage: 12.00, Current: 0.304, Channel1: CV, Channel2: CV, Lock: Off, Beep: On, Output: On

> ka3005p power off
> ka3005p status
Voltage: 12.00, Current: 0.305, Channel1: CV, Channel2: CV, Lock: Off, Beep: On, Output: Off

> ka3005p voltage 12.1
> ka3005p status
Voltage: 12.10, Current: 0.303, Channel1: CV, Channel2: CV, Lock: Off, Beep: On, Output: Off

# If you need to manually specify the power supply e.g. If you have multiple plugged in
> ka3005p -d /dev/ttyUSB0 status
Voltage: 12.10, Current: 0.302, Channel1: CV, Channel2: CV, Lock: Off, Beep: On, Output: Off
```

## Installation
1. Grab the latest binaries from the [Releases](https://github.com/JackNewman12/ka3005p/releases)
2. Run the binary!
3. Optionally copy to your bin folder for system wide access
```bash
mv ka3005p-x86_64-unknown-linux-musl /usr/bin/ka3005p
```
## Building
Building of the musl versions should be as simple as
```bash
git clone git@github.com:Nicoretti/ka3005p.git
cd ka3005p
cargo build --release --target x86_64-unknown-linux-musl
```

If you wish to build the gnu versions you will need to download the libudev dependency. 
```bash
sudo apt install libudev-dev
```

On Windows, `cargo build --release` (MSVC toolchain) builds `target\release\ka3005p.exe`;
no extra dependency is needed.

## Python bindings
The Python module is built from this repository with [maturin](https://www.maturin.rs)
inside a **virtual environment (venv)** in `.venv/`: maturin and the module are installed
into the venv only, never into the system Python. Step-by-step instructions for
Windows and Linux: [python/README.md — Building from Source](python/README.md#building-from-source).

## Smoke tests
`scripts/smoke_test.py` (Python 3.8+, standard library only) runs elementary checks
against a built CLI and, with `--python`, the installed Python module.

**Without hardware** — what CI runs: version, help, `list`, exit code 2 on bad usage,
exit code 1 and no panic for a missing device; with `--python` also import,
`list_power_supplies()` and a catchable `Exception` for a missing device.

```bash
cargo build --release
python scripts/smoke_test.py --cli target/release/ka3005p --python      # Windows: ka3005p.exe
```

**With hardware** — add `--device <port>` (e.g. `COM5`, `/dev/ttyACM0`; `ka3005p list` shows it).
This additionally reads the status, sets the voltage and current **setpoints** to test values,
reads them back and restores the originals. **The output must be off**: the test refuses to
run (exit code 2) if it is on, and never switches it on. Still, disconnect any load first.

```bash
python scripts/smoke_test.py --cli target/release/ka3005p --python --device /dev/ttyACM0
```

The last line says whether hardware was tested: `hardware: RUN on <port>` or
`hardware: NOT RUN`. Exit code 0 = all passed, 1 = a check failed, 2 = usage or precondition.

## Continuous integration
`.github/workflows/ci.yml` runs on pushes to `master`/`main`, on pull requests and on demand
(Actions tab, *Run workflow*):

1. **lint** — `cargo fmt --check`, `cargo clippy -D warnings` (with and without the Python module).
2. **build + smoke test** — on native GitHub-hosted runners, each with unit tests, release CLI,
   Python wheel, wheel install and the smoke test **without hardware**:

   | | x64 (AMD64) | arm64 |
   | :--- | :--- | :--- |
   | Linux | `ubuntu-24.04` | `ubuntu-24.04-arm` |
   | Windows | `windows-latest` | `windows-11-arm` |
   | macOS | `macos-15-intel` | `macos-15-intel`, cross-built (temporary, see below) |

   **Temporary (since 2026-12):** GitHub's Apple Silicon runners currently do not pick up
   jobs ([runner-images#15291](https://github.com/actions/runner-images/issues/15291)), so the
   macOS arm64 build is cross-compiled on Intel and checked for its architecture, but **not
   executed**. The native arm64 smoke test is the opt-in job `macos-arm64-native`: set the
   repository variable `MACOS_ARM64_RUNNER` to `macos-15` to run it. `ci.yml` says how to revert.

3. **macOS universal** — combines both macOS CLI builds with `lipo` into one binary for
   x64 + arm64 and smoke-tests it.
4. **package** — `scripts/make_release_page.py` gives the files user-facing names
   (`ka3005p-<version>-windows-x64.exe`, `…-macos-universal`, …), writes `SHA256SUMS.txt`
   and **`DOWNLOADS.md`**: one page with a "which file do I need" table and install / usage
   instructions. The page is shown on the run's summary page, and everything is uploaded as
   one artifact `ka3005p-<version>-all-platforms` (kept 14 days).

**Releasing:** push a tag — any tag; it decides what is released and names the release.
The package job then creates the GitHub Release with all files and uses `DOWNLOADS.md` as
the release text. The file names, the wheels and `ka3005p --version` carry the version from
`Cargo.toml`, which need not equal the tag.

```bash
git tag 0.8.0 && git push origin 0.8.0
```

The arm64 Linux and Windows runners are free for public repositories only.

## Known working power supplies
If this tool works for you please add your device to this list:
* Korad KA3005P
* Korad KD3005P
* Tenma 72-2540
* RS PRO RS6005p

## Interactive Mode
Using the interactive mode you can send continues stream of commands to the power supply.
This can be used e.g. to apply an automated voltage ramp.

```bash
> python3 ramp.py -f 10 -t 20 -p 10 | ka3005p interactive
```

For more details check out the `ramp.py` script in `scripts/ramp.py`.

# License
Licensed under either of

- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE) or
  http://www.apache.org/licenses/LICENSE-2.0)

- MIT license ([LICENSE-MIT](LICENSE-MIT) or http://opensource.org/licenses/MIT)

at your option.
