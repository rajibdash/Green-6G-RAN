# 5G NR PUCCH Energy Efficiency Optimization: Reducing OFDM Symbol Occupancy (Including PF1 & PF3)

> Research notes only: numerical savings, deployment assumptions, and claims of
> standards alignment in Sections 1-10 are hypotheses, not validated results.
> The Python models use simplified assumptions and do not verify 3GPP compliance,
> actual BLER, scheduling feasibility, or hardware sleep support. 3GPP has not
> published a 6G PUCCH specification; the "6G" items in Sections 8-10 are
> research proposals. Section 11 lists the mechanisms that NR specifications
> define, with references and reproducible occupancy results. See the
> [README](../README.md) and [technical design document](technical-design.md) for model scope.

## 1. Executive Summary & Energy-Saving Mechanics

In 5G New Radio (NR), the **Physical Uplink Control Channel (PUCCH)** carries Uplink Control Information (UCI), including Hybrid Automatic Repeat Request Acknowledgments (HARQ-ACK), Scheduling Requests (SR), and Channel State Information (CSI). By default, network deployments prioritize cell-edge coverage by configuring **Long PUCCH formats (PF1, PF3, and PF4)** 
spanning 4 to 14 OFDM symbols and **Short PUCCH formats (PF0 & PF2)** spanning 1 to 2 OFDM symbols across a slot.

While long durations improve link budget via coherent combining and frequency hopping, they force both User Equipment (UE) and gNodeB (gNB) transceivers to remain active across nearly the entire slot duration—even when transmitting only 1 to 20 bits of control payload.

From an energy efficiency perspective—encompassing both **User Equipment (UE) battery life** (RF Power Amplifier active duration) and **gNodeB (gNB) Network Energy Savings (NES)** (baseband processing, RF receive chain duty cycling, and micro-sleep opportunities) — reducing the number of OFDM symbols occupied by PUCCH Physical Resource Blocks (PRBs) over the spectrum is a high-leverage optimization. 

This document provides a comprehensive technical analysis of how PUCCH symbol occupancy impacts energy consumption and details concrete, standards-aligned (3GPP TS 38.211, TS 38.213, TS 38.331, Release 15–18) architectural and algorithmic approaches to minimize OFDM symbol usage without compromising uplink coverage or UCI reliability.

### Why Reducing OFDM Symbols Saves Energy
1. **UE Power Amplifier (PA) Duty-Cycle Reduction:** The RF Power Amplifier dominates UE uplink power consumption. Compressing a PUCCH transmission from 14 symbols down to 1–2 symbols (using Short PUCCH) or 4–6 symbols (using optimized Long PUCCH) reduces PA on-time by **55% to 93%**, allowing the UE baseband and RF front-end to enter micro-sleep immediately after transmission.
2. **gNB Symbol-Level Micro-Sleep (Cell DTX/DRX):** Modern 5G base stations utilize dynamic transceiver shutdown (turning off DACs/ADCs, power amplifiers, and baseband processing chains) during empty OFDM symbols. Eliminating scattered, long-duration PUCCH transmissions creates contiguous symbol blocks free of uplink reception, maximizing gNB deep-sleep opportunities.
3. **Elimination of Intra-Slot Frequency Hopping Overhead:** Long PUCCH formats typically split transmissions into two hops (`startingPRB` and `secondHopPRB`) across slot boundaries. Concentrating PUCCH into fewer symbols or localized PRBs reduces RF retuning overhead and baseband channel estimation cycles.

---

## 2. 3GPP NR PUCCH Format Architecture & Resource Footprint

Per **3GPP TS 38.211 (Section 6.3.2)** and **TS 38.213 (Section 9.2)**, NR defines five PUCCH formats categorized by symbol duration and payload capacity:

| PUCCH Format | Classification | OFDM Symbols (`nrofSymbols`) | PRB Allocation (`nrofPRBs`) | UCI Payload Size | Multiplexing Capacity per PRB | Primary Use Case |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Format 0 (PF0)** | Short PUCCH | **1 – 2** | 1 PRB | 1 – 2 bits | Up to 12 UEs (Cyclic Shift) | Fast HARQ-ACK, SR |
| **Format 1 (PF1)** | Long PUCCH | **4 – 14** | 1 PRB | 1 – 2 bits | Up to 84 UEs (12 CS × 7 OCC) | Cell-edge HARQ-ACK, SR |
| **Format 2 (PF2)** | Short PUCCH | **1 – 2** | 1 – 16 PRBs | > 2 bits | 1 UE per PRB set (FDM) | CSI reports, Multi-bit ACK |
| **Format 3 (PF3)** | Long PUCCH | **4 – 14** | 1 – 16 PRBs | > 2 bits | 1 UE per PRB set (FDM) | High-capacity CSI + HARQ-ACK |
| **Format 4 (PF4)** | Long PUCCH | **4 – 14** | 1 PRB | > 2 bits | 2 or 4 UEs (Pre-DFT OCC) | Medium CSI + HARQ-ACK |

---

