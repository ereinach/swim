import pytest

from swim import books, records, store

from test_records import home  # noqa: F401  (the fixture)


def inv(**f):
    return records.create("zero", "invoice", {"title": "Site redesign", "party": "Acme", "issued": "2026-02-10", "subtotal": 100000,
                                              "taxes": {"gst": 5000, "qst": 9975}, "source": "swim:doc/zero/uploads/a", **f})


def test_a_period_is_cut_from_the_fiscal_year_and_its_return_is_due_a_month_after(home):
    assert books.period("2026-02-10") == ("2026-01-01", "2026-03-31")
    assert books.period("2026-12-31") == ("2026-10-01", "2026-12-31")
    assert books.period("2026-01-15", fiscal=2) == ("2025-11-01", "2026-01-31")  # a fiscal year that starts in February
    assert books.period("2026-02-10", every=1) == ("2026-02-01", "2026-02-28")
    assert books.period("2026-02-10", fiscal=7, every=12) == ("2025-07-01", "2026-06-30")
    assert books.due("2026-03-31", books.REGIMES["qc"]) == "2026-04-30"
    assert books.due("2026-01-31", books.REGIMES["qc"]) == "2026-02-28"


def test_the_figures_of_a_quebec_quarter(home):
    books.configure("zero", {"regime": "qc"})
    inv()
    inv(title="Hosting", direction="out", party="Host", subtotal=20000, taxes={"gst": 1000, "qst": 1995})
    inv(title="Next quarter", issued="2026-04-02")
    got = books.figures("zero", "2026-01-01", "2026-03-31")
    assert (got["sales"], got["expenses"], got["count"]) == (100000, 20000, 2)
    assert {x["box"] or "total": x["amount"] for x in got["lines"]} == {
        "101": 100000, "103": 5000, "106": 1000, "113": 4000, "203": 9975, "206": 1995, "213": 7980, "total": 11980}
    assert got["total"] == 11980


def test_what_an_agent_writes_is_not_counted_until_the_owner_confirms(home):
    books.configure("zero", {"regime": "qc"})
    r = records.create("zero", "invoice", {"title": "Read from a mail", "issued": "2026-02-01", "subtotal": 5000, "confirmed": True}, by="Main")
    assert r["fields"]["confirmed"] is False
    assert books.figures("zero", "2026-01-01", "2026-03-31")["sales"] == 0
    assert records.update("zero", "invoice", r["id"], {"confirmed": True}, by="Main")["fields"]["confirmed"] is False  # not its to say
    r = records.update("zero", "invoice", r["id"], {"confirmed": True})
    assert books.figures("zero", "2026-01-01", "2026-03-31")["sales"] == 5000
    assert records.update("zero", "invoice", r["id"], {"note": "seen"}, by="Main")["fields"]["confirmed"] is True
    assert records.update("zero", "invoice", r["id"], {"subtotal": 9000}, by="Main")["fields"]["confirmed"] is False  # the amount changed


def test_an_invoice_is_paid_by_its_confirmed_payments(home):
    a = inv(due="2026-03-10")
    state = lambda today: books.invoices("zero", today)[0]["state"]
    assert state("2026-03-01") == "open" and state("2026-03-11") == "late"
    p = records.create("zero", "payment", {"date": "2026-03-12", "amount": 50000, "invoice": a["id"]})
    assert state("2026-03-01") == "part" and books.invoices("zero")[0]["got"] == 50000
    q = records.create("zero", "payment", {"date": "2026-03-13", "amount": 64975, "invoice": a["id"]}, by="Main")
    assert state("2026-03-20") == "late"  # the second one waits for the owner
    records.update("zero", "payment", q["id"], {"confirmed": True})
    assert state("2026-03-20") == "paid"
    with pytest.raises(records.Refused, match="points to it"):
        records.remove("zero", "invoice", a["id"])
    assert p["fields"]["external"] == ""


def test_what_came_from_a_service_is_kept_once(home):
    inv(external="stripe:in_1")
    with pytest.raises(records.Refused, match="already here"):
        inv(external="stripe:in_1")


def test_amounts_as_banks_write_them():
    for text, want in [("1,234.56", 123456), ("1 234,56 $", 123456), ("(45.00)", -4500), ("-12", -1200), ("$0.5", 50),
                       ("1.234,5", 123450), ("", 0), ("12.345", 1234)]:
        assert books.cents(text) == want, text


