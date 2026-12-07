# Green-6G-RAN. _Work In Progress_

<!--[![CI](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml/badge.svg)](https://github.com/rajibdash/Green-6G-RAN/actions/workflows/ci.yml) 
-->

Energy efficiency (EE) in a radio access network depends on both delivered
traffic and the energy consumed by the gNB and its UEs. Minimizing power alone
can increase queueing delay or leave traffic unserved; comparisons should
therefore include delivered traffic, backlog, energy and, where possible,
latency and coverage.

The perspectives:
* 6G Radio - what we can offer and demonstrate low consumtion? New KPI informations. if L1/PHY (BB L1 Lower) compute is heavy due to AI-Native algo? is Radio using Neural receivers?
* 6G Base station/gNB - UL and DL optimization to compress/reduce OFDM symbols? directional Digital beamforing to users?
* AI-Based Energy Saving on node is applying legacy features based on monitoring current n/w traffic or predicting traffic volume in advance via AI algo.(Supported)
* Dynamic Cell/TRP/SCell Control: Enable fine-grained power state management through cell DTX/DRX, TRP on/off control, and SCell dormancy with fast (de)activation coordinated by real-time traffic context.
* On-Demand Signaling as Norm: Shift from periodic to on-demand transmission for SS/PBCH/SIB1 to reduce baseline power consumption while preserving accessibility for idle and low-activity UEs.

## Mechanisms and standardization

| Area | Candidate mechanisms | Trade-offs and status |
| --- | --- | --- |
| gNB downlink (DL) | Adapt transmit power, bandwidth and active antenna resources to traffic; sleep unused cells or radio chains. | Reducing resources or sleeping can affect coverage, capacity, and wake-up delay. Coordination with neighboring cells may be needed. |
| gNB uplink (UL) | Adapt receive resources and schedule UL transmissions to aggregate activity; sleep idle receive chains where hardware permits. | Aggregation can increase delay; UL reception and coverage must remain adequate. |
| UE DL and UL | Use discontinuous reception (DRX), adapt monitoring and transmission activity, and schedule traffic in bursts to allow idle periods. | Longer sleep periods reduce energy but can increase latency and missed opportunities. |
| AI-assisted RAN | Predict traffic and choose sleep, resource allocation or DRX configurations subject to service constraints. | Training/inference energy, prediction errors, fairness and safe fallback policies must also be considered. |

These are research directions, not a claim that every mechanism is mandated by
3GPP or is available in every deployment. 3GPP NR specifications provide the
existing context: [TS 38.300](https://www.3gpp.org/ftp/Specs/archive/38_series/38.300/)
describes NR and NG-RAN, while

[TS 38.321](https://www.3gpp.org/ftp/Specs/archive/38_series/38.321/)
defines MAC procedures including DRX. Consult the relevant release and
specification for actual behavior and configuration.

For further context, [TR 38.840](https://www.3gpp.org/DynaReport/38840.htm)
documents the Release 16 study on NR UE power saving, and
[TS 28.310](https://www.3gpp.org/ftp/Specs/archive/28_series/28.310/)
includes 5G management use cases for network energy saving, including
activation and deactivation of capacity booster cells. These 5G NR efforts
provide a starting point for 6G research rather than a 6G specification.

## Illustrative AI simulation

Run with Python 3 (standard library only):

```sh
python3 simulation.py
```

Run the focused checks with `python3 -m unittest -v test_simulation`.

The simulation compares an always-on baseline with a tabular Q-learning
controller on the same seeded, bursty DL and UL arrivals. Each slot the
controller observes the current queues after arrivals and selects whether the
gNB and UE are awake or asleep. Both must be
awake to serve up to one packet in each direction. Results report offered,
delivered and queued packets, gNB and UE energy, and delivered packets per
energy unit. Training uses separate seeded traffic from evaluation.

This is a deliberately simplified, dimensionless model: its power costs,
traffic and reward are illustrative, not measurements. It omits radio
propagation, scheduling and signaling overhead, wake-up delays, actual DRX
timers, QoS guarantees and the energy cost of training/inference. It does not
implement or validate a 3GPP protocol, predict real-world savings, or establish
6G performance. In particular, backlog must be considered alongside efficiency;
an energy-saving policy can defer traffic rather than serve it.
# Green 6G RAN
6G SA + AI deployments could consume two to three times more energy than current 5G networks if allows hardware refresh.