## 3. Spectrum Grid Architecture & Full PRB Mapping Details

In 5G NR, PUCCH resources are placed at the **upper and lower edges of the Bandwidth Part (BWP)** to preserve a contiguous central block of PRBs for Physical Uplink Shared Channel (PUSCH) single-carrier / DFT-s-OFDM efficiency.

### 3.1 Full Time-Frequency PRB Grid Topology (14-Symbol Uplink Slot)

The diagram below illustrates a standard 14-symbol uplink slot (Symbols `l = 0` to `l = 13`) across a 50-PRB BWP (`PRB 0` to `PRB 49`), contrasting **Legacy Coverage-Centric Mapping** (Long PF1/PF3 with Intra-Slot Hopping) against **Energy-Optimized Mapping** (Short PF0/PF2 + Compressed PF1/PF3):

```text

PRB Index   | Sym 0 | Sym 1 | Sym 2 | Sym 3 | Sym 4 | Sym 5 | Sym 6 | Sym 7 | Sym 8 | Sym 9 | Sym 10| Sym 11| Sym 12| Sym 13|
------------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+
PRB 49      |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  | <-- Legacy Hop 1/2
PRB 48      |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  | <-- Legacy Hop 1/2
PRB 47      |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  | [PF3*] | [PF3*] | [PF3*] | [PF3*] | <-- Opt. PF3 (4-sym)
PRB 46      |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  | [PF3*] | [PF3*] | [PF3*] | [PF3*] | <-- Opt. PF3 (FDM)
PRB 45      |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  | [PF1*] | [PF1*] | [PF1*] | [PF1*] | <-- Opt. PF1 (4-sym)
PRB 44      |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  | [PF2*] | [PF2*] | <-- Opt. PF2 (Freq Exp)
PRB 43      |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  | [PF2*] | [PF2*] | <-- Opt. PF2 (Freq Exp)
...         |       |       |       |       |       |       |       |       |       |       |       |       |       |       |
PRB 25 (Mid)|  PUSCH / gNB Micro-Sleep Zone (Idle Symbols 0..9 when no PUSCH scheduled)                                 |
...         |       |       |       |       |       |       |       |       |       |       |       |       |       |       |
PRB 3       |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  | [PF0*] | <-- Opt. PF0 (1-sym)
PRB 2       |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  | [PF1*] | [PF1*] | [PF1*] | [PF1*] | <-- Opt. PF1 (4-sym)
PRB 1       |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  | <-- Legacy Hop 2/1
PRB 0       |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF1  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  |  PF3  | <-- Legacy Hop 2/1
------------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+-------+
gNB State   | <----------- Legacy: gNB Active All 14 Symbols -----------> | <--- Optimized: 10 Symbols Sleep ---> | Active|

```

### 3.2 Intra-PRB Resource Element (RE) Structure by Format

As we know, each PRB spans **12 subcarriers (`k = 0..11`)** in frequency. 
Understanding how Reference Signals (DMRS) and UCI symbols are mapped inside a PRB 
and explains why PF1 and PF3 PUCCH formats consume extra symbols and how to compress 
them for energy saving purpose (feasible or not):

#### A. PUCCH Format 1 (PF1) Intra-PRB Grid (4-Symbol vs. 14-Symbol)
PF1 alternates **DMRS symbols** (even relative indices `0, 2, 4...`) and 
**UCI data symbols** (odd relative indices `1, 3, 5...`) across all __12 subcarriers__ 
using computer-generated low-PAPR base sequences and Orthogonal Cover Codes (OCC):

```text

Subcarrier (k) | Sym 10 (Rel 0) | Sym 11 (Rel 1) | Sym 12 (Rel 2) | Sym 13 (Rel 3) |
---------------+----------------+----------------+----------------+----------------+
k = 11         |      DMRS      |   UCI (BPSK/   |      DMRS      |   UCI (BPSK/   |
k = 10         |      DMRS      |      QPSK)     |      DMRS      |      QPSK)     |
...            |      DMRS      |   UCI + OCC    |      DMRS      |   UCI + OCC    |
k = 1          |      DMRS      |   UCI + OCC    |      DMRS      |   UCI + OCC    |
k = 0          |      DMRS      |   UCI + OCC    |      DMRS      |   UCI + OCC    |
---------------+----------------+----------------+----------------+----------------+

```
* **14-Symbol PF1:** Uses 7 DMRS symbols + 7 UCI symbols (OCC length $N_{	ext{SF}} = 7$ without hopping, or $3 + 4$ with hopping).
* **4-Symbol Optimized PF1:** Uses **2 DMRS symbols + 2 UCI symbols** (OCC length $N_{	ext{SF}} = 2$), cutting airtime by **71.4%** while maintaining coherent demodulation and CDM multiplexing.

#### B. PUCCH Format 3 (PF3) Intra-PRB Grid (4-Symbol vs. 14-Symbol)
PF3 uses DFT-s-OFDM (transform precoding) where DMRS occupies dedicated full OFDM symbols, 
and UCI occupies all 12 subcarriers of the remaining symbols (per **3GPP TS 38.211 Table 6.4.1.3.3.2-1**):

