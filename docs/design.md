# Design document

Author: Rajib Dash

This document records what the three reference papers contribute, the
requirements taken from them, the model built for each requirement, where
every parameter comes from, and how each model is verified. Page numbers are
PDF page numbers of the files in [papers/](papers/).

## 1. Scope

The package models energy use in a radio access network at four levels:
uplink control resources (PUCCH), idle-mode signalling of a cell, network-wide
mechanism planning, and per-application accounting. The models are analytical
or small simulations written in Python, chosen over MATLAB so that they
install and run in CI without a licence.

They are illustrative. They do not implement 3GPP procedures, simulate a
waveform or channel, or reproduce any paper's measurement. 3GPP has not
published 6G specifications: 6G radio is studied in Release 20 and normative
specifications are planned for Release 21. Where a model uses NR
specifications, the mechanisms are candidates for 6G.

## 2. Sources

| Source | Kind | Used for |
| --- | --- | --- |
| Frenger et al., Ericsson white paper, November 2024 ([PDF](papers/6g-energy-performance.pdf)) | Industry position paper with one quantitative evaluation (Figure 4) | Idle-mode signalling model |
| Shaibu et al., ICT Express 12 (2026) 985-1007 ([PDF](papers/Toward%20green%206G%20RAN.pdf)) | Survey | Mechanism taxonomy, saving ranges, metrics, standardisation status |
| Dandekar et al., 5G-MeMU '24 ([PDF](papers/3694810.3700158.pdf)) | Measurement method and testbed results | Application energy and carbon attribution |
| 3GPP TS 38.211, 38.212, 38.213, 38.214, 38.300, 38.331 | NR specifications | PUCCH formats, sizing rules and configuration |
| 3GPP TR 38.864 clause 5.1 | Study report | Base-station power states |

### 2.1 Ericsson white paper

- Definition: energy performance is minimum network energy for given
  throughput, capacity and latency requirements; one poor component can spoil
  the system (p. 3).
- Where energy goes: RAN 76% of network energy; sites carry several
  generations of equipment, some over ten years old (p. 4).
- Traffic: almost all sessions are small, about 1% exceed 20 MB and those
  carry most of the volume. Average resource utilisation over 24 hours and all
  cells is about 20% in LTE and 6% in NR (p. 4). A cell most likely has no
  traffic and no users in a given millisecond; power should be proportional to
  load and near zero at zero traffic (p. 5).
- Lean design in three domains (pp. 6-7): shorter time footprint of
  system-information, paging and random-access signals; system information
  from a subset of transmission points; carriers without system information
  or mobility reference signals. Always-on transmissions: 4000 per second in
  4G, 50 in 5G, 5-10 proposed for 6G (Figure 3).
- Periodicity (pp. 7-8, Figures 4-5): with SSB, SIB1 and random-access
  reception every 160 ms instead of 20 ms, idle energy falls by 77%. Periods
  up to 1280 ms are evaluated; at 1280 ms a cell uses about twice the energy
  of deep sleep, but idle UEs cannot be expected to detect it. Synchronisation
  periods were 5 ms in 4G and 20 ms in 5G.
- Separation of concerns (pp. 8-12): idle-mode functions, target-cell
  measurements and serving-cell signals should use different signals, because
  a shared signal must meet the strictest requirement in every dimension.
  Connected-mode functions should rely on aperiodic, on-demand signals.
- Requirement management (pp. 13-14): energy use follows requirements more
  than traffic volume. Service requirements should be mapped to radio settings
  (linearity, RF power, bandwidth, antenna ports) and compute settings (power
  and clock gating, voltage and frequency scaling), limited in time and space.
- Conclusion (p. 15): a factor-of-four idle energy reduction from the 160 ms
  period, more with the node and frequency domains; observability of user
  experience and energy is required.

### 2.2 Survey

- Energy split: RAN about 73% of network energy, range 70-80%; PAs dominate
  the radio unit (Section 2.1). Without countermeasures 6G could use two to
  three times the energy of 5G (Section 1).
- Metrics (Table 4): bits per joule, kWh per TB, site power, energy per bit at
  the UE, area energy efficiency, and time-weighted energy saving gain against
  user-perceived throughput.