def test_a_statement_proposes_what_each_line_settles(home, monkeypatch):
    a = inv(due="2026-03-10")  # 1,149.75 owed by Acme
    inv(title="Hosting", direction="out", party="Host", subtotal=20000, taxes={})
    text = ("Account 123\n\nDate;Description;Retrait;Dépôt\n"
            "15/03/2026;VIREMENT ACME INC;;1 149,75\n16/03/2026;HOST.COM;200,00;\n17/03/2026;EPICERIE;54,10;\n18/03/2026;DEPOT;;300,00\n")
    assert books.lines(text)[0] == {"date": "2026-03-15", "amount": 114975, "label": "VIREMENT ACME INC"}
    assert books.statement("zero", text, "Chequing") == {"matched": 2, "unmatched": 1, "left": 1, "known": 0, "remitted": 0, "transfers": 0}
    pays = {p["fields"]["label"]: p["fields"] for p in records.find("zero", "payment")}
    assert pays["VIREMENT ACME INC"]["invoice"] == a["id"] and pays["VIREMENT ACME INC"]["confirmed"] is False
    assert pays["DEPOT"]["invoice"] is None and pays["DEPOT"]["confirmed"] is True and "EPICERIE" not in pays
    assert books.invoices("zero")[-1]["got"] == 0  # a guess pays nothing until the owner says Right
    assert books.statement("zero", text, "Chequing") == {"matched": 0, "unmatched": 0, "left": 1, "known": 3, "remitted": 0, "transfers": 0}  # dropped twice
    with pytest.raises(ValueError, match="Date column"):
        books.lines("a,b\n1,2\n")


def test_what_is_missing_in_a_period(home):
    books.configure("zero", {"regime": "qc"})
    inv(source="")
    inv(title="Odd tax", taxes={"gst": 4000, "qst": 9975}, issued="2026-01-05")
    records.create("zero", "invoice", {"title": "Proposed", "issued": "2026-01-06", "subtotal": 100}, by="Main")
    records.create("zero", "payment", {"date": "2026-02-02", "amount": 9900, "label": "DEPOT"})
    got = books.missing("zero", "2026-01-01", "2026-03-31")
    assert any(x.startswith("No document behind it: Site redesign") for x in got)
    assert any(x.startswith("GST is 40.00 where the rate gives 50.00") for x in got)
    assert any(x.startswith("Not confirmed by the owner") for x in got)
    assert "Nothing at all in 2026-03" in got and "Nothing at all in 2026-02" not in got
    assert any(x.startswith("Money came in with no invoice: 99.00") for x in got)


def test_a_late_invoice_gets_a_task_closed_when_it_is_paid(home):
    a = inv(due="2026-03-10")
    assert books.chase("zero", "2026-03-11") == 1 and books.chase("zero", "2026-03-12") == 0
    a = records.get("zero", "invoice", a["id"])
    task = records.get("zero", "task", a["fields"]["task"])["fields"]
    assert task["title"] == "Chase Acme: Site redesign" and "1,149.75 CAD" in task["note"] and a["fields"]["confirmed"]
    records.create("zero", "payment", {"date": "2026-03-12", "amount": 114975, "invoice": a["id"]})
    books.chase("zero", "2026-03-13")
    assert records.get("zero", "task", a["fields"]["task"])["fields"]["status"] == "done"


def test_a_filing_keeps_its_figures_once_filed(home):
    books.configure("zero", {"regime": "qc"})
    inv()
    f = books.prepare("zero", "2026-02-20")
    assert (f["fields"]["start"], f["fields"]["end"], f["fields"]["due"]) == ("2026-01-01", "2026-03-31", "2026-04-30")
    assert books.prepare("zero", "2026-03-01")["id"] == f["id"]  # once per period
    f = books.file("zero", f["id"], {"filed": "2026-04-12", "confirmation": "RQ-1"})
    assert f["fields"]["status"] == "filed" and f["fields"]["figures"]["103"] == 5000 and f["fields"]["figures"]["Remittance, or refund when below zero"] == 14975
    with pytest.raises(ValueError, match="no regime"):
        books.configure("zero", {"regime": "mars"})
    assert "Site redesign" in books.export("zero") and store.workspace("zero")["books"]["regime"] == "qc"
    assert books.overview("zero")["owed"]["in"] == 114975