```text
Subcarrier (k) | Sym 10 (Rel 0) | Sym 11 (Rel 1) | Sym 12 (Rel 2) | Sym 13 (Rel 3) |
---------------+----------------+----------------+----------------+----------------+
k = 0..11      |  UCI (DFT-s)   |      DMRS      |  UCI (DFT-s)   |  UCI (DFT-s)   |  <-- 4-Symbol PF3 (No Hop)
```
* **14-Symbol PF3 (with Hopping):** Uses 4 DMRS symbols (`l = 1, 5, 8, 12`) + 10 UCI symbols (`10 × 12 = 120 REs/PRB`).
* **4-Symbol Optimized PF3 (No Hopping):** Uses **1 DMRS symbol (`l = 1`) + 3 UCI symbols (`l = 0, 2, 3`)**, yielding `3 × 12 = 36 REs/PRB`. When expanded to **3 PRBs** (`3 × 36 = 108 REs`), it delivers nearly identical coding rate and payload capacity as a 1-PRB 14-symbol allocation in **28.5% of the time**.

---

## 4. Deep-Dive Optimization for PUCCH Format 1 (PF1) & Format 3 (PF3)

While switching to Short PUCCH (PF0/PF2) offers the largest energy savings for cell-center/mid-cell UEs, 
**PF1 and PF3 remain indispensable** for cell-edge coverage, high-capacity CSI, and multi-UE CDM multiplexing. 
Below is the exact methodology to optimize PF1 and PF3 in the spectrum grid. Lets see the mechanisms...

### 4.1 Optimizing PUCCH Format 1 (PF1)

1. **Symbol Duration Compression (`nrofSymbols`: 14 → 4 or 6):**
   * Reduce `PUCCH-format1.nrofSymbols` from 14 to **4 symbols** (for mid-cell/weak-cell UEs) or **6 symbols** (for deep cell-edge UEs).
   * **Power-Time Trade-off:** Because reducing symbols from 14 to 4 lowers total integrated energy by $10 \log_{10}(14/4) = 5.44	ext{ dB}$, the UE increases transmit power spectral density (PSD) via fractional power control (up to $P_{	ext{CMAX}}$). Because RF PA efficiency peaks near maximum output power (avoiding deep power back-off), transmitting at higher power for 4 symbols consumes **~55–65% less total energy (Joules)** than transmitting at lower power across 14 symbols.
2. **High-Density CDM Stacking via Cyclic Shift & OCC:**
   * A single 4-symbol PF1 PRB supports **up to 24 simultaneous UEs** (`12 Cyclic Shifts` × `2 Time-Domain OCCs` $[+1, +1]$ and $[+1, -1]$).
   * Instead of assigning separate PRBs or staggered symbol positions to different UEs, pack all cell-edge HARQ-ACK/SR UEs into the **same 1 PRB and same 4-symbol window** (`startingSymbolIndex = 10`, `nrofSymbols = 4`).
3. **Disable Intra-Slot Frequency Hopping (`intraSlotFrequencyHopping = disabled`):**
   * In 4-symbol PF1, enabling hopping splits the allocation into 2 symbols per hop (only 1 DMRS + 1 UCI symbol per hop), degrading channel estimation and requiring an extra DMRS symbol in some configurations. Keeping PF1 localized in a single PRB at the band edge eliminates RF retuning and maximizes coherent combining across the 4 symbols.

### 4.2 Optimizing PUCCH Format 3 (PF3)

1. **Time-to-Frequency Trading (Symbol Compression + PRB Expansion):**
   * PF3 supports `nrofPRBs` $\in \{1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 16\}$ and `nrofSymbols` $\in \{4..14\}$.
   * Replace a `1 PRB × 14 Symbols` PF3 resource (120 UCI REs) with a **`4 PRBs × 4 Symbols` PF3 resource** (`4 PRBs × 3 UCI symbols × 12 subcarriers = 144 UCI REs`).
   * **Energy Impact:** The UE gets **20% more UCI Resource Elements** (enabling a lower, more robust code rate) while shutting off its PA **10 symbols earlier** (71.4% reduction in symbol duration).
2. **DMRS Overhead Minimization (`additionalDMRS = false`):**
   * In 4-symbol PF3 without frequency hopping, 3GPP TS 38.211 places only **1 DMRS symbol** (at relative symbol `l = 1`), achieving a **75% UCI RE efficiency** (`3/4` symbols carry data).
   * By contrast, enabling intra-slot frequency hopping on 4-symbol PF3 forces **2 DMRS symbols** (`l = 0` and `l = 2`), dropping UCI efficiency to **50%** (`2/4` symbols carry data) and requiring double the PRBs to carry the same UCI payload. Therefore, **disable intra-slot hopping** on compressed PF3 for low/medium-mobility UEs.
