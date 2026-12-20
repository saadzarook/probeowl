# Author: @SaadZarook
"""Five messages a newcomer meets say the control, the line and the fix (#213)."""

import pytest

from probeowl.catalog.edit import checked
from probeowl.checks.rules import parse_draft
from probeowl.connectors.failures import Failure, failure_message
from probeowl.engine.expressions import parse
from probeowl.errors import ConfigError, RequestError
from tests.conftest import Setup

# What a library or a file's key would say, where a person needs the control or the fix.
NEVER = ("Value error", "<unicode string>", "see trust_server_certificate", "or see encrypt")


def test_a_certificate_that_cannot_be_verified_names_the_tls_choice() -> None:
    message = failure_message(Failure.TLS_NOT_TRUSTED, 2)
    assert "choose Trust this server's certificate under TLS and say why" in message
    assert "install a certificate signed by a trusted authority" in message


def test_a_server_without_tls_names_the_no_tls_choice() -> None:
    assert "choose No TLS and say why" in failure_message(Failure.TLS_NOT_OFFERED, 2)


def test_a_refused_login_names_the_forms_two_fields() -> None:
    assert failure_message(Failure.AUTHENTICATION, 2) == (
        "authentication failed; check the login and password"
    )


DRAFT = """probe: visitor_cards
kind: inspect
entity: visitor
owner: access-team
steps:
  - expect: count(profile) == 1
- expect: count(cards) >= 1
"""


def test_broken_yaml_names_the_line_it_breaks_on_and_shows_it() -> None:
    with pytest.raises(ConfigError) as refused:
        parse_draft(DRAFT)
    assert str(refused.value) == (
        'the YAML cannot be read at line 7, column 1: "- expect: count(cards) >= 1" '
        "(expected <block end>, but found '-'; check that line's indentation)"
    )


def test_a_single_equals_says_to_use_two() -> None:
    rule = "count(cards where status = 'active') <= 1"
    with pytest.raises(ConfigError) as refused:
        parse(rule)
    assert str(refused.value) == (
        f'cannot read "{rule}": a single = at "= \'active\'": use == to compare'
    )
    # Any other stray character is still named as it is.
    with pytest.raises(ConfigError, match="unexpected"):
        parse("count(cards) ~ 1")


CATALOG = """catalog: wallet
tables:
  - connector: wallet_db
    table: topups
    label: transaction
    owner: payments-team
    columns:
      id: {roles: [primary_key]}
      created_at: {roles: [time]}
      provider_payment_id: {roles: [external_key]}
"""


def test_a_refused_catalog_entry_says_what_to_do() -> None:
    with pytest.raises(RequestError) as refused:
        checked(CATALOG, "wallet", {"wallet_db"})
    assert str(refused.value) == (
        "the catalog would not be valid: a link or external key column needs where it points "
        "(links_to), and no other column takes one: choose its target, or untick the role"
    )


def test_the_api_gives_a_validators_message_without_the_librarys_prefix(setup: Setup) -> None:
    entry = {
        "connector": "wallet_db",
        "table": "topups",
        "label": "transaction",
        "owner": "payments-team",
        "columns": {
            "id": {"roles": ["primary_key"]},
            "created_at": {"roles": ["time"]},
            "provider_payment_id": {"roles": ["external_key"]},
        },
    }
    response = setup.client().put(
        "/api/applications/wallet/catalog/tables/wallet_db/topups", json={"entry": entry}
    )
    assert response.status_code == 422, response.text
    problem = response.json()
    assert problem["errors"] == [
        {
            "field": "entry.columns.provider_payment_id",
            "message": (
                "a link or external key column needs where it points (links_to), and no other "
                "column takes one: choose its target, or untick the role"
            ),
        }
    ]
    assert not any(never in response.text for never in NEVER)


@pytest.mark.parametrize("failure", list(Failure))
def test_no_connection_message_points_at_a_yaml_key_alone(failure: Failure) -> None:
    try:
        message = failure_message(failure, 2)
    except KeyError:
        return  # not a SQL connector's failure: it has its own wording elsewhere
    assert not any(never in message for never in NEVER)
