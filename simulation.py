#!/usr/bin/env python3

"""
AUTHOR: Rajib Dash
An Illustrative DL/UL power-saving simulation, 
not a 3GPP compliance protocol model.
"""

# Description needed, what simulation is doing and outcome?
import random

# (gNB awake, UE awake); both must be awake to deliver traffic.
ACTIONS = ((False, False), (False, True), (True, False), (True, True))


def traffic(seed, slots):
    """Generate independent, bursty DL and UL packet arrivals."""
    rng = random.Random(seed)
    busy = [False, False]
    for _ in range(slots):
        arrivals = []
        for direction in range(2):
            if rng.random() < 0.1:
                busy[direction] = not busy[direction]
            arrivals.append(int(rng.random() < (0.7 if busy[direction] else 0.05)))
        yield tuple(arrivals)


def state(queues):
    return tuple(min(queue, 2) for queue in queues)


def step(queues, action):
    """Apply one slot and return served packets and dimensionless energy costs."""
    gnb_awake, ue_awake = ACTIONS[action]
    served = [min(queue, 1) if gnb_awake and ue_awake else 0 for queue in queues]
    remaining = [queue - count for queue, count in zip(queues, served)]
    gnb_energy = (2.0 + 0.5 * served[0] + 0.25 * served[1]) if gnb_awake else 0.2
    ue_energy = (0.7 + 0.1 * served[0] + 0.3 * served[1]) if ue_awake else 0.05
    return remaining, served, gnb_energy, ue_energy


def train(seed=1, episodes=300, slots=200):
    """Learn a tabular policy from separate traffic episodes."""
    rng = random.Random(seed)
    q = {s: [0.0] * len(ACTIONS) for s in ((dl, ul) for dl in range(3) for ul in range(3))}
    for episode in range(episodes):
        queues = [0, 0]
        previous = None
        for arrivals in traffic(seed + episode + 1, slots):
            queues = [queue + arrival for queue, arrival in zip(queues, arrivals)]
            current = state(queues)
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
            reward = 4 * sum(served) - gnb_energy - ue_energy - 2 * sum(queues)
            previous = (current, action, reward)
        if previous is not None:
            old_state, action, reward = previous
            q[old_state][action] += 0.1 * (reward - q[old_state][action])
    return q


def evaluate(policy, seed=10000, slots=1000):
    queues = [0, 0]
    offered = [0, 0]
    delivered = [0, 0]
    gnb_energy = ue_energy = 0.0
    for arrivals in traffic(seed, slots):
        offered = [total + count for total, count in zip(offered, arrivals)]
        queues = [queue + arrival for queue, arrival in zip(queues, arrivals)]
        queues, served, gnb_cost, ue_cost = step(queues, policy(state(queues)))
        delivered = [total + count for total, count in zip(delivered, served)]
        gnb_energy += gnb_cost
        ue_energy += ue_cost
    return {
        "offered": offered,
        "delivered": delivered,
        "queued": queues,
        "gnb_energy": gnb_energy,
        "ue_energy": ue_energy,
    }


def print_result(name, result):
    energy = result["gnb_energy"] + result["ue_energy"]
    efficiency = sum(result["delivered"]) / energy if energy else 0.0
    print(f"{name}:")
    print(f"  DL/UL packets offered:   {result['offered']}")
    print(f"  DL/UL packets delivered: {result['delivered']}")
    print(f"  DL/UL packets queued:    {result['queued']}")
    print(f"  gNB/UE energy units:     {result['gnb_energy']:.2f} / {result['ue_energy']:.2f}")
    print(f"  Delivered packets/energy unit: {efficiency:.3f}")


def main():
    q = train()
    baseline = evaluate(lambda _: 3)
    learned = evaluate(lambda s: max(range(len(ACTIONS)), key=lambda a: q[s][a]))
    print_result("Always on", baseline)
    print_result("Q-learning", learned)


if __name__ == "__main__":
    main()