def test_the_panel_over_the_api_and_what_an_agent_may_not_do(home):
    from fastapi.testclient import TestClient
    from swim import agent, gate, permissions, server
    H = {"X-Swim": "1"}
    with TestClient(server.app) as c:
        t = store.create_thread("zero", "Keep the books")
        me = {**H, "X-Swim-Agent": permissions.badge("zero", t["id"])}
        assert c.patch("/api/ws/zero", json={"panels": ["books"]}, headers=H).json()["panels"] == ["books"]
        assert c.put("/api/ws/zero/books/settings", json={"regime": "qc"}, headers=me).status_code == 403
        assert {k: v for k, v in c.put("/api/ws/zero/books/settings", json={"regime": "qc"}, headers=H).json().items() if k in ("regime", "fiscal", "every")} == {"regime": "qc", "fiscal": 1, "every": 3}
        fields = {"title": "Site redesign", "party": "Acme", "issued": "2026-02-10", "subtotal": 100000, "taxes": {"gst": 5000, "qst": 9975}}
        r = c.post("/api/ws/zero/records/invoice", json={"fields": {**fields, "confirmed": True}, "by": "you"}, headers=me).json()
        assert r["created"]["by"] == agent.AGENT and r["fields"]["confirmed"] is False  # whatever it says
        got = c.get("/api/ws/zero/books/figures", params={"start": "2026-01-01", "end": "2026-03-31"}, headers=me).json()
        assert got["total"] == 0 and any(m.startswith("Not confirmed") for m in got["missing"])
        c.patch(f"/api/ws/zero/records/invoice/{r['id']}", json={"fields": {"confirmed": True}}, headers=H)
        got = c.get("/api/ws/zero/books/figures", params={"start": "2026-01-01", "end": "2026-03-31"}, headers=me).json()
        assert got["total"] == 14975 and got["lines"][0] == {"box": "101", "label": "Total supplies (sales before tax)", "amount": 100000}
        text = "Date,Description,Amount\n2026-03-01,ACME,1149.75\n"
        assert c.post("/api/ws/zero/books/statement", json={"text": text}, headers=me).json()["matched"] == 1
        view = c.get("/api/ws/zero/books", headers=H).json()
        assert view["owed"]["in"] == 114975 and view["payments"][0]["fields"]["confirmed"] is False and view["regime"]["office"] == "Revenu Québec"
        f = c.post("/api/ws/zero/books/filings", json={"start": "2026-02-01"}, headers=me).json()
        done = c.post(f"/api/ws/zero/books/filings/{f['id']}/filed", json={"confirmation": "RQ-1"}, headers=me).json()
        assert done["fields"]["status"] == "filed" and done["fields"]["figures"]["113"] == 5000
        assert "Site redesign" in c.get("/api/ws/zero/books/export.csv", headers=H).text
        assert c.post("/api/ws/zero/browser", json={"do": "read"}, headers=me).status_code == 503  # no desktop app in a test
        assert c.get("/api/browser/next", headers=me).status_code == 403
        assert "## Administration" in agent.system_prompt(store.workspace("zero"), 4747) and "## The browser" in agent.system_prompt(store.workspace("zero"), 4747)
    # the calls an agent is taught pass the gate without a question; the settings do not
    for path, free in [("records/invoice", True), ("books/statement", True), ("browser", True), ("books/filings/f-1/filed", True), ("books/sync/stripe", True), ("books/receipt", True), ("books/intake", True), ("books/intake/dismiss", False), ("books/settings", False), ("books/hire", False)]:
        assert gate._free(f"http://127.0.0.1:4747/api/ws/zero/{path}", "curl -X POST") is free, path


# ------------------------------------------------------------------- Stripe

def _stamp(day):
    from datetime import datetime
    return int(datetime.fromisoformat(day + "T12:00").timestamp())


def _stripe_invoice(**more):
    gst = {"amount": 5000, "tax_rate": {"display_name": "GST", "percentage": 5.0}}
    qst = {"amount": 9975, "tax_rate": {"display_name": "TVQ", "percentage": 9.975}}
    return {"id": "in_1", "status": "open", "currency": "cad", "number": "ACME-0001", "customer_name": "Acme", "customer_email": "pay@acme.test",
            "created": _stamp("2026-02-09"), "effective_at": _stamp("2026-02-10"), "due_date": _stamp("2026-03-12"),
            "subtotal": 100000, "total": 114975, "amount_paid": 0, "total_tax_amounts": [gst, qst],
            "hosted_invoice_url": "https://invoice.stripe.com/i/abc", "description": None,
            "lines": {"data": [{"description": "Site redesign"}]}, "status_transitions": {"finalized_at": _stamp("2026-02-10"), "paid_at": None}, **more}


def _stripe(monkeypatch, invoices, payouts=()):
    """Stripe's API answered from these, in pages of one, and what was asked of it."""
    from swim import stripe
    asked = []

    def get(key, path, params):
        asked.append((key, path, dict(params), list(params)))
        data = list(invoices if path == "invoices" else payouts)
        i = next((n + 1 for n, x in enumerate(data) if x["id"] == dict(params).get("starting_after")), 0)
        return {"data": data[i:i + 1], "has_more": i + 1 < len(data)}

    monkeypatch.setattr(stripe.read, "__defaults__", (get,))
    return asked


