import json

from consumer.clean import CompanyUpsert, Rejected, StatusChange, parse_event


def event(**overrides):
    base = {
        "type": "company-upserted",
        "registrationNumber": "SYN-000001",
        "updatedAt": "2026-08-14T09:00:00+08:00",
        "data": {"companyName": "A", "natureOfBusiness": "Bakery", "state": "SELANGOR", "industry": None},
    }
    base.update(overrides)
    return json.dumps(base).encode()


def test_valid_event_is_cleaned():
    result = parse_event(event())
    assert isinstance(result, CompanyUpsert)
    assert result.state == "Selangor"
    assert result.industry is None


def test_registration_number_is_normalised():
    assert parse_event(event(registrationNumber=" syn-000001 ")).registration_no == "SYN-000001"


def test_integer_registration_number_is_rejected():
    assert isinstance(parse_event(event(registrationNumber=119)), Rejected)


def test_broken_json_and_null_are_rejected():
    assert isinstance(parse_event(b'{"type": "company-upserted", "regis'), Rejected)
    assert isinstance(parse_event(b"null"), Rejected)


def test_all_timestamp_formats_agree():
    a = parse_event(event(updatedAt="2026-08-14T09:00:00+08:00")).updated_at
    b = parse_event(event(updatedAt="2026-08-14T01:00:00Z")).updated_at
    c = parse_event(event(updatedAt="2026-08-14T09:00:00")).updated_at
    d = parse_event(event(updatedAt=1786669200000)).updated_at
    assert a == b == c == d


def test_repeated_description_is_collapsed():
    data = {"companyName": "A", "natureOfBusiness": "Hotel butik di Seremban " * 40}
    assert parse_event(event(data=data)).nature_of_business == "Hotel butik di Seremban"


def test_empty_description_becomes_none_but_company_is_kept():
    data = {"companyName": "A", "natureOfBusiness": ""}
    assert parse_event(event(data=data)).nature_of_business is None


def test_bad_data_field_is_rejected():
    assert isinstance(parse_event(event(data="companyName=Foo; state=Perak")), Rejected)


def test_struck_off_event():
    body = json.dumps({"type": "company-struck-off", "registrationNumber": "SYN-001748",
                       "updatedAt": "2026-08-14T16:00:33+08:00"}).encode()
    assert isinstance(parse_event(body), StatusChange)