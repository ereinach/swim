from swim.richtext import rich


def test_plain_stays_plain():
    assert rich("Bonjour,\n\nmerci - à bientôt") == ("Bonjour,\n\nmerci - à bientôt", False)


def test_markdown_becomes_html():
    body, is_html = rich("**gras** et *italique* [lien](https://a.b)\n- un\n- deux")
    assert is_html and "<b>gras</b>" in body and "<i>italique</i>" in body and '<a href="https://a.b">lien</a>' in body and "<li>deux</li>" in body


def test_html_is_escaped():
    assert "&lt;script&gt;" in rich("**x** <script>")[0]
