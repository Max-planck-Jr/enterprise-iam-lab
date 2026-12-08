"""Reconcile one pre-staged AD account's Finance group from midPoint."""

import argparse
from base64 import b64encode
import getpass
import json
import os
from pathlib import Path
import re
import ssl
import sys

from ldap3 import BASE, SUBTREE, Connection, MODIFY_ADD, MODIFY_DELETE, NONE, Server, Tls
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

from import_employee import ImportError, find_user, local_settings
from provision_okta import BASELINE_OID, FINANCE_OID, member_roles
from sync_employees import DEFAULT_STATE, lock_state


GROUP = "GG_NovaBank_Finance_Reporting"
CONFIG = Path("secrets/ad.json")
LOCK = DEFAULT_STATE.with_name("ad-finance")


def load_config(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    fields = ("host", "base_dn", "bind_dn", "ca_file")
    if not isinstance(data, dict) or not all(isinstance(data.get(key), str) and data[key].strip() for key in fields):
        raise ImportError("Configure the AD host, base DN, service bind DN, and CA file.")
    host, base_dn, bind_dn, ca_file = (data[key].strip() for key in fields)
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", host, re.I):
        raise ImportError("Use the domain controller FQDN from its certificate.")
    if not re.fullmatch(r"DC=[a-z0-9-]+(?:,DC=[a-z0-9-]+)+", base_dn, re.I):
        raise ImportError("Use a domain base DN such as DC=novabank,DC=test.")
    domain = ".".join(part[3:] for part in base_dn.split(","))
    if not host.casefold().endswith("." + domain.casefold()):
        raise ImportError("The controller FQDN must be in the configured domain.")
    suffix = f",OU=Service Accounts,OU=NovaBank,{base_dn}"
    if not bind_dn.casefold().endswith(suffix.casefold()) or not re.fullmatch(
        r"CN=[a-z0-9 -]+", bind_dn[:-len(suffix)], re.I
    ):
        raise ImportError("Use a dedicated bind account in the NovaBank Service Accounts OU.")
    return host, base_dn, bind_dn, path.parent / ca_file


def objects(connection, base, query, scope, attributes):
    if not connection.search(base, query, search_scope=scope, attributes=attributes, size_limit=2):
        if connection.result.get("result") != 0:
            raise ImportError(f"AD search failed ({connection.result.get('description', 'unknown result')}).")
    response = connection.response or []
    if any(entry["type"] != "searchResEntry" for entry in response):
        raise ImportError("AD search returned an unexpected referral or entry.")
    return response


def one_value(entry, attribute):
    value = entry["attributes"][attribute]
    if isinstance(value, list):
        if len(value) != 1:
            raise ImportError(f"Expected one value for AD attribute {attribute}.")
        return value[0]
    return value


def account(connection, base_dn, key):
    user_query = f"(&(objectCategory=person)(objectClass=user)(employeeNumber={escape_filter_chars(key)}))"
    results = objects(connection, f"OU=People,OU=NovaBank,{base_dn}", user_query, SUBTREE,
                      ["employeeNumber", "userAccountControl"])
    if len(results) != 1:
        raise ImportError("Expected one pre-staged AD user with the exact employee number in the NovaBank People OU.")
    entry = results[0]
    if one_value(entry, "employeeNumber") != key:
        raise ImportError("The AD employee number did not match exactly.")
    return entry["dn"], not bool(int(one_value(entry, "userAccountControl")) & 2)


def membership(connection, group_dn, user_dn):
    group = objects(connection, group_dn, "(objectClass=group)", BASE, ["groupType"])
    if len(group) != 1:
        raise ImportError("The dedicated NovaBank AD group was not found.")
    flags = int(one_value(group[0], "groupType"))
    if flags & 0x80000002 != 0x80000002:
        raise ImportError("The dedicated NovaBank AD group must be Global Security.")
    query = f"(&(objectClass=group)(member={escape_filter_chars(user_dn)}))"
    return bool(objects(connection, group_dn, query, BASE, ["1.1"]))


def entitlement(person):
    if not person:
        raise ImportError("The employee was not found in midPoint.")
    status = (person.get("activation") or {}).get("effectiveStatus")
    if status not in {"enabled", "disabled", "archived"}:
        raise ImportError("The midPoint effective status is unknown.")
    return status == "enabled" and {BASELINE_OID, FINANCE_OID} <= member_roles(person)


def reconcile(connection, base_dn, key, read_identity, *, apply):
    person = read_identity()
    entitled = entitlement(person)
    user_dn, active = account(connection, base_dn, key)
    group_dn = f"CN={GROUP},OU=Groups,OU=NovaBank,{base_dn}"
    existing = membership(connection, group_dn, user_dn)
    expected = entitled and active
    if entitled and not active and not existing:
        return "AD_ACCOUNT_DISABLED"
    if expected == existing:
        return "PRESENT" if existing else "ABSENT"
    if not apply:
        return "WOULD_ADD" if expected else "WOULD_REMOVE"

    current = read_identity()
    if entitlement(current) != entitled or current["oid"] != person["oid"]:
        raise ImportError("The midPoint identity or entitlement changed during reconciliation. Rerun the preview.")
    if account(connection, base_dn, key) != (user_dn, active):
        raise ImportError("The AD account changed during reconciliation. Rerun the preview.")
    operation = MODIFY_ADD if expected else MODIFY_DELETE
    changed = connection.modify(group_dn, {"member": [(operation, [user_dn])]})
    if not changed and connection.result.get("result") not in {16, 20}:
        raise ImportError(f"AD membership update failed ({connection.result.get('description', 'unknown result')}).")
    if membership(connection, group_dn, user_dn) != expected:
        raise ImportError("AD did not confirm the expected membership.")
    return "VERIFIED_ADDED" if expected else "VERIFIED_REMOVED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employee", required=True, type=int, help="OrangeHRM internal employee number")
    parser.add_argument("--ad-config", type=Path, default=CONFIG)
    parser.add_argument("--apply", action="store_true", help="Apply the previewed AD group change")
    args = parser.parse_args()
    if args.employee < 1:
        parser.error("--employee must be positive")
    host, base_dn, bind_dn, ca_file = load_config(args.ad_config)
    mid_password = os.environ.get("NOVABANK_OKTA_EXPORT_PASSWORD") or getpass.getpass("midPoint export password: ")
    ad_password = os.environ.get("NOVABANK_AD_BIND_PASSWORD") or getpass.getpass("AD bind password: ")
    _, users_url, _ = local_settings()
    mid_auth = "Basic " + b64encode(f"okta-export.service:{mid_password}".encode()).decode()
    key = f"orangehrm-local:{args.employee}"
    if not mid_password or not ad_password:
        parser.error("Supply both service account passwords.")

    tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=str(ca_file))
    server = Server(host, port=636, use_ssl=True, tls=tls, get_info=NONE, connect_timeout=10)
    with lock_state(LOCK):
        with Connection(server, user=bind_dn, password=ad_password, auto_bind=True, auto_referrals=False,
                        receive_timeout=15, read_only=not args.apply) as connection:
            state = reconcile(connection, base_dn, key, lambda: find_user(users_url, mid_auth, key), apply=args.apply)
    print(f"{state} {key} {GROUP}")


if __name__ == "__main__":
    try:
        main()
    except LDAPException as error:
        sys.exit(f"AD reconciliation stopped ({type(error).__name__}). Check LDAPS, credentials, and delegated permissions.")
    except (ImportError, OSError, TypeError, ValueError, KeyError) as error:
        sys.exit(f"AD reconciliation stopped: {error}")