3. **Dynamic Switching Between PF2 and Compressed PF3:**
   * Configure **Resource Set 1** (payload > 2 bits) with:
     * **Resources 0–3:** 2-symbol **PF2** (2 to 8 PRBs) for UEs with pathloss $< 	ext{PL}_{	ext{thresh}}$ (e.g., $< 125	ext{ dB}$).
     * **Resources 4–7:** 4-symbol **PF3** (2 to 6 PRBs) for power-limited UEs with pathloss $\ge 	ext{PL}_{	ext{thresh}}$, utilizing DFT-s-OFDM's **~2–3 dB lower Peak-to-Average Power Ratio (PAPR)** compared to CP-OFDM PF2.

---

## 5. Additional System-Level Spectrum & Scheduling Optimizations

### 5.1 Dynamic Link Adaptation (Short PF0/PF2 vs. Compressed Long PF1/PF3)
Configure two tiers within `PUCCH-ResourceSet` via RRC (`PUCCH-Config`) and dynamically switch per slot using the **3-bit PUCCH Resource Indicator (PRI)** in DCI Formats `1_0` / `1_1` / `1_2`:
* **Tier 1 (Good/Moderate SINR — ~75–85% of UEs):** Select **1-symbol PF0** (1–2 bits) or **1-to-2-symbol PF2** (multi-PRB, >2 bits).
* **Tier 2 (Cell-Edge / Power-Limited — ~15–25% of UEs):** Select **4-symbol PF1** (CDM-stacked) or **4-symbol PF3** (multi-PRB, low PAPR).

### 5.2 TDD Special Slot Consolidation & Boundary Alignment
* **Align All PUCCH to Slot End (`startingSymbolIndex` = `14 - nrofSymbols`):**
  * Place 1-symbol PF0 at `Sym 13`, 2-symbol PF2 at `Sym 12–13`, and 4-symbol PF1/PF3 at `Sym 10–13`.
  * This leaves **`Sym 0` through `Sym 9` completely empty** whenever no PUSCH is scheduled, creating a deterministic **10-symbol contiguous micro-sleep window** for the gNB baseband/RF chain.
* **Exploit TDD Special Slot (`S`-Slot) Uplink Symbols:**
  * In standard TDD patterns (e.g., `DDDSU` with `10:2:2` symbol split), map 1–2 symbol PF0/PF2 directly into the 2 uplink symbols (`UpPTS`) of the `S`-slot, allowing a full `U`-slot to enter deep sleep when uplink traffic is light.

### 5.3 UCI Multiplexing onto PUSCH (UCI Piggybacking)
* Per **3GPP TS 38.213 Section 9.3**, whenever a UE has an active PUSCH grant in the same slot as a scheduled PUCCH (including periodic CSI on PF3 or HARQ-ACK on PF1), multiplex the UCI onto PUSCH Resource Elements and **drop the PUCCH transmission entirely**.
* **Energy Benefit:** Eliminates simultaneous PUCCH + PUSCH transmission, avoids multi-cluster PA power back-off (MPR), and frees the edge PUCCH PRBs.

---

## 6. Quantitative Comparison: Legacy vs. Energy-Optimized Configuration

The table below compares a standard coverage-first PUCCH configuration against an energy-optimized configuration across a 14-symbol slot (30 kHz SCS, 100 MHz / 273 PRBs):

| Metric / Parameter | Legacy (Coverage-First) | Energy-Optimized (Hybrid PF0/PF2 + Compressed PF1/PF3) | Impact / Energy Gain |
| :--- | :--- | :--- | :--- |
| **1–2 Bit UCI Format (Cell Center)** | PF1 (`14 symbols`, 1 PRB) | **PF0 (`1 symbol`, 1 PRB)** | **-92.9% OFDM symbols** |
| **1–2 Bit UCI Format (Cell Edge)** | PF1 (`14 symbols`, hopping) | **PF1 (`4 symbols`, no hop, CDM stacked)** | **-71.4% OFDM symbols** |
| **>2 Bit CSI/ACK (Cell Center)** | PF3 (`14 symbols`, 1 PRB) | **PF2 (`2 symbols`, 4–6 PRBs)** | **-85.7% OFDM symbols** |
| **>2 Bit CSI/ACK (Cell Edge)** | PF3 (`14 symbols`, 1 PRB, hop) | **PF3 (`4 symbols`, 3–4 PRBs, no hop)** | **-71.4% OFDM symbols** |
| **Starting Symbol Alignment** | `Sym 0` (Full-slot occupancy) | **`Sym 10` (PF1/3), `Sym 12` (PF2), `Sym 13` (PF0)** | **10 contiguous idle symbols** |
| **UE PA Active Duty Cycle (Avg)** | ~100% of UL slot | **~7% to 28% of UL slot** | **~70–90% UE RF energy saved** |
| **gNB Symbol Micro-Sleep Window** | 0 symbols (blocked by PF1/3) | **Up to 10–13 symbols per idle UL slot** | **~25–40% gNB PA/TRX savings** |

---

## 7. Implementation Checklist & Key Trade-Offs

### Step-by-Step Optimization Workflow

