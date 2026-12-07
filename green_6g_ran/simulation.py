#!/usr/bin/env python3

"""Traffic-aware sleep control for one gNB-UE pair, learned with Q-learning.

Author: Rajib Dash

What it models
    Time is divided into slots.  Downlink and uplink packets arrive in bursts.
    In every slot a controller decides whether the gNB and the UE are awake.
    A packet can be delivered only when both are awake; a sleeping node uses
    little energy but lets packets wait.  A tabular Q-learning agent learns
    the awake/asleep decision from the queue lengths and is compared with an
    always-on baseline on the same traffic.

Why it exists
    The survey by Shaibu et al. (ICT Express 12, 2026, Sections 4.2.2 and 4.5)
    describes reinforcement learning with a reward that weighs energy against
    service.  This module is the smallest working example of that idea and
    reports delivered traffic, backlog and packet delay next to energy, so a
    saving obtained by deferring traffic is visible.

Limits
    Energy costs are dimensionless and illustrative.  There is no radio
    channel, no scheduler and no 3GPP DRX timer.  Waking a node can be given an
    energy cost but takes no time.
"""

from __future__ import annotations

import random
from collections import deque
from typing import Callable, Iterator, Sequence

# (gNB awake, UE awake); both must be awake to deliver traffic.
ACTIONS = ((False, False), (False, True), (True, False), (True, True))
ALWAYS_ON = 3

Observation = tuple[int, ...]
QTable = dict[Observation, list[float]]
Policy = Callable[[Observation], int]


def traffic(seed: int, slots: int) -> Iterator[tuple[int, int]]:
    """Generate independent, bursty downlink and uplink packet arrivals.

    Each direction is a two-state source.  In every slot it switches between
    idle and busy with probability 0.1, then emits one packet with probability
    0.7 when busy and 0.05 when idle.

    Args:
        seed: Seed of the private random generator; equal seeds give equal traffic.
        slots: Number of slots to generate.

    Yields:
        ``(downlink_packets, uplink_packets)`` for one slot, each 0 or 1.
    """
    rng = random.Random(seed)
    busy = [False, False]
    for _ in range(slots):
        arrivals = []
        for direction in range(2):
            if rng.random() < 0.1:
                busy[direction] = not busy[direction]
            arrivals.append(int(rng.random() < (0.7 if busy[direction] else 0.05)))
        yield arrivals[0], arrivals[1]


def state(queues: Sequence[int]) -> Observation:
    """Reduce the queue lengths to the state the agent observes.

    Queue lengths are capped at 2 so that the Q-table stays small: the agent
    distinguishes empty, one packet, and two or more packets per direction.

    Args:
        queues: ``[downlink, uplink]`` queue lengths in packets.

    Returns:
        ``(downlink_state, uplink_state)``, each 0, 1 or 2.
    """
    return min(queues[0], 2), min(queues[1], 2)


def observe(queues: Sequence[int], previous_action: int, track_wake: bool) -> Observation:
    """Build the agent's observation for one slot.

    Args:
        queues: ``[downlink, uplink]`` queue lengths in packets.
        previous_action: Index into ``ACTIONS`` chosen in the previous slot.
        track_wake: When true, append whether the gNB and the UE were awake in
            the previous slot, which the agent needs to weigh a wake-up cost.

    Returns:
        ``state(queues)``, extended by two 0/1 flags when ``track_wake`` is set.
    """
    if not track_wake:
        return state(queues)
    gnb_awake, ue_awake = ACTIONS[previous_action]
    return (*state(queues), int(gnb_awake), int(ue_awake))


def step(
    queues: Sequence[int], action: int
) -> tuple[list[int], list[int], float, float]:
    """Apply one slot: serve packets and charge energy.

    At most one packet per direction is served, and only when both nodes are
    awake.  An awake gNB costs 2.0 plus 0.5 per downlink and 0.25 per uplink
    packet; asleep it costs 0.2.  An awake UE costs 0.7 plus 0.1 per downlink
    and 0.3 per uplink packet; asleep it costs 0.05.

    Args:
        queues: ``[downlink, uplink]`` queue lengths after this slot's arrivals.
        action: Index into ``ACTIONS``.

    Returns:
        ``(remaining, served, gnb_energy, ue_energy)``: queue lengths after
        service, packets served per direction, and the dimensionless energy of
        each node in this slot.
    """
    gnb_awake, ue_awake = ACTIONS[action]
    served = [min(queue, 1) if gnb_awake and ue_awake else 0 for queue in queues]
    remaining = [queue - count for queue, count in zip(queues, served)]
    gnb_energy = (2.0 + 0.5 * served[0] + 0.25 * served[1]) if gnb_awake else 0.2
    ue_energy = (0.7 + 0.1 * served[0] + 0.3 * served[1]) if ue_awake else 0.05
    return remaining, served, gnb_energy, ue_energy