def test_a_stripe_invoice_as_the_books_keep_it():
    from swim import stripe
    taxes = books.REGIMES["qc"]["taxes"]
    got = stripe.invoice(_stripe_invoice(), taxes)
    assert got == {"external": "stripe:in_1", "gone": False, "paid": None, "title": "Site redesign", "party": "Acme", "email": "pay@acme.test",
                   "number": "ACME-0001", "issued": "2026-02-10", "due": "2026-03-12", "subtotal": 100000, "taxes": {"gst": 5000, "qst": 9975},
                   "currency": "CAD", "source": "https://invoice.stripe.com/i/abc", "note": ""}
    paid = stripe.invoice(_stripe_invoice(status="paid", amount_paid=114975, status_transitions={"paid_at": _stamp("2026-03-01")}), taxes)
    assert paid["paid"] == {"date": "2026-03-01", "amount": 114975, "label": "Stripe, invoice ACME-0001"}
    assert stripe.invoice(_stripe_invoice(status="paid", paid_out_of_band=True), taxes)["paid"]["amount"] == 114975
    assert stripe.invoice(_stripe_invoice(status="void"), taxes)["gone"] and stripe.invoice(_stripe_invoice(status="draft"), taxes)["gone"]
    # a rate with no name is told by its percentage; one the regime does not know keeps its name; a discount comes off the subtotal
    odd = _stripe_invoice(total=104000, total_tax_amounts=[{"amount": 5000, "tax_rate": {"percentage": 5}}, {"amount": 4000, "tax_rate": {"display_name": "PST"}}])
    assert stripe.invoice(odd, taxes)["taxes"] == {"gst": 5000, "pst": 4000} and stripe.invoice(odd, taxes)["subtotal"] == 95000
    assert stripe.invoice(_stripe_invoice(currency="jpy", total=1000, total_tax_amounts=[]), taxes)["subtotal"] == 100000  # yen have no cents
    assert stripe.payout({"id": "po_1", "status": "failed", "amount": 5, "created": 1}) is None


def test_stripe_is_read_into_the_books_once_and_kept_in_step(home, monkeypatch):
    from swim import settings
    books.configure("zero", {"regime": "qc"})
    with pytest.raises(ValueError, match="not connected"):
        books.sync("zero", "stripe")
    settings.set_workspace_key("zero", "STRIPE_API_KEY", "rk_test_123456789")
    assert books.services("zero")[0]["connected"] and books.services("zero")[0]["last"] is None
    data = [_stripe_invoice(), _stripe_invoice(id="in_2", number="ACME-0002", status="draft")]
    pos = [{"id": "po_1", "status": "paid", "amount": 111000, "currency": "cad", "arrival_date": _stamp("2026-03-03"), "created": _stamp("2026-03-01"), "statement_descriptor": "STRIPE"}]
    asked = _stripe(monkeypatch, data, pos)
    got = books.sync("zero", "stripe", "2026-03-20")
    assert {k: got[k] for k in ("added", "changed", "paid", "removed", "payouts", "error")} == {"added": 1, "changed": 0, "paid": 0, "removed": 0, "payouts": 1, "error": ""}
    assert asked[0][0] == "rk_test_123456789" and ("expand[]", "data.total_tax_amounts.tax_rate") in asked[0][3] and len([a for a in asked if a[1] == "invoices"]) == 2  # two pages
    inv = books.invoices("zero", "2026-03-20")[0]
    assert inv["fields"]["confirmed"] and inv["created"]["by"] == "Stripe" and inv["state"] == "late" and inv["fields"]["external"] == "stripe:in_1"
    assert books.figures("zero", "2026-01-01", "2026-03-31")["total"] == 14975  # counted at once
    records.update("zero", "invoice", inv["id"], {"category": "Design"})  # the owner's own
    # paid since, and renumbered; read again: the same invoice, in step, with its payment
    data[0] = _stripe_invoice(status="paid", amount_paid=114975, number="ACME-1", status_transitions={"paid_at": _stamp("2026-03-21")})
    got = books.sync("zero", "stripe", "2026-03-22")
    assert (got["added"], got["changed"], got["paid"], got["payouts"]) == (0, 1, 1, 0)
    inv = books.invoices("zero")[0]
    assert len(books.invoices("zero")) == 1 and inv["state"] == "paid" and inv["fields"]["number"] == "ACME-1" and inv["fields"]["category"] == "Design"
    assert books.sync("zero", "stripe", "2026-03-22")["changed"] == 0 and len(records.find("zero", "payment")) == 2
    # the payout is a transfer: not income, and the deposit a statement shows is the same money
    po = records.find("zero", "payment", external="stripe:po_1")[0]["fields"]
    assert (po["amount"], po["transfer"], po["date"], po["invoice"]) == (-111000, True, "2026-03-03", None)
    assert books.statement("zero", "Date,Description,Amount\n2026-03-04,STRIPE PAYOUT,1110.00\n2026-03-05,DEPOT,1110.00\n")["transfers"] == 1
    landed = [p["fields"] for p in records.find("zero", "payment") if p["fields"]["pair"]]
    assert len(landed) == 1 and landed[0]["label"] == "STRIPE PAYOUT" and landed[0]["transfer"]
    assert [m for m in books.missing("zero", "2026-01-01", "2026-03-31") if m.startswith("Money came in")] == ["Money came in with no invoice: 1,110.00 on 2026-03-05 (DEPOT)"]
    # voided there: gone here, with its payment
    data[0] = _stripe_invoice(status="void")
    assert books.sync("zero", "stripe", "2026-03-23")["removed"] == 1 and books.invoices("zero") == []


