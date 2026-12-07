# Green 6G RAN: Technical Design Document

| | |
| --- | --- |
| Author | Rajib Dash |
| Package | `green_6g_ran` 0.1.0, Python 3.12 or later |
| Status | Research prototype; models are illustrative, not validated against a network |
| Sources | Three papers in [papers/](papers/), 3GPP NR specifications, TR 38.864, TR 38.840 |

## How to read this document

Read the part that matches what you need. Each section stands on its own.

| You want to | Read |
| --- | --- |
| Understand what the software is for and what it is not | Sections 1 and 2 |
| See how the pieces fit together | Section 3 |
| Understand one model in depth: data, algorithm, equations, limits | The matching part of Section 4 |
| Run it, or follow what happens when it runs | Section 5 and the [README](../README.md) |
| Call it from your own code | Section 6 |
| Check where a number comes from | Section 7 |
| Judge how far the results can be trusted | Sections 8 and 9 |
| Know why it was built this way | Section 10 |

Every diagram is followed by an explanation of what it shows and why it
matters. Page numbers are PDF page numbers of the files in [papers/](papers/).

## 1. Purpose and scope

### 1.1 Problem

The radio access network uses most of a mobile network's energy: 76% according
to the Ericsson white paper (p. 4), about 73% according to the survey and the
application-energy paper. Most of that energy is spent when little or no
traffic is carried: average resource utilisation is about 6% in NR and 20% in
LTE (Ericsson, p. 4). Saving energy therefore means letting equipment do less
and sleep more without failing the service.

### 1.2 What the software does

It gives a small, inspectable model for each level at which that question is
asked:

| Level | Question | Model |
| --- | --- | --- |
| Uplink control resources | How many OFDM symbols must stay active for PUCCH? | `pucch_symbol_reduction`, two PUCCH link models |
| UE | What do DRX, a wake-up signal and a narrow BWP save, at what delay? | `ue_power` |
| Cell | What does idle-mode signalling cost, and what do sleep states and hardware scaling save? | `bs_power`, `lean_signaling`, `energy_domains` |
| Control policy | Can a learned policy sleep without deferring traffic? | `simulation` |
| Accounting | How much energy and CO2 belongs to one application? | `app_energy` |

### 1.3 Non-goals

- It is not a 3GPP protocol implementation, a link-level or system-level
  simulator, or a measurement tool.
- It does not simulate a waveform, a channel, block error rate, a scheduler or
  protocol timers beyond the simplified DRX of `ue_power`.
- It does not reproduce any paper's measurements. Where a model is compared
  with a published number, the comparison and its limits are stated.
- 3GPP has not published 6G specifications. 6G radio is a Release 20 study
  and normative work is planned for Release 21. Mechanisms taken from NR
  specifications are candidates for 6G.

## 2. Sources and the requirements taken from them

### 2.1 What each source contributes

**Ericsson white paper** (Frenger et al., November 2024). Energy performance
is minimum energy for given requirements (p. 3). Lean design should be
strengthened in time and extended to nodes and carriers (pp. 6-7). Sending
SSB, SIB1 and listening for random access every 160 ms instead of 20 ms saves
77% of idle energy; at 1280 ms a cell uses about twice the energy of deep
sleep (pp. 7-8, Figure 4). Idle-mode and connected-mode functions should use
separate signals (pp. 8-12). Service requirements should be mapped to hardware
settings and limited in time and space (pp. 13-14).

**Survey** (Shaibu et al., ICT Express 12, 2026). Four domains of saving
(time, frequency, spatial, power) with indicative ranges, complexity and
trade-offs (Table 5); metric types (Table 4); measured examples showing that
gains depend on load and latency bounds (Sections 3.5, 4.5); reinforcement
learning with an energy-versus-service reward (Section 4.2.2); 3GPP maturity
per mechanism (Table 6); PA efficiency and site budgets (Table 9, Section
8.2); no agreed energy measurement method (Section 7.1.2). The survey places
the start of 6G standardisation in Release 19; this document follows 3GPP's
plan of studies in Release 20 and specifications in Release 21. The survey
dates RRC inactive to Release 16; NR has had it since Release 15.