1. **Audit UCI Payload & Pathloss Distribution:** Measure the CDF of UE Pathloss and UCI bit-widths (`HARQ-ACK` codebook size + `CSI` report size) to determine the split between Short PUCCH (PF0/PF2) and Compressed Long PUCCH (PF1/PF3).
2. **Reconfigure `PUCCH-ResourceSet`:**
   * Set `ResourceSet 0` (1–2 bits) with 1-symbol PF0 resources (`startingSymbolIndex = 13`) for normal SINR and 4-symbol PF1 resources (`startingSymbolIndex = 10`, CDM cyclic shifts `0, 3, 6, 9` + OCC `0, 1`) for cell-edge UEs.
   * Set `ResourceSet 1` (>2 bits) with 2-symbol PF2 resources (`nrofPRBs = 2..8`, `startingSymbolIndex = 12`) and 4-symbol PF3 resources (`nrofPRBs = 2..4`, `startingSymbolIndex = 10`, `intraSlotFrequencyHopping = disabled`).
3. **Tune Closed-Loop Power Control (`p0-Nominal` & `alpha`):**
   * Increase `p0-PUCCH` by **3–5 dB** when transitioning from 14-symbol PF1/PF3 to 4-symbol PF1/PF3 or 1–2 symbol PF0/PF2 so that target BLER (1% for HARQ-ACK, 10% for CSI) is maintained without retransmissions.
4. **Enable Dynamic PRI Selection & gNB Micro-Sleep:**
   * Activate gNB scheduler logic to select the shortest valid PUCCH resource via DCI PRI based on real-time SRS/PUSCH SINR estimates, and enable gNB symbol-level PA muting across `Sym 0–9`.

### Engineering Trade-Offs to Monitor

* **Spectral Efficiency vs. Time Occupancy:** Expanding PF2 and compressed PF3 across 3–8 PRBs consumes more frequency resources in `Sym 10–13`. Ensure edge PRB allocations do not fragment PUSCH resource allocation (`RIV` Type 1 contiguous allocation) during peak uplink throughput hours.
* **High-Speed Mobility Impact:** Disabling intra-slot frequency hopping and reducing DMRS to 1 symbol in 4-symbol PF3 works well for pedestrian/urban mobility ($< 60	ext{ km/h}$). For high-speed rail or highway cells ($> 120	ext{ km/h}$), retain `additionalDMRS = true` on PF3 to prevent Doppler-induced channel estimation errors.
* **Cell-Edge Coverage Boundary:** At extreme cell edge where the UE hits maximum transmit power ($23	ext{ dBm}$ for Power Class 3) even with 4-symbol PF1/PF3, retain a fallback 8-to-14 symbol PF1/PF3 resource in the RRC resource set exclusively for UEs reporting Power Headroom (`PHR`) $\le 0	ext{ dB}$.

## 8. PUCCH (Physical Uplink Control Channel) Optimizations

Although PUCCH carries fewer bits than PUSCH, its frequent, periodic, and narrowband transmissions 
keep the UE RF chain active and prevent gNB sleep transitions.

### A. Channel State Information (CSI) Compression
* **AI/ML Two-Sided CSI Autoencoders:**
  * Replaces bulky Type-I/Type-II codebook matrices with a **UE-side neural encoder** that compresses high-dimensional channel eigenvectors into a compact latent vector, reconstructed by a **gNB-side neural decoder**. This shrinks PUCCH Formats 2/3/4 payload sizes by **50–80%** while preserving massive MIMO beamforming accuracy.
* **Event-Driven & Differential CSI Reporting:**
  * Suppresses periodic CSI transmissions when channel variation remains below a learned threshold, transmitting only delta updates when angular or delay profiles shift.

### B. HARQ-ACK & Scheduling Request (SR) Streamlining
* **Deferred, Bundled, and Group HARQ-ACK:**
  * Instead of waking up the UE transmitter immediately after every downlink slot, 6G bundles multiple HARQ-ACK bits into a single scheduled PUCCH occasion aligned with DRX active windows or gNB wake cycles.
* **NACK-Only HARQ Feedback:**
  * Configured for high-reliability traffic; the UE remains completely silent on successful decoding (ACK) and transmits on PUCCH only when a decoding failure (NACK) occurs.
* **Lean & Contention-Based Scheduling Requests (SR):**
  * Replaces dedicated periodic SR opportunities with shared contention-based SR pools or piggybacked buffer status indicators, avoiding empty periodic PUCCH allocations.

### C. Unified Control Signaling & Beam Management
* **Trigger Decoupling & Unified MAC-CE Reporting:**
  * Consolidates fragmented Layer-1 PUCCH reports and Layer-2 MAC Control Elements (e.g., Power Headroom Report, Buffer Status Report, Beam Failure Recovery) into a single unified transmission burst.
* **AI-Predicted Beam Tracking (Zero-Overhead Beam Management):**
  * Reduces periodic L1-RSRP/SINR beam reporting on PUCCH by forecasting UE trajectory and blockage events using historical beam measurements and sensor fusion.