def wake_energy(
    action: int, previous_action: int, wake_cost: tuple[float, float]
) -> tuple[float, float]:
    """Energy charged for nodes that were asleep and are awake now.

    Args:
        action: Index into ``ACTIONS`` for this slot.
        previous_action: Index into ``ACTIONS`` for the previous slot.
        wake_cost: ``(gnb, ue)`` energy of one sleep-to-awake transition.

    Returns:
        ``(gnb_energy, ue_energy)`` to add in this slot; 0.0 for a node that
        did not wake up.
    """
    now, before = ACTIONS[action], ACTIONS[previous_action]
    return (
        wake_cost[0] if now[0] and not before[0] else 0.0,
        wake_cost[1] if now[1] and not before[1] else 0.0,
    )


def greedy(q: QTable) -> Policy:
    """Turn a Q-table into a policy that picks the highest-valued action.

    Args:
        q: Q-table from ``train``.

    Returns:
        A function mapping an observation to an index into ``ACTIONS``.
    """
    return lambda observation: max(
        range(len(ACTIONS)), key=lambda action: q[observation][action]
    )


def train(
    seed: int = 1,
    episodes: int = 300,
    slots: int = 200,
    wake_cost: tuple[float, float] = (0.0, 0.0),
) -> QTable:
    """Learn a sleep policy with tabular Q-learning.

    The reward of a slot is ``4 * packets served - gNB energy - UE energy -
    2 * packets still queued``, so the agent is paid for delivery and charged
    for energy and for backlog.  Learning rate 0.1, discount 0.9, and
    exploration falling linearly from 0.3 to 0.05 over the episodes.  Episode
    ``i`` uses traffic seed ``seed + i + 1``; evaluation uses a different seed.

    Args:
        seed: Seed for exploration and for the training traffic.
        episodes: Number of training episodes.
        slots: Slots per episode.
        wake_cost: ``(gnb, ue)`` energy per wake-up.  When non-zero the
            observation also carries which nodes were awake in the previous slot.

    Returns:
        The Q-table: observation -> list of action values, one per ``ACTIONS`` entry.
    """
    rng = random.Random(seed)
    track_wake = any(wake_cost)
    flags = [(g, u) for g in (0, 1) for u in (0, 1)] if track_wake else [()]
    q: QTable = {
        (dl, ul, *flag): [0.0] * len(ACTIONS)
        for dl in range(3) for ul in range(3) for flag in flags
    }
    for episode in range(episodes):
        queues = [0, 0]
        previous = None
        previous_action = ALWAYS_ON
        for arrivals in traffic(seed + episode + 1, slots):
            queues = [queue + arrival for queue, arrival in zip(queues, arrivals)]
            current = observe(queues, previous_action, track_wake)
            if previous is not None:
                old_state, action, reward = previous
                q[old_state][action] += 0.1 * (
                    reward + 0.9 * max(q[current]) - q[old_state][action]
                )
            epsilon = max(0.05, 0.3 * (1 - episode / episodes))
            action = rng.randrange(len(ACTIONS)) if rng.random() < epsilon else max(
                range(len(ACTIONS)), key=lambda a: q[current][a]
            )
            queues, served, gnb_energy, ue_energy = step(queues, action)
            extra = wake_energy(action, previous_action, wake_cost)
            gnb_energy += extra[0]
            ue_energy += extra[1]
            reward = 4 * sum(served) - gnb_energy - ue_energy - 2 * sum(queues)
            previous = (current, action, reward)
            previous_action = action
        if previous is not None:
            old_state, action, reward = previous
            q[old_state][action] += 0.1 * (reward - q[old_state][action])
    return q


