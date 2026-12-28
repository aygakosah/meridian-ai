"""Late supplier deliveries that several customers are waiting for, and what stock is spare.

In the main generator each late delivery holds up one order, so there is nothing to share out.
These are added on top with their own random numbers: nothing generated before them changes.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from data.erp.generate import SITES, Erp
from services.ap.rules import add_working_days

CASES = 6


@dataclass
class Late:
    purchase_orders: list[tuple[Any, ...]] = field(default_factory=list)
    orders: list[tuple[Any, ...]] = field(default_factory=list)
    order_lines: list[tuple[Any, ...]] = field(default_factory=list)
    stock: list[tuple[str, str, int]] = field(default_factory=list)  # site, sku, spare units


def generate_late(erp: Erp, anchor: date, seed: int = 8) -> Late:
    rng = random.Random(seed)
    out = Late()
    sites = [s for s, _ in SITES]
    keys = [c for c in erp.customers if c[2] == "key_account"]
    others = [c for c in erp.customers if c[2] != "key_account"]
    spare = {(s, p[0]): rng.choice([0, 0, 5, 10, 15]) for s in sites for p in erp.products}
    order_n = 180001
    for i, product in enumerate(rng.sample(erp.products, CASES)):
        site = sites[i % len(sites)]
        po = f"PO-{600001 + i}"
        needed = 0
        n_keys = rng.choice([1, 1, 2])
        for c in rng.sample(keys, n_keys) + rng.sample(others, rng.randint(2, 4)):
            qty = rng.randint(6, 30)
            needed += qty
            placed = anchor - timedelta(days=rng.randint(1, 3))
            while placed.weekday() >= 5:
                placed -= timedelta(days=1)
            promised = add_working_days(anchor, rng.choice([3, 4]))
            oid = f"SO-{order_n}"
            order_n += 1
            out.orders.append((oid, c[0], site, placed, promised, "open"))
            out.order_lines.append((oid, 1, product[0], qty, po))
        expected = add_working_days(anchor, 2)
        out.purchase_orders.append((po, product[2], site, product[0], needed + 20, expected, None))
        # Enough elsewhere for some of them, never for all: somebody has to choose.
        for s in sites:
            spare[(s, product[0])] = 0
        spare[(rng.choice([s for s in sites if s != site]), product[0])] = round(needed * 0.55)
    out.stock = [(s, sku, n) for (s, sku), n in spare.items()]
    return out
