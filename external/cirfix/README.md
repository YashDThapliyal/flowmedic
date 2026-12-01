# CirFix benchmark (external, phase 12)

- Source: https://github.com/hammad-a/verilog_repair (artifact of the paper below), commit
  `8219cd0405fbd024c406703fa1b969abefaba81a`.
- License: MIT (copied to `LICENSE` here). Only this README and the license are committed;
  `make cirfix` fetches the sources into `external/cirfix/src/` (gitignored) with
  `scripts/fetch_cirfix.sh` and converts them with `flowmedic/cirfix.py` into
  `bench/external/cirfix/` (gitignored). The oracle files total about 11 MB, so they are not
  vendored.
- Citation: Hammad Ahmad, Yu Huang, Westley Weimer. *CirFix: Automatically Repairing Defects in
  Hardware Design Code.* ASPLOS 2022.

What we change, and what we don't:
- CirFix testbenches and oracles are copied unchanged.
- Our `tb/oracle_check.v` wraps the testbench. It stops the simulation one time unit after the
  oracle's last sample and compares the recorded output file with the oracle line by line.
- `tb/timescale_reset.v` (only for testbenches without a `timescale`) keeps the testbench's
  default time units, because our filelist compiles the RTL before the testbench.

Scenarios that cannot run under Icarus are listed in `bench/external/cirfix/excluded.csv`, with
the reason.

Cases are anonymous (`ext_01`..`ext_32`); nothing the model sees names CirFix. The mapping to CirFix's file names is in `bench/external/cirfix/manifest.csv` and `excluded.csv`.