**Application-energy paper** (Dandekar et al., 5G-MeMU '24). A four-step
method (p. 2): measure dynamic energy of gNB and UPF containers, count packets
per application with IOAM, share each node's energy by packet count, convert
to CO2. Published totals (p. 4): 12,689 J and 0.90 g for a 10 Mbit/s stream,
30,597 J and 2.17 g for 25 Mbit/s. Limits (p. 5): equal energy per packet,
152 bytes of telemetry per packet, no control-plane energy, simulated radio.

**3GPP.** TS 38.211, 38.212, 38.213, 38.214, 38.300 and 38.331 define the
PUCCH formats, sizing rules and configuration fields. TR 38.864 clause 5.1
gives the base-station power model; TR 38.840 clauses 8.1.1 and 8.1.3 give the
UE power model.

### 2.2 Requirements and traceability

| ID | Requirement | Source | Implemented in | Verified by |
| --- | --- | --- | --- | --- |
| R1 | Report delivered traffic, backlog and delay with energy | Ericsson p. 3; survey 2.3 | `simulation.evaluate` | `SimulationTests` |
| R2 | Learn a sleep policy from an energy-versus-service reward | Survey 4.2.2 | `simulation.train` | `test_learned_policy_compared_with_baseline` |
| R3 | Charge an energy cost for waking a node | Survey 4.3.2 | `simulation.wake_energy` | `test_delay_wake_ups_and_wake_energy_are_accounted` |
| R4 | Base-station power states with transition time and energy | TR 38.864 5.1 | `bs_power.gap_energy` | `BSPowerTests` |
| R5 | Scale active power with antennas, bandwidth and PSD | TR 38.864 5.1; survey Table 5 | `bs_power.BSPowerModel.dl_power` | `test_active_power_scales_with_antennas_bandwidth_and_psd` |
| R6 | Map a capacity requirement to a hardware configuration | Ericsson pp. 13-14 | `bs_power.best_configuration` | `test_best_configuration_meets_the_capacity_at_lowest_power` |
| R7 | Idle energy against signalling period | Ericsson pp. 7-8 | `lean_signaling.idle_power` | `test_idle_power_falls_with_signalling_period` |
| R8 | Idle signalling from a share of nodes or carriers | Ericsson pp. 6, 11 | `lean_signaling.network_idle_power` | `test_silent_nodes_and_traffic_load` |
| R9 | A latency bound limits sleep depth | Ericsson pp. 13-14; survey 4.5 | `max_wake_ms` in `gap_energy`, `idle_power` | `test_latency_bound_limits_sleep_depth` |
| R10 | On-demand SSB/SIB1 | Survey 3.1.2 | `dl_probability` in `idle_power` | `test_latency_bound_and_on_demand_signalling` |
| R11 | Saving over a day of varying load | Survey Table 4 | `lean_signaling.daily_saving` | `test_daily_saving_is_bounded_by_the_idle_saving` |
| R12 | Four-domain catalogue and layered what-if | Survey Tables 5, 6 | `energy_domains` | `test_layered_combination` |
| R13 | Physical per-domain evaluation | Survey 3.5; TR 38.864 | `energy_domains.domain_contributions` | `test_physical_domain_contributions` |
| R14 | UE DRX, wake-up signal and BWP adaptation | Survey 3.1, 3.2.1; TR 38.840 | `ue_power.simulate` | `UEPowerTests` |
| R15 | Application energy by packet share, with scaling factor | ACM pp. 2, 5 | `app_energy.attribute_energy` | `ApplicationEnergyTests` |
| R16 | Carbon from energy; telemetry overhead | ACM pp. 2-5 | `app_energy.carbon_grams`, `telemetry_overhead` | `test_carbon_and_telemetry_overhead_against_published_values` |
| R17 | Accept real measurements | ACM p. 3 | `app_energy.read_measurements` | `test_measurements_are_read_from_csv` |
| R18 | PUCCH symbol occupancy in the mirrored edge regions per mechanism | NR specifications | `pucch_symbol_reduction` | `SpecificationRuleTests`, `LayoutTests` |
| R19 | PUCCH link margin and energy per format and carrier | PUCCH notes | two `pucch_energy_optimization_sim*` modules | `tests/test_pucch.py` |
| R20 | Energy metrics | Survey Table 4 | `metrics` | `MetricTests` |
| R21 | Reproducible, recorded evaluation | Survey 7.1.2 | `scripts/generate_reports.py`, CI | `EntryPointTests` |

## 3. Architecture

### 3.1 System context

```mermaid
flowchart LR
    user["Engineer or researcher"]
    ci["GitHub Actions"]
    subgraph inputs["Inputs"]
        params["Published parameters<br/>3GPP TR 38.864, TR 38.840,<br/>NR tables, paper values"]
        csv["Measurement CSV<br/>node energy and packet counts"]
    end
    subgraph repo["Repository"]
        cli["Commands<br/>green6g-*"]
        pkg["Package green_6g_ran"]
        tests["tests/"]
        gen["generate_reports.py"]
        reports["reports/"]
    end
    user --> cli
    user --> gen
    ci --> tests
    ci --> gen
    cli --> pkg
    tests --> pkg
    gen --> tests
    gen --> pkg
    gen --> reports
    params -.->|coded as defaults| pkg
    csv --> pkg
    reports --> user
```

The package has no service, database or network dependency. A person runs a
command, or CI runs the tests and the report generator; both end in the same
package code. Published parameters are compiled in as default values of
dataclasses, so a run without arguments reproduces the documented results.
The only runtime input file is the optional measurement CSV of `app_energy`.
The only outputs are text on standard output, the files in `reports/`, and the
sweep CSV.

### 3.2 Module structure

```mermaid
flowchart TD
    subgraph shared["Shared foundations"]
        metrics["metrics<br/>energy-efficiency metrics"]
        bs["bs_power<br/>sleep states, scaling,<br/>configuration choice"]
    end
    subgraph cell["Cell level"]
        lean["lean_signaling<br/>idle signalling energy"]
        dom["energy_domains<br/>four-domain evaluation"]
    end
    subgraph ue["UE level"]
        uep["ue_power<br/>DRX, wake-up signal, BWP"]
    end
    subgraph pucch["Uplink control"]
        psr["pucch_symbol_reduction<br/>occupancy and mechanisms"]
        p1["pucch_energy_optimization_sim<br/>link and energy"]
        p2["pucch_energy_optimization_sim_tdd<br/>by carrier and TDD pattern"]
    end
    subgraph other["Policy and accounting"]
        sim["simulation<br/>Q-learning sleep control"]
        app["app_energy<br/>attribution and carbon"]
        sweep["autocsvexport<br/>path-loss sweep"]
    end
    lean --> bs
    lean --> metrics
    dom --> bs
    dom --> lean
    dom --> metrics
    uep --> bs
    uep --> metrics
    app --> metrics
    p1 --> psr
    p2 --> psr
```

Arrows point from a module to what it imports. Two modules are foundations.
`metrics` holds unit conversions and efficiency ratios. `bs_power` holds the
sleep-state rule, which both the cell models and the UE model use, because
TR 38.864 and TR 38.840 define sleep states in the same way: a power, a total
transition time and an additional transition energy. The PUCCH link models
take the DM-RS symbol rule from `pucch_symbol_reduction`, so the table from
TS 38.211 exists once. `simulation`, `autocsvexport` and
`pucch_symbol_reduction` import nothing from the package and can be read
alone. There are no import cycles.

### 3.3 Time scales

```mermaid
flowchart LR
    a["OFDM symbol<br/>36 us at 30 kHz<br/><br/>pucch_symbol_reduction<br/>PUCCH link models"]
    b["Slot<br/>0.5 to 1 ms<br/><br/>simulation<br/>ue_power"]
    c["Signalling and<br/>DRX periods<br/>20 to 1280 ms<br/><br/>bs_power<br/>lean_signaling"]
    d["Hours and days<br/><br/>daily_saving<br/>energy_domains"]
    e["Measurement<br/>interval<br/>about an hour<br/><br/>app_energy"]
    a --> b --> c --> d --> e
```

Each box names a time scale and, below it, the models that work at that
scale. Each model works at one time scale. This is why they are separate modules
rather than one simulator: a sleep decision at symbol level (can the receiver
be off for ten symbols?) and one at period level (can the cell reach deep
sleep between bursts?) need different state and different parameters. The
sleep-state rule of `bs_power` links them: a gap is useful only if it exceeds
the transition time of a sleep state, which is 6 ms for light sleep and 50 ms
for deep sleep at the base station. A run of free PUCCH symbols, at most half
a millisecond, can therefore only reach micro sleep.

## 4. Detailed design

### 4.1 `bs_power`: base-station power states and scaling

**Responsibility.** Hold the TR 38.864 power model and answer three
questions: what does a gap without activity cost, what does transmitting cost
in a reduced configuration, and which configuration meets a demand at the
lowest power.

```mermaid
stateDiagram-v2
    direction LR
    ActiveDL: Active downlink, 280
    ActiveUL: Active uplink, 110
    Micro: Micro sleep, 55
    Light: Light sleep, 25
    Deep: Deep sleep, 1
    ActiveDL --> Micro: immediate
    ActiveUL --> Micro: immediate
    Micro --> ActiveDL: immediate
    Micro --> Light: gap over 6 ms, costs 90
    Light --> Deep: gap over 50 ms, costs 1000
    Light --> ActiveDL
    Deep --> ActiveDL
```

The numbers are relative powers of BS Category 1, Set 1, with deep sleep as 1.
The diagram shows why short gaps are worth little. Micro sleep is free to
enter but still draws 55. Light sleep draws 25 but needs a gap longer than
6 ms and costs 90 extra. Deep sleep draws 1 but needs more than 50 ms and
costs 1000. `gap_energy` evaluates every state the gap allows and returns the
cheapest:

```text
energy(state, gap) = power(state) * gap + transition_energy(state)
allowed(state)     = transition_ms(state) == 0
                     or (gap > transition_ms(state)
                         and (max_wake_ms is None or transition_ms(state) <= max_wake_ms))
```

`max_wake_ms` is a latency bound. It removes states whose transition time
exceeds the bound. The total transition time covers entering and leaving, so
comparing it with a wake-up bound is conservative.

**Scaling of active power** (TR 38.864 5.1):

```text
D        = P4 - P3                      (225 for Set 1)
P_DL     = P3 + s_a * ( A * D + (s_f * s_p / eta) * (1 - A) * D )
P_UL     = P3 + s_a * (P5 - P3)
carriers = P * (1 + 0.7 * (n - 1))      contiguous intra-band carriers
```

`s_a` is the fraction of active transceiver units, `s_f` the fraction of
bandwidth, `s_p` the power spectral density relative to the reference, `A` =
0.4 the share that scales only with antennas, and `eta` an efficiency factor
that is 1, or optionally 0.76 when `s_f * s_p < 0.5`.

```mermaid
flowchart TD
    start(["required capacity c, PSD s_p"]) --> enum["Enumerate antennas in 1, 0.5, 0.25<br/>and bandwidth in 1, 0.5, 0.25"]
    enum --> feas{"antennas x bandwidth<br/>at least c?"}
    feas -- no --> drop["Discard"]
    feas -- yes --> power["Compute P_DL"]
    power --> pick["Keep the lowest P_DL"]
    pick --> out(["antennas, bandwidth, power"])
```

`best_configuration` is the requirement-management step the Ericsson paper
describes: a service requirement becomes a hardware setting. Its feasibility
rule, capacity proportional to antennas times bandwidth, is an assumption of
this module; the loss of array gain with fewer antennas is not modelled. With
a quarter of the capacity needed, a quarter of the antennas at full bandwidth
(111.25) is cheaper than half of each (133.75) or full antennas at a quarter
of the bandwidth (178.75), because the antenna term scales everything inside
the bracket while the bandwidth term scales only the power-amplifier part.

**Limits.** Relative units only. One carrier unless `carriers_power` is used.
Antenna adaptation is instantaneous.

### 4.2 `lean_signaling`: idle-mode signalling

**Responsibility.** Average power of a cell without traffic as a function of
how often it signals, and what that means at a given load.

```mermaid
flowchart LR
    subgraph period["One signalling period T"]
        dl["Downlink burst<br/>SSB and SIB1<br/>t_DL at 280"] --> ul["Uplink listening<br/>random access<br/>t_UL at 110"] --> gap["Gap T - t_DL - t_UL<br/>cheapest allowed sleep state"]
    end
    gap --> next["Next period"]
```

A period is one burst followed by one contiguous gap. The average power is

```text
E_period = t_DL * P_DL + t_UL * P_UL + gap_energy(T - t_DL - t_UL)
P_idle   = E_period / T
```

Lengthening the period helps twice: the burst is paid less often, and the gap
becomes long enough for a deeper sleep state. At 20 ms the 17 ms gap reaches
only light sleep; from 80 ms the gap exceeds 50 ms and deep sleep is used.

Extensions, all built on the same period energy:

| Function or argument | Meaning | Formula |
| --- | --- | --- |
| `dl_probability` | On-demand SSB/SIB1: the burst is sent only when requested; the cell always listens | `q * E(with burst) + (1 - q) * E(listening only)` |
| `max_wake_ms` | Latency bound on the sleep state | passed to `gap_energy` |
| `network_idle_power` | Only a share `f` of nodes signals | `f * P_idle + (1 - f) * P_deep` |
| `power_at_load` | Traffic for a fraction `u` of time | `u * P_DL(s_a, s_f, s_p) + (1 - u) * P_idle` |
| `daily_saving` | Day of varying load | time-weighted energy saving over the profile |

**Comparison with the paper.**

| Quantity | Paper | Model |
| --- | --- | --- |
| Saving at 160 ms against 20 ms | 77% | 80.7% |
| Power at 1280 ms relative to deep sleep | about 2 | 2.3 |

The burst durations (2 ms downlink, 1 ms uplink) are assumed because the paper
does not publish them. The agreement shows the model has the same structure
as the paper's evaluation; it is not a reproduction.

**Limits.** `power_at_load` assumes traffic does not break up idle gaps, which
overstates sleep at higher loads. UE cell-search time and UE energy, which the
paper names as the limit on long periods, are not modelled. The daily load
shape is assumed; its mean matches the paper's 6%.

### 4.3 `energy_domains`: four domains, two evaluations

**Responsibility.** Hold the survey's catalogue and answer "how far do the
domains get together?" in two independent ways.

```mermaid
flowchart TD
    q(["How much do the four domains save?"])
    q --> a["A. What-if on survey ranges"]
    q --> b["B. Physical evaluation"]
    a --> a1["Largest saving per domain<br/>low or high bound, Table 5"]
    a1 --> a2["Multiply remaining energy<br/>across domains"]
    a2 --> a3(["Cumulative saving per layer,<br/>compared with the 50% target"])
    b --> b1["Baseline cell: full configuration,<br/>20 ms signalling, micro sleep only"]
    b1 --> b2["Change one domain at a time<br/>using bs_power and lean_signaling"]
    b2 --> b3(["Average power per domain<br/>and for all domains together"])
```

Method A uses published ranges and an assumed combination rule: within a
domain only the largest saving counts, because mechanisms of one domain act on
the same idle resources, and across domains the remaining energy is
multiplied. The ranges mix UE-side and network-side baselines, so A is a bound
for discussion.

Method B makes no use of the ranges. It computes the average power of one cell
from the TR 38.864 model:

| Row | Change from the baseline |
| --- | --- |
| Time: light and deep sleep | sleep states allowed in the idle gaps |
| Time: sleep states and 160 ms | also a longer signalling period |
| Spatial | fewest transceiver units meeting the capacity |
| Frequency | narrowest bandwidth meeting the capacity |
| Power | PSD halved (assumes 3 dB coverage headroom, not checked) |
| All domains | all of the above, antennas and bandwidth from `best_configuration` |

Method B shows something the ranges cannot: which domain matters depends on
load. At 6% utilisation the time domain saves 70% and the spatial domain 11%;
at 50% utilisation the order reverses (19% and 47%), because the time domain
acts on idle time and the others on active time.

### 4.4 `ue_power`: DRX, wake-up signal, BWP

**Responsibility.** Average UE power and packet delay under connected-mode
DRX, with and without a wake-up signal and a narrow monitoring BWP.

```mermaid
stateDiagram-v2
    direction LR
    Sleep: Sleep, cheapest state for the interval
    Monitor: Awake, PDCCH only, 100 x BWP scaling
    Receive: Awake, PDCCH and PDSCH, 300
    Sleep --> Monitor: cycle start, unless wake-up signal says no data
    Monitor --> Receive: packet waiting
    Receive --> Monitor: inactivity timer running
    Monitor --> Sleep: on-duration and inactivity timer expired
```

The simulation advances in 1 ms slots. A packet arrives with a fixed
probability per slot. The UE is awake during the on-duration of each cycle and
for the inactivity time after each reception. With a wake-up signal, the UE
spends one monitoring slot at the cycle start and stays asleep if nothing is
waiting. Each sleep interval is priced by `bs_power.gap_energy` with the UE's
states (deep 1, light 20, micro 45; transitions 20 ms and 450, 6 ms and 100).
The monitoring power is scaled by `0.4 + 0.6 * (X - 20) / 80` for a BWP of X
MHz (TR 38.840 8.1.3).

**Behaviour.** DRX saves 65% to 90% against continuous monitoring and adds 49
to 70 ms mean delay with a 160 ms cycle. The wake-up signal saves a further
37% at one packet per second, 7% at ten, and almost nothing at fifty, because
it only helps in cycles without data. The survey reports 9% to 33% from the
literature for the same mechanism.

**Limits.** Downlink only; one packet per slot; no HARQ or retransmission
timers; the BWP widens for data without switching delay; the wake-up signal
costs one PDCCH-only slot rather than a low-power receiver's power.

### 4.5 `pucch_symbol_reduction`: PUCCH occupancy in the mirrored edge regions

**Responsibility.** Place the PUCCH resources of one uplink slot in the two
PRB regions at the edges of the bandwidth part and count the OFDM symbols and
PRBs they occupy, for a baseline and for each mechanism the NR specifications
provide.

**Geometry.**

```text
PRB N-1  +----------------------------+  upper region (R PRBs)
   ...   |  mirror of the lower region |
PRB N-R  +----------------------------+
         |                            |
         |   PUSCH                    |
         |                            |
PRB R-1  +----------------------------+
   ...   |  lower region (R PRBs)     |
PRB 0    +----------------------------+
          symbol 0  ...  symbol 13
```

A block that starts `k` PRBs in from the lower edge starts at PRB `k`; its
mirror starts at `N - k - M` for a block of `M` PRBs. A hopping resource puts
its first `floor(n/2)` symbols in one block and the rest in the mirrored
block, so both regions are used by design.

```mermaid
classDiagram
    class Demand {
        small_ues, small_bits
        large_ues, large_bits
        small_ues_with_pusch, large_ues_with_pusch
        edge_small_ues, edge_large_ues
    }
    class Plan {
        short_formats, long_symbols
        large_long_format, pf4_occ_length, pi2_bpsk
        hopping, additional_dmrs
        packing, cdm_limit
        uci_on_pusch, max_code_rate
    }
    class EdgeRegions {
        bwp_prbs, region_prbs
        block(edge, offset, n_prbs)
        mirror(prb)
    }
    class PUCCHResource {
        fmt, prb, n_prbs
        start, n_symbols
        second_hop_prb, ues
        cells()
    }
    class Occupancy {
        occupied_symbols, free_symbols
        longest_free_run
        prbs_used, prb_symbols, ue_symbols
    }
    class Mechanism {
        key, title, reference
        effect, scope, changes
    }
    Mechanism ..> Plan : apply() sets fields
    Plan --> PUCCHResource : build_layout()
    Demand --> PUCCHResource : build_layout()
    EdgeRegions --> PUCCHResource : positions
    PUCCHResource --> Occupancy : evaluate()
```

`Demand` says what must be carried, `Plan` how the network chooses to
configure PUCCH, and `EdgeRegions` where it may go. `build_layout` turns the
three into placed `PUCCHResource` objects; `evaluate` reduces the placement to
an `Occupancy`. A `Mechanism` is a named change to a `Plan`, with the
specification clauses that define it. Keeping demand, policy and geometry
apart lets a mechanism be judged on the same demand as the baseline.

**Sizing rules** (the first two reproduce TS 38.211 tables and are tested
against them):

```text
PF1 cover codes     floor(n/2) without hopping; floor(floor(n/2)/2) with hopping
PF3/PF4 DM-RS       n = 4: 1 (2 with hopping); n = 5..9: 2; n = 10..14: 2 (4 with additional DM-RS)
Coded bits per PRB  PF2: 8 * n * 2
                    PF3: 12 * (n - DM-RS) * Qm
                    PF4: (12 / cover-code length) * (n - DM-RS) * Qm
CRC                 0 up to 11 bits, 6 for 12..19 bits, 11 from 20 bits
PRBs                smallest M with bits + CRC <= M * coded bits * maxCodeRate
                    PF2: 1..16; PF3: 1,2,3,4,5,6,8,9,10,12,15,16; PF4: 1
UEs per PRB         PF0: 12 / 2^bits; PF1: 12 * cover codes; PF4: cover-code length
```

**Layout algorithm.**

```mermaid
flowchart TD
    s(["Plan, Demand, EdgeRegions"]) --> req["Derive resource requests:<br/>format, PRBs, symbols, hopping, UEs<br/>large UCI first, edge UEs first"]
    req --> loop{"More requests?"}
    loop -- no --> done(["Layout"])
    loop -- yes --> cand["Next candidate position<br/>in packing order"]
    cand --> fits{"Overlaps an earlier resource?"}
    fits -- yes --> more{"Candidates left?"}
    more -- yes --> cand
    more -- no --> err(["ValueError: regions full"])
    fits -- no --> place["Place the resource"] --> loop
```

Placement is first fit. The order of candidates is the packing policy. With
"time" packing a PRB is filled across the slot before another PRB is used,
which uses few PRBs. With "end" packing the last symbols are filled across the
region before earlier symbols, which uses few symbols. A hopping resource
tries both hop orders on one PRB pair before moving to the next pair, so two
hopped resources share a pair in complementary halves. The algorithm is
deterministic and its cost is negligible: at most a few dozen resources, each
with at most `14 * 2 * R` candidates.

**Mechanisms.** Fifteen NR-specified mechanisms are catalogued in
`MECHANISMS`, each with its clauses and a scope that says how it is
quantified: seven change the slot layout, one is the PRB sizing rule, four
reduce how often the regions are used, two change the payload, and one
changes the repetitions needed for coverage. The catalogue and results are in
[pucch-energy-efficiency.md](pucch-energy-efficiency.md), Section 11.

**Main result.** Shortening resources reduces what each UE transmits but frees
no symbol unless the resources also share the same trailing symbols. With
coverage-limited UEs in the cell, short formats for the others free nothing
either; only compressing the long formats as well does.

**Limits.** Occupancy only. A free symbol is necessary for the base station to
sleep in it, not sufficient: PUSCH, SRS and PRACH in the slot and the
transition times of Section 4.1 also decide. No link budget: a resource 3.5
times shorter delivers 5.4 dB less energy per bit at equal power.
Code-multiplexing capacities are orthogonality limits.

### 4.6 PUCCH link and energy models

`pucch_energy_optimization_sim` and `pucch_energy_optimization_sim_tdd`
estimate, per PUCCH format and path loss, whether the link closes and how much
energy the UE and gNB use.

```mermaid
flowchart LR
    cfg["PUCCH configuration<br/>format, PRBs, symbols"] --> re["Resource elements<br/>DM-RS and UCI"]
    re --> snr_req["Required SNR<br/>approximate threshold"]
    pl["Path loss"] --> pc["Open-loop power control<br/>capped at 23 dBm"]
    pc --> snr["Achieved SNR<br/>noise per PRB, array gain"]
    snr --> margin{"Margin at least 0?"}
    snr_req --> margin
    pc --> pa["PA efficiency curve"] --> ue["UE energy<br/>power x transmit time"]
    cfg --> sleep["gNB idle symbols"] --> gnb["gNB annual uplink energy"]
    margin --> note["Savings are marked when the link fails"]
```

The two modules follow the same flow with different approximations and
default parameters, so their numbers are not interchangeable. The basic module
compares formats at three path losses; the TDD module adds carrier,
numerology, antenna count and TDD pattern. Required-SNR thresholds, the PA
efficiency curve and the gNB powers are assumptions of these modules. A saving
is annotated when the configuration it belongs to does not close the link in
the model.

### 4.7 `simulation`: learned sleep control

```mermaid
sequenceDiagram
    participant T as Traffic source
    participant E as Environment (queues, energy)
    participant A as Q-learning agent
    loop every slot
        T->>E: downlink and uplink arrivals
        E->>A: observation: queue states, previous awake flags if wake cost
        A->>E: action: gNB awake?, UE awake?
        E->>E: serve one packet per direction if both awake
        E->>A: reward = 4 x served - energy - 2 x backlog
        A->>A: update Q(observation, action)
    end
```

Each slot the agent sees how many packets wait in each direction (0, 1, or 2
and more) and chooses which nodes are awake. The reward pays for delivery and
charges for energy and backlog, so sleeping while packets wait is penalised.
Training uses learning rate 0.1, discount 0.9 and exploration falling from 0.3
to 0.05; evaluation uses a traffic seed that training never saw. When waking
has an energy cost, the observation also carries which nodes were awake in the
previous slot, because the cost of an action then depends on it.

`evaluate` reports offered, delivered and queued packets, mean and maximum
delay of delivered packets, wake-ups and energy, so that a policy cannot look
efficient by deferring traffic.

**Limits.** Dimensionless costs; a wake-up costs energy but no time; one
gNB-UE pair.

### 4.8 `app_energy`: attribution and carbon

```mermaid
flowchart LR
    k["Kepler<br/>energy per container"] --> csv["Measurement CSV<br/>read_measurements"]
    i["IOAM traces<br/>packets per application"] --> csv
    c["cAdvisor<br/>packets per node"] --> csv
    csv --> attr["attribute_energy<br/>per node"]
    w["Scaling factors<br/>optional"] --> attr
    attr --> total["application_energy<br/>sum over nodes"]
    total --> co2(["carbon_grams<br/>energy and CO2<br/>per application"])
    f["Emissions factor"] --> co2
```

The left column is the paper's testbed and lies outside this software. The
software starts at the CSV. For each node,

```text
E_node(app) = E_node * w_app * Pkt(app) / ( sum_a w_a * Pkt(a) + Pkt(untraced) )
E(app)      = sum over nodes of E_node(app)
CO2(app)    = E(app) / 3.6e6 * factor
```

With all weights 1 this is the paper's Step III. Untraced packets keep their
share, so the energy attributed never exceeds what the node used. A node is
any function with an energy reading and packet counts, so control-plane
functions can be included when measured.

**Check against the paper.** Its energy totals at its stated 258.6 g/kWh give
0.911 g and 2.198 g; it reports 0.90 g and 2.17 g, 1.3% lower, without
explanation. 258.6 / 11 is 23.5 where the paper states 22.

### 4.9 `metrics` and `autocsvexport`

`metrics` provides `joules_to_kwh`, `bits_per_joule`, `joules_per_bit`,
`kwh_per_terabyte`, `area_energy_efficiency`, `saving` and
`time_weighted_saving`. No bundled model has a deployment area, so
`area_energy_efficiency` is offered for the caller's own data.

`autocsvexport.run_path_loss_sweep` computes a generic link budget over a
range of path losses and writes it to CSV with PASS, MARGINAL or FAIL per
row. It needs NumPy and pandas and is independent of the other models.

## 5. Execution flows

### 5.1 One command

```mermaid
sequenceDiagram
    actor U as User
    participant S as Shell
    participant M as Module main()
    participant F as Model functions
    U->>S: green6g-lean  (or python -m green_6g_ran.lean_signaling,<br/>or python green_6g_ran/lean_signaling.py)
    S->>M: start interpreter, import module
    M->>F: call with default parameters
    F-->>M: results (dataclasses, floats)
    M-->>S: formatted tables on standard output
    S-->>U: report text
```

All three ways of starting a model reach the same `main()`. Modules that
import siblings add the repository root to the import path when started as a
file, so "Run Python File" in an editor works without installing the package.

### 5.2 Report generation

```mermaid
sequenceDiagram
    participant G as generate_reports.py
    participant P as Python subprocesses
    participant R as reports/
    G->>P: compileall green_6g_ran tests scripts
    P-->>G: exit status
    G->>R: compile-results.txt
    G->>P: unittest discover -s tests -v
    P-->>G: verbose test output
    G->>R: test-results.txt
    loop each model
        G->>P: python -m green_6g_ran.<model>
        P-->>G: report text
        G->>R: <model>.txt
    end
    G->>P: path-loss sweep
    P-->>R: path-loss-sweep.csv
    G->>R: README.md (environment, summary, per-test table)
    G-->>G: exit 1 if anything failed
```

The generator runs everything in fresh interpreter processes, so a report
shows what a user would see. It parses the verbose test output into one row
per test with the first line of the test's docstring, which is why every test
has a docstring that states what it verifies.

### 5.3 Continuous integration

```mermaid
flowchart LR
    push(["Push or<br/>pull request"]) --> setup["Checkout v6<br/>Python 3.12<br/>pip install"]
    setup --> check["compileall<br/>unittest"]
    check --> gen["generate_reports.py"]
    gen --> art1(["Job summary and<br/>artifact: reports"])
    check --> build["python -m build"]
    build --> art2(["Artifact: package<br/>wheel and sdist"])
```

Every push runs the same commands a developer runs locally. The report step
runs even when tests fail, so a failing run still shows which tests failed.
`actions/checkout` v6 is required because the repository uses Git's SHA-256
object format, which earlier versions cannot fetch.

### 5.4 Development workflow

```mermaid
flowchart TD
    a["Change a model"] --> b["Add or update a test with a hand-calculated expectation"]
    b --> c["python -m unittest discover -s tests"]
    c --> d{"Pass?"}
    d -- no --> a
    d -- yes --> e["python scripts/generate_reports.py"]
    e --> f["Update documents if numbers changed"]
    f --> g["Commit and push"]
    g --> h["CI repeats the checks and publishes artifacts"]
```

## 6. Interfaces

### 6.1 Commands

| Command | Module | Arguments |
| --- | --- | --- |
| `green6g-pucch-symbols` | `pucch_symbol_reduction` | none |
| `green6g-pucch` | `pucch_energy_optimization_sim` | none |
| `green6g-pucch-tdd` | `pucch_energy_optimization_sim_tdd` | none |
| `green6g-lean` | `lean_signaling` | none |
| `green6g-domains` | `energy_domains` | none |
| `green6g-ue-power` | `ue_power` | none |
| `green6g-app-energy` | `app_energy` | `--input FILE`, `--emissions-factor G_PER_KWH` |
| `green6g-traffic` | `simulation` | none |
| `green6g-sweep` | `autocsvexport` | none; writes `./exports/` |

### 6.2 Python API

Every public function and class has a docstring with arguments, units, return
value and errors. The main entry points:

| Module | Call | Returns |
| --- | --- | --- |
| `bs_power` | `BSPowerModel().dl_power(antennas, bandwidth, psd)` | relative power |
| | `gap_energy(model, gap_ms, max_wake_ms)` | `(state, energy)` |
| | `best_configuration(model, required_capacity, psd)` | `(antennas, bandwidth, power)` |
| `lean_signaling` | `idle_power(period_ms, max_wake_ms=, dl_probability=)` | `IdleResult` |
| | `power_at_load(utilisation, period_ms, ...)` | `(power, idle share)` |
| | `daily_saving(period_ms)` | fraction |
| `energy_domains` | `layered_roadmap(bound)` | `[(domain, cumulative saving)]` |
| | `domain_contributions(utilisation, required_capacity)` | `[(label, power)]` |
| `ue_power` | `simulate(DRXConfig(...), arrival_probability)` | `UEResult` |
| | `uplink_energy(symbols, full_power)` | relative energy |
| `pucch_symbol_reduction` | `apply(Plan(), *keys)` | `Plan` |
| | `evaluate(plan, demand, regions)` | `Occupancy` |
| | `build_layout(...)`, `render_grid(layout)` | resources, text map |
| | `min_prbs(...)`, `harq_ack_bits(...)`, `uci_payloads(...)`, `repetitions_needed(...)` | sizing values |
| `simulation` | `train(wake_cost=)`, `greedy(q)`, `evaluate(policy)` | Q-table, policy, result dict |
| `app_energy` | `read_measurements(path)`, `application_energy(nodes, weights)`, `carbon_grams(j, factor)` | nodes, joules, grams |

Errors: invalid input raises `ValueError` with a message naming the problem.
No function returns a sentinel for an error.

### 6.3 Measurement file

`app_energy --input` reads a CSV with one row per node and application:

```text
node,dynamic_energy_j,total_packets,application,application_packets
gNB,6000,1000000,video,500000
gNB,6000,1000000,sensor,100000
UPF,9000,1500000,video,500000
```

The energy and total of a node are repeated on its rows and must agree.

## 7. Parameters and provenance

| Parameter | Value | Source |
| --- | --- | --- |
| BS relative power: deep, light, micro, active DL, active UL | 1, 25, 55, 280, 110 | TR 38.864 5.1, Category 1 Set 1 |
| BS transitions: light, deep | 6 ms and 90; 50 ms and 1000 | TR 38.864 5.1 |
| BS scaling: A, eta, extra carrier | 0.4; 1 or 0.76; 0.7 | TR 38.864 5.1 |
| UE relative power: deep, light, micro, PDCCH-only, PDCCH+PDSCH, UL 0/23 dBm | 1, 20, 45, 100, 300, 250/700 | TR 38.840 8.1.1, FR1 |
| UE transitions: light, deep | 6 ms and 100; 20 ms and 450 | TR 38.840 8.1.1 |
| BWP scaling | 0.4 + 0.6 (X - 20) / 80 | TR 38.840 8.1.3 |
| PF1 cover codes; PF3/PF4 DM-RS | tables | TS 38.211 Tables 6.3.2.4.1-1, 6.4.1.3.3.2-1 |
| PRB determination | inequality | TS 38.213 9.2.3 |
| Survey saving ranges, PA efficiency, site budgets, 50% target | Table values | Survey Tables 5, 9; Sections 8, 9 |
| Emissions factors; IOAM sizes; published energy and CO2 | 258.6 and 11 g/kWh; 152, 1284, 1084 bytes; 12,689 J, 30,597 J | ACM pp. 3-5 |
| Utilisations 6% and 20% | NR and LTE averages | Ericsson p. 4 |
| Idle burst 2 ms DL, 1 ms UL | | Assumption |
| Daily load profile | 24 hourly values, mean 6.25% | Assumption |
| Capacity proportional to antennas x bandwidth | | Assumption |
| Domain combination rule (method A) | maximum per domain, product across | Assumption |
| PUCCH scenario | 51 PRBs, 6 per edge, 24 + 2 UEs, 24 bits, rate 0.25, CDM cap 6 | Assumption |
| DRX defaults | 160 ms cycle, 8 ms on, 20 ms inactivity | Assumption |
| Repetition gain 10 log10(N); DM-RS bundling gain | input | Assumption |
| Traffic model costs and reward weights | see `simulation.py` | Assumption |
| PUCCH link thresholds, PA curve, gNB powers | see the two modules | Assumption |

Values marked TR 38.864, TR 38.840 and the two TS 38.211 tables were checked
on 7 December 2026 against an online rendering of the documents
(itecspec.com), not the 3GPP source files.

## 8. Verification

### 8.1 Strategy

| Layer | What is checked | Where |
| --- | --- | --- |
| Rules from specifications | Table values and sizing results equal the published tables and hand calculations | `SpecificationRuleTests`, `BSPowerTests`, `UEPowerTests` |
| Model behaviour | Outputs equal closed-form hand calculations for chosen inputs; invariants hold (packets conserved, no overlap, energy not created) | every test class |
| Published numbers | Carbon and overhead within rounding of the paper | `ApplicationEnergyTests` |
| Invalid input | Each validation raises `ValueError` | every test class |
| Execution | Every command prints its report; every source and test file runs when started directly | `EntryPointTests` |
| Reproducibility | Same seed gives the same result | `SimulationTests`, `UEPowerTests` |

Expected values in tests are derived by hand from the published parameters and
written in the test's docstring, so a test does not restate the
implementation.

### 8.2 How to run

```sh
python -m compileall -q green_6g_ran tests scripts
python -m unittest discover -s tests -v
python scripts/generate_reports.py
```

Results of the last run are in [../reports/README.md](../reports/README.md).

### 8.3 What verification does not show

The tests show that the code computes what this document says it computes.
They do not show that the models match a real network: no model has been
compared with measurements, and the assumptions of Section 7 are untested.

## 9. Assumptions, limits and what is not modelled

### 9.1 Limits that apply to every model

No waveform, channel, block error rate or scheduler. Relative or dimensionless
energy units, except `app_energy`, which works in joules supplied by the
caller. One cell or one gNB-UE pair.

### 9.2 Not modelled, and why

| Topic from the sources | Reason |
| --- | --- |
| RIS, terahertz, holographic MIMO, non-terrestrial networks | The survey treats them qualitatively and gives no quantitative model |
| Cell-free massive MIMO, beam adaptation | Need a channel and deployment model that this package does not have |
| Loss of array gain and coverage with fewer antennas or lower PSD | Needs a link model; `best_configuration` assumes linear capacity |
| AI model lifecycle, federated learning | Architectural topics, not energy models |
| Traffic prediction for sleep control | The reported result depends on a specific data set |
| Collection of Kepler and IOAM data | Needs a testbed; `read_measurements` accepts its exports |
| HARQ, retransmission and BWP switching delays in `ue_power` | Kept out to keep the DRX model small |
| UE cell-search time for long signalling periods | Needs a cell-search model |
| Energy saving gain against user-perceived throughput as one metric | The survey names it without a formula; saving and delay are reported separately |

### 9.3 Known issues in the older modules

A line-by-line review of the two PUCCH link models and the sweep found these
points. They are documented rather than fixed, because fixing them changes
the published numbers of those models.

| Module | Issue |
| --- | --- |
| `pucch_energy_optimization_sim` | The module docstring describes power-control terms (numerology, format offset, closed loop) that the code does not apply; it applies `P0 + 10 log10(PRBs) + alpha x path loss`. |
| `pucch_energy_optimization_sim` | With hopping the gNB is taken as awake from the start symbol to the end of the slot whatever the resource length; the TDD module instead uses 14 minus the resource length. |
| `pucch_energy_optimization_sim` | `gnb_rx_antennas` and `bwp_prbs` are printed or stored but not used in a calculation; the 15 dB array gain is a separate parameter. |
| `pucch_energy_optimization_sim_tdd` | Each configuration has its own target power `p0_nominal_dbm`, so formats are not compared at equal target power. |
| `pucch_energy_optimization_sim_tdd` | Special slots count as whole uplink slots in the annual energy even when a format does not fit their uplink symbols; the fit is reported only. |
| `pucch_energy_optimization_sim_tdd` | The power boost for a high code rate is zero for all built-in configurations, so it never acts in the default study. |
| Both | The text maps of the PRB grid are fixed drawings, not derived from the configurations. |
| `autocsvexport` | The reported sensitivity cut-off uses the rounded margin while the PASS/FAIL status uses the unrounded one; the summary prints `nan` when no row qualifies; the default file name truncates non-integer bounds. |

Fixed in the same review: both link models now take the PF3 DM-RS symbol
count from `pucch_symbol_reduction.pf3_dmrs_symbols` (they previously
disagreed with each other and with TS 38.211 Table 6.4.1.3.3.2-1), both
validate their inputs, and both mark a saving whose configuration does not
close the link.

## 10. Design decisions

| Decision | Reason | Consequence |
| --- | --- | --- |
| Python, standard library only for the models | Runs anywhere and in CI without a licence; MATLAB was the alternative | NumPy and pandas only for the sweep |
| One module per time scale | Each needs different state and parameters (Section 3.3) | Models are small and independently testable |
| Sleep-state rule shared by BS and UE | Both 3GPP reports define sleep states the same way | One implementation, tested once |
| Published parameters as dataclass defaults | A run without arguments reproduces the documented numbers | Changing a scenario means passing a different dataclass |
| Demand, plan and geometry separated in the PUCCH model | A mechanism can be judged on the same demand as the baseline | `Mechanism` is a named change to `Plan` |
| DM-RS rule defined once | The two link models disagreed with each other and the table | They import it from `pucch_symbol_reduction` |
| Absolute imports with a path fallback | Files must run from an editor without installation | A four-line block in modules that import siblings |
| Reports committed and regenerated by script | Readers see results without running anything | Reports carry a timestamp and change on every regeneration |
| Tests state hand-calculated expectations | A test that restates the code proves nothing | Each test docstring shows the calculation |
| `actions/checkout` v6 | The repository uses SHA-256 object names | Earlier versions fail to fetch |

## 11. Glossary

| Term | Meaning |
| --- | --- |
| BWP | Bandwidth part: the part of the carrier a UE uses |
| CDM | Code-division multiplexing of several UEs in the same resource |
| CSI | Channel state information reported by the UE |
| DM-RS | Demodulation reference signal |
| DRX | Discontinuous reception |
| HARQ-ACK | Acknowledgement of downlink data |
| IOAM | In-situ operations, administration and maintenance: telemetry carried in packets |
| OCC | Orthogonal cover code |
| PF0 to PF4 | PUCCH formats 0 to 4 |
| PRB | Physical resource block, 12 subcarriers |
| PSD | Power spectral density |
| PUCCH, PUSCH | Physical uplink control and shared channels |
| SR | Scheduling request |
| SSB, SIB1 | Synchronisation signal block and system information block 1 |
| UCI | Uplink control information |

## 12. References

1. P. Frenger et al., "Energy Performance of 6G Radio Access Networks: A once
   in a decade opportunity", Ericsson white paper GFTL-24:001335, November 2024.
2. J. Shaibu, H. Oh, M. Seo, H. Han, G. Noh, T. Kim, I. Bang, "Toward green 6G
   RAN: A survey of energy-efficient mechanisms and 3GPP standardization
   efforts", ICT Express 12 (2026) 985-1007, doi:10.1016/j.icte.2026.06.015.
3. A. Dandekar, J. Wegener, A. Rahman, J. Schulz-Zander, "Towards Application
   Level Energy Monitoring for Green 6G Networks", 5G-MeMU '24, ACM,
   doi:10.1145/3694810.3700158.
4. 3GPP TR 38.864, "Study on network energy savings for NR", Release 18.
5. 3GPP TR 38.840, "Study on User Equipment (UE) power saving in NR", Release 16.
6. 3GPP TS 38.211, 38.212, 38.213, 38.214, 38.300, 38.331.
