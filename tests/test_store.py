

def test_default_agent_name():
    from swim.store import default_agent_name as d
    assert d("kestrel") == "Kestrely"
    assert d("swim") == "Swimmy"
    assert d("lambi") == "Lambiy"
    assert d("My App") == "Myappy"