- Trade-offs (Section 2.3): energy against spectral efficiency, latency,
  reliability and densification. Design principle "less on, more off"
  (Section 2.4).
- Four domains with saving ranges, complexity and trade-off (Table 5); the
  values are in `green_6g_ran/energy_domains.py`. Suggested order: time,
  then frequency, then spatial, then power-domain hardware (Section 3.5).
- Measured examples (Section 3.5): wake-up signalling 9-33% less power than
  DRX with 9-34% more latency; a wake-up-receiver modem 140 mW to 100 mW at a
  25 ms delay bound; bandwidth reduction gives little once packet arrival
  probability exceeds about 0.04; antenna selection raised energy efficiency
  from 18.71 to 34.85 Mbit/J.
- AI/ML (Section 4): reinforcement learning with a reward that balances power,
  throughput and delay (Figure 6). Reported results (Section 4.5): traffic
  prediction error 8.481% and DU sleep time raised from 5 or 9 hours to 14;
  learned on/off switching 98.87% faster than optimisation with about 45%
  better energy efficiency than always-on; cell-switching gain 52% under a
  simplified power model and 17% under a realistic one; sleep control up to
  80% saving at a 50 ms latency bound, 75% at 20 and 10 ms, 20% at 1 ms, and
  about 5% when QoS has priority. Net gain must include the energy of
  training and inference.
- Standardisation (Section 5, Table 6): RRC inactive (the survey dates it to
  Release 16; NR has had the state since Release 15); Release 17
  small data transmission and RedCap; Release 18 network-side energy saving;
  Release 19 LP-WUS, enhanced wake-up receiver and on-demand SSB/SIB1
  standardised; Release 20 AI/ML energy management and energy KPIs under
  study; Release 21 directions anticipated only.
- Hardware and targets (Table 9, Section 8.2): PA efficiency 40-50% for 5G
  GaAs and 65-80% for 6G GaN/SiC/envelope tracking; operator site budgets of
  5-7 kW against more than 10 kW today; 50% site energy reduction target.
- Open problems (Section 7): no standard AI model lifecycle, no agreed energy
  measurement method or reference conditions, and migration from Release
  15-18 equipment.

The survey describes Release 19 as the start of 6G standardisation. 3GPP's
own plan places the 6G studies in Release 20 and specifications in
Release 21; this repository follows the 3GPP plan.

### 2.3 Application-level energy monitoring paper

- Context (p. 1): RAN 73% and core 13% of 5G network energy. Operators may
  need energy and carbon per slice, function, UE or application.
- Method (p. 2), four steps: (I) dynamic energy of the gNB and UPF containers
  from Kepler over the measurement time; (II) total packets per node from
  cAdvisor and per-application packets from IOAM traces; (III) the
  application's share of each node's energy by packet count, summed over gNB
  and UPF; (IV) joules to kWh times an emissions factor.
- Testbed (p. 3): one server, Kubernetes, OpenAirInterface in rfsimulator mode
  with a virtual UE, Open5GS, IOAM in IPv6 hop-by-hop headers, Jaeger,
  Prometheus. Uplink only, user plane only.
- Results (p. 4, Table 1): 10 Mbit/s for 60 minutes, 4.3 GB, 12,689 J, 0.90 g;
  25 Mbit/s, 10.5 GB, 30,597 J, 2.17 g. The gNB used twice the UPF's total
  energy but only about 10% of it could be attributed to traffic. A 2.5 times
  higher data rate doubled UPF energy and raised gNB energy 16 times.
- Emissions (pp. 3, 5): 258.6 g/kWh for the testbed's supply (58.9%
  renewable), 11 g/kWh for wind; the paper states a 22-fold reduction.
- Overhead (p. 5, Table 2): 152 bytes per packet, 11.83% of a 1284-byte
  packet and 14.02% of its 1084-byte payload.
- Limits (p. 5): equal energy per packet is assumed, although uplink costs
  more CPU than downlink at an OAI gNB, for which the paper proposes a scaling
  factor; control-plane energy is not measured; the radio is simulated.

## 3. Requirements and where they are implemented

