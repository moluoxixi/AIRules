"""Derive the map, evidence verdicts and chat brief from one selected snapshot."""
from collections import Counter, defaultdict
import json
import re

from atlas_assertion import check_assertion, has_input
from atlas_sources import LINE_PIN, OUTSIDE, digest
from panorama import parse_json, reference_href, successors


def records(value):
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ValueError("地图中的记录需要对象数组。")
    return value


def strings(values):
    if values is None:
        return []
    if not isinstance(values, list) or not all(isinstance(s, str) and s.strip() for s in values):
        raise ValueError("请逐项填写非空文字。")
    return list(dict.fromkeys(values))


def unique(rows, kind):
    result = {}
    for row in rows:
        key = row.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[\w.-]{1,150}", key) or key in result:
            raise ValueError(kind + "需要不重复的代号，请按来源核对。")
        result[key] = row
    return result


def compact(value, length=600):
    if not isinstance(value, str):
        return ""
    # Do not turn file references embedded in old human notes into discovery.
    value = re.sub(r"(?:[A-Za-z]:[\\/]|/(?:Users|home|private|Volumes|var|tmp)/|\.\./)[^\s，。；]+",
                   "〔本机位置已隐藏〕", value)
    return value.strip()[:length]


def select_fields(row, *keys):
    return {key: compact(row.get(key)) for key in keys}


def text_source(row):
    """A textual statement is part of the reviewed target, never a missing file."""
    value = row.get("source")
    if (row.get("sourceBinding") == {"status": "text"} and isinstance(value, str) and "\\" not in value
            and not reference_href(value.strip()) and not re.match(r"^(?:/|[A-Za-z][\w+.-]*:)", value.strip())):
        return compact(value)
    return ""


def evidence_status(targets, evidence, disputed=False, required=None):
    """A failed real assertion outranks any partial success in the same scope."""
    outcomes = {}
    for name in targets:
        # A verified integration failure is a real gap. Passing integration is
        # a prerequisite for testing and cannot replace an independent test.
        valid = [e for e in evidence if e["target"] == name and e["valid"]
                 and (e.get("stage") != "integration" or e["status"] == "fail")]
        covered = {(e.get("task"), e.get("case")) for e in valid if not e.get("exploratory")}
        missing = any((task, case) not in covered if case else not any(t == task for t, _ in covered)
                      for task, case in (required or {}).get(name, ()))
        outcomes[name] = ("fail" if any(e["status"] == "fail" for e in valid)
                          else "pass" if covered and not missing else "unknown")
    states = set(outcomes.values())
    if disputed:
        status = "待确认"
    elif "fail" in states:
        status = "存在缺口"
    elif states == {"pass"}:
        status = "已满足"
    elif "pass" in states:
        status = "部分完成"
    else:
        status = "未验证"
    return status, outcomes


def verification(clauses):
    """Keep the evidence for a feature distinct from its inferred call sequence."""
    counts = Counter(c["status"] for c in clauses)
    labels = [f"{name} {counts[name]} 条" for name in ("存在缺口", "待确认", "未验证", "部分完成", "已满足")
              if counts[name]]
    if any(c["conflict"] and "fail" in c["outcomes"].values() for c in clauses):
        labels.append("待确认项含实测失败")
    return " · ".join(labels) or "尚未实测"


