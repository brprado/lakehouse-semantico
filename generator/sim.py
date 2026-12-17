"""Day-by-day simulation of the store. Deterministic: the same seed and dates give the same data.

The traps the agent has to handle are planted on purpose (lesson 3, ADR 0003):
  1 Pix that expired             -> order cancelled, payment expired
  2 cancelled after payment      -> order cancelled, payment refunded
  3 partial return               -> one item returned out of several
  4 duplicated payment           -> same gateway_payment_id twice (webhook retried)
  5 customer moved city          -> customers.city overwritten
  6 same person, two accounts    -> email with different case/spaces
  7 orders.total includes freight
"""

from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from faker import Faker

TZ = ZoneInfo("America/Sao_Paulo")
CENT = Decimal("0.01")

TABLES = [
    "customers",
    "products",
    "product_variants",
    "orders",
    "order_items",
    "payments",
    "returns",
]

CITIES = [  # (city, uf, weight)
    ("São Paulo", "SP", 18),
    ("Rio de Janeiro", "RJ", 12),
    ("Belo Horizonte", "MG", 6),
    ("Florianópolis", "SC", 6),
    ("Salvador", "BA", 5),
    ("Curitiba", "PR", 5),
    ("Brasília", "DF", 5),
    ("Fortaleza", "CE", 4),
    ("Recife", "PE", 4),
    ("Porto Alegre", "RS", 4),
    ("Campinas", "SP", 4),
    ("Vitória", "ES", 3),
    ("Niterói", "RJ", 3),
    ("Santos", "SP", 3),
    ("Natal", "RN", 3),
    ("Balneário Camboriú", "SC", 3),
    ("Goiânia", "GO", 3),
    ("Maceió", "AL", 2),
    ("João Pessoa", "PB", 2),
    ("Ubatuba", "SP", 1),
]
CITY_W = [c[2] for c in CITIES]

CATALOG = {  # category -> (models, price range in reais, number of products)
    "bikini": (
        [
            "Cortininha",
            "Asa Delta",
            "Hot Pants",
            "Tomara que Caia",
            "Lacinho",
            "Top Faixa",
            "Cropped",
            "Fio Duplo",
        ],
        (139, 249),
        24,
    ),
    "one_piece": (["Decote V", "Costas Nuas", "Tomara que Caia", "Recorte Lateral"], (169, 299), 8),
    "cover_up": (["Kimono", "Vestido Longo", "Pareô", "Chemise"], (119, 219), 5),
    "accessory": (["Bolsa de Palha", "Chapéu", "Canga"], (39, 89), 3),
}
# Product names are catalog data of a Brazilian store, so they stay in Portuguese.
LABEL = {"bikini": "Biquíni", "one_piece": "Maiô", "cover_up": "Saída de Praia", "accessory": ""}
COLORS = [
    "Coral",
    "Preto",
    "Animal Print",
    "Tropical",
    "Off White",
    "Azul Bic",
    "Verde Água",
    "Lilás",
    "Terracota",
    "Amarelo Manteiga",
]
SIZES, SIZE_W = ["P", "M", "G", "GG"], [25, 35, 28, 12]
SEASON = {
    1: 1.6,
    2: 1.4,
    3: 1.0,
    4: 0.7,
    5: 0.55,
    6: 0.5,
    7: 0.6,
    8: 0.6,
    9: 0.8,
    10: 1.0,
    11: 1.4,
    12: 1.9,
}
WEEKDAY = [1.1, 1.05, 1.0, 1.0, 1.05, 0.85, 0.9]
DOMAINS = [
    "gmail.com",
    "gmail.com",
    "gmail.com",
    "hotmail.com",
    "outlook.com",
    "yahoo.com.br",
    "icloud.com",
]
FEE = {"pix": Decimal("0.0099"), "credit_card": Decimal("0.0498")}


def money(x) -> Decimal:
    return Decimal(x).quantize(CENT, ROUND_HALF_UP)


def poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def black_friday(year: int) -> date:
    d = date(year, 11, 30)
    while d.weekday() != 4:
        d -= timedelta(days=1)
    return d


@dataclass
class Store:
    seed: int
    rows: dict = field(default_factory=lambda: {t: {} for t in TABLES})
    dirty: dict = field(default_factory=lambda: {t: set() for t in TABLES})
    items_by_order: dict = field(default_factory=dict)
    pays_by_order: dict = field(default_factory=dict)
    open_orders: set = field(default_factory=set)
    open_returns: set = field(default_factory=set)
    traps: Counter = field(default_factory=Counter)
    counters: dict = field(default_factory=dict)

    # ---------- bookkeeping ----------
    def next_id(self, table: str) -> int:
        n = self.counters.get(table, max(self.rows[table], default=0)) + 1
        self.counters[table] = n
        return n

    def put(self, table: str, row: dict):
        self.rows[table][row["id"]] = row
        self.dirty[table].add(row["id"])

    def touch(self, table: str, rid: int, ts: datetime, **changes):
        row = self.rows[table][rid]
        row.update(changes)
        row["updated_at"] = ts
        self.dirty[table].add(rid)

    def rebuild_indexes(self):
        """After loading from the database: rebuild the lookups and which orders still have events ahead."""
        for it in self.rows["order_items"].values():
            self.items_by_order.setdefault(it["order_id"], []).append(it["id"])
        for p in self.rows["payments"].values():
            self.pays_by_order.setdefault(p["order_id"], []).append(p["id"])
        for o in self.rows["orders"].values():
            if o["status"] in ("pending", "paid", "shipped") or (
                o["status"] == "delivered" and o["updated_at"] > self.last_ts() - timedelta(days=30)
            ):
                self.open_orders.add(o["id"])
        self.open_returns = {
            r["id"] for r in self.rows["returns"].values() if r["status"] == "requested"
        }

    def last_ts(self) -> datetime:
        return max(
            (o["created_at"] for o in self.rows["orders"].values()),
            default=datetime(2025, 1, 1, tzinfo=TZ),
        )

    # ---------- catalog ----------
    def build_catalog(self, start: date):
        rng = random.Random(f"{self.seed}-catalog")
        ts = datetime.combine(start - timedelta(days=60), time(9), TZ)
        for cat, (models, (lo, hi), n) in CATALOG.items():
            used = set()
            while len([p for p in self.rows["products"].values() if p["category"] == cat]) < n:
                model, color = rng.choice(models), rng.choice(COLORS)
                if (model, color) in used:
                    continue
                used.add((model, color))
                pid = self.next_id("products")
                name = " ".join(x for x in (LABEL[cat], model, color) if x)
                self.put(
                    "products", dict(id=pid, name=name, category=cat, created_at=ts, updated_at=ts)
                )
                price = money(rng.randrange(lo, hi + 1, 10) - Decimal("0.10"))
                for size in ["U"] if cat == "accessory" else SIZES:
                    vid = self.next_id("product_variants")
                    self.put(
                        "product_variants",
                        dict(
                            id=vid,
                            product_id=pid,
                            sku=f"BCB-{pid:03d}-{size}",
                            size=size,
                            color=color,
                            price=price,
                            created_at=ts,
                            updated_at=ts,
                        ),
                    )

    # ---------- one simulated day ----------
    def run_day(self, d: date):
        rng = random.Random(f"{self.seed}-{d.isoformat()}")
        fake = Faker("pt_BR")
        fake.seed_instance(f"{self.seed}-{d.isoformat()}")
        self._progress_orders(d, rng)
        self._progress_returns(d, rng)
        self._move_customers(d, rng, fake)
        self._change_prices(d, rng)
        self._new_orders(d, rng, fake)

    def _at(self, d: date, rng: random.Random, h0=8, h1=23) -> datetime:
        secs = rng.randrange(h0 * 3600, h1 * 3600 + 3599)
        return datetime.combine(d, time(0), TZ) + timedelta(seconds=secs)

    # orders placed today
    def _new_orders(self, d: date, rng: random.Random, fake: Faker):
        lam = 13.0 * SEASON[d.month] * WEEKDAY[d.weekday()] * (1.25 if d.year >= 2026 else 1.0)
        bf = black_friday(d.year)
        if d == bf:
            lam *= 4
        elif bf < d <= bf + timedelta(days=3):
            lam *= 2
        customers = list(self.rows["customers"].values())
        for _ in range(poisson(rng, lam)):
            ts = self._at(d, rng)
            if customers and rng.random() < 0.35:
                cust = rng.choice(customers)
                if rng.random() < 0.03:  # trap 6: same person opens a second account
                    cust = self._new_customer(ts, rng, fake, twin_of=cust)
                    self.traps["6 duplicated account"] += 1
                is_new = False
            else:
                cust = self._new_customer(ts, rng, fake)
                is_new = True
            self._place_order(cust, ts, d, rng, is_new)

    def _new_customer(self, ts, rng, fake, twin_of=None) -> dict:
        cid = self.next_id("customers")
        created = ts - timedelta(minutes=rng.randint(2, 30))
        if twin_of:
            local, dom = twin_of["email"].strip().split("@")
            email = rng.choice(
                [
                    local.capitalize() + "@" + dom,
                    local + "@" + dom + " ",
                    (local + "@" + dom).upper(),
                    " " + local + "@" + dom,
                ]
            )
            base = dict(
                name=twin_of["name"],
                cpf=twin_of["cpf"],
                phone=twin_of["phone"],
                address_line=twin_of["address_line"],
                city=twin_of["city"],
                uf=twin_of["uf"],
            )
        else:
            first, last = fake.first_name_female(), fake.last_name()
            local = f"{first}.{last}".lower()
            for a, b in zip("áàâãéêíóôõúç ", "aaaaeeiooouc.", strict=True):
                local = local.replace(a, b)
            email = f"{local}{rng.randint(1, 999)}@{rng.choice(DOMAINS)}"
            city, uf, _ = rng.choices(CITIES, CITY_W)[0]
            base = dict(
                name=f"{first} {last}",
                cpf=fake.cpf(),
                phone=fake.cellphone_number(),
                address_line=fake.street_address(),
                city=city,
                uf=uf,
            )
        row = dict(id=cid, email=email, **base, created_at=created, updated_at=created)
        self.put("customers", row)
        return row

    def _place_order(self, cust, ts, d, rng, is_new):
        oid = self.next_id("orders")
        products = sorted(self.rows["products"].values(), key=lambda p: p["id"])
        weights = [1 / (i + 1) ** 0.7 for i in range(len(products))]
        n_items = rng.choices([1, 2, 3, 4], [55, 30, 12, 3])[0]
        lines: dict[int, int] = {}
        for _ in range(n_items):
            p = rng.choices(products, weights)[0]
            variants = [
                v for v in self.rows["product_variants"].values() if v["product_id"] == p["id"]
            ]
            if p["category"] != "accessory":
                size = rng.choices(SIZES, SIZE_W)[0]
                variants = [v for v in variants if v["size"] == size]
            v = variants[0]
            lines[v["id"]] = lines.get(v["id"], 0) + (2 if rng.random() < 0.08 else 1)
        subtotal = sum(self.rows["product_variants"][vid]["price"] * q for vid, q in lines.items())

        bf = black_friday(d.year)
        coupon, pct = None, Decimal(0)
        if bf <= d <= bf + timedelta(days=3) and rng.random() < 0.5:
            coupon, pct = "BLACK20", Decimal("0.20")
        elif is_new and rng.random() < 0.15:
            coupon, pct = "BEMVINDA15", Decimal("0.15")
        elif rng.random() < 0.06:
            coupon, pct = "VERAO10", Decimal("0.10")
        discount = money(subtotal * pct)
        if subtotal - discount >= 299:
            shipping = Decimal(0)
        else:
            shipping = money(
                rng.choice([14.9, 18.9, 22.9])
                if cust["uf"] in ("SP", "RJ", "MG")
                else rng.choice([24.9, 29.9, 34.9, 39.9])
            )
        total = subtotal - discount + shipping  # trap 7: freight is inside the total

        order = dict(
            id=oid,
            customer_id=cust["id"],
            status="pending",
            coupon_code=coupon,
            discount=discount,
            shipping_cost=shipping,
            total=total,
            ship_city=cust["city"],
            ship_uf=cust["uf"],
            created_at=ts,
            updated_at=ts,
        )
        self.put("orders", order)
        self.items_by_order[oid] = []
        for vid, q in lines.items():
            iid = self.next_id("order_items")
            self.put(
                "order_items",
                dict(
                    id=iid,
                    order_id=oid,
                    variant_id=vid,
                    quantity=q,
                    unit_price=self.rows["product_variants"][vid]["price"],
                    created_at=ts,
                    updated_at=ts,
                ),
            )
            self.items_by_order[oid].append(iid)
        self.pays_by_order[oid] = []
        self.open_orders.add(oid)

        method = "pix" if rng.random() < 0.62 else "credit_card"
        pay_ts = ts + timedelta(minutes=rng.randint(1, 5))
        if method == "credit_card" and rng.random() < 0.09:
            self._payment(order, "credit_card", "rejected", pay_ts, rng)
            if rng.random() < 0.5:  # tries again with Pix: two payment rows, both legitimate
                pay_ts += timedelta(minutes=rng.randint(2, 10))
                method = "pix"
            else:
                self.touch("orders", oid, pay_ts, status="cancelled")
                self.open_orders.discard(oid)
                return
        if method == "pix" and rng.random() < 0.16:
            self._payment(order, "pix", "pending", pay_ts, rng)  # expires tomorrow (trap 1)
            return
        pay = self._payment(order, method, "approved", pay_ts, rng)
        self.touch("orders", oid, pay_ts, status="paid")
        if rng.random() < 0.012:  # trap 4: the webhook arrives twice
            dup = dict(pay, id=self.next_id("payments"))
            dup["created_at"] = dup["updated_at"] = pay_ts + timedelta(seconds=rng.randint(2, 40))
            self.put("payments", dup)
            self.pays_by_order[oid].append(dup["id"])
            self.traps["4 duplicated payment"] += 1

    def _payment(self, order, method, status, ts, rng) -> dict:
        pid = self.next_id("payments")
        approved = status == "approved"
        row = dict(
            id=pid,
            order_id=order["id"],
            gateway_payment_id=f"mp_{rng.getrandbits(48):012x}",
            method=method,
            status=status,
            amount=order["total"],
            fee=money(order["total"] * FEE[method]) if approved else Decimal(0),
            paid_at=ts if approved else None,
            created_at=ts,
            updated_at=ts,
        )
        self.put("payments", row)
        self.pays_by_order[order["id"]].append(pid)
        return row

    # what happens to orders placed on earlier days
    def _progress_orders(self, d: date, rng: random.Random):
        for oid in sorted(self.open_orders):
            o = self.rows["orders"][oid]
            if o["created_at"].date() >= d:
                continue
            ts = max(self._at(d, rng, 9, 18), o["updated_at"] + timedelta(minutes=1))
            if o["status"] == "pending":  # trap 1: Pix not paid in 24 h
                ts = o["created_at"] + timedelta(days=1)
                for pid in self.pays_by_order[oid]:
                    if self.rows["payments"][pid]["status"] == "pending":
                        self.touch("payments", pid, ts, status="expired")
                self.touch("orders", oid, ts, status="cancelled")
                self.open_orders.discard(oid)
                self.traps["1 expired pix"] += 1
            elif o["status"] == "paid":
                if rng.random() < 0.025:  # trap 2: cancelled after payment, money refunded
                    for pid in self.pays_by_order[oid]:
                        p = self.rows["payments"][pid]
                        if p["status"] == "approved" and pid == self._first_approved(oid):
                            self.touch("payments", pid, ts, status="refunded")
                    self.touch("orders", oid, ts, status="cancelled")
                    self.open_orders.discard(oid)
                    self.traps["2 cancelled after payment"] += 1
                elif rng.random() < 0.55:
                    self.touch("orders", oid, ts, status="shipped")
            elif o["status"] == "shipped":
                if (d - o["updated_at"].date()).days >= 2 and rng.random() < 0.35:
                    self.touch("orders", oid, ts, status="delivered")
            elif o["status"] == "delivered":
                age = (d - o["updated_at"].date()).days
                if age > 30:
                    self.open_orders.discard(oid)
                elif rng.random() < 0.0024:
                    self._open_return(o, ts, rng)
                    self.open_orders.discard(oid)

    def _first_approved(self, oid):
        """The real payment. A duplicated webhook row (trap 4) is NOT updated by the refund: it stays 'approved'."""
        ids = [
            pid
            for pid in self.pays_by_order[oid]
            if self.rows["payments"][pid]["status"] == "approved"
        ]
        return min(ids) if ids else None

    def _open_return(self, order, ts, rng):
        items = [self.rows["order_items"][i] for i in self.items_by_order[order["id"]]]
        it = rng.choice(items)
        subtotal = sum(i["unit_price"] * i["quantity"] for i in items)
        share = 1 - order["discount"] / subtotal  # refund what was actually paid for the item
        rid = self.next_id("returns")
        self.put(
            "returns",
            dict(
                id=rid,
                order_item_id=it["id"],
                quantity=1,
                reason=rng.choices(["size", "defect", "regret"], [60, 15, 25])[0],
                status="requested",
                refund_amount=money(it["unit_price"] * share),
                created_at=ts,
                updated_at=ts,
            ),
        )
        self.open_returns.add(rid)
        if len(items) > 1 or it["quantity"] > 1:
            self.traps["3 partial return"] += 1
        else:
            self.traps["3b full return"] += 1

    def _progress_returns(self, d: date, rng: random.Random):
        for rid in sorted(self.open_returns):
            r = self.rows["returns"][rid]
            if (d - r["created_at"].date()).days >= 3 and rng.random() < 0.3:
                ts = max(self._at(d, rng, 9, 18), r["updated_at"] + timedelta(minutes=1))
                self.touch("returns", rid, ts, status="refunded")
                self.open_returns.discard(rid)

    def _move_customers(self, d: date, rng: random.Random, fake: Faker):
        older = [c for c in self.rows["customers"].values() if c["created_at"].date() < d]
        for _ in range(poisson(rng, 0.4) if older else 0):  # trap 5: the city is overwritten
            c = rng.choice(older)
            city, uf, _ = rng.choices(
                [x for x in CITIES if x[0] != c["city"]],
                [x[2] for x in CITIES if x[0] != c["city"]],
            )[0]
            ts = max(self._at(d, rng), c["updated_at"] + timedelta(minutes=1))
            self.touch(
                "customers", c["id"], ts, city=city, uf=uf, address_line=fake.street_address()
            )
            self.traps["5 customer moved city"] += 1

    def _change_prices(self, d: date, rng: random.Random):
        for _ in range(poisson(rng, 0.05)):
            p = rng.choice(list(self.rows["products"].values()))
            factor = Decimal(rng.choice(["0.85", "1.10", "1.15"]))
            ts = self._at(d, rng, 7, 8)
            for v in self.rows["product_variants"].values():
                if v["product_id"] == p["id"]:
                    new = money((v["price"] * factor).quantize(Decimal(1)) - Decimal("0.10"))
                    self.touch(
                        "product_variants",
                        v["id"],
                        max(ts, v["updated_at"] + timedelta(minutes=1)),
                        price=new,
                    )
            self.traps["price changed"] += 1