* **Sequence-Based Non-Coherent PUCCH Formats:**
  * Enhances Format 0/1 sequence design with low-PAPR Zadoff-Chu / computer-generated sequences that require **no DMRS**, maximizing link budget at extreme cell edges.

---

## 9. Joint PUSCH & PUCCH Cross-Channel Optimizations

| Optimization Mechanism | Target Channels | Energy-Saving Principle | Primary Beneficiary |
| :--- | :--- | :--- | :--- |
| **Adaptive UCI-on-PUSCH Multiplexing** | PUCCH + PUSCH | Piggybacks HARQ-ACK and compressed CSI onto active PUSCH slots instead of transmitting simultaneous PUCCH + PUSCH, preserving single-carrier low PAPR. | **UE** (Avoids dual-channel PAPR spike & PA back-off) |
| **TDD Channel Reciprocity Exploitation** | SRS + PUSCH/PUCCH | Uses sparse uplink Sounding Reference Signals (SRS) for downlink precoding, eliminating heavy CSI feedback on PUCCH. | **UE & gNB** (Cuts PUCCH duty cycle by >60%) |
| **Aligned UL/DL Active Windows** | PDCCH + PDSCH + PUSCH + PUCCH | Synchronizes DL reception and UL control/data transmission into tight micro-bursts so RF components power down together. | **UE & gNB** (Maximizes deep-sleep duration) |
| **Sub-Band Full-Duplex (SBFD) / XDD** | PUSCH + PUCCH | Dedicates continuous uplink sub-bands within TDD carriers, allowing low-power narrowband PUCCH/PUSCH transmissions over longer durations without waiting for TDD UL slots. | **UE** (Reduces peak transmit power density) |

---

## 10. Key Engineering Trade-Offs in 6G Uplink EE

* **Latency vs. Sleep Depth:** Aggregating PUCCH HARQ-ACKs and batching CG-PUSCH packets maximizes UE and gNB deep sleep, but increases Round-Trip Time (RTT). 6G resolves this via **QoS-aware sleep profiles** (e.g., URLLC bypasses bundling; eMBB/mMTC uses aggressive aggregation).
  
* **AI Inference Compute vs. RF Transmission Savings:** Running neural CSI encoders or link-adaptation models consumes baseband compute power ($P_{\text{compute}}$). To ensure net energy savings, 6G employs **quantized, pruned, or hardware-accelerated NPUs** where $\Delta P_{\text{RF}} \gg P_{\text{compute}}$.
  
* **Coverage vs. Spectral Efficiency:** Switching to FDSS-DFT-s-OFDM extends cell-edge uplink coverage and PA efficiency, but caps peak spatial multiplexing layers compared to multi-layer CP-OFDM at cell center.

---












## 11. Specified mechanisms for reducing PUCCH symbols in the mirrored edge regions

PUCCH resources sit in two PRB regions at opposite edges of the uplink
bandwidth part, mirrored about its centre, so that PUSCH keeps a contiguous
block between them. This section lists every mechanism found in the NR
specifications that reduces the OFDM symbols those regions occupy, and gives
the occupancy that `green_6g_ran/pucch_symbol_reduction.py` computes for each.

**Status.** These are NR mechanisms (Releases 15 to 18). 3GPP is studying 6G
radio in Release 20 and plans normative specifications in Release 21; no 6G
PUCCH specification exists, so the list is a set of candidates. The list
covers what was found in TS 38.211, 38.212, 38.213, 38.214, 38.300 and 38.331
and is not guaranteed to be exhaustive.

### 11.1 Catalogue