def evaluate(
    policy: Policy,
    seed: int = 10000,
    slots: int = 1000,
    wake_cost: tuple[float, float] = (0.0, 0.0),
) -> dict:
    """Run a policy on seeded traffic and account for service, delay and energy.

    Args:
        policy: Function from observation to an index into ``ACTIONS``.
        seed: Traffic seed; use one that was not used for training.
        slots: Number of slots to simulate.
        wake_cost: ``(gnb, ue)`` energy per wake-up.  Both nodes start awake.

    Returns:
        A dict with, per direction ``[downlink, uplink]``:
        ``offered``, ``delivered`` and ``queued`` packets (offered = delivered
        + queued); ``mean_delay`` and ``max_delay`` of delivered packets in
        slots, where 0 means served in the arrival slot.  It also holds
        ``gnb_energy`` and ``ue_energy`` (dimensionless totals including
        wake-ups) and ``wake_ups`` as ``[gnb, ue]`` counts.
    """
    track_wake = any(wake_cost)
    queues = [0, 0]
    offered = [0, 0]
    delivered = [0, 0]
    waiting: list[deque[int]] = [deque(), deque()]
    delays: list[list[int]] = [[], []]
    wake_ups = [0, 0]
    gnb_energy = ue_energy = 0.0
    previous_action = ALWAYS_ON
    for slot, arrivals in enumerate(traffic(seed, slots)):
        for direction, count in enumerate(arrivals):
            waiting[direction].extend([slot] * count)
        offered = [total + count for total, count in zip(offered, arrivals)]
        queues = [queue + arrival for queue, arrival in zip(queues, arrivals)]
        action = policy(observe(queues, previous_action, track_wake))
        queues, served, gnb_cost, ue_cost = step(queues, action)
        for direction, count in enumerate(served):
            for _ in range(count):
                delays[direction].append(slot - waiting[direction].popleft())
        extra = wake_energy(action, previous_action, wake_cost)
        wake_ups = [total + (cost > 0) for total, cost in zip(wake_ups, extra)]
        delivered = [total + count for total, count in zip(delivered, served)]
        gnb_energy += gnb_cost + extra[0]
        ue_energy += ue_cost + extra[1]
        previous_action = action
    return {
        "offered": offered,
        "delivered": delivered,
        "queued": queues,
        "mean_delay": [sum(d) / len(d) if d else 0.0 for d in delays],
        "max_delay": [max(d, default=0) for d in delays],
        "gnb_energy": gnb_energy,
        "ue_energy": ue_energy,
        "wake_ups": wake_ups,
    }


def print_result(name: str, result: dict) -> None:
    """Print one evaluation result as an indented text block.

    Args:
        name: Heading for the block, for example the policy name.
        result: Dict returned by ``evaluate``.
    """
    energy = result["gnb_energy"] + result["ue_energy"]
    efficiency = sum(result["delivered"]) / energy if energy else 0.0
    mean = result["mean_delay"]
    print(f"{name}:")
    print(f"  DL/UL packets offered:   {result['offered']}")
    print(f"  DL/UL packets delivered: {result['delivered']}")
    print(f"  DL/UL packets queued:    {result['queued']}")
    print(f"  DL/UL mean delay, slots: {mean[0]:.2f} / {mean[1]:.2f}")
    print(f"  DL/UL max delay, slots:  {result['max_delay'][0]} / {result['max_delay'][1]}")
    print(f"  gNB/UE wake-ups:         {result['wake_ups'][0]} / {result['wake_ups'][1]}")
    print(f"  gNB/UE energy units:     {result['gnb_energy']:.2f} / {result['ue_energy']:.2f}")
    print(f"  Delivered packets/energy unit: {efficiency:.3f}")


def main() -> None:
    """Train the agent and print it against the always-on baseline.

    The first comparison has free wake-ups.  The second charges 1.0 (gNB) and
    0.3 (UE) energy units per wake-up, with an agent trained under that cost.
    """
    always_on: Policy = lambda _: ALWAYS_ON
    print_result("Always on", evaluate(always_on))
    print_result("Q-learning", evaluate(greedy(train())))
    cost = (1.0, 0.3)
    print(f"\nWith wake-up energy {cost[0]} (gNB) and {cost[1]} (UE) per transition")
    print_result("Q-learning, wake-up cost", evaluate(greedy(train(wake_cost=cost)), wake_cost=cost))


if __name__ == "__main__":
    main()
