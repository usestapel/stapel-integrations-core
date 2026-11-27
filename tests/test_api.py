import uuid

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from stapel_core.comm import function
from stapel_core.comm.exceptions import FunctionCallError

from stapel_integrations_core import stpl_integrations_crypto as crypto, services
from stapel_integrations_core.gdpr import IntegrationsGDPRProvider
from stapel_integrations_core.models import IntegrationConnection
from stapel_integrations_core.stpl_integrations_net import AuthError
from stapel_integrations_core.stpl_integrations_providers import (
    CheckResult, Field, IntegrationProvider, InvalidField, register_provider,
)

ROLES: dict = {}
BROKEN = {"on": False}
CHECK: dict = {}
BASE = "/integrations/api/v1/connections"
WORKSPACE = str(uuid.uuid4())
TOKEN = "tok-SECRET-123"


class ExampleProvider(IntegrationProvider):
    slug = "example"
    title = "Example"
    fields = (
        Field("url", "url", required=True, rebinds=True),
        Field("note"),
        Field("account_id", read_only=True),
        Field("token", "secret", required=True),
    )

    def clean(self, config, secrets):
        if not config["url"].startswith("https://"):
            raise InvalidField("url")
        return {**config, "url": config["url"].rstrip("/")}, secrets

    def build(self, config, secrets):
        return (config["url"], secrets["token"])

    def check(self, config, secrets):
        if CHECK.get("raise"):
            raise AuthError("bad")
        return CheckResult(True, {"example": ""}, {"account_id": "42", "token": "leak"})


register_provider(ExampleProvider())


@function("workspaces.check_membership")
def _membership(payload):
    if BROKEN["on"]:
        raise FunctionCallError("workspaces is down")
    role = ROLES.get((payload["workspace_id"], payload["user_id"]))
    return {"is_member": role is not None, "role": role, "capabilities": []}


@pytest.fixture(autouse=True)
def _reset():
    ROLES.clear()
    CHECK.clear()
    BROKEN["on"] = False


@pytest.fixture
def people(db):
    made = {}
    for role in ("owner", "admin", "member", "viewer", "outsider"):
        user = get_user_model().objects.create(username=role, email=f"{role}@example.com")
        if role != "outsider":
            ROLES[(WORKSPACE, str(user.pk))] = role
        made[role] = user
    return made


SCOPE = {"scope_type": "workspace", "scope_id": WORKSPACE}


def body(**extra):
    return {**SCOPE, "provider": "example", "name": "Team", "config": {"url": "https://a.example/"},
            "secrets": {"token": TOKEN}, **extra}


def as_(api_client, user):
    api_client.force_authenticate(user)
    return api_client


@pytest.fixture
def connection(api_client, people):
    response = as_(api_client, people["owner"]).post(BASE, body(), format="json")
    assert response.status_code == 201, response.content
    return response.json()


def url(connection, suffix=""):
    return f"{BASE}/{connection['id']}{suffix}"


def test_secret_is_write_only_and_encrypted(api_client, people, connection):
    row = IntegrationConnection.objects.get()
    assert row.config == {"url": "https://a.example"} and row.use_level == "members"
    assert TOKEN not in row.secrets_encrypted and services.read_secrets(row) == {"token": TOKEN}
    for response in (api_client.get(BASE, SCOPE), api_client.get(url(connection))):
        text = response.content.decode()
        assert response.status_code == 200
        assert TOKEN not in text and row.secrets_encrypted not in text and "secrets" not in text


def test_providers_describe_their_forms(api_client, people):
    listed = as_(api_client, people["member"]).get("/integrations/api/v1/providers").json()
    example = next(p for p in listed if p["slug"] == "example")
    assert [(f["name"], f["kind"], f["rebinds"]) for f in example["fields"]][:1] == [("url", "url", True)]


@pytest.mark.parametrize("who", ["admin", "member", "viewer", "outsider"])
def test_only_the_owner_manages(api_client, people, connection, who):
    client = as_(api_client, people[who])
    assert client.get(BASE, SCOPE).status_code == 403
    assert client.post(BASE, body(name="Mine"), format="json").status_code == 403
    hidden = (403,) if who in ("admin", "member") else (404,)
    assert client.get(url(connection)).status_code in hidden
    assert client.patch(url(connection), {"name": "x"}, format="json").status_code in hidden
    assert client.delete(url(connection)).status_code in hidden
    assert client.post(url(connection, "/check")).status_code in hidden
    assert IntegrationConnection.objects.get().name == "Team"


@pytest.mark.parametrize("level,allowed", [
    ("members", {"owner", "admin", "member"}),
    ("admins", {"owner", "admin"}),
    ("owner", {"owner"}),
])
def test_who_may_use_follows_the_connections_level(people, connection, level, allowed):
    services.set_use_level(people["admin"], connection["id"], level)
    for who, user in people.items():
        if who in allowed:
            row = services.get_connection(user, connection["id"], services.USE)
            assert services.open_integration(row) == ("https://a.example", TOKEN)
        else:
            with pytest.raises((services.Forbidden, services.ConnectionNotFound)):
                services.get_connection(user, connection["id"], services.USE)


@pytest.mark.parametrize("who,status", [("owner", 204), ("admin", 204), ("member", 403), ("outsider", 404)])
def test_owner_and_admins_set_access(api_client, people, connection, who, status):
    response = as_(api_client, people[who]).put(url(connection, "/access"), {"use_level": "owner"}, format="json")
    assert response.status_code == status
    assert IntegrationConnection.objects.get().use_level == ("owner" if status == 204 else "members")


