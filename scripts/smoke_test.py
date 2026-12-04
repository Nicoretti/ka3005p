#!/usr/bin/env python3
# LEGAL NOTE:
# Copyright (C) 2026 Owner of blessini.com (a.k.a Blessia)
# email: blessia AT blessini.com
#
# This program is licenced under the
#   Apache License Version 2.0, January 2004
#     http://www.apache.org/licenses/
#   Licence can be found in the root folder of the repository
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# END OF NOTE

"""Elementary smoke tests for the ka3005p CLI and, optionally, the Python module.

Two modes:

* Without hardware (default; this is what CI runs): the CLI starts, reports the
  version from Cargo.toml, lists its subcommands, lists serial ports, rejects bad
  usage with exit code 2 and reports a missing device with exit code 1 - without
  a panic. With --python, the installed module imports, lists power supplies and
  raises a catchable Exception for a missing device.

* With hardware (--device PORT): additionally reads the status of the supply on
  PORT, changes the voltage and current *setpoints* and restores them. The
  output must be OFF before the test starts and stays OFF throughout; the test
  refuses to run otherwise. Nothing is switched on.

Exit codes: 0 = all checks passed, 1 = a check failed,
            2 = usage error or a precondition is not met (e.g. output is ON).

Only the Python standard library is used (Python >= 3.8).

Examples:
    python scripts/smoke_test.py --cli target/release/ka3005p
    python scripts/smoke_test.py --cli target/release/ka3005p.exe --python
    python scripts/smoke_test.py --cli target/release/ka3005p.exe --python --device COM5
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SUBCOMMANDS = ("power", "status", "voltage", "current", "save", "load",
               "ocp", "ovp", "beep", "list", "interactive")

# A port name that cannot exist, so opening it must fail cleanly.
MISSING_PORT = "KA3005P-NO-SUCH-PORT" if os.name == "nt" else "/dev/ka3005p-no-such-port"

# Markers of a Rust panic (plain, and as reported by the human_panic crate).
PANIC_MARKERS = ("panicked", "Well, this is embarrassing")

# Status line as printed by `impl Display for Status` in src/lib.rs, e.g.
# "Voltage:  0.00 ( 2.55), Current: 0.000 (2.000), CH1: Cc, CH2: Cv Lock: Unlocked, Beep: On, Output: Off"
STATUS_RE = re.compile(
    r"Voltage:\s*(?P<v>[\d.]+)\s*\(\s*(?P<v_set>[\d.]+)\),\s*"
    r"Current:\s*(?P<i>[\d.]+)\s*\(\s*(?P<i_set>[\d.]+)\).*"
    r"Output:\s*(?P<output>On|Off)"
)

# Setpoint round trip: two candidates each, so the test value always differs
# from the original setpoint. Tolerances follow the PSU's resolution
# (10 mV, 1 mA) plus one step.
VOLTAGE_CANDIDATES = (1.23, 2.34)
CURRENT_CANDIDATES = (0.123, 0.234)
VOLTAGE_TOL = 0.011
CURRENT_TOL = 0.0011
SETTLE_S = 0.2  # pause between a set command and the read-back


class PreconditionError(Exception):
    """The hardware is not in a state the test may touch (exit code 2)."""


#**************************************************************
# Runner
#**************************************************************
class Runner:
    """Runs named checks, prints one PASS/FAIL line each, keeps the tally."""

    def __init__(self):
        self.passed = 0
        self.failed = 0

    def check(self, name, func):
        try:
            detail = func()
        except AssertionError as err:
            self.failed += 1
            print(f"FAIL  {name}: {err}")
            return
        self.passed += 1
        print(f"PASS  {name}" + (f": {detail}" if detail else ""))
# Runner END ***************************************************


#**************************************************************
# run_cli
#**************************************************************
def run_cli(cli, *args, timeout=30):
    """Run the CLI with args; return (exit code, stdout, stderr)."""
    proc = subprocess.run([str(cli), *args], capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr
# run_cli END **************************************************


#**************************************************************
# run_python
#**************************************************************
def run_python(code, *args):
    """Run code in a fresh interpreter, outside the repository.

    The working directory is a temp dir, so `import ka3005p` resolves to the
    installed module and never to the source folder python/ka3005p.
    """
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run([sys.executable, "-c", code, *args], capture_output=True,
                              text=True, cwd=tmp, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr
# run_python END ***********************************************


#**************************************************************
# assert_no_panic
#**************************************************************
def assert_no_panic(*outputs):
    for text in outputs:
        for marker in PANIC_MARKERS:
            assert marker not in text, f"panic marker {marker!r} in output: {text.strip()!r}"
# assert_no_panic END ******************************************


#**************************************************************
# cargo_version
#**************************************************************
def cargo_version():
    """The package version from Cargo.toml (first `version = "..."` line)."""
    text = (REPO_ROOT / "Cargo.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit("smoke_test: no version found in Cargo.toml")
    return match.group(1)
# cargo_version END ********************************************


#**************************************************************
# parse_status
#**************************************************************
def parse_status(text):
    """Parse a status line into floats and the output state; assert on mismatch."""
    match = STATUS_RE.search(text)
    assert match, f"status line not recognised: {text.strip()!r}"
    return {
        "v": float(match["v"]), "v_set": float(match["v_set"]),
        "i": float(match["i"]), "i_set": float(match["i_set"]),
        "output": match["output"],
    }
# parse_status END *********************************************


#**************************************************************
# no_hw_cli_checks
#**************************************************************
def no_hw_cli_checks(runner, cli):
    """CLI checks that need no power supply."""
    state = {}

    def version():
        code, out, err = run_cli(cli, "--version")
        assert code == 0, f"exit {code}, stderr {err.strip()!r}"
        expected = f"ka3005p {cargo_version()}"
        assert out.strip() == expected, f"got {out.strip()!r}, expected {expected!r}"
        return out.strip()

    def help_lists_subcommands():
        code, out, err = run_cli(cli, "--help")
        assert code == 0, f"exit {code}, stderr {err.strip()!r}"
        missing = [c for c in SUBCOMMANDS if not re.search(rf"^\s+{c}\s", out, re.MULTILINE)]
        assert not missing, f"subcommands missing from --help: {missing}"

    def list_detected():
        code, out, err = run_cli(cli, "list")
        assert code == 0, f"exit {code}, stderr {err.strip()!r}"
        text = out.strip()
        assert text.startswith("[") and text.endswith("]"), f"not a list: {text!r}"
        state["detected_empty"] = text == "[]"
        return "none detected" if state["detected_empty"] else text.replace("\n", " ")

    def list_all_ports():
        code, out, err = run_cli(cli, "list", "--verbose")
        assert code == 0, f"exit {code}, stderr {err.strip()!r}"

    def bad_usage():
        code, out, err = run_cli(cli, "no-such-command")
        assert code == 2, f"exit {code}, expected 2 (usage error)"
        assert_no_panic(out, err)
        code, out, err = run_cli(cli, "voltage")  # missing argument
        assert code == 2, f"'voltage' without value: exit {code}, expected 2"

    def missing_port():
        code, out, err = run_cli(cli, "--device", MISSING_PORT, "status")
        assert code == 1, f"exit {code}, expected 1"
        assert "Error" in err, f"no error message on stderr: {err.strip()!r}"
        assert_no_panic(out, err)
        return err.strip()

    def no_supply_autodetect():
        code, out, err = run_cli(cli, "status")
        assert code == 1, f"exit {code}, expected 1"
        assert "No Power Supply Found" in err, f"stderr {err.strip()!r}"
        assert_no_panic(out, err)

    runner.check("cli --version matches Cargo.toml", version)
    runner.check("cli --help lists all subcommands", help_lists_subcommands)
    runner.check("cli list (detected supplies)", list_detected)
    runner.check("cli list --verbose (all serial ports)", list_all_ports)
    runner.check("cli rejects bad usage with exit 2", bad_usage)
    runner.check("cli missing port: exit 1, message, no panic", missing_port)
    if state.get("detected_empty"):
        runner.check("cli status without supply: exit 1, no panic", no_supply_autodetect)
    else:
        print("SKIP  cli status without supply: a supply is detected")
    return state
# no_hw_cli_checks END *****************************************


#**************************************************************
# no_hw_python_checks
#**************************************************************
def no_hw_python_checks(runner, detected_empty):
    """Python module checks that need no power supply."""

    def imports():
        code, out, err = run_python(
            "import os, ka3005p; print(os.path.dirname(ka3005p.__file__))")
        assert code == 0, f"import failed: {err.strip()}"
        return f"from {out.strip()}"

    def lists():
        code, out, err = run_python(
            "from ka3005p import PowerSupply\n"
            "devs = PowerSupply.list_power_supplies()\n"
            "assert isinstance(devs, list), type(devs)\n"
            "print(devs)")
        assert code == 0, err.strip()
        return out.strip()

    def missing_port_raises_exception():
        code, out, err = run_python(
            "import sys\n"
            "from ka3005p import PowerSupply\n"
            "try:\n"
            "    PowerSupply(sys.argv[1])\n"
            "except Exception as e:\n"
            "    print(type(e).__name__)\n"
            "else:\n"
            "    sys.exit('no exception for a missing port')\n", MISSING_PORT)
        assert code == 0, err.strip()
        assert_no_panic(out, err)
        return f"raised {out.strip()}"

    def no_supply_raises_exception():
        code, out, err = run_python(
            "import sys\n"
            "from ka3005p import PowerSupply\n"
            "try:\n"
            "    PowerSupply()\n"
            "except Exception as e:\n"
            "    print(type(e).__name__)\n"
            "else:\n"
            "    sys.exit('no exception without a supply')\n")
        assert code == 0, err.strip()
        assert_no_panic(out, err)

    runner.check("python: import ka3005p (installed module)", imports)
    runner.check("python: list_power_supplies() returns a list", lists)
    runner.check("python: missing port raises a catchable Exception", missing_port_raises_exception)
    if detected_empty:
        runner.check("python: PowerSupply() without supply raises Exception",
                     no_supply_raises_exception)
    else:
        print("SKIP  python: PowerSupply() without supply: a supply is detected")
# no_hw_python_checks END **************************************


#**************************************************************
# hw_status
#**************************************************************
def hw_status(cli, device):
    code, out, err = run_cli(cli, "--device", device, "status")
    assert code == 0, f"status on {device}: exit {code}, stderr {err.strip()!r}"
    return parse_status(out)
# hw_status END ************************************************


#**************************************************************
# hw_set
#**************************************************************
def hw_set(cli, device, command, value):
    code, _out, err = run_cli(cli, "--device", device, command, f"{value}")
    assert code == 0, f"{command} {value} on {device}: exit {code}, stderr {err.strip()!r}"
# hw_set END ***************************************************


#**************************************************************
# hw_checks
#**************************************************************
def hw_checks(runner, cli, device, with_python):
    """Checks on a real supply. Touches setpoints only; the output stays off."""

    def port_listed():
        code, out, err = run_cli(cli, "list", "--verbose")
        assert code == 0, f"exit {code}, stderr {err.strip()!r}"
        assert device.lower() in out.lower(), f"{device} not among serial ports"

    runner.check(f"hw: {device} is a serial port", port_listed)

    # Guard: never touch a supply whose output is on - a load may be connected.
    try:
        start = hw_status(cli, device)
    except AssertionError as err:
        runner.failed += 1
        print(f"FAIL  hw: read status: {err}")
        return
    print(f"PASS  hw: read status: setpoints {start['v_set']:.2f} V / "
          f"{start['i_set']:.3f} A, output {start['output']}")
    runner.passed += 1
    if start["output"] != "Off":
        raise PreconditionError(f"output of {device} is ON - switch it off; the hardware "
                                "smoke test only runs with the output off")

    v_test = next(v for v in VOLTAGE_CANDIDATES if abs(v - start["v_set"]) > VOLTAGE_TOL)
    i_test = next(i for i in CURRENT_CANDIDATES if abs(i - start["i_set"]) > CURRENT_TOL)

    def setpoint_round_trip():
        try:
            hw_set(cli, device, "voltage", v_test)
            hw_set(cli, device, "current", i_test)
            time.sleep(SETTLE_S)
            now = hw_status(cli, device)
            assert abs(now["v_set"] - v_test) <= VOLTAGE_TOL, \
                f"voltage setpoint {now['v_set']}, expected {v_test}"
            assert abs(now["i_set"] - i_test) <= CURRENT_TOL, \
                f"current setpoint {now['i_set']}, expected {i_test}"
            assert now["output"] == "Off", "output switched on during the test"
        finally:
            hw_set(cli, device, "voltage", start["v_set"])
            hw_set(cli, device, "current", start["i_set"])
        return f"set {v_test} V / {i_test} A, read back"

    def setpoints_restored():
        time.sleep(SETTLE_S)
        now = hw_status(cli, device)
        assert abs(now["v_set"] - start["v_set"]) <= VOLTAGE_TOL, \
            f"voltage setpoint {now['v_set']}, expected {start['v_set']}"
        assert abs(now["i_set"] - start["i_set"]) <= CURRENT_TOL, \
            f"current setpoint {now['i_set']}, expected {start['i_set']}"
        assert now["output"] == "Off", "output is on"

    def python_reads():
        code, out, err = run_python(
            "import sys\n"
            "from ka3005p import PowerSupply\n"
            "ps = PowerSupply(sys.argv[1])\n"
            "print(ps.status)\n"
            "assert isinstance(ps.voltage, float)\n", device)
        assert code == 0, err.strip()
        assert parse_status(out)["output"] == "Off", "output is on"

    runner.check("hw: setpoint round trip (output off)", setpoint_round_trip)
    runner.check("hw: setpoints restored, output still off", setpoints_restored)
    if with_python:
        runner.check("hw python: PowerSupply(port).status and .voltage", python_reads)
# hw_checks END ************************************************


#**************************************************************
# absolute_cli
#**************************************************************
def absolute_cli(path):
    """The CLI path made absolute.

    Path("./ka3005p") becomes the bare name "ka3005p", and on Linux/macOS
    subprocess looks a bare name up on PATH only, never in the current folder
    (Windows does search it) - so a file that is_file() sees is "not found".
    """
    return Path(path).resolve()
# absolute_cli END *********************************************


#**************************************************************
# main
#**************************************************************
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cli", required=True, type=Path, help="path to the ka3005p executable")
    parser.add_argument("--python", action="store_true",
                        help="also check the installed Python module (this interpreter)")
    parser.add_argument("--device", metavar="PORT",
                        help="serial port of a connected supply (e.g. COM5, /dev/ttyACM0); "
                             "enables the hardware checks")
    args = parser.parse_args(argv)

    if not args.cli.is_file():
        print(f"smoke_test: CLI not found: {args.cli}", file=sys.stderr)
        return 2
    args.cli = absolute_cli(args.cli)

    runner = Runner()
    state = no_hw_cli_checks(runner, args.cli)
    if args.python:
        no_hw_python_checks(runner, state.get("detected_empty", False))

    hardware = "NOT RUN (no --device given)"
    if args.device:
        try:
            hw_checks(runner, args.cli, args.device, args.python)
        except PreconditionError as err:
            print(f"STOP  {err}", file=sys.stderr)
            return 2
        hardware = f"RUN on {args.device}"

    print(f"\n{runner.passed} passed, {runner.failed} failed; hardware: {hardware}")
    return 1 if runner.failed else 0
# main END *****************************************************


if __name__ == "__main__":
    sys.exit(main())