def test_a_refused_key_is_said_and_kept_for_the_panel(home, monkeypatch):
    from swim import settings, stripe
    settings.set_workspace_key("zero", "STRIPE_API_KEY", "rk_test_123456789")

    def refuse(key, path, params):
        raise ValueError("Stripe refused the key: Invalid API Key provided")

    monkeypatch.setattr(stripe.read, "__defaults__", (refuse,))
    with pytest.raises(ValueError, match="refused the key"):
        books.sync("zero", "stripe")
    assert books.overview("zero")["services"][0]["last"]["error"].startswith("Stripe refused the key")
    assert "rk_test" not in str(books.overview("zero"))  # the key's value never leaves


# ------------------------------------------------------------------- Wave

def _wave_invoice(**more):
    tax = lambda name, rate, amount: {"amount": {"value": amount}, "salesTax": {"name": name, "abbreviation": name, "rate": rate}}
    return {"id": "QnVz1", "status": "SENT", "title": "Invoice", "subhead": "", "invoiceNumber": "12", "invoiceDate": "2026-02-10", "dueDate": "2026-03-12",
            "modifiedAt": "2026-02-10T15:00:00.000Z", "viewUrl": "https://next.waveapps.com/i/abc", "memo": "",
            "amountPaid": {"value": "0.00"}, "total": {"value": "1149.75"}, "currency": {"code": "CAD"}, "customer": {"name": "Acme", "email": "pay@acme.test"},
            "items": [{"description": "Site redesign", "product": {"name": "Design"}, "taxes": [tax("GST", "0.05", "50.00"), tax("QST", "0.09975", "99.75")]}], **more}


def test_a_wave_invoice_as_the_books_keep_it():
    from swim import wave
    taxes = books.REGIMES["qc"]["taxes"]
    assert wave.invoice(_wave_invoice(), taxes) == {
        "external": "wave:QnVz1", "gone": False, "paid": None, "title": "Site redesign", "party": "Acme", "email": "pay@acme.test", "number": "12",
        "issued": "2026-02-10", "due": "2026-03-12", "subtotal": 100000, "taxes": {"gst": 5000, "qst": 9975}, "currency": "CAD",
        "source": "https://next.waveapps.com/i/abc", "note": ""}
    paid = wave.invoice(_wave_invoice(status="PAID", amountPaid={"value": "1149.75"}, modifiedAt="2026-03-01T09:00:00Z"), taxes)
    assert paid["paid"] == {"date": "2026-03-01", "amount": 114975, "label": "Wave, invoice 12"}
    assert wave.invoice(_wave_invoice(status="DRAFT"), taxes)["gone"] is True
    french = _wave_invoice()
    french["items"][0]["taxes"][1]["salesTax"] = {"name": "Taxe de vente du Québec", "abbreviation": "TVQ", "rate": "0.09975"}
    assert wave.invoice(french, taxes)["taxes"] == {"gst": 5000, "qst": 9975}


def test_wave_is_read_into_the_books_business_by_business(home, monkeypatch):
    from swim import settings, wave
    asked = []

    def post(key, query, variables=None):
        asked.append((key, variables))
        if "businesses" in query:
            return {"businesses": {"edges": [{"node": {"id": "b1", "name": "Mine", "isPersonal": False}}, {"node": {"id": "me", "name": "Personal", "isPersonal": True}}]}}
        page = variables["page"]
        node = _wave_invoice() if page == 1 else _wave_invoice(id="QnVz2", invoiceNumber="13", status="PAID", amountPaid={"value": "1149.75"})
        return {"business": {"invoices": {"pageInfo": {"currentPage": page, "totalPages": 2}, "edges": [{"node": node}]}}}

    monkeypatch.setattr(wave.read, "__defaults__", (post,))
    books.configure("zero", {"regime": "qc"})
    settings.set_key(wave.KEY, "tok")
    got = books.sync("zero", "wave", "2026-03-20")
    assert (got["added"], got["paid"], got["error"]) == (2, 1, "")
    assert [v["business"] for k, v in asked if v] == ["b1", "b1"] and asked[1][1]["since"] == "2024-12-01"  # the personal one is left alone
    rows = {r["fields"]["number"]: r for r in books.invoices("zero", "2026-03-20")}
    assert rows["12"]["state"] == "late" and rows["13"]["state"] == "paid" and rows["12"]["fields"]["confirmed"]
    assert books.sync("zero", "wave", "2026-03-20")["added"] == 0  # once


# ------------------------------------------------------------------- the remittance

def _filed():
    books.configure("zero", {"regime": "qc"})
    inv()
    f = books.prepare("zero", "2026-02-20")
    return books.file("zero", f["id"], {"filed": "2026-04-12", "confirmation": "RQ-1"})