def test_unknown_level(api_client, people, connection):
    response = api_client.put(url(connection, "/access"), {"use_level": "everyone"}, format="json")
    assert response.status_code == 400


def test_available_hides_account_details(api_client, people, connection):
    listed = as_(api_client, people["member"]).get(f"{BASE}/available", SCOPE)
    assert listed.json() == [{
        "id": connection["id"], "provider": "example", "name": "Team", "use_level": "members",
        "can_use": True, "can_set_access": False, "can_manage": False,
    }]
    assert "a.example" not in listed.content.decode()
    services.set_use_level(people["owner"], connection["id"], "owner")
    assert as_(api_client, people["member"]).get(f"{BASE}/available", SCOPE).json() == []
    admin = as_(api_client, people["admin"]).get(f"{BASE}/available", SCOPE).json()
    assert (admin[0]["can_use"], admin[0]["can_set_access"]) == (False, True)
    assert as_(api_client, people["viewer"]).get(f"{BASE}/available", SCOPE).json() == []


def test_provider_filter_guards_a_pickers_connection(people, connection):
    with pytest.raises(services.ConnectionNotFound):
        services.get_connection(people["owner"], connection["id"], services.USE, provider="other")


@override_settings(STAPEL_INTEGRATIONS_CORE={"INTEGRATIONS_MANAGE_ROLES": ["owner", "admin"]})
def test_a_host_can_widen_who_manages(people):
    row = IntegrationConnection.objects.create(
        provider="example", **SCOPE, name="n", secrets_encrypted="x")
    assert services.get_connection(people["admin"], row.id) == row


def test_role_lookup_failure_denies_with_503(api_client, people, connection):
    BROKEN["on"] = True
    response = api_client.get(url(connection))
    assert response.status_code == 503 and "access_unavailable" in response.content.decode()


def test_unknown_scope_type_is_refused(api_client, people):
    response = as_(api_client, people["owner"]).post(BASE, body(scope_type="project"), format="json")
    assert response.status_code == 403


def test_personal_scope_belongs_to_that_user_only(api_client, people):
    owner = people["owner"]
    data = body(scope_type="user", scope_id=str(owner.pk).upper())
    created = as_(api_client, owner).post(BASE, data, format="json")
    assert created.status_code == 201
    assert as_(api_client, people["admin"]).get(url(created.json())).status_code == 404


def test_moving_a_connection_needs_the_secret_again(api_client, people, connection):
    move = {"config": {"url": "https://b.example"}}
    refused = api_client.patch(url(connection), move, format="json")
    assert refused.status_code == 400 and "secret_required" in refused.content.decode()
    moved = api_client.patch(url(connection), {**move, "secrets": {"token": "tok-new"}}, format="json")
    assert moved.status_code == 200 and moved.json()["config"] == {"url": "https://b.example"}


def test_harmless_change_keeps_the_secret(api_client, people, connection):
    before = IntegrationConnection.objects.get().secrets_encrypted
    changed = api_client.patch(url(connection), {"name": "New", "config": {"note": "hi"}}, format="json")
    assert changed.status_code == 200
    assert IntegrationConnection.objects.get().secrets_encrypted == before


@pytest.mark.parametrize("extra,key", [
    ({"config": {"url": "http://a.example"}}, "invalid_field"),
    ({"config": {}}, "invalid_field"),
    ({"config": {"url": "https://a.example", "account_id": "1"}}, "invalid_field"),
    ({"config": {"url": "https://a.example", "token": "x"}}, "invalid_field"),
    ({"secrets": {}}, "secret_required"),
    ({"provider": "nope"}, "unknown_provider"),
])
def test_bad_input(api_client, people, extra, key):
    response = as_(api_client, people["owner"]).post(BASE, body(**extra), format="json")
    assert response.status_code == 400 and key in response.content.decode()
    assert IntegrationConnection.objects.count() == 0


def test_duplicate_name_is_409(api_client, people, connection):
    assert api_client.post(BASE, body(), format="json").status_code == 409


def test_anonymous_is_refused(api_client, db):
    assert api_client.get(BASE, SCOPE).status_code in (401, 403)


def test_no_key_stores_nothing(api_client, people, monkeypatch):
    monkeypatch.setattr(crypto, "_keys", lambda: [])
    response = as_(api_client, people["owner"]).post(BASE, body(), format="json")
    assert response.status_code == 503 and IntegrationConnection.objects.count() == 0


def test_check_records_result_and_cannot_write_secrets(api_client, people, connection):
    result = api_client.post(url(connection, "/check")).json()
    assert result["last_check_ok"] is True and result["config"]["account_id"] == "42"
    assert "token" not in result["config"]
    CHECK["raise"] = True
    failed = api_client.post(url(connection, "/check"))
    assert failed.status_code == 200
    assert failed.json()["last_check_errors"] == {"example": "auth_failed"}


def test_gdpr_removes_the_persons_credentials(people, connection):
    exported = IntegrationsGDPRProvider().export(people["owner"].pk)
    assert exported["connections"][0]["name"] == "Team" and TOKEN not in str(exported)
    IntegrationsGDPRProvider().delete(people["owner"].pk)
    assert IntegrationConnection.objects.count() == 0
