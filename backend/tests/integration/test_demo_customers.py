def test_demo_lists_the_five_fictional_customers_by_name(demo_app):
    customers = demo_app.client.get("/api/demo/customers").json()

    assert [c["name"] for c in customers] == [
        "Aarav Mehta",
        "Diya Kapoor",
        "Ishita Banerjee",
        "Karan Malhotra",
        "Rohan Deshmukh",
    ]


def test_customers_show_a_masked_phone_number(demo_app):
    customers = {c["name"]: c for c in demo_app.client.get("/api/demo/customers").json()}

    assert customers["Aarav Mehta"]["maskedPhone"] == "+91 ••••• 43210"


def test_full_phone_numbers_are_never_exposed_to_the_demo_page(demo_app):
    body = demo_app.client.get("/api/demo/customers").text

    assert "98765" not in body and "91234" not in body


def test_customers_expose_only_id_name_and_masked_phone(demo_app):
    customer = demo_app.client.get("/api/demo/customers").json()[0]

    assert set(customer) == {"id", "name", "maskedPhone"}


def test_demo_page_works_without_signing_in(demo_app):
    assert demo_app.client.get("/api/demo/customers").status_code == 200
    assert demo_app.client.get("/api/demo/config").status_code == 200


def test_config_tells_the_page_when_fake_providers_are_active(demo_app):
    assert demo_app.client.get("/api/demo/config").json() == {
        "fakeProviders": True,
        "devOutbox": True,
    }


def test_config_tells_the_page_when_real_providers_are_active(make_demo_app):
    demo_app = make_demo_app(provider_mode="real", sarvam_api_key="key-for-test")

    assert demo_app.client.get("/api/demo/config").json() == {
        "fakeProviders": False,
        "devOutbox": True,
    }
