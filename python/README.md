# KA3005P Python Library
This Python library provides a high-level interface to control Korad, Tenma, RS, Velleman, Stamos, and other compatible power supplies via their serial interface. It is built on top of a Rust library [ka3005p](https://crates.io/crates/ka3005p).

## Installation
Make sure you have Python 3.8 or higher installed. You can install the library from PyPI by running the following command in your terminal:

```bash
pip install ka3005p
```

Note:
If you are using Linux, you may need to add users to the dialout group or adjust the permissions of the serial interfaces that are needed to communicate with the power supply.

To add a user to the dialout group, you can use the following command: 
`sudo usermod -a -G dialout username`(please remember that logging out and logging back in may be required for the changes to take effect).

## Usage

```python
from ka3005p import PowerSupply

# List connected power supplies
devices = PowerSupply.list_power_supplies()

# Take control over a power supply
#
# Attention: Only one handle at the time is allowed to exist for a single PowerSupply.
#            A handle may only be used from the Python thread that created it;
#            using it from another thread raises pyo3_runtime.PanicException,
#            which derives from BaseException ("except Exception" does not catch it).
#
#  Note: If no parameter is specified the first power supply which was found will be used.
power_supply = PowerSupply(devices[0])


# Prepare output voltage and current
power_supply.voltage = 12.0
power_supply.current = 0.5

# Turn on the output
power_supply.enable()

# Read voltage and current  
v = power_supply.voltage
a = power_supply.current

# Store current settings in memory slot 1
power_supply.save(1)

# Turn off the output
power_supply.disable()

# Load settings from memory slot 2
power_supply.load(2)
```

## Building from Source
If you need to build the library from the source, you'll need Python development headers and Rust installed.
On Windows (MSVC Rust toolchain) you also need the Visual Studio Build Tools with the
"Desktop development with C++" workload, which provides the linker `link.exe`.

1. Clone the repository:
   ```bash
   git clone git@github.com:nicoretti/ka3005p.git
   cd ka3005p
   ```

2. Create a virtual environment (venv) in the repository and activate it.
   Everything below — maturin and the built `ka3005p` module — is installed
   **into this venv only**, not into your system Python. `maturin develop`
   refuses to run without an active venv. The folder `.venv/` is git-ignored;
   delete it to start from scratch.

   Windows (PowerShell):
   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   # if PowerShell blocks the script:
   #   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```

   Linux / macOS:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   The prompt now starts with `(.venv)`. Each new terminal needs the activate
   step again; `deactivate` leaves the venv.

3. Install maturin into the venv, then build and install the module into it:
   ```bash
   python -m pip install --upgrade pip
   python -m pip install "maturin>=1.5,<2.0"
   maturin develop --release
   ```

4. Check that it imports (with the power supply plugged in, the list is not empty):
   ```bash
   python -c "from ka3005p import PowerSupply; print(PowerSupply.list_power_supplies())"
   ```

   Without activating, the venv's interpreter can also be called directly:
   `.\.venv\Scripts\python.exe your_script.py` (Windows) or
   `.venv/bin/python your_script.py` (Linux / macOS).

5. To build a wheel for use in another environment:
   ```bash
   maturin build --release
   ```
   The wheel lands in `target/wheels/`. Install it in the other environment.
   On Linux / macOS the shell expands the `*`:
   ```bash
   python -m pip install target/wheels/ka3005p-*.whl
   ```
   Windows PowerShell does not expand `*` for programs such as `python`, so let
   PowerShell resolve the file name first (or type it out):
   ```powershell
   python -m pip install (Get-ChildItem target\wheels\ka3005p-*.whl).FullName
   ```
   If `target/wheels/` holds more than one wheel, give the exact file name.

## License
This project is licensed under either of
                                                                                                                 
- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE) or [http://www.apache.org/licenses/LICENSE-2.0](http://www.apache.org/licenses/LICENSE-2.0))
                                                                                                                 
- MIT license ([LICENSE-MIT](LICENSE-MIT) or [http://opensource.org/licenses/MIT](http://opensource.org/licenses/MIT))
                                                                                                                 
at your option.