class Facts:
    def __init__(self, selected, *, previous_release=False, old_repairs=False):
        self.selected = selected
        self.old_repairs = old_repairs
        # Compare historical snapshots as a whole. Display always uses current checks.
        self.release_options = {"previous_release": True} if previous_release else {}
        self.files = selected.files
        self.record_root = None
        self.repair_links = {}
        self.features, self.requirements, self.tasks = [], [], []
        self.suggested = []

    def link(self, value, checksum="", quote=""):
        """A moved line is a hint only. Never substitute another file or version."""
        if isinstance(value, dict):
            if checksum and value.get("sha256", checksum) != checksum:
                return {"note": "原件版本不一致，待复验"}
            return self.link(value.get("source"), value.get("sha256", checksum), value.get("quote", ""))
        key = self.selected.lookup(value, project=self.record_root)
        if not key:
            return {"note": "未选择这份资料，追溯到此为止"} if value else None
        item = self.files[key]
        line = LINE_PIN.search(value)
        number = int(line[1]) if line else 0
        result = {"file": key, "line": number}
        if checksum and checksum != item["sha256"]:
            result.update(note="原件已变，旧证据待复验")
            if isinstance(checksum, str) and re.fullmatch(r"[a-f0-9]{64}", checksum):
                result["previous"] = checksum
        if number > item["lines"] or line and not number:
            result.update(note="位置已变，需复核当前版本", line=0, oldLine=number)
        if not isinstance(quote, str):
            raise ValueError("定位引文需要文字。")
        if quote and item["kind"] != "attachment":
            lines = self.selected.original(key).decode("utf-8-sig").splitlines()
            if not (1 <= number <= len(lines) and quote in lines[number - 1]):
                found = [n for n, s in enumerate(lines, 1) if quote in s]
                result.update(note="同文有多处，待确认" if len(found) > 1 else "位置已变，待确认",
                              candidates=found[:12], line=0, oldLine=number)
        return result

    def original(self, row):
        binding = row.get("sourceBinding", {})
        if text_source(row):
            return None
        link = self.link(row.get("source"), binding.get("sha256", ""))
        if binding and link and (binding.get("status") != "bound" or not binding.get("sha256")):
            # A legacy record may store a selected filename as "text". Retain
            # the historical link, without crediting it as a reviewed pin.
            link.setdefault("note", "记录时未绑定原件，需重新核对")
        return link

    def provenance(self, row):
        """Read the selected fact specimen separately from its stated product source."""
        if self.record_root is None:
            return {}
        text = text_source(row)
        result = {"sourceText": text} if text else {}
        proof = row.get("proof")
        if not isinstance(proof, dict):
            return result
        line, quote = proof.get("line"), proof.get("quote")
        binding = proof.get("sourceBinding", {})
        if (type(line) is int and line > 0 and isinstance(quote, str) and quote.strip()
                and isinstance(proof.get("source"), str) and binding.get("status") == "bound"
                and binding.get("sha256")):
            result["proof"] = self.link(f'{proof["source"]}#L{line}', binding["sha256"], quote.strip())
        else:
            result["proof"] = {"note": "补录证明缺少原件或行号，待核对"}
        if proof.get("receipt"):
            result["proofReceipt"] = self.original(proof["receipt"])
        return result

    @staticmethod
    def visible_assertion(record, shown, checked):
        # A serialized excerpt can end in the middle of an unselected filename.
        # Redact the complete values before shortening the display copy.
        fields = shown.get("assertion", {})
        if fields == record["assertion"]:
            return checked
        return {k: json.dumps(fields[k], ensure_ascii=False, sort_keys=True, separators=(",", ":"))[:600]
                if isinstance(fields, dict) and k in fields else OUTSIDE for k in checked}

    def evidence(self, row, req, clause):
        proof = select_fields(row, "kind", "status", "target", "version", "at", "environment",
                              "input", "expected", "actual", "readback", "task", "case")
        origin = self.link(row.get("source"))
        proof.update(source=origin, valid=False)
        if row.get("kind") != "real":
            proof["reason"] = "模拟或静态观察，不能证明真实结果"
            return proof
        # Assertions must be backed by a selected, byte-pinned record. Neither
        # a caller-supplied boolean nor a green command exit code is evidence.
        source = row.get("source")
        try:
            if not origin or "note" in origin or not isinstance(source, dict) or not source.get("sha256"):
                raise ValueError("执行原件缺失或已变")
            record = parse_json(self.selected.original(origin["file"]).decode("utf-8-sig"))
            if not isinstance(record, dict) or record.get("kind") != "real" or req["version"] == "未知":
                raise ValueError("未取得真实业务断言")
            proof.update(select_fields(record, "kind", "status", "target", "version", "task", "case"))
            shown = self.selected.json_fields(record)
            proof.update(select_fields(shown, "at", "environment", "input", "expected", "actual", "readback"))
            if (record.get("requirement") == req["id"] and record.get("clause") == clause["id"]
                    and proof["version"] and proof["version"] != req["version"]):
                proof.update(historical=True, reason="其他产品版本，仅供追溯")
                return proof
            if (record.get("requirement") != req["id"] or record.get("clause") != clause["id"]
                    or proof["version"] != req["version"] or proof["target"] not in clause["targets"]
                    or record.get("target") != row.get("target")
                    or any(k in row and row[k] != record.get(k) for k in ("task", "case", "round", "version"))
                    or any(k in record and (not proof[k] or proof[k] != record[k]) for k in ("task", "case"))
                    or clause["tasks"] and proof["task"] not in clause["tasks"]):
                raise ValueError("版本或范围不符，待复验")
            if "round" in record:
                if type(record["round"]) is not int or record["round"] < 1 or not proof["task"]:
                    raise ValueError("缺少明确的任务和交付轮次")
                proof["round"] = record["round"]
            # Knowing which execution is required does not settle its result.
            proof["scopeKnown"] = True
            proof["assertion"] = self.visible_assertion(record, shown, check_assertion(record, proof["status"]))
            refs = records(record.get("implementations"))
            feature = next((f for f in self.features if f["id"] == clause["feature"]), None)
            needed = [r for r in clause["refs"] if not r or not r.get("targets") or proof["target"] in r["targets"]]
            basis = (feature or {}).get("source") or {}
            if basis.get("note") and (needed == clause["refs"] or any(
                    x.get("file") == basis.get("file") for x in needed)):
                raise ValueError("相关功能原件缺失或已变，待复验")
            body, anchor = req.get("source"), clause.get("source")
            if not body or body.get("note") or not anchor:
                raise ValueError("需求原件缺失或已变，待复验")
            anchors = [("product", anchor), ("design", req.get("design"))]
            if body["file"] != anchor.get("file") or "requirementSource" in record:
                anchors.append(("requirementSource", body))
            for label, anchor in anchors:
                if label == "design" and not anchor:
                    continue
                pin = record.get(label)
                if (not anchor or anchor.get("note") or not isinstance(pin, dict) or not pin.get("sha256")
                        or self.link(pin) != anchor):
                    raise ValueError("产品或原型依据缺失或已变，待复验")
            links = [self.link(ref) for ref in refs]
            if (not refs or any(not ref.get("sha256") for ref in refs)
                    or any(not r or r.get("note") or self.files[r["file"]]["kind"] != "code" for r in needed + links)
                    or {r["file"] for r in needed} != {r["file"] for r in links}):
                raise ValueError("所测实现缺失或已变，待复验")
            proof.update(valid=True, refs=links)
        except (ValueError, TypeError, KeyError, RecursionError) as error:
            proof["reason"] = str(error) if type(error) is ValueError else "无法核对执行原件"
        return proof

    def clause(self, row, req):
        clause = dict(id=row.get("id"), title=compact(row.get("title")), targets=strings(row.get("targets")),
                      source=self.link(row["source"]) if "source" in row else req["source"], feature=compact(row.get("feature")),
                      conflict=compact(row.get("conflict")), refs=[],
                      tasks=strings(row.get("tasks")))
        if not clause["targets"]:
            clause["targets"] = ["完整流程"]
        for ref in row.get("refs", []):
            link = self.link(ref) or {"note": "缺少对应实现定位"}
            if isinstance(ref, dict) and "targets" in ref:
                link["targets"] = strings(ref["targets"])
                if not link["targets"] or not set(link["targets"]) <= set(clause["targets"]):
                    raise ValueError("实现适用端必须属于条款核验范围。")
            clause["refs"].append(link)
        expected = {name: [(task, "") for task in clause["tasks"]] for name in clause["targets"]}
        proof, rounds, unresolved = [], {}, []
        for e in records(row.get("evidence")):
            item = self.evidence(e, req, clause)
            proof.append(item)
            if e.get("kind") != "real" or item.get("historical") or e.get("target") not in expected:
                continue
            known = item.pop("scopeKnown", False)
            if known:
                task, case = item["task"], item["case"]
            else:
                # The guide can require a newer round even while its original
                # is unavailable. It can never itself establish a result.
                task, case = compact(e.get("task")), compact(e.get("case"))
                number = e.get("round")
                if task and type(number) is int and number > 0:
                    item.update(task=task, case=case, round=number)
            # A named execution needs its own complete assertion and bindings.
            # Anonymous examples with known input impose no extra case.
            if not item["valid"] and (not known or task or case or not has_input(item)):
                unresolved.append((e["target"], task, case, item.get("round")))
            if "round" in item:
                rounds[task] = max(rounds.get(task, 0), item["round"])
            if task or case:
                expected[e["target"]].append((task, case))
        for target, task, case, number in unresolved:
            if not case or not number or number == rounds.get(task):
                # Another success in this same round cannot stand in for a
                # missing record whose verdict is unknown.
                expected[target].append((None, None))
        for item in proof:
            if item["valid"] and item["task"] in rounds and item.get("round") != rounds[item["task"]]:
                item.update(valid=False, historical=True, reason="其他交付轮次，仅供追溯")
        status, outcomes = evidence_status(clause["targets"], proof, bool(clause["conflict"]), expected)
        # Rereading a pinned assertion adds prose that was never in the filtered
        # guide. Only project it after evaluating the original typed values.
        # An execution record uses project paths even when the guide gives
        # an unrelated source the same name. Resolved file pins stay aliases.
        displayed = [self.selected.shareable(item, projected=True,
                                             allowed=self.selected.json_source if item["kind"] == "real" else None)
                     for item in proof]
        clause.update(evidence=displayed, status=status, outcomes=outcomes)
        return clause

    def feature(self, row):
        versions = records(row.get("versions"))
        current = versions[-1] if versions else row
        result = select_fields(current, "detail", "role", "environment", "baseline")
        result.update(id=row["id"], title=compact(row.get("title")), source=self.original(current),
                      version=str(current.get("revision") or current.get("version") or ""),
                      refs=[self.link(x) for x in current.get("refs", []) if x],
                      versions=[self.version(v) for v in versions], **self.provenance(current))
        self.features.append(result)

    def change_reference(self, change):
        text = text_source(change)
        return {"sourceText": text} if text else self.original(change)

    def version(self, version):
        return dict(**select_fields(version, "title", "detail", "recordedAt", "baseline", "role", "environment"),
                    version=str(version.get("revision") or version.get("version") or ""),
                    source=self.original(version), features=strings(version.get("features")),
                    document=self.original(version.get("prd") or {}), design=self.original(version.get("ui") or {}),
                    changes=[self.change_reference(c) for c in records(version.get("changes"))],
                    scope=strings(version.get("scope")), acceptance=strings(version.get("acceptance")),
                    **self.provenance(version))

    def verified(self, check, version, subject, rd=None):
        """Offline relationship checks only. Never open the host from a selected map."""
        from lifecycle import verify_record
        try:
            if self.threads[check["receipt"]["thread"]] != 1 or rd and check["round"] != rd["round"]:
                return False
            verify_record(self.model, check, version, check["stage"], task=subject)
            return True
        except (KeyError, ValueError, TypeError, AttributeError):
            return False

    def verify_owner_failure(self, task, before, failure):
        from task_dispatch import observation_proof
        for issue in failure["report"]["bugs"]:
            ref = self.link(issue)
            if not ref or ref.get("note"):
                raise ValueError("缺少首次缺陷原件")
        for obs in failure["report"].get("observations", []):
            ref = self.link(obs)
            if not ref or ref.get("note"):
                raise ValueError("缺少首次失败的实测原件")
            proof = parse_json(self.selected.original(ref["file"]).decode("utf-8-sig"))
            observation_proof(task, before, failure, obs, proof)

    def verify_implementation(self, saved):
        proof = self.link(saved["report"]["selfTest"])
        if not proof or proof.get("note"):
            raise ValueError("缺少负责人自测原件")

    def progress_record(self, progress):
        """The offline check may only read a selected, byte-pinned progress document."""
        if self.release_options:
            # Earlier maps could never verify an interrupted repair offline.
            raise ValueError("旧地图未核实修复进展")
        link = self.original(progress)
        if not link or "note" in link or not progress["sourceBinding"].get("sha256"):
            raise ValueError("修复进展原件未选择或已变化")
        return parse_json(self.selected.original(link["file"]).decode("utf-8-sig"))

    def verify(self, record, version, stage, task):
        """Offline receipt callback for the shared candidate and carried-repair checks."""
        rd = None if stage == "requirements" else task["rounds"][record["round"] - 1]
        if (record["stage"] != stage or (rd and record not in rd["reviews"])
                or not self.verified(record, version, task, rd)):
            raise ValueError("原始派单或回执不符")
        return record["report"]

    def release(self, row, version, info, targets):
        """Follow the archived target and its delivery rounds, never a coincident revision number."""
        from lifecycle import delivered_changes, dual, feature_matches, get, release_review
        delivery = version["delivery"]
        target = targets.get(delivery.get("target"))
        if not target or target["base"] + 1 != version["revision"]:
            return
        try:
            receipt = get(self.model["receipts"], delivery["receipt"])
            report = {k: delivery[k] for k in ("target", "tasks", "deferred")}
            review = release_review(target, report, receipt)
            if (receipt["action"] != "requirement" or receipt["object"] != row["id"] or receipt["round"]
                    or receipt["version"] != str(target["revision"])
                    or receipt["result"] != dict(report, revision=version["revision"], review=review["request"])
                    or not self.verified(review, digest(report), row) or not dual(review["report"])
                    or any(version[k] != target[k] for k in ("title", "source", "sourceBinding"))):
                return
            changes = delivered_changes(target, report)
            features = list(dict.fromkeys(target["features"] + [c["id"] for c in changes]))
            if features != version["features"]:
                return
            accepted, labels, scope = [], set(), set()
            delivered = set()
            for entry in report["tasks"]:
                task = get(self.model["tasks"], entry["task"])
                rd = task["rounds"][entry["round"] - 1]
                if (rd["object"] != row["id"] or rd["target"] != report["target"]
                        or rd["round"] != entry["round"] or rd["revision"] != target["revision"]
                        or rd["scope"] != entry["scope"] or rd.get("delivery") != entry["delivery"]):
                    return
                accepted.append(dict(task=task["id"], round=rd["round"]))
                labels.update(rd["acceptance"])
                scope.update(rd["scope"])
                delivered.update((label, part) for label in rd["acceptance"] for part in rd["scope"])
            if accepted:
                postponed = {(label, part) for d in report["deferred"]
                             for label in d["acceptance"] for part in d["scope"]} - delivered
                info.update(target=report["target"], tasks=accepted, draftRevision=target["revision"],
                            changedFeatures=[c["id"] for c in changes],
                            scope=[s for s in target["scope"] if s in scope],
                            acceptance=[c for c in target["acceptance"] if c in labels],
                            acceptanceScope={c: [p for p in target.get("acceptanceScope", {}).get(c, target["scope"])
                                                 if p in scope and (c, p) not in postponed]
                                             for c in target["acceptance"] if c in labels},
                            document=self.original(target.get("prd", {})), design=self.original(target.get("ui", {})),
                            changes=[self.change_reference(c) for c in changes])
                for change in changes:
                    owners = [d for d in report["tasks"] if change["scope"] in d["scope"]
                              and ("task" not in change or change["task"] == d["task"])]
                    if len(owners) != 1:
                        continue  # Sharing a scope alone cannot identify a task.
                    feature = get(self.model["features"], change["id"])
                    if not feature_matches(feature, change):
                        continue
                    entry = owners[0]
                    self.deliveries[entry["task"], entry["round"]][change["id"]] = change["base"] + 1
        except (KeyError, ValueError, TypeError, IndexError, StopIteration):
            return  # Keep the original version readable without crediting unbound delivery.

    def material(self, row, *, allow_text=False, written=None):
        if not (allow_text and text_source(row) and compact(row.get("detail"))):
            binding = row.get("sourceBinding", {})
            link = self.original(row)
            if not (binding.get("status") == "bound" and binding.get("sha256") and link and not link.get("note")):
                return False
            if self.release_options:
                return True  # Older maps checked only the product file in this branch.
        if "proof" not in row:
            return True
        links = self.provenance(row)
        specimen = links.get("proof") or {}
        if self.release_options:
            return bool(specimen and not specimen.get("note") and not (links.get("proofReceipt") or {}).get("note"))
        if not specimen:
            return False
        proof = row["proof"]
        if "receipt" not in proof:
            # The historical source line stays marked as changed even when a
            # delivery explains its replacement.
            if "note" in specimen and "previous" not in specimen:
                return False
            return (written and written(specimen["file"])) or "note" not in specimen
        receipt = links.get("proofReceipt")
        if (not receipt or "note" in receipt or "note" in specimen
                or not proof["receipt"].get("sourceBinding", {}).get("sha256")):
            return False
        return self.verified_inputs(receipt["file"], specimen["file"], written)

    def verified_inputs(self, receipt, log, written):
        """Check the pinned log and recorded inputs without discovering any files."""
        from evidence import OUTPUT_SUFFIX, valid_snapshot
        saved = parse_json(self.selected.original(receipt).decode("utf-8-sig"))
        before = saved["inputs_before"]
        roots = valid_snapshot(self.record_root, before)
        if (saved["format"] != 1 or saved["execution"] != "succeeded" or saved["exit_code"] != 0
                or saved["freshness"] != "current"
                or before != saved["inputs_after"] or saved["log"]["sha256"] != self.files[log]["sha256"]
                or self.selected.lookup(saved["log"]["path"], project=self.record_root) != log
                or saved["log"]["path"] != self.selected_path(receipt) + OUTPUT_SUFFIX):
            return False
        inputs = set()
        for entry in before["files"]:
            if entry["kind"] == "directory":
                continue
            key = self.selected.lookup(entry["path"], project=self.record_root)
            if (entry["kind"] != "file" or not key or self.selected_path(key) != entry["path"]
                    or not (written and written(key)) and self.files[key]["sha256"] != entry["sha256"]):
                return False
            inputs.add(key)
        # Any other selected file under an input directory is a change too,
        # except for this execution's outputs and the candidate's own writes.
        return bool(inputs) and not any(
            key not in inputs and key not in (receipt, log)
            and any((root / name).is_relative_to(self.record_root / base) for base in roots)
            and not (written and written(key))
            for key, (root, name) in self.selected.paths.items())

    def selected_path(self, key):
        root, name = self.selected.paths[key]
        return (root / name).relative_to(self.record_root).as_posix()

    def pin_writes(self, task, rd, goal):
        """Only a checked candidate or a later formal delivery of this requirement can replace a pin."""
        from lifecycle import get
        from task_dispatch import code_files
        latest = {}

        def manifest(writer, delivery, revision):
            for file in delivery["candidate"]["files"]:
                key = self.selected.lookup(file["source"], project=self.record_root)
                if key:
                    # Two writers in one release have no provable ordering.
                    conflict = key in latest and latest[key][2] == revision
                    latest[key] = writer, delivery, revision, None if conflict else file["sha256"]

        manifest(task, rd, None)
        if not goal["draft"]:
            for version in self.releases[goal["id"]][int(goal["version"]):]:
                # These entries are exposed only after verifying the archive review,
                # decision, exact task round, scope and delivery digest in release().
                for entry in version["tasks"]:
                    writer = get(self.model["tasks"], entry["task"])
                    manifest(writer, writer["rounds"][entry["round"] - 1], version["version"])

        def written(key):
            if key not in latest:
                return False
            writer, delivery, revision, sha = latest[key]
            if delivery is not writer["rounds"][-1] or self.files[key]["sha256"] != sha:
                raise ValueError("采用的依据与最新交付不符")
            code_files(self.record_root, delivery["candidate"], delivery, historical=True)
            if revision is not None:
                # The writer may follow this task in the model. Check its actual
                # tests and prerequisites after processing all selected evidence.
                self.writers[task["id"]].add(writer["id"])
            return True

        return written

    def upstream(self, task):
        """Check every writer used to resolve a pin, including those of prerequisites."""
        from lifecycle import dependencies, get
        pending, checked = [task], set()
        while pending:
            writer = pending.pop()
            if writer["id"] in checked:
                continue
            required = [writer] + [t for t, _ in dependencies(self.model, writer, writer["rounds"][-1])]
            for other in required:
                checked.add(other["id"])
                pending.extend(get(self.model["tasks"], key) for key in self.writers.get(other["id"], ()))
        return checked - {task["id"]}

    def product_reviews(self, row, target, goal):
        """Only completed requirements reviews establish a basis. Any same-target failure holds it."""
        from lifecycle import PRODUCT, REQUIRED, assessment, dual, latest, prototype_pending, related_dispatches, subject

        def entry(check, draft, report, *, pending=False):
            receipt = check["receipt"]
            at = (next((h["at"] for h in reversed(check["history"]) if h["action"] == "receipt"), "")
                  if pending else check["recordedAt"])
            item = dict(revision=draft["revision"], stage=check["stage"], version=check["version"],
                        request=check["id"] if pending else check["request"], task=check["task"],
                        role=check["role"], thread=receipt["thread"], item=receipt["item"], at=at,
                        current=False, pending=pending)
            for field in REQUIRED:
                part = report[field]
                shown = self.selected.shareable(part, project=self.record_root)
                item[field] = dict(status="pass" if assessment(part, field) else "fail",
                                   basis=compact(shown["basis"]), issues=list(map(compact, shown["issues"])),
                                   coverage=select_fields(shown["coverage"], *REQUIRED[field]))
                if part.get("rule") in draft["acceptance"]:
                    item[field]["rule"] = part["rule"]
            if "goal" in report:
                shown = self.selected.shareable(report["goal"], project=self.record_root)
                item["goal"] = dict(status="pass" if assessment(report["goal"]) else "fail",
                                    basis=compact(shown["basis"]), issues=list(map(compact, shown["issues"])))
            goal["reviews"].append(item)
            return item

        rules = latest(target["reviews"], "requirements")
        current = []
        for draft in row["drafts"]:
            for check in draft["reviews"]:
                stage = check["stage"]
                if stage not in PRODUCT:
                    continue
                report = entry(check, draft, check["report"])
                if draft is not target or not goal["bound"]:
                    continue
                version = goal["target"]
                if stage in ("archive-prd", "archive-ui"):
                    version = digest([stage, version, target.get(stage.removeprefix("archive-"))])
                elif stage == "archive-requirement":
                    version = check["version"]
                if not self.verified(check, version, row):
                    continue
                dispatch = subject(self.model, check["task"])["dispatches"][check["request"]]
                if dispatch.get("target", goal["target"]) != goal["target"]:
                    continue
                current.append(report)
                if check is rules:
                    for field in REQUIRED:
                        goal[field] = report[field]["status"]
                if stage == "requirements" and dual(check["report"]):
                    self.reviewed.add(goal["target"])
        if prototype_pending(self.model, row) and not (target.get("ui") and rules and not dual(rules["report"])):
            goal.update(prototypePending=True, state="pending", logic="pending")
        for dispatch in related_dispatches(self.model, row):
            if dispatch["state"] != "delivering" or dispatch["stage"] not in PRODUCT:
                continue
            version = (dispatch["version"] if dispatch["stage"] == "requirements"
                       else dispatch.get("target", goal["target"]))
            if version == goal["target"]:
                current.append(entry(dispatch, target, dispatch["pendingReport"], pending=True))
        for report in current:
            if report.get("goal", {}).get("status") == "fail":
                report["current"] = not report["pending"]
            for field in REQUIRED:
                if report[field]["status"] == "fail":
                    goal[field] = "fail"
                    report["current"] = not report["pending"]
        if current and all(goal[k] == "pass" for k in REQUIRED):
            completed = [r for r in current if not r["pending"]]
            if completed:
                completed[-1]["current"] = True

    def dispute(self, row, target, goal):
        """Keep the execution hold distinct from the observations on the reviewed target."""
        from lifecycle import REQUIRED, pending_rule
        reasons, unresolved = {}, set()

        def register(report, labels, cases=()):
            # Only an explicit rule, a mapped case or a single applicable clause identifies the dispute.
            # A failing observation and a substring in free prose are not a rule assignment.
            rule = report.get("rule")
            if "case" in report:
                mapped = next((c["rule"] for c in cases if c["id"] == report["case"]), None)
                rule = mapped if rule in (None, mapped) else None
            if rule not in labels:
                rule = labels[0] if len(labels) == 1 else None
            if not rule:
                unresolved.update(labels)
            for text in [report["basis"], *strings(report.get("issues"))]:
                reasons.setdefault(compact(text), set()).add(rule)

        for task in self.model["tasks"]:
            for rd in task.get("rounds", []):
                if rd["object"] != row["id"] or rd["target"] != goal["target"]:
                    continue
                for check in rd["reviews"]:
                    report = check["report"]
                    if report.get("kind") == "rule" and self.verified(check, check["version"], task, rd):
                        register(report, rd["acceptance"], rd.get("cases", {}).get("cases", []))
        for review in goal["reviews"]:
            if not review["current"]:
                continue
            if review.get("goal", {}).get("status") == "fail":
                register(review["goal"], target["acceptance"])
            for field in REQUIRED:
                part = review[field]
                if part["status"] == "fail":
                    register(part, target["acceptance"])
        if pending_rule(self.model, row) or not reasons:
            reasons["请核对冲突原件与收讫"] = set()
            unresolved.update(target["acceptance"])
        goal["conflict"] = "；".join(filter(None, reasons))
        if unresolved and len(goal["clauses"]) > 1:
            goal["conflict"] += "；请确认争议涉及哪些条款"
        for clause in goal["clauses"]:
            if len(goal["clauses"]) == 1:
                clause["conflict"] = goal["conflict"]
            else:
                clause["conflict"] = "；".join(text for text, labels in reasons.items() if clause["title"] in labels)
                if clause["title"] in unresolved:
                    clause["unresolvedRule"] = True

    def design_link(self, report):
        # Unselected or changed originals are stops, never links to another edition.
        ref = self.link(report)
        return {"note": ref["note"]} if ref and ref.get("note") else ref

    def solution_info(self, item, solution):
        # Only the selected, pinned design can supply option text or the review of those options.
        from lifecycle import solutions
        value = solutions()["describe"](item, solution, model=self.model)
        ref = self.design_link(value)
        header = dict(revision=value["revision"], status=value["status"], current=value["current"], source=ref)
        if not ref or ref.get("note"):
            return header
        return {**{k: v for k, v in value.items() if k not in ("source", "sha256")}, **header}

    def requirement(self, row, *, model=False, independent=False):
        versions, drafts = records(row.get("versions")), records(row.get("drafts")) if model else []
        history = [self.version(v) for v in versions]
        origin = row.get("origin") if model else None
        target = drafts[-1] if drafts else versions[-1] if versions else origin or row
        released = False
        if drafts:
            from lifecycle import feature_matches, find, rule_conflict, target_version
            targets = {target_version(row, d): d for d in drafts}
            for original, info in zip(versions, history):
                if original.get("delivery"):
                    self.release(row, original, info, targets)
            released = bool(history and history[-1].get("target") == target_version(row))
        latest = versions[-1] if released else target
        version = str(latest.get("revision") or latest.get("version") or "未知")
        result = dict(id=row["id"], title=compact(latest.get("title") or row.get("title")),
                      detail=compact(latest.get("detail")), version=version,
                      source=self.original(latest), draft=bool(drafts and not released), versions=history,
                      scope=history[-1]["scope"] if released else strings(target.get("scope")),
                      features=strings(latest.get("features")),
                      drafts=[self.version(d) for d in drafts], reviews=[], state="pending", logic="pending",
                      design=self.original(target.get("ui") or {}) if model else self.link(row.get("design")),
                      **self.provenance(latest))
        # User-provided maps can flag a whole requirement independently of
        # its clauses. Registered project conflicts come from receipts below.
        if not model and compact(latest.get("conflict")):
            result["conflict"] = compact(latest["conflict"])
        if origin:
            result["origin"] = self.version(origin)
        if model and target.get("prd"):
            result["document"] = self.original(target["prd"])
        if drafts:
            result["target"] = target_version(row)
            if row.get("solutions"):
                result["solutions"] = [self.solution_info(row, sol) for sol in row["solutions"]
                                       if sol["target"] in targets]
            result["targetRevision"] = target["revision"]
            result["acceptanceScope"] = target.get("acceptanceScope", {})
            changes = [c for c in target["changes"] if not released or c["id"] in history[-1]["changedFeatures"]]
            result["bound"] = (len(versions) == target["base"] + int(released)
                               and self.material(target, allow_text=True)
                               and all(self.material(target[k]) for k in ("prd", "ui") if k in target)
                               and all(self.material(c, allow_text=True) for c in changes))
            for change in changes:
                feature = find(self.model["features"], change["id"]) or {"versions": []}
                expected = change["base"]
                if released:
                    if not feature_matches(feature, change):
                        result["bound"] = False
                elif len(feature["versions"]) != expected:
                    result["bound"] = False
            if "confirmed" in target and target["confirmed"] == row.get("intent"):
                result["confirmed"] = True
            self.product_reviews(row, target, result)
        clauses = records(latest.get("clauses"))
        if not clauses:
            clauses = []
            for n, label in enumerate(strings(target.get("acceptance")), 1):
                if released and label not in history[-1]["acceptance"]:
                    continue
                mapping = history[-1]["acceptanceScope"] if released else result.get("acceptanceScope", {})
                parts = mapping.get(label, result["scope"])
                parts = [part for part in parts if part in result["scope"]]
                if parts or not result["scope"]:
                    clauses.append({"id": str(n), "title": label, "targets": parts})
        result["clauses"] = [self.clause(c, result) for c in unique(clauses, "条款").values()]
        if drafts:
            for clause in result["clauses"]:
                clause["source"] = result.get("document") or clause["source"]
                if not clause["source"] and result.get("sourceText"):
                    clause["sourceText"] = result["sourceText"]
            if rule_conflict(self.model, row):
                self.dispute(row, target, result)
        if not independent:
            self.requirements.append(result)
        return result

    def project(self, model):
        from lifecycle import get, historical_repair_summary, prior_release, repair_handoffs
        from project import summary, validate
        validate(model)
        self.model = model
        self.threads = Counter(r["receipt"]["thread"] for row in model["requirements"] + model["tasks"]
                               for group in ("drafts", "solutions", "rounds") for d in row.get(group, []) for r in d["reviews"])
        coverage = defaultdict(lambda: defaultdict(list))
        self.deliveries = defaultdict(dict)
        self.reviewed, self.supported = set(), set()
        features_by_id = {}
        for row in model["features"]:
            self.feature(row)
            features_by_id[row["id"]] = self.features[-1]
        requirements = {r["id"]: self.requirement(r, model=True) for r in model["requirements"]}
        self.releases = {key: value["versions"] for key, value in requirements.items()}
        self.writers = defaultdict(set)
        goals = list(requirements.values())
        project_tasks, previous = {}, {}
        for row in model["tasks"]:
            status = summary(model, row, **self.release_options) if model["schema"] == "project-panorama/2" else {}
            if status and self.old_repairs:
                status = historical_repair_summary(row, status)
            # Derive reader links from the selected model and its pinned originals.
            if status and not self.release_options:
                handoffs = [{"label": label, "source": self.original(source) if source else None}
                            for _, label, source in repair_handoffs(row)]
                if handoffs:
                    self.repair_links[row["id"]] = handoffs
            contexts = records(row.get("contexts"))
            active = contexts[-1] if contexts else {}
            reqs = [r["id"] for r in active.get("requirements", [])]
            features = [f["id"] for f in active.get("features", [])]
            if row.get("requirement"):
                reqs.append(row["requirement"])
            task = dict(**select_fields(row, "title", "detail", "recordedAt"), id=row["id"],
                        source=self.original(row), contexts=[{**c, "baseline": list(map(compact, c["baseline"]))}
                                                             for c in contexts], stages=status,
                        status=status.get("status", "history"), requirements=strings(reqs), features=strings(features),
                        results=[], rounds=[], issues=[])
            goal = requirements.get(status.get("requirement"))
            if not reqs and row.get("drafts"):
                goal = task["goal"] = self.requirement(row, model=True, independent=True)
                goals.append(goal)
            elif goal and row.get("rounds"):
                rd = row["rounds"][-1]
                owner = get(model["requirements"], goal["id"])
                prior = prior_release(owner, row, rd)
                if prior and rd["target"] != goal.get("target"):
                    # A later draft must neither grant credit to nor borrow evidence from this delivery.
                    if rd["target"] not in previous:
                        past = dict(owner, versions=owner["versions"][:prior["revision"]],
                                    drafts=owner["drafts"][:rd["revision"]])
                        previous[rd["target"]] = self.requirement(past, model=True, independent=True)
                    goal = previous[rd["target"]]
            for result in row["results"]:
                task["results"].append(dict(**select_fields(result, "detail", "recordedAt", "gap"),
                                            context=result.get("context"), source=self.original(result)))
            for rd in row.get("rounds", []):
                release = None
                live = (rd is row["rounds"][-1] and goal and rd["object"] == goal["id"]
                        and rd["revision"] == goal.get("targetRevision"))
                if goal and "goal" not in task:
                    accepted = dict(task=row["id"], round=rd["round"])
                    release = next((v for v in goal["versions"] if accepted in v.get("tasks", ())), None)
                    if release and rd is row["rounds"][-1]:
                        task["release"] = dict(id=goal["id"], revision=release["version"])
                    if live and not goal["draft"]:
                        live = release is goal["versions"][-1]
                task["rounds"].append(self.round_info(row, rd, goal if live else None, coverage))
                if release:
                    task["rounds"][-1]["release"] = dict(id=goal["id"], revision=release["version"])
                for fid, revision in self.deliveries.get((row["id"], rd["round"]), {}).items():
                    task["rounds"][-1].setdefault("features", []).append(dict(id=fid, revision=revision))
                    version = features_by_id[fid]["versions"][revision - 1]
                    version.setdefault("tasks", []).append(dict(task=row["id"], round=rd["round"]))
                    if rd is row["rounds"][-1] and fid not in task["features"]:
                        task["features"].append(fid)
            batches = self.selected.visible_batches(row, self.record_root)
            for bug in row.get("bugs", []):
                batch = next((b for b in reversed(batches) if bug["id"] in b.get("bugs", [])), {})
                task["issues"].append(dict(**select_fields(bug, "id", "title", "scope", "status", "owner"),
                                           cause=compact(batch.get("rootCause")),
                                           refs=[self.link(f) for f in bug.get("findings", [])]))
            if goal and goal.get("target"):
                status.update(state=goal["state"], logic=goal["logic"])
                if goal.get("prototypePending") and not row.get("deferred"):
                    status.update(status="blocked", next="请核收原型并纳入草案，再按实际交稿独立审核。")
                elif (not goal.get("confirmed") and any(goal[k] != "pass" for k in ("state", "logic"))
                      and not row.get("deferred")):
                    status.update(status="blocked", next="暂停执行，核对当前产品、原型、功能变更和两项独立审核。")
                if goal.get("conflict") and not row.get("deferred"):
                    status.update(status="blocked", next="暂停执行，业务规则待确认。请核对冲突原件与收讫、补正需求并独立复审。")
            self.tasks.append(task)
            project_tasks[row["id"]] = task

        for row in model["tasks"]:
            task = project_tasks[row["id"]]
            stages = task["stages"]
            if task["rounds"]:
                current = task["rounds"][-1]
                try:
                    upstream = self.upstream(row)
                    if any(key not in self.supported for key in upstream):
                        raise ValueError("前置交付待复验")
                    if any(not project_tasks[key]["rounds"][-1]["verified"] for key in upstream):
                        # A shared review hold blocks delivery, without erasing evidence on an unchanged build.
                        current["verified"] = False
                        if not row.get("deferred") and stages["status"] != "blocked":
                            stages.update(status="blocked", next="前置任务审核待确认，请核对原件与收讫。")
                except (KeyError, ValueError, TypeError, IndexError):
                    self.supported.discard(row["id"])
                    current["verified"] = False
                    for item in current["checks"]:
                        item.update(valid=False, reason="前置交付或依据已变化，待复验")
                    if not row.get("deferred"):
                        stages.update(status="blocked", next="前置交付或依据已变化，待复验。")
                if stages.get("testing") == "已通过" and not current["verified"]:
                    stages.update(testing="待复验", development="已有实现")
                    if stages["status"] in ("delivered", "archived"):
                        stages.update(status="blocked", next="测试待复验，请核对本轮原件、适用端及全部必验用例。")
                if row["id"] not in self.supported:
                    delivery = row["rounds"][-1].get("delivery", {}).get("test")
                    for bug, issue in zip(row.get("bugs", []), task["issues"]):
                        if delivery and bug.get("verification") == delivery and bug["status"] == "closed":
                            issue.update(status="待复验", recordedStatus=bug["status"])
                if any(e["stage"] == "test" and e["valid"] and e["status"] == "fail" for e in current["checks"]):
                    stages["testing"] = "未通过"
                for milestone in current["milestones"]:
                    stages[milestone["kind"]] = ("待复验" if not milestone["bound"] else
                                                 "已通过" if milestone["verdict"] == "pass" else "未通过")
            task["status"] = stages.get("status", "history")
        for goal in goals:
            for clause in goal["clauses"]:
                clause["status"], clause["outcomes"] = evidence_status(
                    clause["targets"], clause["evidence"], bool(clause["conflict"]), coverage[id(clause)])
                if clause.pop("unresolvedRule", False) and not clause["conflict"] and clause["status"] != "存在缺口":
                    clause.update(status="待确认", conflict="争议涉及的条款尚未明确，请核对原件。")

    def current_review(self, task, rd, review, goal):
        """Validate the local chain only. No host access or implicit file discovery."""
        from lifecycle import (acceptance_cases, adopted, approval_binding, assessment, derived_plan, engineering_check,
                               get, human_review, intents, latest, planning_stages, scope_key)
        from task_dispatch import (business_checks, candidate_key, check_exploration, risk_closure, check_order, checks, pending_retests,
                                   verified_candidate, verify_carried_repairs)
        try:
            if (task.get("deferred") or rd["target"] != goal["target"] or not goal["bound"]
                    or not goal.get("confirmed") and (goal["target"] not in self.reviewed
                                                      or "pending" in (goal["state"], goal["logic"]))
                    or rd["context"] != len(task["contexts"]) or not set(rd["scope"]) <= set(goal["scope"])
                    or rd.get("acceptanceScope", goal["acceptanceScope"]) != goal["acceptanceScope"]):
                return False
            if "solution" in rd and not any(s["revision"] == rd["solution"] and s.get("choice")
                                                  for s in goal.get("solutions", [])):
                return False
            release = None if goal["draft"] else goal["id"]
            if rd["adopted"] != adopted(self.model, task, released_requirement=release, released_round=rd,
                                        **self.release_options):
                return False
            checks(rd["cases"], rd)
            business_checks(rd)
            verified_candidate(self, task, rd)
            if task["contexts"]:
                ctx = task["contexts"][-1]
                originals = [get(self.model[k], ref["id"])["versions"][ref["revision"] - 1]
                             for k in ("requirements", "features") for ref in ctx[k]]
                written = None
                if not self.release_options and any("proof" in v for v in originals):
                    written = self.pin_writes(task, rd, goal)
                if any(not self.material(v, allow_text=True, written=written) for v in originals):
                    return False
            scope = scope_key(task, rd)
            if "intent" in rd:
                if rd["stop"] != "delivery" or (goal["draft"] and rd["intent"] != task["intent"]):
                    return False
                decision = intents()["recorded"](self.model, task, rd["intent"])
                target = get(self.model["requirements"] + self.model["tasks"], rd["object"])["drafts"][rd["revision"] - 1]
                intents()["check_round"](decision, target, rd, task["id"])
                basis = intents()["goal_for"](self.model, target, rd["intent"], rd)
            stages = planning_stages(rd)
            for stage, key, action in (("plan", "plan", "start"), ("design", "cases", "cases")):
                if stage in stages:
                    proof = latest(rd["reviews"], stage)
                    generation = rd["generation"][stage]
                    if not self.verified(proof, digest([scope, stage, generation]), task, rd) or proof["report"] != rd[key]:
                        return False
                elif rd[key] != (derived_plan(rd) if stage == "plan" else acceptance_cases(rd, basis)):
                    return False
                if not human_review(rd, action):
                    if rd["checks"].get(action) != engineering_check(task, rd, action):
                        return False
                    continue
                approval = get(self.model["receipts"], rd["approvals"][action])
                binding = approval_binding(task, rd, action, rd[key], approval)
                if (approval["object"] != task["id"]
                        or approval["action"] != action or approval["version"] != rd[key]["version"]
                        or approval["round"] != rd["round"] or approval["result"] != {"sha256": digest(binding)}):
                    return False
            if "cases" in stages:
                check = latest(rd["reviews"], "cases")
                design = latest(rd["reviews"], "design")
                if not self.verified(check, digest([scope, design]), task, rd) or not assessment(check["report"]):
                    return False
            version = candidate_key(task, rd)
            for stage in check_order(rd)[:-1]:
                check = latest(rd["reviews"], stage)
                if not self.verified(check, version, task, rd):
                    return False
                passed = assessment(check["report"])
                if stage == "integration" and check is review:
                    # Failure stops the flow here. No post-review or test should
                    # be needed to see a verified failure on this candidate.
                    return True
                if not passed or stage == "integration" and any(
                        o.get("verdict") != "pass" for o in check["report"]["observations"]):
                    return False
                version = digest([version, check])
            if review["stage"] != "test" or not self.verified(review, version, task, rd):
                return False
            if not assessment(review["report"]):
                return not rd.get("delivery")
            check_exploration(rd, review["report"])
            risk_closure(task, rd, review)
            defects = pending_retests(task, rd)
            if defects or review["report"].get("retested"):
                verify_carried_repairs(self, task, rd)
                if (not compact(review["report"].get("regression"))
                        or set(review["report"]["retested"]) != {b["id"] for b in defects}):
                    return False
            delivery = rd["delivery"]
            return (delivery["sha256"] == digest([version, review]) and delivery["test"] == review["request"]
                    and delivery["candidate"] == rd["candidate"]["candidate"]
                    and all(b["status"] == "closed" for b in task.get("bugs", [])))
        except (KeyError, ValueError, TypeError, AttributeError, IndexError):
            return False

    def round_info(self, task, rd, req, coverage):
        """Show every round, but only credit evidence from the current target and candidate."""
        from lifecycle import assessment, latest, plan_blockers, uses_criteria
        from task_dispatch import applicable, check_carry, integration_pairs, milestone_proof, observation_proof
        plan, cases, code = rd.get("plan", {}), rd.get("cases", {}), rd.get("candidate", {})
        refs = [self.link(x) for x in code.get("files", [])]
        rules = {c["id"]: c for c in cases.get("cases", [])}
        checks = []
        test, integration = (latest(rd["reviews"], stage) for stage in ("test", "integration"))
        current = bool(req and test and self.current_review(task, rd, test, req))
        current_integration = bool(req and integration and rd["integration"] == "required"
                                   and (current or self.current_review(task, rd, integration, req)))
        required = applicable(rd, req["acceptanceScope"]) if req and "cases" in rd else set()
        cross = integration_pairs(rd, required)
        # Keep the link and its original together while deciding what can be
        # shown. The task view flattens these documents into plain summaries.
        shown_plan, shown_cases, shown_code = (self.selected.shareable(doc, project=self.record_root)
                                               for doc in (plan, cases, code))
        plan_ref = self.design_link(plan) if plan else None
        files = ([] if "steps" in rd else [plan]) + ([] if uses_criteria(rd) else [cases])
        inputs = list(rd.get("inputs", []))
        for kind in ("implementation", "correction"):
            if kind in rd:
                inputs.append(rd[kind]["report"]["selfTest"])
        files.extend(inputs)
        if plan_ref and plan_ref.get("note"):
            shown_plan = {}
        result = dict(round=rd["round"], revision=rd["revision"], scope=rd["scope"], context=rd["context"],
                      object=rd["object"], target=rd["target"], verified=False, milestones=[],
                      dependencies=rd.get("dependencies", []), baseline=list(map(compact, rd["baseline"])),
                      plan=compact(shown_plan.get("detail")), cases=compact(shown_cases.get("detail")),
                      materials=[ref for ref in (plan_ref, self.link(cases), *map(self.link, inputs)) if ref],
                      implementation=select_fields(shown_code, "candidate", "before", "after", "methods", "interface",
                                                   "data", "choices"), refs=refs, checks=checks,
                      reviews=[dict(stage=r["stage"], role=r["role"], at=r["recordedAt"],
                                    thread=r["receipt"]["thread"]) for r in rd["reviews"]])
        issues = plan_blockers(task, rd)
        if issues and plan_ref:
            if req:
                result["planBlocked"] = True
            if not plan_ref.get("note"):
                result["blockers"] = issues
        if "solution" in rd:
            result["solution"] = rd["solution"]
        code_bound = bool(refs and all(x.get("sha256") for x in code["files"])
                          and all(ref and not ref.get("note") for ref in refs))
        for m in test["report"].get("milestones", []) if test else []:
            origin = self.link(m)
            if m.get("kind") in ("deployment", "acceptance"):
                bound = False
                if current and code_bound and m.get("sha256") and origin and not origin.get("note"):
                    try:
                        original = parse_json(self.selected.original(origin["file"]).decode("utf-8-sig"))
                        milestone_proof(task, rd, test, m, original)
                        bound = True
                    except (KeyError, TypeError, ValueError, StopIteration, RecursionError):
                        pass  # Keep the historical entry without crediting this candidate.
                result["milestones"].append(dict(**select_fields(m, "kind", "environment", "at", "actual", "verdict"),
                                                 source=origin, bound=bound))
        clauses = {}
        if req:
            for clause in req["clauses"]:
                if clause["title"] not in rd["acceptance"]:
                    continue
                clauses[clause["title"]] = clause
                clause["tasks"].append(task["id"])
                clause["refs"].extend(refs)
                for part in set(rd["scope"]).intersection(clause["targets"]):
                    ids = [key for key, target in required if target == part and rules[key]["rule"] == clause["title"]]
                    coverage[id(clause)][part].extend((task["id"], cid) for cid in ids or [""])
        integrated, passed = set(), set()
        for review in rd["reviews"]:
            if review["stage"] not in ("test", "integration"):
                continue
            testing = review["stage"] == "test"
            originals, missing = [], set()
            for obs in review["report"].get("observations", []):
                origin = self.link(obs)
                case = rules.get(obs.get("case"), {})
                clause = clauses.get(case.get("rule"))
                pair = (obs.get("case"), obs.get("scope"))
                shown = self.selected.shareable(obs, project=self.record_root)
                item = dict(**select_fields(shown, "at", "environment", "input", "expected", "actual", "readback",
                                            "request", "response", "write", "feedback"),
                            case=pair[0], stage=review["stage"], target=pair[1], task=task["id"], round=rd["round"],
                            version=str(rd["revision"]), status=obs.get("verdict"), source=origin,
                            kind="real" if obs.get("mode") == "actual" else "mock", valid=False)
                if obs.get("exploratory"):
                    item["exploratory"] = True
                checks.append(item)
                if not clause or review is not (test if testing else integration):
                    item["reason"] = "历史轮次或旧候选，供追溯"
                    continue
                clause["evidence"].append(item)
                if not (current if testing else current_integration):
                    item["reason"] = "目标、实现版本或独立回执未核实，待复验"
                elif (not code_bound or not (clause.get("sourceText")
                                             or clause["source"] and not clause["source"].get("note"))
                      or any(not x.get("sha256") for x in [obs, *files])
                      or any(not r or r.get("note") for r in [origin, *result["materials"]])):
                    item["reason"] = "本轮原件缺失或已变，待复验"
                elif (item["kind"] != "real" or pair not in required or item["target"] not in clause["targets"]
                      or item["status"] not in ("pass", "fail") or obs.get("environment") != rd["environment"]
                      or not obs.get("exploratory") and obs.get("expected") != case["expected"]):
                    item["reason"] = "未按本轮环境、范围和用例实测"
                elif (testing and item["status"] == "pass"
                      and pair in cross and pair not in integrated):
                    item["reason"] = "该端用例的联调实证缺失或已变，待复验"
                else:
                    try:
                        original = parse_json(self.selected.original(origin["file"]).decode("utf-8-sig"))
                        assertion = observation_proof(task, rd, review, obs, original)
                        if assertion:
                            item.update(assertion=self.visible_assertion(obs, shown, assertion), valid=True)
                            originals.append(obs)
                            if item["status"] == "pass" and not obs.get("exploratory"):
                                (passed if testing else integrated).add(pair)
                    except (KeyError, TypeError, ValueError, StopIteration, RecursionError):
                        item["reason"] = "实测原件与任务、轮次、阶段、候选或业务断言不符，待复验"
                if not item["valid"] and pair in required and item["kind"] == "real":
                    missing.add(pair)
            if not (review is test and current or review is integration and current_integration):
                continue
            if assessment(review["report"]):
                try:
                    # One input cannot stand in for a different input on the same device and case.
                    check_carry(task, rd, originals, review["stage"])
                except (KeyError, TypeError, ValueError, IndexError, StopIteration):
                    if not missing:
                        missing.update(required)
            (passed if testing else integrated).difference_update(missing)
            for cid, part in missing:
                clause = clauses.get(rules[cid]["rule"])
                if clause:
                    coverage[id(clause)][part].append((None, None))
        if (current and required and cross <= integrated and passed == required and assessment(test["report"])
                and all(o.get("verdict") == "pass" for o in test["report"]["observations"])):
            self.supported.add(task["id"])
            result["verified"] = not req.get("conflict")
        return result

    def card_link(self, source, value, binding):
        """Old handbooks use paths relative to the card. Resolve only selected aliases."""
        key = self.selected.lookup(value, card=source)
        if not key:
            return {"note": "未选择原件，保留历史记录"}
        line = LINE_PIN.search(value)
        return self.link(key + (line[0] if line else ""), binding.get("sha256"))

    def card(self, source, work):
        """Keep historic single-card evidence as history. No imported execution rights."""
        stories = work.get("stories", {})
        if not isinstance(stories, dict):
            stories = {}
        clauses = []
        for key, story in stories.items():
            if isinstance(story, dict):
                clauses.append(dict(id=key, title=story.get("title") or key, source=source,
                                    targets=[story.get("actor") or "完整流程"]))
        features = {}
        for feature in records(work.get("features")):
            key = feature["id"]
            fid = key if self.feature_counts[key] == 1 else key[:120] + "-" + digest([source, key])[:12]
            features[key] = fid
            self.feature(dict(id=fid, title=feature["title"], source=source, revision=feature.get("revision"),
                              detail=feature.get("description")))
            self.features[-1].update(legacy=True, retired=bool(feature.get("retired")))
        result = self.requirement(dict(id=work["id"], title=work["title"], source=source, detail=work.get("goal"),
                                       version=str(work.get("revision") or "未知"), clauses=clauses,
                                       features=list(features.values())))
        result["legacy"] = True
        result["records"] = []
        history = records(work.get("records"))
        corrections = successors(history)
        for record in unique(history, "历史记录").values():
            bindings = record.get("sourceBindings", {})
            refs = [self.card_link(source, s, bindings.get(s, {})) for s in strings(record.get("sources"))]
            result["records"].append(dict(
                **select_fields(record, "id", "kind", "title", "detail", "expected", "actual",
                                "environment", "limitations", "supersedes"),
                revision=record.get("revision"), refs=refs, supersededBy=corrections.get(record["id"], []),
                needsReview=bool(record.get("applicability", {}).get("needsReview")),
                features=[features[k] for k in strings(record.get("features")) if k in features]))
        for clause in result["clauses"]:
            story = stories[clause["id"]]
            clause.update(detail=compact(story.get("goal")), steps=strings(story.get("flow")),
                          examples=[select_fields(x, "given", "when", "then") for x in records(story.get("examples"))])

    def discover_products(self):
        for src in self.selected.sources:
            if src["kind"] != "product":
                continue
            key = src["id"]
            docs = [file for file in self.files.values() if file["source"] == key and file["kind"] == "document"]
            for doc in docs:
                self.requirement(dict(id="doc-" + digest(doc["id"])[:10], title=doc["title"], source=doc["id"],
                                      detail="已收录原文，尚未逐条核对。", version=doc["sha256"][:12]))

    def discover(self):
        """Route literals are leads. Only matching endpoints can form a suggested hop."""
        http = defaultdict(list)
        for lead in self.selected.leads:
            if lead["kind"] == "http":
                http[lead["value"]].append(lead["ref"])
        for lead in self.selected.leads:
            if lead["kind"] == "outside":
                continue
            related = http.get(lead["value"], []) if lead["kind"] == "api-call" else []
            caption = {"menu": "菜单", "route": "页面路由", "api-call": "请求", "http": "服务入口",
                       "background": "后台任务"}[lead["kind"]]
            if lead.get("method"):
                caption += " " + lead["method"]
            self.feature(dict(id="f-" + digest(lead)[:12], title=caption + " · " + lead["value"],
                              source=lead["ref"], refs=related,
                              detail="找到同路径服务入口，仍需核对权限、写入和返回。" if related
                              else "代码观察，尚未实测。请继续核对调用方、目标服务和最终结果。"))
            if lead["kind"] == "api-call":
                steps = [{"title": "发出请求", "actor": "调用方", "detail": lead["value"], "source": lead["ref"]}]
                if len(related) == 1:
                    steps.append({"title": "同路径服务", "actor": "服务端", "detail": "需核对实际环境和处理逻辑。",
                                  "source": related[0]})
                else:
                    steps.append({"title": "服务入口待核对", "actor": "服务端",
                                  "detail": "同名路径有多处，请核实实际目标。" if related else "请补充服务端路由和权限依据。"})
                steps.append({"title": "结果待验证", "actor": "调用方", "detail": "继续核实写入、回读和失败后的反馈。"})
                self.suggested.append({"id": "flow-" + digest(lead)[:12], "feature": self.features[-1]["id"],
                                       "title": lead["value"], "steps": steps})
        if not self.features:
            for file in self.files.values():
                if file["kind"] == "code":
                    self.feature(dict(id="f-" + digest(file["id"])[:12], title=file["title"],
                                      source=file["id"], detail="源码线索，需从业务入口核对。"))

    def build(self, guide, risk_links=None):
        self.feature_counts = Counter(f["id"] for f in records(guide.get("features")))
        for _, model in self.selected.models:
            self.feature_counts.update(f["id"] for f in records(model.get("work", model).get("features")))
        for ref, model in self.selected.models:
            try:
                groups = (self.features, self.requirements, self.tasks)
                starts = [len(group) for group in groups]
                if model.get("schema") in ("project-panorama/1", "project-panorama/2"):
                    self.record_root = self.selected.model_root(ref)
                    self.project(model)
                else:
                    self.card(ref, model["work"])
                # Validate receipts against the original model. Only public
                # projections may feed changes, search, the brief or the API.
                card = ref if self.record_root is None else None
                for group, start in zip(groups, starts):
                    group[start:] = self.selected.shareable(group[start:], project=self.record_root, card=card,
                                                            projected=True)
                self.record_root = None
            except (ValueError, TypeError, KeyError, IndexError, RecursionError) as exc:
                raise ValueError("所选项目记录与版本不一致，请先核对原件：" + ref) from exc
        for row in records(guide.get("features")):
            self.feature(row)
        for row in records(guide.get("requirements")):
            self.requirement(row)
        if not (self.features or self.requirements or self.tasks):
            self.discover()
        if not (self.requirements or self.tasks):
            self.discover_products()
        features = unique(self.features, "功能")
        requirements = unique(self.requirements, "需求")
        tasks = unique(self.tasks, "任务")
        modules, assigned = [], set()
        for row in records(guide.get("modules")):
            known = [f for f in strings(row.get("features")) if f in features]
            if known:
                modules.append(dict(title=compact(row.get("title")), features=known))
                assigned.update(known)
        for src in self.selected.sources + [{"id": None, "label": "其他功能"}]:
            unassigned = [k for k, f in features.items() if k not in assigned
                          and (f["source"] or {}).get("file", "").partition("/")[0] == (src["id"] or "")]
            if unassigned:
                modules.append(dict(title=src["label"], features=unassigned))
        flows = []
        for row in records(guide.get("flows")) or self.suggested:
            if row.get("feature") not in features:
                continue
            steps = [dict(**select_fields(st, "title", "actor", "detail", "from", "to", "exception", "method"),
                          source=self.link(st.get("source"))) for st in records(row.get("steps"))]
            if steps:
                flows.append(dict(id=row["id"], title=compact(row.get("title")), feature=row["feature"], steps=steps))
        unique(flows, "流程")
        by_feature = defaultdict(list)
        for rid, req in requirements.items():
            for clause in req["clauses"]:
                fid = clause["feature"]
                if fid in features:
                    by_feature[fid].append(clause)
                if fid in features and fid not in req["features"]:
                    req["features"].append(fid)
                for tid in clause["tasks"]:
                    if tid in tasks and tasks[tid]["status"] == "history" and rid not in tasks[tid]["requirements"]:
                        tasks[tid]["requirements"].append(rid)
                    if (tid in tasks and rid in tasks[tid]["requirements"]
                            and fid in features and fid not in tasks[tid]["features"]):
                        tasks[tid]["features"].append(fid)
        for fid, f in features.items():
            f["verification"] = verification(by_feature[fid])
        for rid, req in requirements.items():
            req["tasks"] = [t["id"] for t in self.tasks if rid in t["requirements"]
                            and (t.get("release", {}).get("id") != rid or (
                                not req["draft"] and t["release"]["revision"] == req["version"]))
                            and (not t["contexts"] or not t["contexts"][-1]["requirements"]
                                 or any(c["id"] == rid and str(c["revision"]) == req["version"] and not req["draft"]
                                        for c in t["contexts"][-1]["requirements"])
                                 or any(t["id"] in c["tasks"] for c in req["clauses"]))]
        changes = [dict(**select_fields(c, "title", "detail", "date", "feature"), source=self.original(c))
                   for c in records(guide.get("changes"))]
        for task in self.tasks:
            for r in task["results"]:
                changes.append(dict(title=task["title"], date=r["recordedAt"][:10], task=task["id"],
                                    detail=r["detail"], source=r["source"]))
        changes.sort(key=lambda c: c["date"], reverse=True)
        notes = guide.get("risks")
        if notes is None:
            notes = []
        if not isinstance(notes, list):
            raise ValueError("待核对事项需要文字或带来源的记录数组。")
        risks = strings([row.get("title") if isinstance(row, dict) else row for row in notes])
        # Link only projected objects, never IDs inferred from a user note. One
        # visible line can have multiple targets when two tasks share a title.
        links = defaultdict(list)
        # Atlas already applied shareable() to the whole guide, including titles
        # and nested pins. Resolve only those public pins, even on a saved map.
        origins = {}
        for row in notes:
            if isinstance(row, dict):
                source = self.link(row)
                if not source:
                    raise ValueError("请为待核对事项填写来源，或直接使用文字。")
                origins[row["title"], digest(source)] = source
        for (message, _), source in origins.items():
            links[message].append(dict(kind="source", source=source))

        def risk(message, **target):
            risks.append(message)
            links[message].append(target)

        for req in requirements.values():
            if req.get("conflict"):
                risk(req["id"] + " · 业务规则待确认　" + req["conflict"], kind="requirement", id=req["id"])
            for c in req["clauses"]:
                if c["status"] in ("存在缺口", "待确认"):
                    risk(req["id"] + " · " + c["title"] + "　" + c["status"],
                         kind="clause", id=req["id"], clause=c["id"])
        for t in self.tasks:
            if t["status"] == "blocked":
                risk(t["title"] + " · " + t["stages"]["next"], kind="task", id=t["id"])
        products = [*self.requirements, *(t["goal"] for t in self.tasks if "goal" in t)]
        product_refs = ((r.get("document") or r["source"], r.get("sourceText"))
                        for r in products if not r.get("legacy"))
        if not any((ref and not ref.get("note")) or (not ref and text) for ref, text in product_refs):
            risk("缺少产品依据，尚不能判断代码是否符合要求。", kind="product")
        # Older snapshots appended the service reminder after deduplication.
        if not origins:
            risks = list(dict.fromkeys(risks))
        if not any(s["kind"] == "service" and s["count"] for s in self.selected.sources) and not any(
                lead["kind"] == "http" for lead in self.selected.leads):
            risk("未找到服务端处理依据，需补充接口、权限和实际结果。", kind="service")
        if origins:
            risks = list(dict.fromkeys(risks))
        if risk_links is not None:
            risk_links.extend(links[message] for message in risks)
        focus = guide.get("focus")
        if focus not in features:
            focus = flows[0]["feature"] if flows else next(iter(features), "")
        counted = [t for t in self.tasks if t["status"] != "history"]
        done = sum(t["status"] in ("archived", "delivered") for t in counted)
        # Aggregate only roles that survived the selected-source projection.
        roles = [f["role"] for f in self.features if f["role"] and f["role"] != OUTSIDE]
        # riskLinks is display-only. Bind the resolved source identities too:
        # two aliases can exchange identical files on a project-relative remap.
        extra = {"riskSourceVersion": digest(list(origins))} if origins else {}
        return dict(title=compact(guide.get("title")) or "我的项目",
                    summary=compact(guide.get("summary")) or "按所选文件整理的初步线索，尚未核对全部业务规则。",
                    focus=focus, why=compact(guide.get("why")) or "先从当前能定位到的业务入口查看，再逐步补齐缺失依据。",
                    roles=strings(guide.get("roles")) or list(dict.fromkeys(roles)), modules=modules, flows=flows,
                    features=self.features, requirements=self.requirements, tasks=self.tasks, risks=risks,
                    changes=changes, sources=self.selected.sources, files=list(self.files.values()),
                    leads=self.selected.leads, progress=dict(done=done, total=len(counted),
                                                          history=len(self.tasks)-len(counted)), **extra)


