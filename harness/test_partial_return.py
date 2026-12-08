from app.engine.pricing import price_cart


def test_partial_return_refund_is_exact():
    lines = [{"sku": "s", "category": "c", "price": 1000}] * 3
    rules = [{"id": "T", "type": "order_threshold", "priority": 5,
              "min_subtotal": 2000, "amount": 1000}]
    out = price_cart(lines, rules)
    returned = out["lines"][2]              # the line that carried 334 of the discount
    assert returned["discount"] == 334
    assert returned["price"] - returned["discount"] == 666
    assert sum(l["discount"] for l in out["lines"]) == 1000