| ID | Requirement | Source | Module | Tests |
| --- | --- | --- | --- | --- |
| R1 | Judge energy together with delivered and deferred traffic | Ericsson p. 3; survey Section 2.3 | `simulation` | `SimulationTests` |
| R2 | Learn a sleep policy from a reward that weighs energy against service | Survey Section 4.2.2, Figure 6 | `simulation` | `SimulationTests.test_learned_policy_compared_with_baseline` |
| R3 | Idle-cell energy as a function of signalling period, with sleep states and transition costs | Ericsson pp. 7-8; TR 38.864 5.1 | `lean_signaling.idle_power` | `LeanSignalingTests` |
| R4 | Idle signalling from a subset of nodes or carriers | Ericsson pp. 6, 11 | `lean_signaling.network_idle_power` | `LeanSignalingTests.test_silent_nodes_and_traffic_load` |
| R5 | Power against traffic load at observed utilisations | Ericsson pp. 4-5 | `lean_signaling.power_at_load` | same |
| R6 | Four-domain catalogue with ranges, complexity, trade-off and status | Survey Tables 5, 6 | `energy_domains.MECHANISMS` | `EnergyDomainTests` |
| R7 | Layered combination against the 50% target | Survey Sections 3.5, 9 | `energy_domains.layered_roadmap` | `EnergyDomainTests.test_layered_combination` |
| R8 | PA efficiency improvement | Survey Table 9 | `energy_domains.pa_supply_saving` | `EnergyDomainTests.test_pa_efficiency_and_invalid_input` |
| R9 | Share node energy between applications by packets, with an optional scaling factor | ACM pp. 2, 5 | `app_energy.attribute_energy` | `ApplicationEnergyTests` |
| R10 | Carbon from energy and an emissions factor | ACM pp. 2-3 | `app_energy.carbon_grams` | `ApplicationEnergyTests.test_carbon_and_telemetry_overhead_against_published_values` |
| R11 | Telemetry overhead | ACM p. 5 | `app_energy.telemetry_overhead` | same |
| R12 | Energy metrics: bits per joule, kWh per TB | Survey Table 4 | `metrics` | through `app_energy` |
| R13 | OFDM symbols occupied by PUCCH in the mirrored edge regions, per specified mechanism | NR specifications; PUCCH notes | `pucch_symbol_reduction` | `SpecificationRuleTests`, `LayoutTests` |
| R14 | PUCCH link margin and energy per format, carrier and TDD pattern | PUCCH notes | `pucch_energy_optimization_sim`, `pucch_energy_optimization_sim_tdd` | `BasicPUCCHTests`, `CarrierPUCCHTests` |
| R15 | Reproducible evaluation with recorded results | Survey Section 7.1.2 | `scripts/generate_reports.py`, CI workflow | `EntryPointTests` |

## 4. Models

### 4.1 Idle-mode signalling (`lean_signaling`)

Once per period `T` the cell transmits for `t_DL` and receives for `t_UL`,
then sleeps for the gap `g = T - t_DL - t_UL` in the cheapest allowed state.

```text
E_active = t_DL * P_DL + t_UL * P_UL
E_sleep  = min over states s with g > T_s of  P_s * g + E_s
P_avg(T) = (E_active + E_sleep) / T
saving   = 1 - P_avg(T) / P_avg(20 ms)
```

`T_s` and `E_s` are the total transition time and additional transition
energy of state `s`. TR 38.864 requires the sleep interval to exceed the
transition time; the additional energy is added to the sleep power over the
whole gap. With a fraction `f` of nodes or carriers signalling and the rest in
deep sleep, `P_net = f * P_avg(T) + (1 - f) * P_deep`. At utilisation `u`,
`P(u) = u * P_DL + (1 - u) * P_avg(T)`, which assumes that traffic does not
shorten the idle gaps.

Comparison with the paper:

| Quantity | Paper | Model |
| --- | --- | --- |
| Saving at 160 ms against 20 ms | 77% | 80.7% |
| Power at 1280 ms relative to deep sleep | about 2 | 2.3 |

The paper's burst composition is not published, so `t_DL = 2 ms` and
`t_UL = 1 ms` are assumptions and the agreement is not a reproduction.

### 4.2 Four-domain layering (`energy_domains`)

For bound `b` (low or high) and domain `d` with mechanisms `m`:

