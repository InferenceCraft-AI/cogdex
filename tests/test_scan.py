from cogdex.scan import Line, join_rows, latin_lookalikes


def _line(text: str, x: float, y: float, width: float = 100, slope: float = 0.0) -> Line:
    return Line(text, x, y + slope * x, x + width, y + slope * (x + width), 20)


def _receipt(slope: float = 0.0) -> list[Line]:
    """Column by column, the way Apple Vision returns a receipt."""
    labels = ["Kitchen & Co", "Coffee machine", "Tax", "TOTAL"]
    amounts = ["429.00", "36.46", "$465.46"]
    return [_line(text, 50, 40 * i, slope=slope) for i, text in enumerate(labels)] + [
        _line(text, 500, 40 * (i + 1), 60, slope) for i, text in enumerate(amounts)
    ]


def test_amounts_go_back_beside_their_labels() -> None:
    expected = ["Kitchen & Co", "Coffee machine  429.00", "Tax  36.46", "TOTAL  $465.46"]
    assert join_rows(_receipt()) == expected


def test_a_tilted_photo_pairs_the_same_rows() -> None:
    # Over this width the tilt moves an amount down by more than a whole row.
    assert join_rows(_receipt(slope=0.1)) == join_rows(_receipt())


def test_a_form_label_gets_its_value_and_an_empty_one_stays_empty() -> None:
    lines = [_line("Court:", 0, 0), _line("Judge:", 0, 40), _line("Filed:", 0, 80),
             _line("San Francisco", 300, 0), _line("July 23, 1998", 300, 80)]
    assert join_rows(lines) == ["Court:  San Francisco", "Judge:", "Filed:  July 23, 1998"]


def test_two_columns_of_sentences_are_left_alone() -> None:
    lines = [_line("The board met", 0, 0), _line("in October.", 0, 40),
             _line("Quiet hours were", 400, 0), _line("extended.", 400, 40)]
    assert join_rows(lines) == [line.text for line in lines]


def test_a_quantity_price_and_amount_stay_in_order() -> None:
    lines = [_line("Noodles", 0, 0), _line("3,000", 500, 0), _line("2", 200, 0, 10), _line("1,500", 300, 0)]
    assert join_rows(lines) == ["Noodles  2  1,500  3,000"]


def test_letters_read_in_the_wrong_alphabet_are_put_right() -> None:
    card = "Harbor Auto Insurance\nPolicy Number\n\u041d\u0410-5521-0098\nSAM RIVERA"
    assert "HA-5521-0098" in latin_lookalikes(card)


def test_a_russian_page_keeps_its_letters() -> None:
    page = "\u041d\u043e\u043c\u0435\u0440 \u0434\u043e\u0433\u043e\u0432\u043e\u0440\u0430 \u0410\u0412-12"
    assert latin_lookalikes(page) == page