def test_a_filed_return_waits_for_its_payment_and_a_bank_line_closes_it(home, monkeypatch):
    f = _filed()
    assert f["fields"]["remit"] == 14975
    assert books.remittances("zero") == [{"id": f["id"], "start": "2026-01-01", "end": "2026-03-31", "due": "2026-04-30", "left": 14975}]
    assert books.remind("zero", "2026-04-20") == 0 and books.remind("zero", "2026-04-24") == 1 and books.remind("zero", "2026-04-25") == 0
    task = records.get("zero", "task", records.get("zero", "filing", f["id"])["fields"]["task"])
    assert task["fields"]["title"] == "Pay the remittance: 2026-01-01 to 2026-03-31" and task["fields"]["owner"] == "you" and task["fields"]["due"] == "2026-04-30"
    assert "149.75 to pay to Revenu Québec" in task["fields"]["note"]
    got = books.statement("zero", "Date,Description,Amount\n2026-04-28,REVENU QUEBEC TPS-TVQ,-149.75\n2026-04-28,EPICERIE,-20.00\n", "Chequing")
    assert (got["remitted"], got["left"], got["matched"]) == (1, 1, 0)
    (p,) = records.find("zero", "payment")
    assert p["fields"]["filing"] == f["id"] and p["fields"]["confirmed"] is False
    assert books.remittances("zero")[0]["left"] == 14975  # a guess until the owner says Right
    assert books.statement("zero", "Date,Description,Amount\n2026-04-29,REVENU QUEBEC AGAIN,-149.75\n", "Chequing")["remitted"] == 0  # not matched twice
    records.update("zero", "payment", p["id"], {"confirmed": True})
    assert books.remittances("zero") == [] and books.periods("zero", "2026-05-02")[1]["left"] == 0 and books.periods("zero", "2026-05-02")[1]["paid"] == 14975
    books.remind("zero", "2026-05-02")
    assert records.get("zero", "task", task["id"])["fields"]["status"] == "done"
    with pytest.raises(records.Refused, match="filing"):
        records.create("zero", "payment", {"date": "2026-04-28", "amount": -5, "filing": f["id"], "transfer": True})


def test_a_refund_is_a_return_below_zero(home):
    books.configure("zero", {"regime": "qc"})
    inv(title="Laptop", direction="out", party="Shop", subtotal=200000, taxes={"gst": 10000, "qst": 19950})
    f = books.file("zero", books.prepare("zero", "2026-02-20")["id"], {"filed": "2026-04-12"})
    assert books.remittances("zero")[0]["left"] == -29950 and books.remind("zero", "2026-04-29") == 0  # nothing to pay
    assert books.statement("zero", "Date,Description,Amount\n2026-05-20,REVENU QUEBEC REMB,299.50\n")["remitted"] == 1
    records.update("zero", "payment", records.find("zero", "payment")[0]["id"], {"confirmed": True})
    assert books.remittances("zero") == [] and f["fields"]["remit"] == -29950


def test_bank_lines_an_agent_read_on_the_page(home, monkeypatch):
    from fastapi.testclient import TestClient
    from swim import permissions, server
    a = inv(due="2026-03-10")
    badge = {"X-Swim-Agent": permissions.badge("zero", "t1"), "X-Swim": "1"}
    with TestClient(server.app) as c:
        lines = [{"date": "2026-03-15", "amount": 114975, "label": "VIREMENT  ACME"}, {"date": "2026-03-18", "amount": 30000, "label": "DEPOT"}, {"date": "2026-03-19", "amount": -900, "label": "FEE"}]
        got = c.post("/api/ws/zero/books/statement", json={"lines": lines, "account": "Venn"}, headers=badge).json()
        assert (got["matched"], got["unmatched"], got["left"]) == (1, 1, 1)
        assert c.post("/api/ws/zero/books/statement", json={"lines": lines, "account": "Venn"}, headers=badge).json()["known"] == 2
        assert c.post("/api/ws/zero/books/statement", json={"lines": [{"date": "15 mars", "amount": 5}]}, headers=badge).status_code == 400
    pays = sorted(records.find("zero", "payment"), key=lambda p: p["fields"]["date"])
    assert [(p["fields"]["invoice"], p["fields"]["confirmed"], p["fields"]["label"]) for p in pays] == [(a["id"], False, "VIREMENT ACME"), (None, False, "DEPOT")]  # the owner says Right
    assert books.received("zero") == {}


# ------------------------------------------------------------------- intake: receipts and the mail

class _Read:
    """What the step read off a document."""
    def __init__(self, **said):
        self.__dict__.update({"kind": "bill", "party": "Host Inc.", "title": "Hosting, March", "number": "H-77", "issued": "2026-03-02", "due": "",
                              "subtotal": "200.00", "taxes": {"TPS": "10.00", "TVQ 9.975%": "19.95"}, "total": "229.95", "currency": "CAD",
                              "paid": True, "attached": False, "why": "Read in the file.", **said})


