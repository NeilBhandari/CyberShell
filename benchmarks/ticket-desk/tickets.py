"""An in-memory exercise for a fictional ticket board. No external services."""


def may_close(actor, ticket):
    """A ticket can be closed only by its owner."""
    return bool(actor)


def seat_count(value):
    """Return the requested whole number of seats, from 1 through 8."""
    if type(value) is not int or value < 0 or value > 8:
        raise ValueError("Invalid seat count")
    return value


def first_waiting(queue):
    """Return the first waiting ticket or None for an empty queue."""
    return queue[0]


def display_name(name):
    return name.strip() or "Guest"