```text
s_d    = max over m in d of saving_b(m)
S(D)   = 1 - product over d in D of (1 - s_d)
```

Only the largest saving in a domain counts because mechanisms of one domain
act on the same idle resources (for example DRX and wake-up signalling).
Domains multiply the remaining energy, which never exceeds 100% and is more
conservative than adding. The survey calls power-domain gains additive; it
does not give a combination rule. PA supply power for a fixed RF output
changes by `1 - eta_old / eta_new`.

### 4.3 Application attribution (`app_energy`)

```text
E_node(app) = E_node * w_app * Pkt_node(app) / (sum_a w_a * Pkt_node(a) + Pkt_node(untraced))
E(app)      = E_gNB(app) + E_UPF(app)
CO2(app)    = E(app) / 3.6e6 * factor_g_per_kWh
```

With every weight `w` equal to 1 this is the paper's Step III. The weights
implement the scaling factor the paper proposes for streams that cost more
per packet. Untraced packets keep their share, so attributed energy never
exceeds the node's dynamic energy.

Check against the paper: 12,689 J and 30,597 J at 258.6 g/kWh give 0.911 g and
2.198 g; the paper reports 0.90 g and 2.17 g, 1.3% lower, without explanation.
258.6 / 11 = 23.5, where the paper states 22. 152 / 1284 = 11.84%, where the
paper prints 11.83%.

### 4.4 Traffic-aware sleep (`simulation`)

Two queues (downlink, uplink) receive seeded bursty arrivals. Each slot a
tabular Q-learning agent observes the queue lengths (capped at 2) and chooses
whether the gNB and the UE are awake; both must be awake to serve one packet
per direction. The reward is `4 * served - gNB energy - UE energy - 2 *
backlog`. Training and evaluation use different seeds. Costs are
dimensionless.

### 4.5 PUCCH symbol occupancy (`pucch_symbol_reduction`)

Two regions of `R` PRBs sit at the edges of a bandwidth part of `N` PRBs. A
block `k` PRBs in from the lower edge starts at PRB `k`; its mirror starts at
`N - k - M` for a block of `M` PRBs. Resources are placed first fit. With
"time" packing a PRB is filled across the slot before another is used; with
"end" packing the last symbols are filled across the region before earlier
ones. A hopping resource uses `floor(n/2)` symbols in one region and the rest
in the mirrored block.

Sizing rules from the specifications:

```text
PF1 cover codes     : floor(n/2) without hopping; floor(floor(n/2)/2) with hopping
PF3 DM-RS symbols   : n = 4: 1 (2 with hopping); n = 5..9: 2; n = 10..14: 2 (4 with additional DM-RS)
Coded bits per PRB  : PF2 8 * n * 2;  PF3 12 * (n - DM-RS) * 2      (QPSK)
CRC                 : 0 up to 11 bits, 6 for 12..19 bits, 11 from 20 bits
PRBs                : smallest M with  bits + CRC <= M * coded bits * maxCodeRate
                      (PF2: 1..16; PF3: 1,2,3,4,5,6,8,9,10,12,15,16)
UEs per PRB         : PF0 12 / 2^bits;  PF1 12 * cover codes;  PF2, PF3: 1
```

Outputs: occupied symbols in each region and in either, free symbols, longest
free run, PRBs and PRB-symbols used, and the sum of UE transmit symbols.
Periodic occasions are counted as `symbols * repetitions * slots per second /
period * active fraction`. The mechanism catalogue and results are in
[pucch-energy-efficiency.md](pucch-energy-efficiency.md), Section 11.

### 4.6 PUCCH link and energy (`pucch_energy_optimization_sim`, `..._tdd`)

Open-loop power control capped at 23 dBm, thermal noise per PRB, an
approximate required SNR per format, an exponential PA efficiency curve, UE
energy as power times transmit duration, and gNB power averaged over active
and sleeping symbols. The two modules use different approximations and
parameters and are not interchangeable.

## 5. Parameters and their provenance

