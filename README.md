# Green 6G RAN

[![CI](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml/badge.svg)](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml)

Python models and research notes on energy-efficient radio access networks,
built from three reference papers and the 3GPP NR specifications.
Author: Rajib Dash.

**Research prototype.** The models are simplified and their outputs are
illustrative, not measurements. Nothing here is a 3GPP implementation, and
3GPP has not yet published 6G specifications: 6G radio is a Release 20 study,
with normative work planned for Release 21. Mechanisms taken from NR
specifications are candidates for 6G, not 6G requirements.

## Quick links

| What | Where |
| --- | --- |
| CI status and run history | [GitHub Actions, CI workflow](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml) (available once the workflow file is pushed) |
| CI definition | [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| Test results | [reports/README.md](reports/README.md) (summary and per-test table), [reports/test-results.txt](reports/test-results.txt) (raw log) |
| Simulation reports | [reports/](reports/), one text file per model |
| Design document | [docs/design.md](docs/design.md): paper findings, equations, parameters, verification matrix |
| PUCCH notes and mechanism catalogue | [docs/pucch-energy-efficiency.md](docs/pucch-energy-efficiency.md) |
| Papers | [Ericsson white paper](docs/papers/6g-energy-performance.pdf), [Green 6G RAN survey](docs/papers/Toward%20green%206G%20RAN.pdf), [Application-level energy monitoring](docs/papers/3694810.3700158.pdf) |
| 3GPP NR physical layer | [TS 38.211](https://www.3gpp.org/ftp/Specs/archive/38_series/38.211/), [TS 38.212](https://www.3gpp.org/ftp/Specs/archive/38_series/38.212/), [TS 38.213](https://www.3gpp.org/ftp/Specs/archive/38_series/38.213/), [TS 38.214](https://www.3gpp.org/ftp/Specs/archive/38_series/38.214/) |
| 3GPP NR protocols | [TS 38.300](https://www.3gpp.org/ftp/Specs/archive/38_series/38.300/), [TS 38.321](https://www.3gpp.org/ftp/Specs/archive/38_series/38.321/), [TS 38.331](https://www.3gpp.org/ftp/Specs/archive/38_series/38.331/) |
| 3GPP energy studies | [TR 38.864](https://www.3gpp.org/DynaReport/38864.htm) (network energy savings), [TR 38.840](https://www.3gpp.org/DynaReport/38840.htm) (UE power saving) |
| License | [GPL-3.0](LICENSE) |

## What the reference papers say

Page numbers are PDF page numbers. Full notes are in
[docs/design.md](docs/design.md).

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

| Command | Module | Built from | What it computes |
| --- | --- | --- | --- |
| `green6g-pucch-symbols` | `pucch_symbol_reduction` | NR TS 38.211/213/331 | OFDM symbols and PRBs that PUCCH occupies in the two mirrored band-edge regions, for a baseline and each specified mechanism |
| `green6g-lean` | `lean_signaling` | Ericsson pp. 4-8; TR 38.864 power model | Idle-cell power versus signalling period, share of silent nodes, and load |
| `green6g-domains` | `energy_domains` | Survey Tables 5, 6, 9 | Four-domain catalogue and a layered what-if against the 50% target |
| `green6g-app-energy` | `app_energy` | ACM paper Section 3 | Per-application energy and CO2 from node energy and packet counts |
| `green6g-traffic` | `simulation` | Survey Sections 4.2.2, 4.5 | Q-learning sleep control versus always-on, with delivered and queued packets |
| `green6g-pucch` | `pucch_energy_optimization_sim` | PUCCH notes | Illustrative PUCCH link margin, UE energy and gNB sleep per format |
| `green6g-pucch-tdd` | `pucch_energy_optimization_sim_tdd` | PUCCH notes | The same per carrier, antenna count and TDD pattern |
| `green6g-sweep` | `autocsvexport` | Link-budget context | Path-loss sweep exported to CSV |

Limits that apply to all of them: no waveform or channel simulation, no
measured BLER, no protocol timers, no hardware validation. The two older PUCCH
link models use approximate thresholds and can report a saving for a
configuration that fails their own link-margin check. `lean_signaling` assumes
the burst durations; `energy_domains` assumes how domains combine;
`pucch_symbol_reduction` counts occupancy and does not show that a base
station can sleep in a free symbol. See [docs/design.md](docs/design.md),
Section 6.

## Results

Generated by `python scripts/generate_reports.py`; the complete outputs are in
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

Shortening resources cuts UE transmit time but frees no symbols for the base
station unless the resources are also aligned to the same trailing symbols.
Short formats free the most symbols and need twice the PRBs. Removing
intra-slot hopping alone empties one region and frees no symbols.

### Idle-mode signalling period

TR 38.864 relative powers, with an assumed burst of 2 ms downlink and 1 ms
uplink per period ([full report](reports/lean-signalling.txt)).

| Period | 20 ms | 40 ms | 80 ms | 160 ms | 320 ms | 640 ms | 1280 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Average power (deep sleep = 1) | 59.3 | 42.1 | 21.8 | 11.4 | 6.2 | 3.6 | 2.3 |
| Saving versus 20 ms | 0% | 28.9% | 63.1% | 80.7% | 89.5% | 93.9% | 96.1% |

The model gives 80.7% at 160 ms where the paper reports 77%, and 2.3 times
deep-sleep power at 1280 ms where the paper says about twice. The burst
composition is assumed, so this is agreement in kind, not a reproduction. At
6% utilisation, idle signalling is 77% of average power with a 20 ms period
and 39% with 160 ms.

### Four-domain layering

One mechanism per domain, domains multiplying the remaining energy
([full report](reports/energy-domains.txt)).

| Domains deployed | Low bound | High bound |
| --- | --- | --- |
| Time | 20.0% | 30.0% |
| Time + frequency | 32.0% | 47.5% |
| Time + frequency + spatial | 45.6% | 65.9% |
| All four | 56.5% | 76.1% |

Under these assumptions the 50% target needs all four domains at the low
bounds and three at the high bounds. The survey's ranges are indicative and
their baselines differ, so this is a what-if, not a prediction.

### Application energy and carbon

Applying the paper's stated 258.6 g/kWh to its published energy totals gives
0.911 g and 2.198 g, 1.3% above the 0.90 g and 2.17 g it reports; the paper
does not explain the difference. The same totals correspond to about
0.82 kWh/TB ([full report](reports/application-energy.txt)).

### Traffic-aware sleep control

With the default seeds and 1,000 slots, both policies delivered all 375
downlink and 345 uplink packets. Always-on used 3,114.75 energy units and the
learned policy 2,132.30 ([full report](reports/traffic-q-learning.txt)). These
are dimensionless values for one toy scenario.

## Install and run

Python 3.12 or later. From the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ".[sweep]"
```

The `sweep` extra installs NumPy and pandas, which only `green6g-sweep` needs;
`pip install .` is enough for everything else. Then run any command from the
Models table, for example:

```sh
green6g-pucch-symbols
green6g-lean
```

Without installing, run a module from the repository root, for example
`python -m green_6g_ran.pucch_symbol_reduction`.

`green6g-sweep` writes a timestamped CSV to `./exports/`. It generates points
at the requested step and includes the upper bound only when it lies on that
grid.

## Tests, reports and CI

```sh
python -m compileall -q green_6g_ran tests scripts
python -m unittest discover -s tests -v
python scripts/generate_reports.py
```

- The last local run on Python 3.12.10 compiled every source and passed all
  30 tests. The per-test table is in [reports/README.md](reports/README.md).
- `scripts/generate_reports.py` rewrites [reports/](reports/): compile result,
  test log, one report per model and the sweep CSV. It exits with status 1 if
  anything fails.
- The [CI workflow](.github/workflows/ci.yml) runs on every push and pull
  request with Python 3.12. It installs the package, compiles,
  tests, regenerates the reports, shows the summary on the run page and
  uploads `reports/` as an artifact. Runs appear on the
  [Actions page](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml).

The tests check model behaviour against hand-calculated values, the 3GPP
tables and the papers' published numbers. They do not show that the models
match a real network.

## Repository layout

| Path | Content |
| --- | --- |
| `green_6g_ran/` | Installable package: the eight models and shared metrics |
| `tests/` | Unit tests and command smoke tests |
| `scripts/generate_reports.py` | Report generator |
| `reports/` | Generated test results and simulation reports |
| `docs/design.md` | Design document |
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

Repository code is licensed under [GPL-3.0](LICENSE). The bundled papers keep
their own licences.
