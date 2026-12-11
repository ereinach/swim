"""Products to buy (swim/shop.py): what the agent writes, and what Swim works out from it."""
from datetime import date

from swim import shop

TODAY = date(2026, 12, 10)

REPLY = """Here is what I found.

```product Taro powder
name: Bossen Premium Taro Powder
price: 52.53 CAD
size: 1 kg
link: https://www.amazon.ca/Bossen-Premium/dp/B01N0Z3ZQ5/ref=sr_1_1
rating: 4.5 (1,203)
delivery: Prime, Fri Dec 12
seen: 2026-12-10 web search
why: Real taro flavour.
```

```product Taro powder
name: Generic taro bubble tea powder
price: $28.99
size: 1 kg
pick: yes
link: https://www.amazon.ca/dp/B0ABCDEF12
```

```product Taro powder
name: 100% pure taro powder
price: 28.65 CAD
size: 100 g
```

```product Protein powder
name: Isopure Zero Carb Creamy Vanilla
price: 47.49 CAD
size: 406 g
link: https://www.amazon.ca/dp/B0DQ9D9WSF
image: javascript:alert(1)
pick: yes
```
Tell me which."""


def test_products_are_read_out_of_the_reply():
    text, got = shop.parse(REPLY, TODAY)
    assert "```" not in text and text.startswith("Here is what I found.") and text.endswith("Tell me which.")
    assert [p["group"] for p in got] == ["Taro powder"] * 3 + ["Protein powder"]
    bossen, generic, pure, iso = got
    assert bossen["price"] == {"amount": 52.53, "currency": "CAD"}
    assert bossen["unit"] == {"value": 5.253, "per": "100 g", "dim": "mass"}
    assert generic["price"]["currency"] == "CAD"   # a bare $ on amazon.ca
    assert round(generic["unit"]["value"], 2) == 2.90 and pure["unit"]["value"] == 28.65
    assert generic["best"] and not bossen.get("best") and not iso.get("best")   # best value within a group only
    assert bossen["rating"] == {"stars": 4.5, "reviews": 1203} and bossen["by"] == "2026-12-12"
    assert bossen["seen"] == "2026-12-10" and bossen["seen_how"] == "web search"
    assert (bossen["amazon"], bossen["asin"], bossen["store"]) == ("ca", "B01N0Z3ZQ5", "Amazon.ca")
    assert "asin" not in pure and generic["pick"] and not bossen["pick"]
    assert iso["image"] == ""   # only a web address is drawn


def test_sizes_and_units():
    assert shop.size("2 × 500 ml") == {"amount": 1000, "dim": "volume"}
    assert shop.size("500ml x 2") == {"amount": 1000, "dim": "volume"}
    assert shop.size("2 lb")["dim"] == "mass" and round(shop.size("2 lb")["amount"]) == 907
    assert shop.size("60 capsules") == {"amount": 60, "dim": "count:capsule"}
    assert shop.unit_price({"amount": 30}, shop.size("60 caps")) == {"value": 0.5, "per": "capsule", "dim": "count:capsule"}
    assert shop.unit_price({"amount": 30}, {}) == {}


def test_prices_ratings_deliveries_and_stores():
    assert shop.price("from $19.97", "ca") == {"amount": 19.97, "currency": "CAD", "from": True}
    assert shop.price("€12,99") == {"amount": 12.99, "currency": "EUR"}
    assert shop.price("1,299.00 USD")["amount"] == 1299
    assert shop.rating("4.3 stars from 1.2k ratings") == {"stars": 4.3, "reviews": 1200}
    assert shop.delivery("2-4 days", TODAY) == "2026-12-14" and shop.delivery("tomorrow", TODAY) == "2026-12-11"
    assert shop.delivery("Jan 3", TODAY) == "2027-01-03" and shop.delivery("soon", TODAY) == ""
    assert shop.store_of("https://www.amazon.co.uk/x/dp/B07XYZ1234?th=1") == {"amazon": "co.uk", "asin": "B07XYZ1234"}
    assert shop.store_of("https://amazon.com/gp/product/B000000001") == {"amazon": "com", "asin": "B000000001"}
    assert shop.store_of("https://example.com/dp/B0DQ9D9WSF") == {}


def test_units_measured_differently_are_not_compared():
    text = "\n".join(f"```product Protein\nname: {n}\nprice: {p} CAD\nsize: {s}\n```" for n, p, s in
                     (("A", 40, "1 kg"), ("B", 30, "900 g"), ("C", 1, "60 capsules")))
    _, got = shop.parse(text, TODAY)
    assert [p.get("best", False) for p in got] == [False, True, False]


def test_a_reply_without_products_is_left_as_it_is():
    assert shop.parse("Nothing to buy.", TODAY) == ("Nothing to buy.", [])