| # | Mechanism | NR reference | Effect on the edge regions | In the model |
| --- | --- | --- | --- | --- |
| 1 | Short formats PF0 and PF2 | TS 38.211 6.3.2.3, 6.3.2.5; TS 38.213 9.2.2; TS 38.331 `PUCCH-format0`, `PUCCH-format2` | 1-2 symbols instead of 4-14; PF2 widens to 1-16 PRBs | Slot layout |
| 2 | Shorter long formats PF1, PF3 (and PF4) | TS 38.331 `nrofSymbols` 4..14; TS 38.211 6.3.2.4, 6.3.2.6 | 4 symbols instead of 14 for UEs that need a long format | Slot layout |
| 3 | Common trailing start symbol | TS 38.331 `startingSymbolIndex` | Resources share the last symbols and spread over PRBs, so the occupied symbols coincide | Slot layout |
| 4 | Cyclic-shift and cover-code multiplexing | TS 38.211 6.3.2.3, Table 6.3.2.4.1-1; TS 38.213 9.2.3; TS 38.331 `initialCyclicShift`, `timeDomainOCC` | More PF0/PF1 UEs per PRB, leaving room in the trailing symbols | Slot layout |
| 5 | No intra-slot frequency hopping | TS 38.331 `intraSlotFrequencyHopping`; TS 38.213 9.2.1; TS 38.211 Tables 6.3.2.4.1-1, 6.4.1.3.3.2-1 | A resource stays in one region; 4-symbol PF3 needs 1 DM-RS symbol instead of 2; PF1 keeps all its cover codes | Slot layout |
| 6 | No additional DM-RS on PF3/PF4 | TS 38.331 `additionalDMRS`; TS 38.211 Table 6.4.1.3.3.2-1 | 2 instead of 4 DM-RS symbols for 10-14 symbol resources, so more UCI per symbol | Slot layout |
| 7 | UCI multiplexed on PUSCH | TS 38.213 9.3; TS 38.212 6.3.2 | A UE whose PUSCH overlaps its PUCCH sends no PUCCH | Slot layout |
| 8 | PRB expansion at the configured code rate | TS 38.213 9.2.3, Table 9.2.5.2-1; TS 38.331 `nrofPRBs`, `maxCodeRate` | PF2/PF3 use the fewest PRBs that keep the code rate, trading PRBs for symbols | Always applied |
| 9 | Longer scheduling-request periodicity | TS 38.213 9.2.4; TS 38.331 `SchedulingRequestResourceConfig` | Fewer slots contain SR resources | Occasion count |
| 10 | Longer periodic CSI period, or aperiodic CSI on PUSCH | TS 38.214 5.2.1.4; TS 38.331 `CSI-ReportConfig` | Fewer slots contain CSI on PUCCH | Occasion count |
| 11 | Repetition only where needed | TS 38.213 9.2.6; TS 38.331 `nrofSlots`, `pucch-RepetitionNrofSlots` (Rel-17) | A per-resource factor avoids repeating every PUCCH of the cell | Occasion count |
| 12 | Cell DRX | TS 38.300 15.4.2.3 (Rel-18) | UEs send no SR in the cell DRX non-active duration | Occasion count |
| 13 | DM-RS bundling over repetitions | TS 38.331 `DMRS-BundlingPUCCH-Config` (Rel-17) | Joint channel estimation can lower the repetitions needed | Repetition count |
| 14 | HARQ-ACK codebooks and spatial bundling | TS 38.213 9.1.2, 9.1.3; TS 38.331 `harq-ACK-SpatialBundlingPUCCH` | Several acknowledgements share one PUCCH; bundling halves a two-codeword payload | Payload size |
| 15 | HARQ-ACK and CSI in one PUCCH | TS 38.213 9.2.5.2; TS 38.331 `simultaneousHARQ-ACK-CSI` | HARQ-ACK and CSI are delivered in one transmission instead of two | Transmission count |

Checked on 7 December 2026 against an online rendering of the specifications
(itecspec.com), not the 3GPP source documents: TS 38.211 Tables
6.3.2.4.1-1 and 6.4.1.3.3.2-1, the PRB inequality of TS 38.213 9.2.3,
`pucch-RepetitionNrofSlots` in TS 38.213 9.2.6, TS 38.300 15.4.2.3,
`DMRS-BundlingPUCCH-Config` in TS 38.331, and the TR 38.864 power model. The
remaining clause numbers and field names are cited from the specifications'
structure and should be confirmed against the release in use.

### 11.2 Scenario

A 51-PRB bandwidth part with 6 PUCCH PRBs at each edge. One uplink slot
carries 24 UEs with 2-bit UCI and 2 UEs with 24-bit UCI at `maxCodeRate`
0.25. The baseline uses 14-symbol PF1 and PF3 with intra-slot hopping,
additional DM-RS and at most 6 code-multiplexed UEs per PRB, filling each PRB
across the slot. Six of the small-UCI UEs and one large-UCI UE also hold a
PUSCH grant that the scheduler can place over their PUCCH symbols.

### 11.3 Results

Each mechanism applied alone to the baseline:

| Plan | Lower region symbols | Upper region symbols | Occupied (either) | Free | PRBs | PRB-symbols | UE transmit symbols |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Baseline | 14 | 14 | 14 | 0 | 6 | 84 | 364 |
| 1 Short formats | 10 | 2 | 10 | 4 | 10 | 28 | 28 |
| 2 Shorter long formats | 12 | 12 | 14 | 0 | 6 | 40 | 104 |
| 3 Trailing start symbol | 14 | 14 | 14 | 0 | 6 | 84 | 364 |
| 4 Full code multiplexing | 14 | 14 | 14 | 0 | 4 | 42 | 364 |
| 5 No hopping | 14 | 0 | 14 | 0 | 6 | 84 | 364 |
| 6 No additional DM-RS | 14 | 14 | 14 | 0 | 6 | 84 | 364 |
| 7 UCI on PUSCH | 14 | 14 | 14 | 0 | 4 | 56 | 266 |

Combined profiles:

| Profile | Mechanisms | Occupied | Free (contiguous) | PRBs | PRB-symbols | UE transmit symbols |
| --- | --- | --- | --- | --- | --- | --- |
| Compressed long formats | 2, 3, 4, 5 | 4 | 10 | 5 | 20 | 104 |
| Short formats | 1, 3, 4, 5 | 3 | 11 | 12 | 28 | 28 |
| Short formats with UCI on PUSCH | 1, 3, 4, 5, 7 | 2 | 12 | 11 | 16 | 20 |

