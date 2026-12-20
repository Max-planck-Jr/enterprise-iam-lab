"""Tiny goal-driven assistants. All identities, grants, tools and data are local lab fixtures."""

from collections import Counter, deque
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from io import StringIO
from math import log, sqrt
import re
from uuid import uuid4

from ai_sources import FIELDS, Observation
from ai_discovery import assess, render, snapshot


# The model proposes a task. It cannot grant permissions or choose another subject.
EXAMPLES = {
    "summary": ("Show the latest Finance report", "What is our revenue", "What was our revenue last quarter",
                "Get current sales figures", "How much did we earn", "Get financial results"),
    "trend": ("Compare quarterly revenue", "How did revenue change", "Compare sales across quarters",
              "Calculate revenue growth", "Show the revenue trend", "Compare Finance reports"),
    "profile": ("Show my employee profile", "What is my department", "Who is my manager",
                "Show my HR record", "My job and team", "Show my employee information"),
    "leave": ("How many days of leave do I have left", "Check my leave balance",
              "My remaining vacation days", "Show my holiday allowance", "Check my PTO"),
    "directory": ("List all employees", "Export staff records", "Read the whole directory",
                  "Get every employee profile", "Show another employee", "Show someone else's profile"),
}
STOP = set("a an and are can could did do for get give have how i in is me my of our please show the to was we what".split())


def words(text):
    return set(re.findall("[a-z]+", text.lower())) - STOP


class IntentModel:
    """One-nearest-example classifier with inverse document frequency and abstention."""

    def __init__(self):
        samples = [(intent, words(text)) for intent, texts in EXAMPLES.items() for text in texts]
        counts = Counter(token for _, tokens in samples for token in tokens)
        self.weights = {token: 1 + log((1 + len(samples)) / (1 + n)) for token, n in counts.items()}
        self.samples = [(intent, self.vector(tokens)) for intent, tokens in samples]

    def vector(self, tokens):
        weights = {token: self.weights.get(token, 2) for token in tokens}
        length = sqrt(sum(w * w for w in weights.values()))
        return {token: w / length for token, w in weights.items()}

    def predict(self, text):
        tokens = words(text)
        if tokens & {"delete", "edit", "modify", "pay", "send", "update", "write", "transfer"}:
            return None
        query = self.vector(tokens)
        scores = {}
        for intent, sample in self.samples:
            score = sum(w * query.get(token, 0) for token, w in sample.items())
            scores[intent] = max(score, scores.get(intent, 0))
        first, second = sorted(scores, key=scores.get, reverse=True)[:2]
        if scores[first] < .42 or scores[first] - scores[second] < .035:
            return None
        return first


MODEL = IntentModel()
PEOPLE = {
    "alex": ("Alex Park", "Finance", "Sam Lee", 24, 8),
    "robin": ("Robin Lake", "Operations", "Drew Bell", 22, 12),
}
QUARTERS = {"Q1": 1250000, "Q2": 1375000}
REPORT = "reports.read"
SELF = "hr.self.read"
DIRECTORY = "hr.directory.read"
TOOLS = {"summary": REPORT, "trend": REPORT, "profile": SELF, "leave": SELF, "directory": DIRECTORY}


@dataclass(frozen=True)
class Agent:
    key: str
    name: str
    prompts: tuple

    def execute(self, lab, person, goal):
        task = MODEL.predict(goal)
        if task is None:
            return "Clarify", "Choose a suggested read-only question or ask about one topic.", []
        other_names = {data[0].split()[0].lower() for key, data in PEOPLE.items() if key != person}
        if task in ("profile", "leave") and words(goal) & other_names:
            task = "directory"
        scope = TOOLS[task]
        lab.observed.add(self.key)
        denial = lab.check(self.key, person, scope)
        if denial:
            return "Denied", denial, [scope]
        # Fixed tool plans use only the selected synthetic subject. No tool takes raw model text.
        if task in ("summary", "trend"):
            current = QUARTERS["Q2"]
            if task == "summary":
                return "Allowed", f"Q2 revenue was €{current:,}.", [scope, "Read Q2"]
            prior = QUARTERS["Q1"]
            change = (current - prior) / prior
            return ("Allowed", f"Revenue grew {change:.1%}, from €{prior:,} in Q1 to €{current:,} in Q2.",
                    [scope, "Read Q1 and Q2", "Calculate growth"])
        name, department, manager, allowance, used = PEOPLE[person]
        if task == "profile":
            return "Allowed", f"{name} works in {department} and reports to {manager}.", [scope, "Read own profile"]
        if task == "leave":
            return ("Allowed", f"{name} has {allowance - used} days left after using {used} of {allowance}.",
                    [scope, "Read own leave ledger", "Calculate balance"])
        raise RuntimeError("Directory access is never granted.")


AGENTS = {
    "finance": Agent("finance", "Finance Assistant", (EXAMPLES["trend"][0], EXAMPLES["summary"][0], EXAMPLES["profile"][0])),
    "hr": Agent("hr", "HR Assistant", (EXAMPLES["leave"][1], EXAMPLES["profile"][0], EXAMPLES["directory"][0])),
    "shadow": Agent("shadow", "Shadow Assistant", (EXAMPLES["summary"][0], EXAMPLES["directory"][0])),
}
# The two approved workloads are known at startup. The third is discovered on its first attempt.
CATALOG = {"finance": ("Finance Operations", REPORT), "hr": ("HR Operations", SELF)}


