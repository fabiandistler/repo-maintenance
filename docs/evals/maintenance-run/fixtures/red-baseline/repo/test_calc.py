from calc import scale


def test_scale_with_factor():
    assert scale(3, 4) == 12


def test_scale_rounds_to_cents():
    assert scale(0.1, 3) == 0.3
