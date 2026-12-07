# Green 6G RAN

[![CI](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml/badge.svg)](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml)

> Author: Rajib Dash.

Python models and research notes on energy-efficient radio access networks for 5G/6G,
built from three reference papers and the 3GPP NR specifications as well.

**Research prototype:** The models are simplified and their outputs are illustrative, 
not measurements. Nothing here is a 3GPP compliance implementation, and 3GPP has not 
yet published 6G specifications: 6G radio is a Release 20 study,with normative work 
planned for Release 21. Mechanisms taken from NR specifications are candidates for 6G, 
not 6G requirements.

## Quick links of research work

| What | Where |
| --- | --- |
| CI status and run history | [GitHub Actions, CI workflow](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml) (available once the workflow file is pushed) |
| CI definition | [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| Test results | [reports/README.md](reports/README.md) (summary and per-test table), [reports/test-results.txt](reports/test-results.txt) (raw log) |
| Simulation reports | [reports/](reports/), one text file per model |
| Technical design document | [docs/technical-design.md](docs/technical-design.md): architecture, diagrams, per-model design, parameters, verification |
| Reference manual (PDF) | [docs/Green-6G-RAN-reference.pdf](docs/Green-6G-RAN-reference.pdf): overview, design with diagrams, mechanism catalogue, test results and API reference in one file |
| PUCCH notes and mechanism catalogue | [docs/pucch-energy-efficiency.md](docs/pucch-energy-efficiency.md) |
| Papers | [Ericsson white paper](docs/papers/6g-energy-performance.pdf), [Green 6G RAN survey](docs/papers/Toward%20green%206G%20RAN.pdf), [Application-level energy monitoring](docs/papers/3694810.3700158.pdf) |
| 3GPP NR physical layer | [TS 38.211](https://www.3gpp.org/ftp/Specs/archive/38_series/38.211/), [TS 38.212](https://www.3gpp.org/ftp/Specs/archive/38_series/38.212/), [TS 38.213](https://www.3gpp.org/ftp/Specs/archive/38_series/38.213/), [TS 38.214](https://www.3gpp.org/ftp/Specs/archive/38_series/38.214/) |
| 3GPP NR protocols | [TS 38.300](https://www.3gpp.org/ftp/Specs/archive/38_series/38.300/), [TS 38.321](https://www.3gpp.org/ftp/Specs/archive/38_series/38.321/), [TS 38.331](https://www.3gpp.org/ftp/Specs/archive/38_series/38.331/) |
| 3GPP energy studies | [TR 38.864](https://www.3gpp.org/DynaReport/38864.htm) (network energy savings), [TR 38.840](https://www.3gpp.org/DynaReport/38840.htm) (UE power saving) |
| License | [GPL-3.0](LICENSE) |

## What the reference papers say?

Page numbers are PDF page numbers. The design built on these findings is in
[docs/technical-design.md](docs/technical-design.md).

### Energy Performance of 6G Radio Access Networks (Ericsson, November 2024)

- Energy performance means minimising network energy for a given set of
  performance requirements (p. 3). The RAN uses about 76% of network energy
  (p. 4).
- Networks are lightly loaded: the 24-hour, network-wide average resource
  utilisation is about 20% in LTE and about 6% in NR, and a typical cell is
  most likely to carry no traffic in any given millisecond (pp. 4-5). The paper
  states that idle-mode functions generally cost much more energy than serving
  user traffic in a nationwide network (p. 3).
- Lean design should be strengthened in time and extended to nodes and
  carriers: always-on transmissions fell from about 4000 per second in 4G to
  50 in 5G, with 5-10 proposed for 6G (pp. 6-7).
- Extending the idle-mode synchronisation period from 20 ms to 160 ms saves
  77% of idle energy in the paper's evaluation; at 1280 ms a cell uses about
  twice the energy of deep sleep (pp. 7-8).
- Idle-mode and connected-mode functions should use separate signals so each
  can be optimised alone, and hardware should be configured from service
  requirements that are limited in time and space (pp. 8-14).

### Toward green 6G RAN (Shaibu et al., ICT Express 12, 2026)

- The RAN accounts for about 73% (70-80%) of network energy. Without
  energy-saving mechanisms, 6G could use two to three times the energy of 5G.
  The survey cites a 50% reduction target for 6G sites (abstract, Sections 1, 8).
- Mechanisms fall into four domains with indicative saving ranges (Table 5):

  | Domain | Mechanisms | Indicative saving |
  | --- | --- | --- |
  | Time | DRX/DTX, on-demand SSB/SIB1, WUS/LP-WUR | 10-30% |
  | Frequency | BWP switching, carrier (de)activation, partial CSI feedback | 5-25% |
  | Spatial | Dynamic spatial adaptation, beam adaptation, cell-free massive MIMO | 15-35% |
  | Power | PA efficiency, dynamic power control, intelligent power sharing | 10-30% |

- Gains depend on conditions (Sections 3.5, 4.5). Wake-up signalling cut power
  9-33% relative to DRX while adding 9-34% latency. In low traffic, learned
  sleep control saved up to 80% under a 50 ms latency bound but 20% under 1 ms. A
  cell-switching gain of 52% under a simplified power model fell to 17% under
  a realistic one.
- Standardisation maturity differs (Section 5, Table 6): LP-WUS, enhanced
  wake-up receiver and on-demand SSB/SIB1 are standardised in Release 19;
  AI/ML-assisted energy management and energy KPIs are under study in
  Release 20; AI-native architecture and mandatory energy KPIs are only
  anticipated for Release 21. There is no agreed energy measurement method
  (Section 7.1.2).

### Towards Application Level Energy Monitoring for Green 6G Networks (Dandekar et al., 5G-MeMU '24)

- Method (p. 2): measure the dynamic energy of the gNB and UPF containers with
  Kepler, count each application's packets with IOAM telemetry, share each
  node's energy by packet count, and convert the sum to CO2.
- Testbed (p. 3): OpenAirInterface with a simulated radio, Open5GS, Kubernetes.
- Results (p. 4): a 10 Mbit/s stream used 12,689 J (0.90 g CO2) in an hour and
  a 25 Mbit/s stream 30,597 J (2.17 g). Only about 10% of gNB energy could be
  attributed to traffic because of the simulated radio.
- Limits (p. 5): every packet is assumed to cost the same energy, the IOAM
  header adds 152 bytes per packet, and control-plane energy is not measured.

## Models

Each model is a module of the `green_6g_ran` package with its own command.

| Command | Module | Built from | What it computes? |
| --- | --- | --- | --- |
| `green6g-pucch-symbols` | `pucch_symbol_reduction` | NR TS 38.211/212/213/331 | OFDM symbols and PRBs that PUCCH occupies in the two mirrored band-edge regions, for a baseline and 15 specified mechanisms |
| `green6g-lean` | `lean_signaling` | Ericsson pp. 4-14; TR 38.864 | Idle-cell power versus signalling period, silent nodes, latency bound, on-demand signalling, load and a daily profile |
| `green6g-domains` | `energy_domains` | Survey Tables 5, 6, 9; TR 38.864 | Four-domain catalogue, layered what-if against the 50% target, and a physical per-domain evaluation |
| `green6g-ue-power` | `ue_power` | Survey 3.1, 3.2.1; TR 38.840 | UE power and delay under DRX, a wake-up signal and a narrow monitoring BWP |
| `green6g-app-energy` | `app_energy` | ACM paper Section 3 | Per-application energy and CO2 from node energy and packet counts, including from a CSV file |
| `green6g-traffic` | `simulation` | Survey 4.2.2, 4.5 | Q-learning sleep control versus always-on, with delivered and queued packets, delay and wake-ups |
| `green6g-pucch` | `pucch_energy_optimization_sim` | PUCCH notes | Illustrative PUCCH link margin, UE energy and gNB sleep per format |
| `green6g-pucch-tdd` | `pucch_energy_optimization_sim_tdd` | PUCCH notes | The same per carrier, antenna count and TDD pattern |
| `green6g-sweep` | `autocsvexport` | Link-budget context | Path-loss sweep exported to CSV |

Two library modules have no command: `bs_power` (base-station sleep states
and power scaling from TR 38.864) and `metrics` (energy-efficiency metrics).

Limits that apply to all of them: no waveform or channel simulation, no
measured BLER, no hardware validation, relative or dimensionless energy
units. Each model's own assumptions are listed in
[docs/technical-design.md](docs/technical-design.md), Sections 4, 7 and 9.

## Results

Generated by `scripts/generate_reports.py`; the complete outputs are in
[reports/](reports/).

### PUCCH symbols in the mirrored edge regions

Scenario: 51-PRB bandwidth part, 6 PUCCH PRBs at each edge, 24 UEs with 2-bit
UCI and 2 UEs with 24-bit UCI, code rate 0.25
([full report](reports/pucch-symbol-occupancy.txt)).

| Plan | Occupied symbols (of 14) | Longest free run | PRBs used | UE transmit symbols |
| --- | --- | --- | --- | --- |
| Coverage-first baseline (14-symbol PF1/PF3, hopping) | 14 | 0 | 6 | 364 |
| Shorter long formats alone (4 symbols) | 14 | 0 | 6 | 104 |
| Compressed long formats (4 symbols, aligned, no hopping, full CDM) | 4 | 10 | 5 | 104 |
| Short formats (PF0/PF2, aligned) | 3 | 11 | 12 | 28 |
| Short formats with UCI on PUSCH for 7 UEs | 2 | 12 | 11 | 20 |
| With 7 coverage-limited UEs: short formats for the others only | 14 | 0 | 12 | 118 |
| With 7 coverage-limited UEs: hybrid (others short, edge compressed) | 4 | 10 | 12 | 48 |

Shortening resources cuts UE transmit time but frees no symbols for the base
station unless the resources also share the same trailing symbols. Short
formats free the most symbols and need twice the PRBs. When some UEs must keep
long formats, short formats for the rest free nothing; the long formats must
be compressed as well.

### Idle-mode signalling period

TR 38.864 relative powers, with an assumed burst of 2 ms downlink and 1 ms
uplink per period ([full report](reports/lean-signalling.txt)).

| Period | 20 ms | 40 ms | 80 ms | 160 ms | 320 ms | 640 ms | 1280 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Average power (deep sleep = 1) | 59.3 | 42.1 | 21.8 | 11.4 | 6.2 | 3.6 | 2.3 |
| Saving versus 20 ms | 0% | 28.9% | 63.1% | 80.7% | 89.5% | 93.9% | 96.1% |

The model gives 80.7% at 160 ms where the paper reports 77%, and 2.3 times
deep-sleep power at 1280 ms where the paper says about twice. The burst
composition is assumed, so this is agreement in kind, not a reproduction.
A latency bound erodes the gain: if the cell must wake within 10 ms the 160 ms
period saves 50.6%, and within 1 ms 27.5%.

### Four domains

Average power of one cell on the TR 38.864 model, with a quarter of the
capacity needed while transmitting ([full report](reports/energy-domains.txt)).

| Change from the baseline | Saving at 6% utilisation | Saving at 50% utilisation |
| --- | --- | --- |
| Time: light and deep sleep | 21.4% | 5.8% |
| Time: sleep states and 160 ms signalling | 70.1% | 19.1% |
| Spatial: a quarter of the transceiver units | 11.0% | 46.8% |
| Frequency: a quarter of the bandwidth | 6.6% | 28.1% |
| Power: PSD halved | 4.4% | 18.7% |
| All domains | 82.2% | 70.6% |

Which domain matters depends on load: the time domain acts on idle time, the
others on active time. A separate what-if on the survey's indicative ranges
reaches the 50% target with all four domains at the low bounds and three at
the high bounds; the rule for combining ranges is an assumption.

### UE power

TR 38.840 relative powers, 160 ms DRX cycle, one packet per 100 ms on average
([full report](reports/ue-power.txt)).

| Configuration | Average power | Saving versus DRX | Mean delay |
| --- | --- | --- | --- |
| Continuous PDCCH monitoring | 102.0 | | 0 ms |
| DRX | 18.4 | | 62.8 ms |
| DRX with wake-up signal | 17.1 | 7.0% | 64.8 ms |
| DRX, wake-up signal, 20 MHz monitoring BWP | 10.9 | 40.9% | 64.8 ms |

The wake-up signal saves 36.8% at one packet per second and almost nothing at
fifty, because it only helps in cycles without data.

### Application energy and carbon

Applying the paper's stated 258.6 g/kWh to its published energy totals gives
0.911 g and 2.198 g, 1.3% above the 0.90 g and 2.17 g it reports; the paper
does not explain the difference. The same totals correspond to about
0.82 kWh/TB ([full report](reports/application-energy.txt)).

### Traffic-aware sleep control

With the default seeds and 1,000 slots, both policies delivered all 375
downlink and 345 uplink packets with no added delay. Always-on used 3,114.75
energy units and the learned policy 2,132.30. With an energy cost per wake-up
the learned policy used 2,352.00 ([full report](reports/traffic-q-learning.txt)).
These are dimensionless values for one toy scenario.

## How to run it: the complete workflow

### 1. Prerequisites

Python 3.12 or later and git. On macOS and Linux the interpreter is called
`python3` until a virtual environment is active; inside one it is `python`.
The commands below assume the environment of step 3 is active.

### 2. Get the code

```sh
git clone https://github.com/rajibdash/Green-6G-RAN.git
cd Green-6G-RAN
```

### 3. Create an environment and install

```sh
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -e ".[sweep]"
```

`-e` installs in editable mode, so your edits take effect without
reinstalling and the `green6g-*` commands exist. The `sweep` extra adds NumPy
and pandas, which only the path-loss sweep and its tests need.

### 4. Run a model

Three equivalent ways; use whichever suits you.

```sh
green6g-lean                                   # installed command
python -m green_6g_ran.lean_signaling          # as a module, from the repository root
python green_6g_ran/lean_signaling.py          # as a file, from any directory
```

The third form is what an editor's "Run Python File" does; it works without
installing the package. All commands are listed in the Models table. Each
prints a text report; none needs arguments. Two take optional input:

```sh
green6g-app-energy --input measurements.csv --emissions-factor 258.6
green6g-sweep                                  # writes ./exports/path_loss_sweep_<...>.csv
```

The measurement file has one row per node and application:

```text
node,dynamic_energy_j,total_packets,application,application_packets
gNB,6000,1000000,video,500000
UPF,9000,1500000,video,500000
```

### 5. Use the models from your own code

```python
from green_6g_ran import bs_power, lean_signaling, pucch_symbol_reduction as psr, ue_power

# PUCCH occupancy for your own cell and demand
plan = psr.apply(psr.Plan(), "long_compression", "end_alignment", "cdm_stacking", "hopping_off")
result = psr.evaluate(plan, psr.Demand(small_ues=40, large_ues=3),
                      psr.EdgeRegions(bwp_prbs=106, region_prbs=8))
print(result.occupied_symbols, result.longest_free_run, result.prbs_used)   # 4 10 8

# Idle power of a cell that must wake within 10 ms
print(lean_signaling.idle_power(160, max_wake_ms=10))

# Cheapest hardware setting for half the capacity
print(bs_power.best_configuration(bs_power.BSPowerModel(), required_capacity=0.5))

# UE power with an 80 ms DRX cycle and a wake-up signal
print(ue_power.simulate(ue_power.DRXConfig(cycle_ms=80, wake_up_signal=True),
                        arrival_probability=0.005))
```

Every function and class has a docstring with its arguments, units, return
value and errors; `python -c "from green_6g_ran import bs_power; help(bs_power)"`
prints them.

### 6. Check that everything compiles and passes

```sh
python -m compileall -q green_6g_ran tests scripts     # no output means success
python -m unittest discover -s tests -v                # all tests
python -m unittest discover -s tests -p "test_paper_models.py"   # one file
python tests/test_simulation.py                        # a test file run directly
```

The tests compare each model with hand-calculated values, the 3GPP tables
and the papers' published numbers, and run every command and every file. They
do not show that the models match a real network.

### 7. Regenerate the reports

```sh
python scripts/generate_reports.py
```

This rewrites [reports/](reports/): the compile result, the test log, one
report per model, the sweep CSV, and [reports/README.md](reports/README.md)
with the environment, a summary and one row per test with what it verifies.
The script exits with status 1 if anything fails.

To rebuild the reference manual after the documents or docstrings change:

```sh
python -m pip install -e ".[docs]"
python scripts/build_reference_pdf.py
```

It needs Google Chrome or Chromium and network access, because the diagrams
are drawn by the Mermaid library loaded from a CDN.

### 8. In VS Code

Open the repository folder, choose the `.venv` interpreter (Python: Select
Interpreter), and use Run Python File on any source or test file. For the
Testing panel choose unittest, the `tests` folder and the pattern `test_*.py`.

### 9. Continuous integration

Every push and pull request runs the [CI workflow](.github/workflows/ci.yml)
on Python 3.12: install, compile, test, regenerate the reports, build the
wheel and source distribution. The run page shows the report summary, and the
run keeps two artifacts: `reports` and `package`. Runs are on the
[Actions page](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml).

### 10. Changing the code

1. Edit a model and add or update a test whose expected value you calculated by hand.
2. Run step 6, then step 7.
3. Update this README and the design document if a published number changed.
4. Commit and push; CI repeats the checks.

### Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `command not found: python` | No environment is active. Run `source .venv/bin/activate`, or use `python3`. |
| `command not found: green6g-...` | The package is not installed in the active environment. Repeat step 3. |
| `No module named green_6g_ran` with `python -m` | You are outside the repository root and the package is not installed. Change directory or repeat step 3. |
| `No module named pandas` (or `numpy`) | The `sweep` extra is missing. Run `python -m pip install -e ".[sweep]"`. |
| Results do not change after an edit | The package was installed without `-e`. Reinstall with step 3. |
| `git push` declined for email privacy | Set your commit email to your GitHub no-reply address: `git config user.email "<id>+<user>@users.noreply.github.com"`. |

## Repository layout

| Path | Content |
| --- | --- |
| `green_6g_ran/` | Installable package: the models, `bs_power` and `metrics` |
| `tests/` | Unit tests and execution tests |
| `scripts/generate_reports.py` | Report generator |
| `scripts/build_reference_pdf.py` | Builds the reference manual PDF from the documents and docstrings |
| `reports/` | Generated test results and simulation reports |
| `docs/technical-design.md` | Technical design document |
| `docs/Green-6G-RAN-reference.pdf` | Reference manual |
| `docs/pucch-energy-efficiency.md` | PUCCH notes and mechanism catalogue |
| `docs/papers/` | The three reference papers |
| `exports/` | Example and generated path-loss sweeps |
| `.github/workflows/ci.yml` | CI workflow |

## References

1. P. Frenger et al., "Energy Performance of 6G Radio Access Networks: A once
   in a decade opportunity", Ericsson white paper GFTL-24:001335, November 2024.
2. J. Shaibu, H. Oh, M. Seo, H. Han, G. Noh, T. Kim, I. Bang, "Toward green 6G
   RAN: A survey of energy-efficient mechanisms and 3GPP standardization
   efforts", ICT Express 12 (2026) 985-1007,
   [doi:10.1016/j.icte.2026.06.015](https://doi.org/10.1016/j.icte.2026.06.015).
3. A. Dandekar, J. Wegener, A. Rahman, J. Schulz-Zander, "Towards Application
   Level Energy Monitoring for Green 6G Networks", 5G-MeMU '24, ACM,
   [doi:10.1145/3694810.3700158](https://doi.org/10.1145/3694810.3700158).
4. 3GPP TR 38.864, "Study on network energy savings for NR", Release 18.
5. 3GPP TR 38.840, "Study on User Equipment (UE) power saving in NR", Release 16.

Repository code is licensed under [GPL-3.0](LICENSE). The bundled papers keep
their own licences.