def test_a_receipt_read_by_the_step_is_proposed_with_its_tax(home, monkeypatch):
    from swim import intake, steps
    books.configure("zero", {"regime": "qc"})
    seen = {}

    def run(signature, ws, model="", files=None, **inputs):
        seen.update(files=files, model=model, **inputs)
        return _Read()
    monkeypatch.setattr(steps, "run", run)
    up = store.save_upload("zero", "receipt.pdf", b"%PDF-1.4")
    r = intake.receipt("zero", up["id"])["invoice"]
    assert seen["files"] == [store.upload_path("zero", up["id"])] and seen["model"] == ""
    f = r["fields"]
    assert (f["direction"], f["party"], f["subtotal"], f["taxes"], f["confirmed"]) == ("out", "Host Inc.", 20000, {"gst": 1000, "qst": 1995}, False)
    assert f["source"] == f"swim:doc/zero/uploads/{up['id']}" and r["created"]["by"] == "Intake" and f["note"] == ""
    (p,) = records.find("zero", "payment")  # a receipt says it was paid: proposed too
    assert (p["fields"]["amount"], p["fields"]["invoice"], p["fields"]["confirmed"]) == (-22995, r["id"], False)
    assert books.figures("zero", "2026-01-01", "2026-03-31")["expenses"] == 0  # nothing counts until the owner confirms
    again = store.save_upload("zero", "the same.pdf", b"%PDF-1.4")
    assert intake.receipt("zero", again["id"])["known"]["id"] == r["id"] and len(records.find("zero", "invoice")) == 1
    with pytest.raises(ValueError, match="a PDF, a picture"):
        intake.receipt("zero", store.save_upload("zero", "books.xlsx", b"PK")["id"])


def test_what_the_step_read_is_checked_by_python(home):
    from swim import intake
    books.configure("zero", {"regime": "qc"})
    off = intake.propose("zero", _Read(total="239.95", number="H-78"), "swim:doc/zero/uploads/x", "doc:x", "2026-03-05")["invoice"]["fields"]
    assert "do not add up" in off["note"] and off["subtotal"] == 20000
    bare = intake.propose("zero", _Read(subtotal="", issued="March", number="H-79", party="Other", paid=False, kind="invoice"), "s", "doc:y", "2026-03-05")["invoice"]["fields"]
    assert (bare["subtotal"], bare["issued"], bare["direction"]) == (20000, "2026-03-05", "in") and "No date read" in bare["note"]
    assert intake.propose("zero", _Read(kind="none"), "s", "doc:z", "2026-03-05") == {"none": "not a bill or an invoice"}
    assert "attachment" in intake.propose("zero", _Read(subtotal="", total="", taxes={}, attached=True), "s", "doc:w", "2026-03-05")["none"]


def test_the_mail_that_talks_of_an_invoice_is_read_once(home, monkeypatch):
    from datetime import datetime, timezone
    from swim import intake, mail, steps
    store.update_workspace("zero", {"panels": ["books"]})
    books.configure("zero", {"regime": "qc"})

    def m(n, subject, day, files=()):
        return {"id": f"m{n}", "key": f"acc:m{n}", "account": "acc", "app": mail.EMAIL[0], "thread": f"t{n}", "from": {"name": "Host", "address": "billing@host.test"}, "to": [],
                "subject": subject, "date": f"2026-03-{day:02d}T10:00:00+00:00", "snippet": "", "labels": [], "attachments": [{"name": f, "type": "application/pdf"} for f in files]}
    box = {"accounts": {}, "messages": {x["key"]: x for x in [m(1, "Your invoice for March", 2), m(2, "Lunch on Friday?", 3), m(3, "Votre facture", 4, ["facture.pdf"]),
                                                               m(4, "Hello", 5, ["Receipt-22.pdf"]), m(5, "Invoice from long ago", 1) | {"date": "2025-12-01T10:00:00+00:00"}]}}
    monkeypatch.setattr(mail, "_box", lambda wid: box)
    monkeypatch.setattr(mail, "boxes", lambda ws: {"acc": mail.EMAIL[0]})
    monkeypatch.setattr(mail, "body", lambda m: f"Body of {m['subject']}")
    monkeypatch.setattr(mail, "_me", lambda acc: "me@mine.test")
    monkeypatch.setattr(mail, "_service", lambda wid, m: None)  # a mailbox that gives no attachment
    asked = []

    def run(signature, ws, model="", files=None, **inputs):
        asked.append((model, inputs["document"]))
        if "Votre facture" in inputs["document"]:
            return _Read(subtotal="", total="", taxes={}, attached=True, paid=False)
        if "Hello" in inputs["document"]:
            raise RuntimeError("Claude Code failed: limit reached")
        return _Read(paid=False)
    monkeypatch.setattr(steps, "run", run)
    now = datetime(2026, 3, 20, tzinfo=timezone.utc)
    st = intake.mail_pass("zero", now)
    assert len(asked) == 3 and asked[0][0] == "haiku" and "the business received" in asked[0][1] and "Body of Your invoice for March" in asked[0][1]  # not the lunch, not the old one
    assert (st["read"], st["proposed"], st["playhead"][:10]) == (2, 1, "2026-03-04") and "limit reached" in st["error"]
    assert st["unread"] == [{"key": mail._conv(box["messages"]["acc:m3"]), "subject": "Votre facture", "from": "Host", "date": "2026-03-04", "tried": True}]
    (r,) = records.find("zero", "invoice")
    assert r["fields"]["source"] == f"swim:mail/zero/{mail._conv(box['messages']['acc:m1'])}" and r["fields"]["external"] == "mail:acc:m1" and not r["fields"]["confirmed"]
    assert records.find("zero", "payment") == []
    asked.clear()
    intake.mail_pass("zero", now)
    assert len(asked) == 1 and "Hello" in asked[0][1]  # carries on from the mail it stopped at
    intake.dismiss("zero", st["unread"][0]["key"])
    assert books.overview("zero")["intake"]["unread"] == [] and books.overview("zero")["intake"]["mail"] is True