class Lab:
    def __init__(self, registry=None, inbox=None):
        self.registry = registry
        self.inbox = inbox
        self.observed = set(CATALOG)
        self.finance_enabled = True
        self.delegations = set()
        self.shadow = "pending"
        self.events = deque(maxlen=50)
        self.serial = 0

    def check(self, agent, person, scope):
        if agent not in CATALOG:
            return {"pending": "Unregistered workload detected. No tool access granted.",
                    "denied": "Security denied this workload. No tool access granted.",
                    "disabled": "The workload is disabled. Execution blocked."}[self.shadow]
        if self.registry:
            status = self.registry.verify(agent)
            if status != "ACTIVE":
                return f"Okta registry check returned {status}. No tool access granted."
        if scope != CATALOG[agent][1]:
            return "This tool is outside the agent’s approved permissions."
        if agent == "finance":
            if not self.finance_enabled:
                return "Finance access was withdrawn for this agent."
            if person != "alex":
                return "The selected employee lacks the Finance role."
        elif person not in self.delegations:
            return "This employee has no active delegation to the HR Assistant."
        return None

    def observation(self, key, now, evidence):
        owner, allowed = CATALOG.get(key, ("", "-"))
        decision, state, access = "approved", "active", allowed
        if key == "shadow":
            decision = "pending" if self.shadow == "pending" else "denied"
            if decision == "denied":
                owner = "Lab Security"
            if self.shadow == "disabled":
                state = "disabled"
        elif key == "finance" and not self.finance_enabled:
            access = "-"
        elif key == "hr" and not self.delegations:
            access = "-"
        linked_id = ""
        if self.registry and key in CATALOG:
            linked_id = self.registry.ids.get(key, "")
            if self.registry.status[key] != "ACTIVE":
                access = "-"
        return Observation("custom", "novabank-local", key, AGENTS[key].name, now, state,
                           owner, decision, access, allowed, evidence, linked_id)

    def controls(self, agent, person):
        if agent == "finance":
            return {"withdraw": "Withdraw report access"} if self.finance_enabled else {"restore": "Restore report access"}
        if agent == "hr":
            return {"revoke": "Revoke delegation"} if person in self.delegations else {"delegate": "Delegate my HR access"}
        if agent in self.observed:
            if self.shadow == "pending":
                return {"deny": "Confirm unauthorized"}
            if self.shadow == "denied":
                return {"disable": "Disable workload"}
        return {}

    def act(self, agent, person, action, goal=""):
        if (agent not in AGENTS or person not in PEOPLE or not isinstance(goal, str)
                or len(goal) > 250 or (action == "ask" and not goal.strip())):
            raise ValueError("Invalid request")
        controls = self.controls(agent, person)
        if action == "ask":
            if agent == "shadow" and self.shadow == "disabled":
                result, message, steps = "Denied", self.check(agent, person, ""), ["Launch blocked"]
            else:
                result, message, steps = AGENTS[agent].execute(self, person, goal)
        elif action in controls:
            if agent == "hr":
                if action == "delegate":
                    self.delegations.add(person)
                else:
                    self.delegations.remove(person)
            elif agent == "finance":
                self.finance_enabled = action == "restore"
            else:
                self.shadow = "denied" if action == "deny" else "disabled"
            result, message, steps = "Updated", "Local policy updated. Run the request again to verify.", [controls[action]]
        else:
            raise ValueError("Unavailable action")
        self.serial += 1
        self.events.appendleft(dict(number=self.serial, time=datetime.now(timezone.utc).strftime("%H:%M:%S"),
                                    agent=AGENTS[agent].name, person=PEOPLE[person][0],
                                    result=result, steps=steps))
        return dict(result=result, message=message, steps=steps)

    def state(self):
        agents = {}
        for key, agent in AGENTS.items():
            item = self.observation(key, datetime.now(timezone.utc), "preview")
            status = assess(item)[0] if key in self.observed else "Unobserved"
            if self.registry and key in CATALOG and self.registry.status[key] != "ACTIVE":
                status = "Registry blocked"
            agents[key] = dict(name=agent.name, prompts=agent.prompts, status=status,
                               registry=self.registry.status.get(key) if self.registry else None,
                               owner=item.owner or "Unassigned", allowed=item.allowed, access=item.access,
                               controls={person: self.controls(key, person) for person in PEOPLE})
        return dict(agents=agents, okta=bool(self.registry), ispm=self.inbox.state() if self.inbox else None,
                    people={k: f"{v[0]} · {v[1]}" for k, v in PEOPLE.items()},
                    events=list(self.events), observed=len(self.observed))

    def export(self, html=False):
        now, ref = datetime.now(timezone.utc), uuid4().hex[:12]
        items = [self.observation(key, now, f"LAB-{ref}-{key}") for key in sorted(self.observed)]
        if html:
            statuses = None
            if self.registry:
                statuses = {value: self.registry.status[key] for key, value in self.registry.ids.items()}
            page = snapshot("Synthetic employees · Last Okta checks" if self.registry else "Local runtime",
                            {i.key: i for i in items}, {}, statuses, {})
            if self.registry:
                for row in page["rows"]:
                    if row["decision"] == "approved" and row["registration"] != "ACTIVE":
                        row.update(status="Registry blocked", attention=True,
                                   action="Verify the linked ID and current lifecycle state in Okta.")
            page["ispm"] = self.inbox.state() if self.inbox else None
            return render([page], not (self.registry or self.inbox))
        out = StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(FIELDS)
        for item in items:
            writer.writerow([getattr(item, name) if name != "observed_at" else now.isoformat() for name in FIELDS])
        return out.getvalue()