Periodic occasions at 30 kHz subcarrier spacing (2000 slots per second):

| Configuration | Region symbols per second |
| --- | --- |
| SR on 1-symbol PF0, period 10 slots | 200 |
| SR on 1-symbol PF0, period 80 slots | 25 |
| SR, period 10 slots, cell DRX active 25% of the time | 50 |
| Periodic CSI on 2-symbol PF2, period 20 slots | 200 |
| Periodic CSI on 2-symbol PF2, period 160 slots | 25 |
| 4-symbol PF1, period 10 slots, 2 repetitions | 1600 |
| 4-symbol PF1, period 10 slots, no repetition | 800 |

Cell with coverage-limited UEs (6 of the 24 small-UCI UEs and 1 of the 2
large-UCI UEs keep long formats whatever the others use):

| Profile | Occupied | Free (contiguous) | PRBs | UE transmit symbols |
| --- | --- | --- | --- | --- |
| Baseline | 14 | 0 | 6 | 364 |
| Compressed long formats | 4 | 10 | 6 | 104 |
| Short formats for the other UEs only | 14 | 0 | 12 | 118 |
| Hybrid: short for the others, compressed long for edge UEs | 4 | 10 | 12 | 48 |

Format options, which change PRBs and not symbols:

| Case | Resources | PRBs |
| --- | --- | --- |
| 4 UEs with 11-bit UCI on PF3, one UE per PRB | 8 | 8 |
| The same on PF4, cover-code length 2 | 6 | 6 |
| The same on PF4, cover-code length 4 | 5 | 6 |
| Compressed long profile, 24-bit UCI, QPSK | 3 | 5 |
| The same with pi/2-BPSK | 3 | 9 |

Payload mechanisms, as symbols one UE transmits:

| Case | Bits | 14-symbol long formats | Short formats |
| --- | --- | --- | --- |
| HARQ-ACK for 2 PDSCH x 2 codewords | 4 | 14 | 2 |
| The same with spatial bundling | 2 | 14 | 1 |
| HARQ-ACK (2 bits) and CSI (24 bits) in separate PUCCHs | 2 + 24 | 28 | 3 |
| The same in one PUCCH | 26 | 14 | 2 |

Repetitions needed for a link shortfall, where the DM-RS bundling gain is an
input because it depends on the link:

| SNR shortfall | No bundling | 2 dB bundling gain |
| --- | --- | --- |
| 3.0 dB | 2 | 2 |
| 5.4 dB (14 to 4 symbols) | 4 | 4 |
| 8.0 dB | 8 | 4 |

The full output, including maps of both regions, is in
[../reports/pucch-symbol-occupancy.txt](../reports/pucch-symbol-occupancy.txt).

### 11.4 What the results show

- With coverage-limited UEs in the cell, short formats for the other UEs free
  no symbol, because the long resources still span the slot. Only the hybrid
  profile, which also compresses the long resources, frees symbols.
- No single mechanism frees a symbol in this scenario except short formats.
  Shorter long formats cut UE transmit symbols by 71% (364 to 104), but under
  time-first packing the resources still cover all 14 symbols between them.
- Alignment to a common trailing start symbol is what turns shorter resources
  into free symbols: 10 contiguous symbols with compressed long formats, 11
  with short formats.
- Short formats free the most symbols and use twice the PRBs of the baseline
  (12 against 6), because PF2 needs 5 PRBs for 24 bits at code rate 0.25.
- Removing hopping empties the mirrored region and frees no symbols. Its
  contribution is indirect: 2 PRBs instead of 3 for a 4-symbol PF3, and 24
  instead of 12 PF1 UEs per PRB.
- Removing additional DM-RS changes nothing here because the 14-symbol PF3
  already fits one PRB. It matters when a payload is close to a PRB boundary.
- The symbol reductions in the Section 6 table (13/14, 10/14 and 12/14 of the
  symbols) are confirmed as arithmetic. Its energy percentages are not: this
  model does not compute energy.

### 11.5 Limits

- Occupancy only. A free symbol is necessary for the base station to sleep in
  it, not sufficient: PUSCH, SRS and PRACH in the same slot and hardware
  transition times also decide.
- No link budget. A resource 3.5 times shorter delivers 5.4 dB less energy per
  UCI bit at the same power; UEs at maximum power cannot compensate. The
  illustrative link models are `pucch_energy_optimization_sim.py` and
  `pucch_energy_optimization_sim_tdd.py`.
- Code-multiplexing capacities are orthogonality limits; delay spread and
  near-far effects reduce the usable number.
- Coverage is an input: the model is told which UEs are coverage-limited and
  does not derive it from a link budget.
- Repetition gain is taken as 10 log10(N) and the DM-RS bundling gain is
  supplied by the caller.
- pi/2-BPSK is modelled only through its lower bits per symbol; its benefit, a
  lower peak-to-average power ratio, is not.