def task_references(req):
    """Project clause references for the reader without changing ownership or saved facts."""
    clauses = {}
    for clause in req["clauses"]:
        refs = dict.fromkeys(task for task in clause["tasks"] if OUTSIDE not in task)
        pending = {}
        for proof in clause["evidence"]:
            task = proof.get("task")
            if (not task or OUTSIDE in task or proof.get("historical") or proof["kind"] != "real"
                    or proof["target"] not in clause["targets"]):
                continue
            if proof["valid"]:
                refs[task] = None
            else:
                pending[task] = None
        clauses[clause["id"]] = dict(ids=list(refs), pending=[t for t in pending if t not in refs])
    return clauses


def requirement_progress(data):
    """Read-only display labels for the current target, never an archive decision."""
    tasks = {t["id"]: t for t in data["tasks"]}
    labels = {}
    for req in data["requirements"]:
        linked = [tasks[key] for key in req["tasks"]]
        current = [t for t in linked if t["stages"].get("requirement") == req["id"]]
        states = {t["status"] for t in current}
        historical = req["versions"] or any(t["status"] == "history" for t in linked)
        if req.get("target") and not req["draft"]:
            label = "整项已归档"
        elif req.get("legacy") or (not req.get("target") and historical):
            label = "历史记录"
        elif not states or states == {"pending"}:
            label = "未开始" if req.get("origin") or req["draft"] else "暂无进度记录"
        elif (states <= {"delivered", "archived"} and req["clauses"]
              and all(c["status"] == "已满足" for c in req["clauses"])
              and set(req["scope"]) <= {s for t in current for s in t["stages"]["scope"]}):
            label = "已交付" if all(t["stages"].get("stop") == "delivery" for t in current) else "已交付待归档"
        else:
            label = "进行中"
        labels[req["id"]] = label
    return labels


