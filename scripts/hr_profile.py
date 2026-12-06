"""Map OrangeHRM contact and job data to the midPoint HR profile."""

from import_employee import ImportError, call

PROFILE_NAMESPACE = "https://novabank.example/schema/hr"


def text(value):
    return value.strip() or None if isinstance(value, str) else None


def identifier(value):
    return value if type(value) is int and value > 0 else None


def employee_profile(orange_url, token, number):
    auth = f"Bearer {token}"
    contacts = call("GET", f"{orange_url}/api/v2/pim/employee/{number}/contact-details",
                    authorization=auth).get("data")
    job = call("GET", f"{orange_url}/api/v2/pim/employees/{number}/job-details",
               authorization=auth).get("data")
    if not isinstance(contacts, dict) or not isinstance(job, dict) or job.get("empNumber") != number:
        raise ImportError("OrangeHRM returned unexpected employee contact or job details.")

    subunit = job.get("subunit") or {}
    location = job.get("location") or {}
    status = job.get("empStatus") or {}
    if not all(isinstance(obj, dict) for obj in (subunit, location, status)):
        raise ImportError("OrangeHRM returned unexpected subunit, location or employment status details.")
    fields = {
        "emailAddress": text(contacts.get("workEmail")),
        "telephoneNumber": text(contacts.get("mobile")),
        "organizationalUnit": text(subunit.get("name")),
        "extension/hrSubunitId": identifier(subunit.get("id")),
        "extension/hrWorkLocationId": identifier(location.get("id")),
        "extension/hrWorkLocation": text(location.get("name")),
        "extension/hrEmploymentStatusId": identifier(status.get("id")),
        "extension/hrEmploymentStatus": text(status.get("name")),
        "extension/hrContactCity": text(contacts.get("city")),
    }
    return {path: value for path, value in fields.items() if value is not None}


def add_profile(employee, profile):
    for path, value in profile.items():
        if path.startswith("extension/"):
            extension = employee.setdefault("extension", {"@ns": PROFILE_NAMESPACE})
            extension[path.split("/", 1)[1]] = value
        else:
            employee[path] = value


def profile_changes(person, expected):
    extension = {
        key.rsplit("#", 1)[-1].rsplit(":", 1)[-1]: value
        for key, value in (person.get("extension") or {}).items()
    }
    changes = {}
    for path, value in expected.items():
        current = (extension.get(path.split("/", 1)[1]) if path.startswith("extension/")
                   else person.get(path))
        if path == "organizationalUnit":
            units = current if isinstance(current, list) else [current]
            current = [unit.get("orig") if isinstance(unit, dict) else unit for unit in units]
            value_matches = current == [value]
        else:
            value_matches = current == value
        if not value_matches:
            changes[path] = value
    return changes


def patch_profile(users_url, auth, oid, changes):
    deltas = []
    for path, value in changes.items():
        if path.startswith("extension/"):
            field = path.split("/", 1)[1]
            path = f'declare namespace hr="{PROFILE_NAMESPACE}"; extension/hr:{field}'
        deltas.append({"path": path, "modificationType": "replace", "value": value})
    call("PATCH", f"{users_url}/{oid}", authorization=auth,
         payload={"objectModification": {"itemDelta": deltas}}, expected=(204,))