def test_a_pdf_attached_to_a_mail_is_fetched_and_read_with_it(home, monkeypatch):
    from datetime import datetime, timezone
    from swim import intake, mail, steps
    store.update_workspace("zero", {"panels": ["books"]})
    books.configure("zero", {"regime": "qc"})
    m = {"id": "m1", "key": "acc:m1", "account": "acc", "app": mail.EMAIL[0], "thread": "t1", "from": {"name": "Host", "address": "billing@host.test"}, "to": [],
         "subject": "Votre facture", "date": "2026-03-04T10:00:00+00:00", "snippet": "", "labels": [],
         "attachments": [{"name": "facture.pdf", "type": "application/pdf"}, {"name": "logo.png", "type": "image/png"}]}
    box = {"accounts": {}, "messages": {"acc:m1": m}}
    monkeypatch.setattr(mail, "_box", lambda wid: box)
    monkeypatch.setattr(mail, "boxes", lambda ws: {"acc": mail.EMAIL[0]})
    monkeypatch.setattr(mail, "body", lambda m: "Ci-joint votre facture.")
    monkeypatch.setattr(mail, "_me", lambda acc: "me@mine.test")
    fetched, seen = [], {}

    class Svc:
        @staticmethod
        def message(account, mid):
            return {"files": [{"att": "a1", "name": "logo.png", "type": "image/png", "size": 900}, {"att": "a2", "name": "facture.pdf", "type": "application/pdf", "size": 4000},
                              {"att": "a3", "name": "catalogue.pdf", "type": "application/pdf", "size": intake.LARGE + 1}]}

        @staticmethod
        def file(account, mid, f):
            fetched.append(f["att"])
            return b"%PDF-1.4 facture"
    svc = [None]
    monkeypatch.setattr(mail, "_service", lambda wid, m: svc[0])

    def run(signature, ws, model="", files=None, **inputs):
        seen.update(files=[(f.name, f.read_bytes()) for f in files or []], document=inputs["document"], folder=files[0].parent if files else None)
        return _Read(paid=False) if files else _Read(subtotal="", total="", taxes={}, attached=True, paid=False)
    monkeypatch.setattr(steps, "run", run)
    now = datetime(2026, 3, 20, tzinfo=timezone.utc)
    st = intake.mail_pass("zero", now)  # as on Outlook: the mail alone, listed for the owner
    assert st["proposed"] == 0 and len(st["unread"]) == 1 and "not readable here" in seen["document"]
    store.write_json(intake._path("zero"), {**store.read_json(intake._path("zero")), "unread": [{k: v for k, v in st["unread"][0].items() if k != "tried"}]})
    svc[0] = Svc
    st = intake.mail_pass("zero", now)  # listed before attachments were fetched: tried once more
    assert fetched == ["a2"] and seen["files"] == [("attached1.pdf", b"%PDF-1.4 facture")] and "the 1 to read" in seen["document"]  # not the logo, not the large one
    assert not seen["folder"].exists() and (st["proposed"], st["unread"], st["files"], st["missed"]) == (1, [], 1, "")
    (r,) = records.find("zero", "invoice")
    assert r["fields"]["external"] == "mail:acc:m1" and r["fields"]["source"].startswith("swim:mail/zero/") and not r["fields"]["confirmed"]
    fetched.clear()
    assert intake.mail_pass("zero", now)["read"] == 0 and fetched == []  # once
    got = intake.one("zero", "acc:m1")  # one mail, asked for by its key
    assert (got["kind"], got["why"], got["files"], got["missed"], got["known"]["id"]) == ("bill", "Read in the file.", 1, "", r["id"]) and fetched == ["a2"]
    with pytest.raises(KeyError):
        intake.one("zero", "nope")


def test_a_tax_is_named_by_the_regime_however_the_document_writes_it():
    from swim import regimes
    taxes = books.REGIMES["qc"]["taxes"]
    for names, rate, want in [(["TPS/TVH"], None, "gst"), (["TVP/TVQ"], None, "qst"), (["QST 9.975%"], None, "qst"), (["Sales tax"], 5, "gst"),
                              (["Taxe"], "0.09975", "qst"), (["PST"], 7, "pst"), ([], None, "tax")]:
        assert regimes.code(names, rate, taxes) == want, names