def brief_source(row):
    refs = []
    if row.get("sourceText"):
        refs.append("原始口径 " + row["sourceText"])
        if row.get("detail"):
            refs.append(row["detail"])
    for key, label in (("source", "原件"), ("proof", "补录证明"), ("proofReceipt", "执行回执")):
        ref = row.get(key)
        if ref and ref.get("file"):
            where = ref["file"] + (f'#L{ref["line"]}' if ref.get("line") else "")
            refs.append(label + " " + where + (" " + ref["note"] if ref.get("note") else ""))
        elif ref and ref.get("note"):
            refs.append(label + " " + ref["note"])
    return " · ".join(refs)


def brief(data):
    p = data["progress"]
    count = f"{p['done']} / {p['total']} 项已交付" if p["total"] else "暂无可核对的交付进度"
    progress = data["requirementProgress"]
    ongoing = [r["id"] + " · " + r["title"] for r in data["requirements"] if progress[r["id"]] == "进行中"]
    # Match the reader's project-wide role list without changing saved map fingerprints.
    roles = [*data["roles"], *(f["role"] for f in data["features"]),
             *(step["actor"] for flow in data["flows"] for step in flow["steps"])]
    names = (name.strip() for role in roles for name in role.split("、"))
    participants = dict.fromkeys(name for name in names if name and name != OUTSIDE)
    lines = [data["title"] + " · " + data["summary"], "本次版本  " + data["snapshot"][:12],
             "参与角色  " + ("、".join(participants) or "待核实"),
             "模块  " + ("、".join(m["title"] for m in data["modules"]) or "尚无功能记录"),
             f"进度  {len(data['requirements'])} 项需求，{count}，另有 {p['history']} 条历史任务。",
             "进行中需求  " + (f"{len(ongoing)} 项　" + "、".join(ongoing) if ongoing else "暂无记录"),
             "资料  " + ("、".join(s["label"] + " " + s["status"] for s in data["sources"]) or "尚未选择资料")]
    focus = next((f for f in data["features"] if f["id"] == data["focus"]), None)
    if focus:
        linked = {r["id"]: sum(c["feature"] == focus["id"] for c in r["clauses"])
                  for r in data["requirements"]}
        lines.append("先看" + focus["title"] + "。" + data["why"] + "（代码观察）")
        if focus.get("proof"):
            lines.append(brief_source(focus))
        lines.append("本功能核对  " + (focus["verification"] if any(linked.values()) else "暂无明确关联的条款"))
        if not any(flow["feature"] == focus["id"] for flow in data["flows"]):
            lines.append("尚未核实该功能的流程，请补充入口与调用依据。")
        for flow in data["flows"]:
            if flow["feature"] == focus["id"]:
                lines.append(" → ".join(st["title"] for st in flow["steps"]))
    if data["changes"]:
        lines.append("最近变化  " + data["changes"][0]["title"])
    reviews = {"pass": "通过", "fail": "不通过", "pending": "待审核"}
    available = {t["id"] for t in data["tasks"]}
    goals = [t["goal"] for t in data["tasks"] if "goal" in t]
    for index, req in enumerate(data["requirements"] + goals):
        if req.get("sourceText") or req.get("proof") or (req.get("origin") and not req.get("target")):
            lines.append(req["id"] + " · " + brief_source(req))
        if req.get("target"):
            lines.append(f'{req["id"]} · {"草案" if req["draft"] else "正式版"} {req["version"]}　'
                         f'状态机{reviews[req["state"]]}，前后端逻辑闭环{reviews[req["logic"]]}'
                         + (" · " + progress[req["id"]] if index < len(data["requirements"]) else ""))
        for solution in req.get("solutions", []):
            if solution["current"]:
                selected = next((o for o in solution.get("options", []) if o["id"] == solution["choice"]), None)
                note = solution["source"].get("note", "")
                if selected:
                    label = "采用" if solution["status"] in ("已采用", "已归档") else "推荐"
                    note = f'{label} {selected["title"]}，重评条件为{solution["reconsider"]}'
                lines.append(f'{req["id"]} · 技术方案第 {solution["revision"]} 版 · {solution["status"]} · {note}')
        if index < len(data["requirements"]) and req["clauses"] and not req.get("legacy"):
            lines.append(f'{req["id"]} · 需求共 {len(req["clauses"])} 条'
                         + (f'，明确关联本功能 {linked[req["id"]]} 条' if focus else ""))
        for clause in req["clauses"]:
            if not req.get("legacy"):
                states = {"pass": "实测通过", "fail": "实测失败", "unknown": "未验证"}
                outcomes = "、".join(name + states[state] for name, state in clause["outcomes"].items())
                lines.append(req["id"] + " · " + clause["title"] + "　" + clause["status"] + " · " + outcomes)
                if clause["conflict"] and clause["conflict"] != req.get("conflict"):
                    lines.append("业务规则待确认　" + clause["conflict"])
        if index < len(data["requirements"]):
            clauses = data["taskReferences"][req["id"]].values()
            refs = dict.fromkeys(t for c in clauses for t in c["ids"])
            missing = [t for t in refs if t not in available]
            cited = [t for t in refs if t in available and t not in req["tasks"]]
            pending = dict.fromkeys(t for c in clauses for t in c["pending"])
            if missing:
                lines.append(req["id"] + " · 缺少任务原件 · " + "、".join(missing) + "。获准后可补选项目模型。")
            if cited:
                lines.append(req["id"] + " · 条款引用 · " + "、".join(cited) + "。原件可查，任务归属待核对。")
            if pending:
                lines.append(req["id"] + " · 任务引用待核对 · " + "、".join(pending) + "。请复验执行原件。")
    for task in data["tasks"]:
        if task.get("goal", {}).get("conflict"):
            lines.append(task["id"] + " · 业务规则待确认　" + task["goal"]["conflict"])
        if task["rounds"]:
            stages = task["stages"]
            lines.append(f'{task["id"]} · 第 {task["rounds"][-1]["round"]} 轮　开发{stages["development"]} · '
                         f'测试{stages["testing"]} · 部署{stages["deployment"]} · 业务验收{stages["acceptance"]}')
    lines.extend("待核对  " + risk for risk in data["risks"])
    return "\n".join(lines)
