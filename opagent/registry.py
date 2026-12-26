"""Registries: owner, products, agents, templates, skills, models, system.

Files in registry/ seed a run. While a run lives, the version log in the database is the one
source of truth, so an owner's change and the event that carried it commit together. `export`
writes the live versions back out as files. An entry that fails its schema never becomes live.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = {"owner": "owners", "product": "products", "agent": "agents", "skill": "skills",
           "models": "models", "system": "system", "template": "templates"}
# Rules no entry may drop, weaken or switch off. The code refuses an owner record without them.
LOCKED_CHECKS = {"not_suppressed", "forbidden_tools", "prices_from_entry", "claims_have_evidence",
                 "no_cross_prospect", "no_human_claim"}


class RegistryError(ValueError):
    pass


def deep_merge(base: dict, over: dict) -> dict:
    """Dicts merge; lists and scalars in the child replace the parent's."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def apply_patch(body: dict, patch: dict) -> dict:
    """Merge-patch, plus {"rules+": [...]} to append to a list."""
    out = copy.deepcopy(body)
    for k, v in patch.items():
        if k.endswith("+"):
            out.setdefault(k[:-1], [])
            out[k[:-1]] = out[k[:-1]] + copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = apply_patch(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".md":  # a skill: frontmatter plus body
        _, front, body = text.split("---", 2)
        return {**yaml.safe_load(front), "body": body.strip()}
    return yaml.safe_load(text)


def schema(kind: str) -> dict:
    return json.loads((ROOT / "registry" / "schemas" / f"{kind}.json").read_text(encoding="utf-8"))


def validate(kind: str, body: dict) -> None:
    try:
        jsonschema.validate(body, schema(kind))
    except jsonschema.ValidationError as e:
        raise RegistryError(f"{kind} {body.get('id')}: {'/'.join(map(str, e.path)) or '(root)'}: {e.message}") from None
    if kind == "product":
        for c in [*body["claims"], *body["limits"], {"id": "outcome", **body["delivers"]}]:
            ev = ROOT / "evidence" / c["evidence"]["file"]
            if not ev.is_file():
                raise RegistryError(f"product {body['id']}: {c['id']} cites a missing file: {c['evidence']['file']}")
            flat = re.sub(r"\s+", " ", ev.read_text(encoding="utf-8", errors="replace"))
            if re.sub(r"\s+", " ", c["evidence"]["quote"]) not in flat:
                raise RegistryError(f"product {body['id']}: {c['id']}: its quote is not in {c['evidence']['file']}")
    if kind == "owner":
        from .policy import CHECKS  # the fixed library a rule may name
        have = {r["check"] for r in body["rules"] if r["scope"]["level"] == "business" and r["outcome"] == "never"}
        if LOCKED_CHECKS - have:
            raise RegistryError(f"owner {body['id']}: missing locked rules: {sorted(LOCKED_CHECKS - have)}")
        for r in body["rules"]:
            if r["check"] not in CHECKS:
                raise RegistryError(f"rule {r['id']}: no check named {r['check']}")
        ids = [r["id"] for r in body["rules"]]
        if len(ids) != len(set(ids)):
            raise RegistryError("two rules share an id")


class Registry:
    def __init__(self, store):
        self.store = store
        self.saved = None                                 # a dict only while an eval measures S3: product entries read once and kept

    def seed(self, at: str, folder: Path = ROOT / "registry", overlays: list[Path] = ()) -> None:
        """Load every entry once. An overlay folder adds or replaces entries (used by evals)."""
        entries: dict[tuple, dict] = {}
        for root in [folder, *overlays]:
            for kind, sub in FOLDERS.items():
                for p in sorted((root / sub).glob("*")) if (root / sub).is_dir() else []:
                    if p.suffix in (".yaml", ".md"):
                        body = load_file(p)
                        entries[(kind, body["id"])] = body
        with self.store.tx():
            if self.store.one("SELECT 1 FROM registry"):
                return
            for (kind, _), body in entries.items():
                self._insert(kind, body, 1, at, "seed", "loaded from files")
            for (kind, id) in entries:
                if kind == "agent":
                    self._check_agent(self.agent(id))

    def _insert(self, kind, body, version, at, by, why):
        validate(kind, body)
        self.store.run("INSERT INTO registry VALUES(?,?,?,?,?,?,?)", kind, body["id"], version,
                       json.dumps(body, sort_keys=True), at, by, why)

    def _check_agent(self, rec: dict) -> None:
        from .context import BLOCKS
        from .tools import TOOLS
        if rec.get("abstract"):
            return
        bad = [t for t in rec["tools"] if t not in TOOLS] + [c["block"] for c in rec["context"] if c["block"] not in BLOCKS]
        if bad:
            raise RegistryError(f"agent {rec['id']}: unknown tools or context blocks: {bad}")

    def version(self, kind: str, id: str) -> int:
        row = self.store.one("SELECT MAX(version) v FROM registry WHERE kind=? AND id=?", kind, id)
        return row["v"] or 0

    def raw(self, kind: str, id: str, version: int | None = None) -> dict:
        row = self.store.one("SELECT body FROM registry WHERE kind=? AND id=? AND version=?",
                             kind, id, version or self.version(kind, id))
        if not row:
            raise RegistryError(f"no {kind} entry {id}")
        return json.loads(row["body"])

    def all(self, kind: str) -> list[dict]:
        ids = [r["id"] for r in self.store.q("SELECT DISTINCT id FROM registry WHERE kind=? ORDER BY id", kind)]
        return [self.raw(kind, i) for i in ids]

    def change(self, kind: str, id: str, patch: dict, at: str, by: str, why: str) -> int:
        """Make a new live version. Raises RegistryError, leaving the old one live, if it is not valid."""
        with self.store.tx():
            v = self.version(kind, id)
            body = apply_patch(self.raw(kind, id), patch) if v else {"id": id, **patch}
            self._insert(kind, body, v + 1, at, by, why)
            return v + 1

    # --- views the rest of the code uses
    def agent(self, id: str) -> dict:
        rec = self.raw("agent", id)
        merged = deep_merge(self.agent(rec["base"]), {**rec, "abstract": rec.get("abstract", False)}) if rec.get("base") else rec
        merged["instructions_full"] = "\n\n".join(filter(None, [
            self.agent(rec["base"])["instructions_full"] if rec.get("base") else "", rec.get("instructions", "")]))
        return merged

    def owner(self) -> dict:
        return self.all("owner")[0]

    def product(self, id: str) -> dict:
        return self.raw("product", id) if self.saved is None else self.saved.setdefault(id, self.raw("product", id))

    def products(self) -> list[dict]:
        return [p for p in (self.product(x["id"]) for x in self.all("product")) if p["status"] == "live"]

    def system(self) -> dict:
        return self.raw("system", "system")

    def model(self, name: str) -> dict:
        return self.raw("models", "models")["models"][name]

    def stamp(self, product_id: str | None = None) -> dict:
        """The entry versions a message was written from, so each claim traces to what was true then."""
        o = self.owner()["id"]
        s = {f"owner:{o}": self.version("owner", o)}
        if product_id:
            s[f"product:{product_id}"] = self.version("product", product_id)
        return s

    def export(self, folder: Path) -> None:
        for kind, sub in FOLDERS.items():
            for body in self.all(kind):
                p = folder / sub / f"{body['id']}.yaml"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"# version {self.version(kind, body['id'])}\n" + yaml.safe_dump(body, sort_keys=False, allow_unicode=True), encoding="utf-8", newline="\n")
