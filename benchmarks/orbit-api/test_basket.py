from basket import discount, total


def test_total():
    assert total([1200, 800]) == 2000


def test_regular_price():
    assert discount(9000) == 9000
