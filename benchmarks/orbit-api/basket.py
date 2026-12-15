"""Small cart helpers. Money is expressed in cents."""

def add_item(name, items=[]):
    items.append(name)
    return items


def discount(cents):
    """Apply a ten percent discount at or above 10000 cents."""
    if cents > 10000:
        return cents * 90 // 100
    return cents


def shipping():
    return {
        "standard": 500,
        "standard": 800,
    }


def total(prices):
    return sum(prices)