| Parameter | Value | Source |
| --- | --- | --- |
| BS relative power: deep, light, micro sleep, active DL, active UL | 1, 25, 55, 280, 110 | TR 38.864 clause 5.1, Category 1, Set 1 |
| Transition time and additional energy: light, deep sleep | 6 ms and 90; 50 ms and 1000 | TR 38.864 clause 5.1 |
| Idle burst per period | 2 ms DL, 1 ms UL | Assumption |
| Utilisations shown | 6%, 20% | Ericsson p. 4 |
| Saving ranges, complexity, trade-offs | 12 mechanisms | Survey Table 5 |
| Combination rule | Maximum per domain, product across domains | Assumption |
| Target saving | 50% | Survey Sections 8, 9 |
| PA efficiency | 40-50% and 65-80% | Survey Table 9 |
| Site power | 10 kW today, 5-7 kW budget | Survey Section 8.2 |
| Emissions factors | 258.6 and 11 g/kWh | ACM p. 3 |
| IOAM header, packet, payload | 152, 1284, 1084 bytes | ACM p. 5 |
| Published energy and CO2 | 12,689 J, 30,597 J; 0.90 g, 2.17 g | ACM p. 4 |
| PF1 cover-code counts | Table | TS 38.211 Table 6.3.2.4.1-1 |
| PF3 DM-RS positions | Table | TS 38.211 Table 6.4.1.3.3.2-1 |
| PRB determination | Inequality | TS 38.213 clause 9.2.3 |
| PUCCH scenario | 51 PRBs, 6 per edge, 24 + 2 UEs, 24 bits, rate 0.25 | Assumption |
| Baseline CDM cap | 6 UEs per PRB | Assumption |
| Traffic model costs and reward weights | See `simulation.py` | Assumption |
| PUCCH link thresholds, PA curve, gNB powers | See the two modules | Assumption |

## 6. Assumptions and limits

1. No model simulates a waveform, channel, BLER, protocol timer or scheduler.
2. `lean_signaling` uses one burst and one contiguous gap per period and
   assumed burst durations. It ignores paging, on-demand signalling, UE cell
   search time and UE energy, which the paper names as the limit on long
   periods.
3. `energy_domains` composes indicative ranges whose baselines differ between
   mechanisms and between UE and network. Its output is a bound for
   discussion.
4. `app_energy` implements the calculation only. It does not collect Kepler or
   IOAM data, and it inherits the paper's equal-energy-per-packet assumption
   unless weights are supplied.
5. `pucch_symbol_reduction` counts occupancy. A free symbol is necessary for
   base-station sleep in that symbol but not sufficient: PUSCH, SRS, PRACH and
   hardware transition times also matter. Shorter resources lower the received
   energy per UCI bit, and the model does not check coverage. CDM capacities
   are orthogonality limits that delay spread reduces. All UEs use one format
   per UCI size.
6. `simulation` has dimensionless costs, no wake-up delay and no latency
   metric beyond backlog.
7. The PUCCH link models can report an energy saving for a configuration that
   fails their link-margin check.

## 7. Verification

Run from the repository root:

```sh
python -m compileall -q green_6g_ran tests scripts
python -m unittest discover -s tests -v
python scripts/generate_reports.py
```

Results of the last run are in [../reports/README.md](../reports/README.md):
every source compiled and all 30 tests passed on Python 3.12.10. CI repeats
this on Python 3.12 for every push and pull request and uploads the
reports ([workflow](../.github/workflows/ci.yml)).

What the tests establish:

- Specification rules reproduce the two TS 38.211 tables and hand-calculated
  PRB counts.
- Layouts never overlap, the baseline is mirror-symmetric, and each profile
  gives the hand-derived occupancy.
- Idle power equals the hand calculation at 20 ms and 160 ms, and sleep states
  respect their transition times.
- Layered savings equal the closed-form products.
- Attribution matches hand calculations and never exceeds node energy; carbon
  is within 2% of the paper's published values.
- Every command runs and prints its report.

They do not establish agreement with a live network.

## 8. Not implemented

- DRX, wake-up signal and BWP timers; carrier activation; antenna and beam
  adaptation; cell-free massive MIMO.
- RIS, terahertz, holographic MIMO and non-terrestrial networks, which the
  survey treats qualitatively.
- AI model lifecycle, federated learning, traffic prediction.
- Kepler, IOAM, Jaeger and Prometheus collection; control-plane energy.
- Mapping of service requirements to hardware configuration.
- Area energy efficiency and the energy-saving-gain against throughput metric.
