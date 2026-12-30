"""D3-08/10 and D5-05/07/11/13. Exercise the write boundary against isolated host records."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from runpy import run_path
import unittest


fixtures = run_path(str(Path(__file__).with_name("test_lifecycle.py")))
check_repair_orders = fixtures["check_repair_orders"]
PASS, DUAL, CASE = (fixtures[name] for name in ("PASS", "DUAL", "CASE"))
assertions = run_path(str(fixtures["SCRIPT"].with_name("atlas_assertion.py")))
check_assertion = assertions["check_assertion"]
WITHDRAWN, DENIED, brief, outcome = (fixtures[name] for name in ("WITHDRAWN", "DENIED", "brief", "outcome"))


class BusinessAssertionTest(unittest.TestCase):
    def record(self, fields, readback=None):
        text = json.dumps(fields, ensure_ascii=False)
        return dict(input="确认撤回", at=fixtures["AT"], environment="本地隔离", expected=text,
                    actual=text, readback=text if readback is None else readback,
                    assertion={k: fields for k in ("expected", "actual", "readback")})

    def test_http_only_prose_or_structured_values_cannot_support_a_verdict(self):
        for text in ("GET /orders/17 HTTP 200", "GET /list 返回 HTTP 200", "POST /items → 201 Created",
                     "GET https://example.invalid/list HTTP/1.1 200 OK", "响应状态码为 200", "命令退出0",
                     "GET /list返回 HTTP 200，耗时 125ms", "/list 返回 200 OK",
                     "GET /list 返回 HTTP 200 Content-Type: application/json",
                     "GET /orders/17 HTTP 200，耗时 0.2 秒", "HTTP/2 204 No Content (0.25s)",
                     "Content-Type: application/json; charset=utf-8", "GET /orders/17，耗时 2 seconds",
                     "GET /list HTTP 200; took 0.2 sec",
                     "HTTP 200，响应时间 0.2 秒", "GET /list HTTP 200; duration_s=0.2; requestId=abc",
                     "GET /list HTTP 200 Server: nginx X-Request-Id: abc", "HTTP 200 application/json",
                     '{"status":200,"contentType":"application/json"}',
                     "https://example.invalid/list HTTP 200", "HTTP 200 OK, 0 bytes", "HTTP 200，响应长度 8 字节",
                     "HTTP 202 Accepted, 10 KiB", "Connection: keep-alive", "GET /list HTTP 200, 32 B",
                     "HTTP 200 OK, Content-Length: 0 bytes", "HTTP/1.1 200 OK (body size: 0 bytes)",
                     "HTTP 200 OK, payload 0 bytes", "HTTP 200, 0 bytes transferred", "HTTP 200, 0-byte response",
                     "HTTP 204 No Content | body=empty", "HTTP 200，响应体为空",
                     "HTTP 200, 0 bytes (Content-Length 0)", "响应 200，响应体长度为 0 字节", "HTTP 200，返回体大小：0 字节"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "业务回读"):
                check_assertion(self.record({"status": "已撤回"}, text), "pass")
        for fields in ({"response": "HTTP 200"}, {"responseStatus": 200}, {"response_status": "200 OK"},
                       {"status": 200, "contentType": "application/json"},
                       {"response": "HTTP 200，耗时 0.2 秒"}, {"elapsedSeconds": 0.2},
                       {"response": {"content-length": 12, "status": "200", "duration_s": 0.2}},
                       {"status": 200, "X-Request-Id": "abc", "响应时间": 0.2},
                       {"result": [{"headers": {"x-id": "101"}, "latencyMs": 75}]},
                       {"payload": {"note": "GET /orders/17 HTTP 200"}}, {"任意字段": "HTTP 200"},
                       {"请求": [{"响应状态码": 200}]}, {"data": [{"status": 200}]}, {"result": []},
                       {"status": 200, "connection": "keep-alive"}, {"response": "HTTP 200 OK, 0 bytes"},
                       {"body": {"bytes": 13, "transfer-encoding": "chunked"}},
                       {"response": {"status": 200, "sizeInBytes": 0}}, {"status": 200, "响应体长度": 0},
                       {"status": 204, "body": "empty"},
                       {"pending": None}, {"recipients": [""]}, {"recipients": [{}]}, {}):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "业务断言"):
                check_assertion(self.record(fields, "订单：已撤回"), "pass")

    def test_only_timing_or_header_changes_do_not_prove_a_business_failure(self):
        actual = {"recipients": ["101"], "durationSeconds": 0.2, "headers": {"X-Request-Id": "a"}}
        expected = dict(actual, durationSeconds=0.4, headers={"X-Request-Id": "b"})
        record = self.record({"response": actual})
        record["assertion"]["expected"] = {"response": expected}
        record["expected"] = json.dumps(record["assertion"]["expected"])
        with self.assertRaisesRegex(ValueError, "业务断言差异"):
            check_assertion(record, "fail")
        with self.assertRaisesRegex(ValueError, "所报结论"):
            check_assertion(record, "pass")
        expected["recipients"] = ["102"]
        record["expected"] = json.dumps(record["assertion"]["expected"])
        self.assertIn("101", check_assertion(record, "fail")["readback"])

    def test_transport_fields_need_a_distinct_business_outcome(self):
        for name, value in (("Retry-After", 30), ("Accept-Ranges", "bytes"), ("Content-Security-Policy", "none"),
                            ("Link", "next"), ("Allow", "POST"), ("Priority", 2), ("Warning", 199),
                            ("Unregistered-Extension", 17), ("Unregistered", "accepted")):
            with self.subTest(name=name):
                for data in ({name: value}, {"status": 200, name: value}, {"response": {name: value}}):
                    with self.assertRaisesRegex(ValueError, "业务断言"):
                        assertions["stated"](brief(data))
                    with self.assertRaisesRegex(ValueError, "业务回读"):
                        check_assertion(self.record(data), "pass")
                actual = {"amount": 200, name: value}
                expected = {"amount": 200, name: "changed"}
                record = self.record(actual)
                record.update(expected=json.dumps(expected))
                record["assertion"]["expected"] = expected
                with self.assertRaisesRegex(ValueError, "业务断言差异"):
                    check_assertion(record, "fail")
                expected["amount"] = 500
                record["expected"] = json.dumps(expected)
                self.assertEqual(json.loads(check_assertion(record, "fail")["actual"]), actual)

    def test_translated_transport_and_unknown_names_are_not_product_fields(self):
        metadata = ("HTTP状态", "HTTP 请求状态", "ＨＴＴＰ＿响应状态", "网络响应耗时", "response耗时ms", "接口响应码")
        for field in (*metadata, "自定义字段", "未知指标", "中文Extension", "μήνυμα", "标识符", "🟢次数"):
            with self.subTest(field=field):
                for data in ({field: 200}, {"响应": {field: 200}}, {"status": 200, field: 200}):
                    for text in (brief(data), json.dumps(data, ensure_ascii=False)):
                        with self.assertRaisesRegex(ValueError, "业务断言"):
                            assertions["stated"](text)
                    with self.assertRaisesRegex(ValueError, "业务回读"):
                        check_assertion(self.record(data), "pass")
                if field in metadata:
                    self.assertIsNone(assertions["business"]({"业务": {field: 200}}))
                expected = {"通知次数": 0, field: 200}
                actual = {"通知次数": 0, field: 500}
                with self.assertRaisesRegex(ValueError, "业务断言差异"):
                    check_assertion({**self.record(actual), **outcome(expected, actual)}, "fail")
                actual["通知次数"] = 1
                check_assertion({**self.record(actual), **outcome(expected, actual)}, "fail")
        for value in ("网络响应耗时 20 毫秒", "请求失败", "HTTP状态：200", "已上线"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_assertion(self.record({"状态": value}), "pass")
        for key in ("业务", "business"):
            data = {key: {"批次可用": False, "credit_total": 0, "可见用户": []}}
            self.assertEqual(assertions["business"](data), data)
            check_assertion(self.record(data, brief(data)), "pass")
        with self.assertRaisesRegex(ValueError, "响应"):
            check_assertion(dict(self.record({"金额": 0}), response="未知余额：99"), "pass")

    def test_explicit_business_object_preserves_custom_fields_and_types(self):
        for data in ({"business": {"eligibleForCredit": False, "creditsLeft": 0, "subscribers": []}},
                     {"业务": {"invoice": {"unitCost": 403, "reference": "200", "customer-tier": "gold"}}},
                     {"business": {"order": {"priority": 0, "amount": 0, "recipients": []}}},
                     {"业务": {"工单": {"priority": False}}}, {"business": {"customer": {"age": 0}}},
                     {"business": {"invoice": {"value": 0}}}, {"business": {"items": {"value": []}}},
                     {"amount": 200}, {"authorized": False}, {"recipients": []}, {"申请状态": "已撤回"}):
            with self.subTest(data=data):
                self.assertEqual(assertions["business"](data), data)
                self.assertEqual(json.loads(check_assertion(self.record(data), "pass")["actual"]), data)
        for data in ({"headers": {"business": {"amount": 200}}}, {"business": {"Retry-After": 2}},
                     {"business": {"order": {"responseHeaders": {"Priority": 2}}}},
                     {"业务": {"工单": {"httpStatus": 200, "exitCode": 0, "commandStatus": "ok"}}},
                     {"业务": {"工单": {"命令状态": "已完成", "state": "command succeeded"}}},
                     {"business": {"order": {"deploymentVersion": "v2", "deployStatus": "done"}}},
                     {"status": "HTTP 200 Mystery: abc"}, {"status": "Not Found"}, {"status": "已部署 v1"},
                     {"business": {"headers": {"amount": 400}}}, {"业务": {"status": 200}}, {"business": True}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check_assertion(self.record(data), "pass")
        record = self.record({"business": {"currency": "CNY"}})
        for response in ({"currency": "EUR"}, {"response": {"currency": "EUR"}}, {"business": {"currency": "EUR"}}):
            with self.subTest(response=response), self.assertRaisesRegex(ValueError, "响应"):
                check_assertion(dict(record, response=json.dumps(response)), "pass")
        check_assertion(dict(record, response='{"headers":{"currency":"EUR"}}'), "pass")

    def test_explicit_domain_state_distinguishes_null_empty_and_missing(self):
        for key in ("business", "业务"):
            def slot(value):
                return {key: {"active_ticket_id": value}}
            for data in (slot(None), slot(""), {key: {"rows": [{"备注": "", "id": None}], "history": [None, ""]}}):
                with self.subTest(data=data):
                    self.assertEqual(assertions["stated"](brief(data)), data)
                    self.assertEqual(assertions["business"](data), data)
                    record = dict(self.record(data), response=json.dumps(data))
                    self.assertEqual(json.loads(check_assertion(record, "pass")["readback"]), data)
            for value in ("", False, 0, "null", "T1"):
                record = {**self.record(slot(value)), **outcome(slot(None), slot(value))}
                check_assertion(record, "fail")
                with self.assertRaises(ValueError):
                    check_assertion(record, "pass")
            with self.assertRaises(ValueError):
                check_assertion(dict(self.record(slot(None)), response=json.dumps(slot(""))), "pass")
            missing = {key: {"count": 1}}
            with self.assertRaises(ValueError):
                check_assertion({**self.record(missing), **outcome({key: {"count": 1, "id": None}}, missing)}, "fail")

    def test_nullable_fields_do_not_authorize_empty_envelopes_or_transport(self):
        for value in (None, ""):
            for data in ({"business": value}, {"业务": {}}, {"note": value}, {"business": {"note": "  "}},
                         {"business": {"httpStatus": value}}, {"业务": {"退出码": value}},
                         {"business": {"headers": {"tag": value}}}, {"business": {"note": None}, "code": value},
                         {"business": {"note": "", "httpStatus": value}}, {"business": {"": value}},
                         {"response": {"data": value}}, {"headers": {"business": {"id": value}}},
                         {"count": 1, "headers": {"business": {"id": value}}}):
                with self.subTest(data=data):
                    with self.assertRaises(ValueError):
                        assertions["stated"](json.dumps(data))
                    with self.assertRaises(ValueError):
                        check_assertion(self.record(data), "pass")
        expected = {"business": {"note": None}, "httpStatus": 200}
        actual = dict(expected, httpStatus=403)
        with self.assertRaisesRegex(ValueError, "业务断言差异"):
            check_assertion({**self.record(actual), **outcome(expected, actual)}, "fail")

    def test_priority_changes_count_only_inside_a_business_object(self):
        expected = {"business": {"order": {"priority": 0}}, "headers": {"Priority": 1}}
        actual = {"business": {"order": {"priority": 0}}, "headers": {"Priority": 2}}
        with self.assertRaisesRegex(ValueError, "业务断言差异"):
            check_assertion({**self.record(actual), **outcome(expected, actual)}, "fail")
        actual["business"]["order"]["priority"] = 2
        record = {**self.record(actual), **outcome(expected, actual)}
        self.assertEqual(json.loads(check_assertion(record, "fail")["readback"]), actual)
        with self.assertRaisesRegex(ValueError, "所报结论"):
            check_assertion(record, "pass")

    def test_nested_fields_are_required_before_reporting_failure(self):
        def order(**fields):
            return {"business": {"order": fields}}

        expected = order(priority=0, enabled=False)
        for incomplete in (order(enabled=False), order(amount=0, enabled=False),
                           order(priority=0, enabled=False, amount=0)):
            for keys in (("actual",), ("readback",), ("actual", "readback")):
                with self.subTest(incomplete=incomplete, keys=keys):
                    record = self.record(expected)
                    for key in keys:
                        record["assertion"][key] = incomplete
                        record[key] = json.dumps(incomplete)
                    with self.assertRaisesRegex(ValueError, "缺少可核对的字段"):
                        check_assertion(record, "fail")
                    for key in keys:
                        record["assertion"][key] = expected
                        record[key] = json.dumps(expected)
                    check_assertion(record, "pass")

        for priority in (1, False, "0"):
            with self.subTest(priority=priority):
                actual = order(priority=priority, enabled=False)
                record = self.record(actual)
                record["assertion"]["expected"] = expected
                record["expected"] = json.dumps(expected)
                check_assertion(record, "fail")
                with self.assertRaisesRegex(ValueError, "所报结论"):
                    check_assertion(record, "pass")

    def test_nested_channel_subsets_preserve_typed_values(self):
        def order(**fields):
            return {"business": {"order": fields}}

        actual = order(priority=0, enabled=False, recipients=[], amounts=[0, 1])
        record = self.record(actual)
        record.update(write=json.dumps(order(priority=0)),
                      feedback=json.dumps(order(enabled=False)),
                      response=json.dumps(order(recipients=[])))
        check_assertion(record, "pass")

        for key in ("write", "feedback", "response"):
            for detail in (actual, order(priority=0), order(enabled=False),
                           order(recipients=[]), order(amounts=[0, 1])):
                with self.subTest(key=key, detail=detail):
                    check_assertion({**record, key: json.dumps(detail)}, "pass")
            for detail in (order(priority=False), order(enabled=0),
                           order(priority="0"), order(amount=0),
                           order(recipients=[0]), order(amounts=[False, 1]),
                           order(amounts=[0]), {"business": {"priority": 0}}):
                with self.subTest(key=key, detail=detail):
                    with self.assertRaisesRegex(ValueError, "与业务实况不一致"):
                        check_assertion({**record, key: json.dumps(detail)}, "pass")

    def test_object_lists_require_fields_but_allow_count_changes(self):
        def orders(items):
            return {"business": {"orders": items}}

        def specimen(expected, actual, readback):
            record = self.record(orders(actual))
            for key, items in (("expected", expected), ("readback", readback)):
                record["assertion"][key] = orders(items)
                record[key] = json.dumps(orders(items))
            return record

        first = {"order": {"priority": 0, "enabled": False}}
        missing = {"order": {"enabled": False}}
        replaced = {"order": {"amount": 0, "enabled": False}}
        changed = {"order": {"priority": False, "enabled": False}}
        for other in (missing, replaced):
            for rows in (([first], [other], [other]),
                         ([first], [first], [other]),
                         ([], [first], [other]),
                         ([first, first], [first, other], [first, other])):
                with self.subTest(rows=rows):
                    with self.assertRaisesRegex(ValueError, "缺少可核对的字段"):
                        check_assertion(specimen(*rows), "fail")

        for before, after in (([], [first]), ([first], []),
                              ([first], [first, first]),
                              ([first, first], [first]),
                              ([first], [changed])):
            with self.subTest(before=before, after=after):
                record = specimen(before, after, after)
                check_assertion(record, "fail")
                with self.assertRaisesRegex(ValueError, "所报结论"):
                    check_assertion(record, "pass")
        for items in ([], [first], [first, first]):
            check_assertion(specimen(items, items, items), "pass")

    def test_deployment_labels_never_supply_a_business_result(self):
        for label in ("已部署v1", "已部署 v1", "已部署。", "部署完成！", "已成功上线2.1", "已发布v1.5.10",
                      "deployed v2", "Successfully released version 2.1!", "deployment completed.",
                      "未部署v1", "尚未上线。", "还未部署", "尚未成功部署", "已部署ｖ１", "部署失败",
                      "not deployed", "undeployed", "deployment failed",
                      "已部署 v1，随后回滚", "deployed v1 but rolled back"):
            self.assertTrue(assertions["transport_only"](label), label)
            for data in ({"status": label}, {"业务": {"工单": [{"状态": label}]}},
                         {"business": {"order": {"state": label}}}):
                with self.subTest(data=data):
                    with self.assertRaisesRegex(ValueError, "业务断言"):
                        assertions["stated"](brief(data))
                    with self.assertRaisesRegex(ValueError, "业务回读"):
                        check_assertion(self.record(data), "pass")
        expected, actual = {"status": "已部署v1", "金额": 0}, {"status": "已部署v2", "金额": 0}
        with self.assertRaisesRegex(ValueError, "业务断言差异"):
            check_assertion({**self.record(actual), **outcome(expected, actual)}, "fail")

    def test_real_business_values_can_be_false_zero_or_empty(self):
        for fields, text in (({"count": 200}, "GET /list 返回 HTTP 200，列表有 200 条"),
                             ({"待处理": 0}, "GET /list 返回 HTTP 200，待处理 0 条"),
                             ({"canWithdraw": False}, "已审核，不能再撤回"),
                             ({"充电桩状态": "已连接"}, "HTTP 200 OK, Content-Length: 8 bytes，充电桩状态已连接"),
                             ({"status": "已撤回"}, "GET /orders/17，状态已撤回"),
                             ({"状态": "已撤回"}, "GET /orders/17返回状态为已撤回"),
                             ({"status": "withdrawn", "contentType": "application/json"},
                              "GET /list HTTP 200 Content-Type: application/json，状态为 withdrawn"),
                             ({"response": {"recipients": ["101"]}}, "HTTP 200，耗时 0.2 秒，收件人 101"),
                             ({"recipients": ["200"]}, '{"recipients":["200"]}'),
                             ({"inbox": {"recipients": []}}, "重新打开收件箱，无收件人")):
            with self.subTest(fields=fields):
                self.assertFalse(assertions["transport_only"](text))
                proof = check_assertion(self.record(fields, brief(fields)), "pass")
                self.assertEqual(json.loads(proof["readback"]), fields)

    def test_typed_oracle_and_each_channel_must_agree_even_when_all_three_assertions_match(self):
        record = {**self.record(DENIED), **outcome(DENIED), "response": "HTTP 403 Forbidden"}
        self.assertEqual(json.loads(check_assertion(record, "pass")["readback"]), DENIED)
        record["readback"] = json.dumps(DENIED, sort_keys=True)
        self.assertEqual(json.loads(check_assertion(record, "pass")["readback"]), DENIED)
        for change in ({"actual": "已撤回"}, {"readback": "列表显示撤回"}, {"write": "待审改撤回"},
                       {"feedback": "界面提示：已撤回"}, {"response": "业务结果：撤回成功"},
                       {"response": '{"写入":"待审改撤回","备注":null}'}, {"response": '{"写入":"待审改撤回"'},
                       {"response": '{"写入":"待审改撤回","写入":"无变更"}'},
                       {"write": "写入：待审改撤回"}, {"assertion": outcome(WITHDRAWN)["assertion"]},
                       {"actual": brief({**DENIED, "通知次数": False})}, {"expected": "拒绝"},
                       {"expected": brief(DENIED) + "；通知次数：0"}, {"actual": '{"通知次数":1,"通知次数":0}'},
                       {"environment": "测试桩"}, {"environment": "接口桩"}, {"environment": "本地打桩"},
                       {"environment": "桩数据"}, {"actual": "模拟拒绝"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_assertion({**record, **change}, "pass")
        for invalid in ("拒绝", "通知次数：NaN", "通知次数：Infinity", "状态：", "收件人：[", "状态：待审；状态：已撤回",
                        "HTTP 200 OK, 0 bytes", "Connection：keep-alive", '{"请求头":{"任意字段":"值"}}'):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "业务断言"):
                assertions["stated"](invalid)
        self.assertEqual(assertions["stated"]('账号："101"；收件人：[]；次数：0；允许：false'),
                         {"账号": "101", "收件人": [], "次数": 0, "允许": False})

    def test_escaped_json_and_quoted_fields_cannot_hide_a_stub_result(self):
        fields = {"环境": "测试桩"}
        for text in (json.dumps(fields), "环境：" + json.dumps(fields["环境"])):
            record = dict(self.record(fields), actual=text, expected=text, readback=text)
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "模拟"):
                check_assertion(record, "pass")
        with self.assertRaisesRegex(ValueError, "模拟"):
            assertions["check_real"]({"actual": json.dumps(fields)})
        assertions["check_real"]({"actual": json.dumps({"订单": "已撤回"})})


class RecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures["LifecycleTest"].prepare_fixtures(cls)

    def setUp(self):
        self.f = fixtures["LifecycleTest"]()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()

    def task(self):
        return self.f.model()["tasks"][0]

    def reject_report(self, stage, report, message=""):
        self.f.reject("dispatch", "T1", stage, "--round", self.f.round, "--action", "receipt",
                      "--request", "q" + str(self.f.n), data=report, message=message)

    def answer(self, stage, report):
        f = self.f
        pending = f.dispatch("T1", stage, action="receipt", data=report)
        f.receive(pending)
        self.assertEqual(f.dispatch("T1", stage, action="ack")["effect"], "advance")

    def test_observation_files_collect_and_stepwise_verify_same_originals(self):
        f = self.f
        f.params.update(scope=["界面", "服务端"], integration="required")
        f.target.update(scope=f.params["scope"])
        f.start_intent()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        for stage in ("integration", "test"):
            report = f.observations()
            opening = f.create("T1", stage, report)
            linked = deepcopy(report)
            refs = [{k: o[k] for k in ("source", "sha256")} for o in linked.pop("observations")]
            linked["observationFiles"] = refs
            executor = f.threads["t" + str(f.n)]
            executor["answer"]["report"] = linked
            self.reject_report(stage, dict(linked, observations=[]), "只能选")
            self.reject_report(stage, dict(linked, observationFiles=refs[:1] * 2), "重复")
            self.reject_report(stage, dict(linked, observationFiles=[dict(refs[0], sha256="0"*64)]), "变化")
            self.reject_report(stage, dict(linked, observationFiles=[dict(refs[0], source="../outside.json")]))
            self.reject_report(stage, dict(linked, observationFiles=[]), "缺少")
            self.reject_report(stage, dict(linked, observationFiles=[dict(refs[0], verdict="pass")]), "未知字段")
            self.reject_report(stage, report, "回执")
            if stage == "integration":
                self.answer(stage, linked)
                f.stage("post", PASS)
            else:
                self.assertTrue(opening["exploration"])
                with self.assertRaisesRegex(ValueError, "已有匹配"):
                    f.dispatch("T1", stage, action="stopped")
                self.assertEqual(f.dispatch("T1", stage, action="collect")["effect"], "advance")
                f.dispatch("T1", stage, action="collect")
                self.assertEqual(self.task()["rounds"][0]["reviews"][-1]["report"], report)
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "verified")
        path = f.root / refs[0]["source"]
        path.write_bytes(path.read_bytes() + b" ")
        self.assertIn("变化", f.cmd("resume", "T1")["gate"]["reason"])

    def test_test_requires_exploration_and_prescribed_case(self):
        f = self.f
        f.start_intent()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        report = f.observations()
        f.create("T1", "test", report)
        self.reject_report("test", {k: v for k, v in report.items() if k != "untested"}, "未测")
        obs = report["observations"][0]
        original = json.loads((f.root / obs["source"]).read_text())
        for edits, message in (({"exploratory": True}, "未覆盖"),
                               ({"exploratory": "true"}, "表外探索"), ({"exploration": ""}, "非空"),
                               ({"exploration": None}, "exploration")):
            body = {**original["observation"], **edits}
            if edits.get("exploration", "present") is None:
                del body["exploration"]
            ref = f.file("other.json", json.dumps(dict(original, observation=body)))
            self.reject_report("test", dict(report, observations=[{**body, **ref}]), message)
        self.answer("test", report)

    def test_resume_points_at_original_request_without_releasing_a_revoked_grant(self):
        f = self.f
        f.start_intent()
        f.plan_round()
        for stage, proof, field in (("develop", f.code(), "development"), ("test", f.observations(), "testing")):
            opened = f.create("T1", stage, proof, pending=True)
            request = opened["request"]["id"]
            thread = "t" + str(f.n)
            for state, label in (("pending", "待核实创建"), ("running", "执行中"), ("delivering", "待收讫")):
                before = f.snapshot()
                gate = f.cmd("resume", "T1")["gate"]
                self.assertEqual((gate[field], gate["inFlight"][0]["state"]), (label, state))
                self.assertIn(request, gate["next"])
                self.assertEqual(before, f.snapshot())
                if state == "pending":
                    f.dispatch("T1", stage, action="created", more=("--thread", thread))
                if state == "running":
                    with unittest.mock.patch.dict(f.auth, clear=True):
                        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "paused")
                    f.dispatch("T1", stage, action="receipt", data=proof)
            f.dispatch("T1", stage, action="ack")
            if stage == "develop":
                f.stage("pre", PASS)
        self.assertNotIn("inFlight", f.cmd("resume", "T1")["gate"])

    def test_stopped_execution_does_not_invite_a_duplicate_run(self):
        f = self.f
        f.start_intent()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        opened = f.create("T1", "test", f.observations())
        executor = f.threads["t" + str(f.n)]
        executor.pop("answer")
        executor["status"] = "cancelled"
        f.dispatch("T1", "test", action="stopped")
        gate = f.cmd("resume", "T1")["gate"]
        self.assertEqual((gate["status"], gate["testing"]), ("paused", "已停止"))
        self.assertIn(opened["request"]["id"], gate["reason"])
        self.assertIn("另开轮次", gate["next"])

    def test_changed_dependency_after_interrupted_repair(self):
        check_repair_orders(self, takeover=False, stopped=True, swap=True)

    def test_changed_dependency_after_completed_handover(self):
        check_repair_orders(self, takeover=True, stopped=False, swap=True)

    def test_changed_dependency_after_interrupted_handover(self):
        check_repair_orders(self, takeover=True, stopped=True, swap=True)

    def test_unchanged_dependency_after_interrupted_handover(self):
        check_repair_orders(self, takeover=True, stopped=True, swap=False)

    def test_previous_draft_stays_invalid_after_interruption_and_dependency_change(self):
        check_repair_orders(self, takeover=True, stopped=True, swap=True, old_draft=True)

    def test_previous_draft_stays_invalid_after_interruption_without_dependency_change(self):
        check_repair_orders(self, takeover=True, stopped=True, swap=False, old_draft=True)

    def test_previous_draft_stays_invalid_after_completion_without_dependency_change(self):
        check_repair_orders(self, takeover=True, stopped=False, swap=False, old_draft=True)

    def test_cases_must_match_actual_designer_and_both_receipts(self):
        f = self.f
        f.use_prefix(type(f).start)
        f.cmd("prepare", "T1", "--round", 1, data=f.params)
        f.stage("design", f.design)
        designer = "t" + str(f.n)
        f.threads["another"] = {**f.threads[designer], "thread": "another"}
        args = ("dispatch", "T1", "cases", "--round", 1, "--request", "bad", "--action", "open")
        f.reject(*args, message="发起人")
        f.reject(*args, "--owner", "another", "--owner-role", "lw-test-designer", message="实际交付人")
        f.reject(*args, "--owner", designer, "--owner-role", "lw-pm", message="发起人")
        f.create("T1", "cases", PASS)
        pending = f.dispatch("T1", "cases", action="receipt", data=PASS)
        first = f.dispatch("T1", "cases", action="ack")
        self.assertEqual(first["targets"], [designer])
        inspect = ("dispatch", "T1", "cases", "--round", 1, "--request", pending["request"]["id"],
                   "--action", "inspect")
        wrong = json.dumps({**json.loads(pending["ack"]), "received": "b" * 64})
        f.receive({**pending, "ack": wrong})
        f.reject(*inspect, message="收讫指纹不符")
        f.events[designer].clear()
        f.receive({**pending, "ack": pending["ack"].replace("received", "other")})
        self.assertEqual(f.dispatch("T1", "cases", action="inspect")["targets"], [designer])
        f.receive(pending)
        (turn, valid), (earlier, unrelated) = f.events[designer]
        self.assertNotEqual(turn, earlier)
        self.assertNotEqual(valid["id"], unrelated["id"])
        for other in (dict(valid, text=wrong), dict(valid, text=valid["text"] + " "), dict(valid, id="other")):
            f.summaries[designer] = [(turn, other)]
            f.reject(*inspect, message="原件冲突")
        f.summaries[designer] = [("other", dict(valid, id="wrong", text=wrong))]
        f.reject(*inspect, message="收讫指纹不符")
        different = {**f.threads[designer]["answer"], "round": 2}
        f.summaries[designer] = [("revision", dict(valid, id="changed", text=json.dumps(different)))]
        f.reject(*inspect, message="原件冲突")
        original = f.threads[designer].pop("answer")
        copy = dict(valid, id="copy", text=f.tools["life"]["canonical"](original))
        f.summaries[designer] = [("revision", copy)]
        f.reject(*inspect, message="回执失效")
        f.threads[designer]["answer"] = original
        f.summaries[designer].clear()
        self.assertEqual(f.dispatch("T1", "cases", action="inspect")["effect"], "advance")
        self.assertEqual(f.dispatch("T1", "cases", action="ack")["effect"], "ignore")
        rd = self.task()["rounds"][0]
        self.assertEqual([r["stage"] for r in rd["reviews"]], ["design", "cases"])
        self.assertEqual(f.events[designer].pop(0)[1]["text"], pending["ack"])
        f.reject("approve", "T1", "cases", "--round", 1, "--preview", message="收讫")

    def test_successor_recovers_unrecorded_owner_ack_before_relay(self):
        f = self.f
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        f.create("T1", "requirements", DUAL)
        pending = f.dispatch("T1", "requirements", action="receipt", data=DUAL)
        f.receive(pending)
        f.host["main_thread"] = lambda project: "next-main"
        recovered = f.dispatch("T1", "requirements", action="inspect")
        self.assertEqual(recovered["targets"], ["next-main"])
        self.assertEqual(set(recovered["request"]["acks"]), {"pm"})
        before = f.snapshot()
        self.assertEqual(f.dispatch("T1", "requirements", action="inspect"), recovered)
        self.assertEqual(f.snapshot(), before)
        self.assertEqual(f.dispatch("T1", "requirements", action="ack")["effect"], "advance")
        self.assertEqual(f.dispatch("T1", "requirements", action="inspect")["effect"], "ignore")

    def test_unloaded_request_requires_terminal_native_creation_and_no_answer(self):
        f = self.f
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        opened = f.dispatch("T1", "requirements")
        self.assertEqual(opened["taskName"], "lw_" + fixtures["sha"](opened["marker"])[:16])
        f.threads["cancelled"] = dict(thread="cancelled", parent="pm", status="unknown",
                                      role="lw-pm-review", isolation="fork_turns=none", created=f.creation(opened))
        def unloaded(project, thread, **opts):
            child = f.child(project, thread, **opts)
            answers = child.pop("answers")
            child["unloaded"] = dict(turn="turn", marked=True, failedCommand=None)
            if answers:
                child["unloaded"]["answers"] = answers
            return child

        f.host["require_unloaded"] = unloaded
        command = ("dispatch", "T1", "requirements", "--round", 1)
        stopped = (*command, "--request", "q0", "--action", "stopped")
        f.reject(*stopped)
        f.reject(*stopped, "--thread", "foreign")
        f.reject(*stopped, "--thread", "cancelled", message="终态不明")
        f.threads["cancelled"]["status"] = "cancelled"
        f.events["cancelled"] = [("turn", {"type": "agentMessage", "phase": "final_answer",
                                            "text": json.dumps({**opened["template"], "report": DUAL})})]
        f.reject(*stopped, "--thread", "cancelled", message="已有匹配")
        f.events["cancelled"].clear()
        saved = f.cmd(*stopped, "--thread", "cancelled")
        self.assertTrue(saved["request"]["terminal"]["unloaded"])
        self.assertNotIn("executor", saved["request"])
        self.assertEqual(f.dispatch("T1", "requirements", action="receipt", data=DUAL)["effect"], "ignore")
        retry = (*command, "--request", "new", "--action", "retry", "--previous", "q0", "--progress", "spec.md")
        f.threads["cancelled"]["status"] = "active"
        f.reject(*retry)
        f.threads["cancelled"]["status"] = "cancelled"
        replacement = f.cmd(*retry)
        self.assertEqual(replacement["effect"], "create")
        self.assertNotEqual(opened["taskName"], replacement["taskName"])
        self.assertEqual(replacement["taskName"], "lw_" + fixtures["sha"](replacement["marker"])[:16])
        self.assertEqual(f.cmd(*retry)["effect"], "lookup")
        self.assertFalse(self.task()["drafts"][0]["reviews"])
        f.events["cancelled"].append(("turn", dict(type="agentMessage", phase="final_answer", id="late",
                                                    text=json.dumps(dict(opened["template"], report=DUAL)))))
        f.threads["fresh"] = dict(thread="fresh", parent="main", role="lw-pm-review", status="completed",
                                  created=f.creation(replacement), isolation="fork_turns=none",
                                  answer=dict(replacement["template"], report=DUAL))
        self.assertEqual(f.cmd(*retry)["effect"], "lookup")
        new = (*command, "--request", "new")
        self.assertEqual(f.cmd(*new, "--action", "created", "--thread", "fresh")["effect"], "lookup")
        self.assertEqual(f.dispatch("T1", "requirements", action="receipt", data=DUAL)["effect"], "ignore")
        f.receive(f.cmd(*new, "--action", "receipt", data=DUAL))
        self.assertEqual(f.cmd(*new, "--action", "ack")["effect"], "advance")
        self.assertEqual(f.cmd(*new, "--action", "ack")["effect"], "ignore")
        self.assertEqual([r["request"] for r in self.task()["drafts"][0]["reviews"]], ["new"])

    def test_review_retry_pins_originals_and_only_receives_the_successor_after_a_late_page(self):
        f = self.f
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        opened = f.create("T1", "requirements", DUAL)
        child = f.threads["t1"]
        answer = child.pop("answer")
        wrong = dict(type="agentMessage", phase="final_answer", id="draft",
                     text=json.dumps(dict(answer, version="0" * 64)))
        late = dict(wrong, id="late", text=json.dumps(answer))
        f.events["t1"] = [("out", wrong)]

        def terminal(project, thread, **opts):
            proof = f.child(project, thread, **opts)
            with f.session(project) as call:
                anchor = f.host["_latest_turn"](call, thread, "终态不明")
                rows = f.host["_final_answers"](call, thread, anchor, "两处原件冲突")
            proof["answers"] = [item["text"] for _, item in rows.values() if item]
            return proof

        f.host["require_terminal"] = terminal
        old = opened["request"]["id"]
        saved = f.dispatch("T1", "requirements", action="stopped")["request"]
        command = ("dispatch", "T1", "requirements", "--round", 1, "--request", "new")
        retry = (*command, "--action", "retry", "--previous", old, "--progress", "spec.md")
        f.summaries["t1"] = [("later", late)]
        f.reject(*retry, message="已有匹配")
        f.summaries["t1"].clear()
        f.host["main_thread"] = lambda project: "next-main"
        new = f.cmd(*retry)
        self.assertEqual(new["effect"], "create")
        f.threads["fresh"] = dict(thread="fresh", parent="next-main", role="lw-pm-review", status="completed",
                                  created=f.creation(new), isolation="fork_turns=none",
                                  answer=dict(new["template"], report=DUAL))
        created = (*command, "--action", "created", "--thread", "fresh")
        # One turn per page. Keep the original wrong version visible on the first page.
        f.summaries["t1"].append(("later", late))
        child["status"] = "cancelled"
        f.reject(*created, message="原请求状态已变化")
        child["status"] = "completed"
        child["parent"] = "next-main"
        f.reject(*created, message="未知独立会话")
        child["parent"] = "pm"
        f.events["t1"].clear()
        f.reject(*created, message="回执已变化")
        f.events["t1"] = [("out", wrong), ("later", dict(late, text="{}"))]
        f.reject(*created, message="两处原件冲突")
        f.events["t1"].pop()
        self.assertEqual(f.cmd(*retry)["effect"], "lookup")
        self.assertEqual(f.cmd(*created)["effect"], "lookup")
        f.events["t1"].append(("later", late))
        f.summaries["t1"].clear()
        self.assertEqual(f.cmd(*created)["effect"], "lookup")
        self.assertEqual(f.dispatch("T1", "requirements", action="receipt", data=DUAL)["effect"], "ignore")
        f.receive(f.cmd(*command, "--action", "receipt", data=DUAL))
        self.assertEqual(f.cmd(*command, "--action", "ack")["effect"], "advance")
        self.assertEqual(f.cmd(*command, "--action", "ack")["effect"], "ignore")
        task = self.task()
        self.assertEqual(task["dispatches"][old], dict(saved, next="new"))
        self.assertEqual([r["request"] for r in task["drafts"][0]["reviews"]], ["new"])
        self.assertEqual(set(task["dispatches"]["new"]["acks"]), {"pm", "next-main"})

    def test_retry_keeps_the_original_proxy_proof_through_interrupted_delivery(self):
        f = self.f
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        first = f.dispatch("T1", "requirements")
        failed = dict(type="collabAgentToolCall", id="failed", tool="spawnAgent", senderThreadId="pm",
                      prompt=first["marker"], status="failed", receiverThreadIds=[], agentsStates={})
        f.events["pm"] = [("first", failed)]
        f.dispatch("T1", "requirements", action="uncreated")
        proxy = f.dispatch("T1", "requirements", action="proxy")
        f.threads["old"] = dict(thread="old", parent="main", role="lw-pm-review", status="completed",
                                created=f.creation(proxy), isolation="fork_turns=none")
        f.dispatch("T1", "requirements", action="created", more=("--thread", "old"))
        wrong = dict(type="agentMessage", phase="final_answer", id="draft",
                     text=json.dumps(dict(proxy["template"], version="0" * 64, report=DUAL)))
        f.events["old"] = [("out", wrong)]
        f.dispatch("T1", "requirements", action="stopped")
        base = ("dispatch", "T1", "requirements", "--round", 1, "--request")
        current = (*base, "new", "--action")
        retry = (*current, "retry", "--previous", "q0", "--progress", "spec.md")
        new = f.cmd(*retry)
        f.threads["fresh"] = dict(f.threads["old"], thread="fresh", created=f.creation(new),
                                  answer=dict(new["template"], report=DUAL))
        same = dict(type="subAgentActivity", id="start", kind="started", agentThreadId="another",
                    agentPath="/root/pm/" + first["taskName"])
        other = dict(same, agentPath="/root/pm/lw_" + "0" * 16)
        created = (*current, "created", "--thread", "fresh")
        for operation, data in ((created, None), ((*current, "receipt"), DUAL), ((*current, "ack"), None)):
            f.summaries["pm"] = [("late", same)]
            f.reject(*operation, data=data, message="启动事件")
            f.summaries["pm"] = [("late", other)]
            pending = f.cmd(*operation, data=data)
        self.assertEqual(pending["targets"], ["pm"])
        f.receive(pending)  # PM acknowledged in Desktop, but the write was interrupted.
        opens = [(*base, key, "--action", "open", "--owner", "pm", "--owner-role", "lw-pm")
                 for key in ("q0", "new", "alias")]
        for command in (*opens, retry, (*current, "inspect"), (*current, "ack")):
            with self.subTest(command=command):
                f.summaries["pm"] = [("late", same)]
                f.reject(*command, message="启动事件")
                f.summaries["pm"] = [("late", other)]
                f.events["old"].clear()
                f.reject(*command, message="回执已变化")
                f.events["old"] = [("out", wrong)]
                f.threads["old"]["status"] = "cancelled"
                f.reject(*command, message="原请求状态已变化")
                f.threads["old"]["status"] = "completed"
        f.summaries["old"] = [("late", dict(wrong, id="late", text=json.dumps(dict(proxy["template"], report=DUAL))))]
        self.assertEqual(f.cmd(*opens[0])["effect"], "advance")
        for command in (*opens, (*current, "inspect"), (*current, "ack")):
            self.assertEqual(f.cmd(*command)["effect"], "ignore")
        self.assertEqual([r["request"] for r in self.task()["drafts"][0]["reviews"]], ["new"])
        self.assertEqual(set(self.task()["dispatches"]["new"]["acks"]), {"pm", "main"})
        # Reusing the completed review must still corroborate the PM's
        # failed direct attempt, including on a new main thread.
        f.host["main_thread"] = lambda project: "next-main"
        prepare = ("prepare", "T1", "--round", 1)
        f.summaries["pm"] = [("late", same)]
        gate = f.cmd("resume", "T1")["gate"]
        self.assertEqual(gate["status"], "paused")
        self.assertIn("启动事件", gate["reason"])
        f.reject(*prepare, data=f.params, message="启动事件")
        f.summaries["pm"] = [("late", other)]
        original = f.events["pm"].pop(0)
        f.reject(*prepare, data=f.params, message="收讫")
        f.events["pm"].insert(0, original)
        f.cmd(*prepare, data=f.params)
        self.assertEqual([r["request"] for r in self.task()["drafts"][0]["reviews"]], ["new"])

    def test_replacement_rechecks_proxy_restriction_and_failed_creation(self):
        f = self.f
        f.add(req=None)
        f.cmd("draft", "T1", "--revision", 0, data=f.target)
        old = ("dispatch", "T1", "requirements", "--round", 1, "--request", "q0",
               "--owner", "pm", "--owner-role", "lw-pm", "--action")
        preview = f.cmd(*old, "open", "--preview")["selected"]["request"]
        refusal = json.loads(f.tools["life"]["dispatcher"]()["refusal"](preview))
        f.threads["pm"].update(status="completed", answer=refusal)
        first = f.cmd(*old, "proxy-open")
        failed = dict(type="collabAgentToolCall", id="failed", tool="spawnAgent", senderThreadId="main",
                      prompt=first["marker"], status="failed", receiverThreadIds=[], agentsStates={})
        f.events["main"] = [("attempt", failed)]
        f.dispatch("T1", "requirements", action="uncreated")
        new = f.dispatch("T1", "requirements", action="retry", request="new",
                         more=("--previous", "q0", "--progress", "spec.md"))
        self.assertEqual(new["request"]["replaces"], "q0")
        inspect = ("dispatch", "T1", "requirements", "--round", 1, "--request", "new", "--action", "inspect")
        refusal["delegation"] = "available"
        f.reject(*inspect, message="回执失效")
        f.reject(*old, "open", message="回执失效")
        refusal["delegation"] = "unavailable"
        failed["status"] = "inProgress"
        f.reject(*old, "proxy-open", message="未确定失败")
        failed["status"] = "failed"
        self.assertEqual(f.cmd(*old, "proxy-open")["effect"], "lookup")
        f.threads["fresh"] = dict(thread="fresh", parent="main", role="lw-pm-review", status="completed",
                                  created=f.creation(new), isolation="fork_turns=none",
                                  answer=dict(new["template"], report=DUAL))
        current = inspect[:-1]
        f.cmd(*current, "created", "--thread", "fresh")
        f.receive(f.cmd(*current, "receipt", data=DUAL))
        self.assertEqual(f.cmd(*current, "ack")["effect"], "advance")
        prepare = ("prepare", "T1", "--round", 1)
        refusal["delegation"] = "available"
        f.reject(*prepare, data=f.params, message="回执失效")
        refusal["delegation"] = "unavailable"
        failed["status"] = "inProgress"
        f.reject(*prepare, data=f.params, message="未确定失败")
        failed["status"] = "failed"
        f.cmd(*prepare, data=f.params)

    def test_reopening_old_cases_request_delivers_only_to_the_bound_round(self):
        f = self.f
        f.use_prefix(type(f).start)
        f.cmd("prepare", "T1", "--round", 1, data=f.params)
        f.stage("design", f.design)
        design = self.task()["rounds"][0]["reviews"][0]["request"]
        opened = f.create("T1", "cases", PASS)
        old = opened["request"]["id"]
        f.threads["t" + str(f.n)].pop("answer")
        f.dispatch("T1", "cases", action="stopped")
        new = f.dispatch("T1", "cases", action="retry", request="new",
                         more=("--previous", old, "--progress", "spec.md"))
        f.threads["fresh"] = dict(thread="fresh", parent="main", role="lw-tester", status="completed",
                                  created=f.creation(new), isolation="fork_turns=none",
                                  answer=dict(new["template"], report=PASS))
        f.dispatch("T1", "cases", action="created", request="new", more=("--thread", "fresh"))
        f.dispatch("T1", "cases", action="receipt", request="new", data=PASS)
        f.receive(f.dispatch("T1", "cases", action="ack", request="new"))
        before = f.snapshot()
        f.file("cases.md", "换版")
        with self.assertRaises(ValueError):
            f.dispatch("T1", "cases", request=old)
        self.assertEqual(f.snapshot(), before)
        f.file("cases.md", "测试申请人撤回")
        self.assertEqual(f.dispatch("T1", "cases", request=old)["effect"], "advance")
        self.assertEqual(f.dispatch("T1", "cases", request=old)["effect"], "ignore")
        self.assertEqual([(r["stage"], r["request"]) for r in self.task()["rounds"][0]["reviews"]],
                         [("design", design), ("cases", "new")])

    def test_capability_restored_after_main_creation_failure(self):
        f = self.f
        f.use_prefix(type(f).start)
        f.cmd("prepare", "T1", "--round", 1, data=f.params)
        opened = f.dispatch("T1", "plan", request="old")
        failure = {"type": "collabAgentToolCall", "tool": "spawnAgent", "senderThreadId": "main",
                   "prompt": opened["marker"], "id": "x", "status": "failed", "agentsStates": {},
                   "receiverThreadIds": []}
        f.events["main"] = [("turn", failure)]
        self.assertEqual(f.dispatch("T1", "plan", request="old", action="uncreated")["effect"], "blocked")
        retry = ("dispatch", "T1", "plan", "--round", 1, "--action", "retry", "--request", "new",
                 "--previous", "old", "--progress", "spec.md")
        failure["status"] = "inProgress"
        f.reject(*retry, message="未确定失败")
        failure["status"] = "failed"
        replacement = f.cmd(*retry)
        self.assertEqual(replacement["effect"], "create")
        self.assertEqual(f.cmd(*retry)["effect"], "lookup")
        f.threads["worker"] = dict(thread="worker", parent="main", status="completed", role="lw-developer",
                                   isolation="fork_turns=none", created=f.creation(replacement),
                                   answer={**replacement["template"], "report": f.plan})
        f.dispatch("T1", "plan", request="new", action="created", more=("--thread", "worker"))
        f.dispatch("T1", "plan", request="new", action="receipt", data=f.plan)
        self.assertEqual(f.dispatch("T1", "plan", request="new", action="ack")["effect"], "advance")
        self.assertEqual(len(self.task()["rounds"][0]["reviews"]), 1)

    def test_replay_of_old_evidence_or_metadata_only_never_proves_new_candidate(self):
        f = self.f
        f.use_prefix(type(f).delivered_prefix)
        old = self.task()["rounds"][0]["reviews"][-1]["report"]
        f.round = 2
        f.plan_round()
        f.stage("develop", f.code(value="revised"))
        f.stage("pre", PASS)
        report = f.observations()
        opened = f.create("T1", "test", report)
        self.reject_report("test", old, "实测原件")
        obs = report["observations"][0]
        original = json.loads((f.root / obs["source"]).read_text(encoding="utf-8"))
        self.assertEqual(original["candidateKey"], opened["candidateKey"])
        for change in ({"candidateKey": "0" * 64}, {"stage": "integration"}, {"baseline": ["pc@other"]},
                       {"dispatch": "old"}, {"round": 1}, {"task": "T2"}, {"candidate": "1"}):
            other = deepcopy(report)
            other["observations"][0].update(f.file("other.json", json.dumps({**original, **change})))
            self.reject_report("test", other, "实测原件")
        for change in ({"at": old["observations"][0]["at"]}, {"at": "2099-01-01T00:00:00+00:00"},
                       {"readback": "GET"}, {"assertion": {k: {"exitCode": 0} for k in obs["assertion"]}},
                       {"readback": "GET /orders/17 HTTP 200",
                        "assertion": {k: {"response": "HTTP 200"} for k in obs["assertion"]}},
                       {"readback": "GET /list 返回 HTTP 200",
                        "assertion": {k: {"responseStatus": 200} for k in obs["assertion"]}},
                       {"readback": "GET /orders/17 HTTP 200，耗时 0.2 秒",
                        "assertion": {k: {"response": "HTTP 200，耗时 0.2 秒"} for k in obs["assertion"]}},
                       {"readback": "GET /list 返回 HTTP 200 Content-Type: application/json",
                        "assertion": {k: {"status": 200, "contentType": "application/json"} for k in obs["assertion"]}},
                       {"assertion": {**obs["assertion"], "readback": {"status": "approved"}}}):
            other = deepcopy(report)
            changed = other["observations"][0]
            changed.update(change)
            changed.update(f.file("other.json", json.dumps({**original, "observation": {
                **original["observation"], **change}})))
            self.reject_report("test", other, "实测时间|业务|所报结论")
        self.answer("test", report)
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "verified")
        f.file(obs["source"], "{}")
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "paused")

    def test_first_run_must_use_the_approved_cross_store_denial(self):
        f = self.f
        f.use_prefix(type(f).start)
        f.cmd("prepare", "T1", "--round", 1, data=f.params)
        f.stage("plan", f.plan)
        case = {**CASE, "precondition": "他店待审单", "steps": "跨店确认撤回", "expected": brief(DENIED)}
        design = {**f.design, "cases": [case]}
        f.create("T1", "design", design)
        for text in ("跨店撤回应拒绝", '{"response":"HTTP 200 OK, 0 bytes"}', "通知次数：0；通知次数：1"):
            self.reject_report("design", {**design, "cases": [{**case, "expected": text}]}, "业务断言")
        self.answer("design", design)
        f.stage("cases", PASS)
        f.approved("approve", "T1", "both", "--round", 1)
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        report = f.observations()
        obs = report["observations"][0]
        obs.update(input="跨店撤回", **outcome(DENIED))
        row = f.create("T1", "test", report)
        task = self.task()
        document = f.tools["life"]["dispatcher"]()["observation_document"]
        for edit in (outcome(WITHDRAWN), {**outcome(WITHDRAWN), "expected": case["expected"]},
                     {"write": "待审改撤回", "feedback": "列表显示撤回"}, {"readback": "通知次数：1"}):
            substitute = {**obs, **edit}
            payload = document(task, task["rounds"][0], row["template"], substitute)
            substitute.update(f.file("wrong.json", json.dumps(payload)))
            self.reject_report("test", {**report, "observations": [substitute]}, "业务")
            self.assertNotIn("delivery", self.task()["rounds"][0])
        self.answer("test", report)
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_milestones_must_prove_this_candidate_and_time_independently_of_test(self):
        f = self.f
        f.start(req=None)
        f.plan_round()
        f.stage("develop", f.code(value="v1"))
        f.stage("pre", PASS)
        deployment = dict(kind="deployment", environment="隔离发布", actual="已部署 v1", verdict="pass")
        f.stage("test", {**f.observations(), "milestones": [deployment]})
        self.assertEqual(f.cmd("resume", "T1")["status"]["deployment"], "已通过")
        # A deployment after development and before test dispatch is still current.
        model = f.model()
        task = model["tasks"][0]
        rd = task["rounds"][0]
        test = rd["reviews"][-1]
        tools = f.tools["life"]["dispatcher"]()
        before_test = {**deployment, "at": f.tools["life"]["latest"](rd["reviews"], "pre")["recordedAt"]}
        tools["milestone_proof"](task, rd, test, before_test,
                                 tools["milestone_document"](task, rd, test, before_test))
        for change in (dict(environment="mock", actual="模拟部署"), dict(environment="测试桩"),
                       dict(actual="HTTP 200 OK, 0 bytes"), dict(actual="本地模拟部署"), dict(mode="dry-run")):
            simulated = {**before_test, **change}
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "模拟"):
                tools["milestone_proof"](task, rd, test, simulated,
                                         tools["milestone_document"](task, rd, test, simulated))
        test["report"]["milestones"][0].pop("candidateKey")
        self.assertEqual(f.tools["life"]["summary"](model, task)["deployment"], "待复验")
        f.round = 2
        f.plan_round()
        f.stage("develop", f.code(value="v2"))
        f.stage("pre", PASS)
        milestone = dict(kind="acceptance", environment="业务验收", actual="金额不符", verdict="fail")
        report = {**f.observations(), "milestones": [milestone]}
        opened = f.create("T1", "test", report)
        self.assertNotEqual(deployment["candidateKey"], opened["candidateKey"])
        self.reject_report("test", {**report, "milestones": [deployment]}, "候选")
        renamed = {**deployment, "candidateKey": opened["candidateKey"]}
        self.reject_report("test", {**report, "milestones": [renamed]}, "实测原件")
        old_log = {**renamed, "at": "2025-01-01T00:00:00Z", **f.file("deploy.log", "2025 年部署记录")}
        self.reject_report("test", {**report, "milestones": [old_log]}, "实测原件")
        original = json.loads((f.root / milestone["source"]).read_text(encoding="utf-8"))
        for change in ({"candidate": "v1"}, {"candidateKey": deployment["candidateKey"]}, {"round": 1},
                       {"task": "T2"}, {"dispatch": "old"}, {"stage": "integration"}, {"baseline": []}):
            bad = {**milestone, **f.file("other.json", json.dumps({**original, **change}))}
            self.reject_report("test", {**report, "milestones": [bad]}, "实测原件")
        for at in (deployment["at"], "2099-01-01T00:00:00Z"):
            wrong_time = {**original, "milestone": {**original["milestone"], "at": at}}
            bad = {**milestone, "at": at, **f.file("other.json", json.dumps(wrong_time))}
            self.reject_report("test", {**report, "milestones": [bad]}, "验收时间")
        self.answer("test", report)
        status = f.cmd("resume", "T1")["status"]
        self.assertEqual((status["testing"], status["deployment"], status["acceptance"]),
                         ("已通过", "未记录", "未通过"))
        f.file(milestone["source"], "{}")
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "paused")

    def test_deployment_pass_needs_an_affirmative_fact_in_its_own_original(self):
        f = self.f
        f.use_prefix(type(f).review_prefix)
        f.stage("pre", PASS)
        deployment = dict(kind="deployment", environment="隔离发布", actual="已部署 v1", verdict="pass")
        acceptance = dict(kind="acceptance", environment="业务验收", actual=CASE["expected"], verdict="pass")
        report = {**f.observations(), "milestones": [deployment, acceptance]}
        f.create("T1", "test", report)
        original = json.loads((f.root / deployment["source"]).read_bytes())
        for value in ("未部署", "部署失败", "没有上线", "尚未发布", "待部署", "未部署成功", "准备发布",
                      "已部署 v1，随后回滚", "not deployed", "deployment failed", "deployed v1 but rolled back",
                      "OK", "已通过", "HTTP 200", CASE["expected"]):
            with self.subTest(value=value):
                changed = dict(original, milestone=dict(original["milestone"], actual=value))
                bad = dict(deployment, actual=value, **f.file("other-deployment.json", json.dumps(changed)))
                self.reject_report("test", {**report, "milestones": [bad, acceptance]}, "部署通过")
        self.answer("test", report)
        status = f.cmd("resume", "T1")["gate"]
        self.assertEqual((status["testing"], status["deployment"], status["acceptance"]), ("已通过",) * 3)
        prior = f.model()
        task = prior["tasks"][0]
        row = task["rounds"][0]["reviews"][-1]["report"]["milestones"][0]
        for actual, verdict, expected in (("已部署", "pass", "已通过"), ("上线成功", "pass", "已通过"),
                                          ("已部署v1", "pass", "已通过"), ("已成功上线2.1！", "pass", "已通过"),
                                          ("Successfully released version 2.1!", "pass", "已通过"),
                                          ("部署成功", "pass", "已通过"), ("deployed release 1.2.1", "pass", "已通过"),
                                          ("部署失败", "fail", "未通过"), ("未部署", "pass", "待复验"),
                                          ("已部署", "fail", "待复验")):
            with self.subTest(actual=actual, verdict=verdict):
                row.update(actual=actual, verdict=verdict)
                summary = f.tools["life"]["summary"](prior, task)
                self.assertEqual((summary["deployment"], summary["acceptance"]), (expected, "已通过"))

    def test_acceptance_needs_approved_business_values_in_its_own_original(self):
        f = self.f
        f.use_prefix(type(f).review_prefix)
        f.stage("pre", PASS)
        milestone = dict(kind="acceptance", environment="隔离发布", actual=brief(WITHDRAWN), verdict="pass")
        report = {**f.observations(), "milestones": [milestone]}
        f.create("T1", "test", report)
        original = json.loads((f.root / milestone["source"]).read_text())
        for value in ("已部署 v1", "发布成功", "deployed release 1.2.1", "请求成功", "HTTP 200", "业务验收通过",
                      '{"status":200,"Retry-After":30}', "部署状态：已上线", "申请状态：已撤回", brief(DENIED),
                      brief(dict(WITHDRAWN, 通知次数=True))):
            with self.subTest(actual=value):
                bad = dict(milestone, actual=value)
                document = dict(original, milestone=dict(original["milestone"], actual=value))
                bad.update(f.file("other-acceptance.json", json.dumps(document)))
                self.reject_report("test", {**report, "milestones": [bad]}, "业务验收")
        self.answer("test", report)
        status = f.cmd("resume", "T1")["status"]
        self.assertEqual((status["testing"], status["deployment"], status["acceptance"]), ("已通过", "未记录", "已通过"))
        prior = f.model()
        task = prior["tasks"][0]
        task["rounds"][0]["reviews"][-1]["report"]["milestones"][0]["actual"] = "已部署 v1"
        self.assertEqual(f.tools["life"]["summary"](prior, task)["acceptance"], "待复验")

    def test_acceptance_covers_every_applicable_case_and_endpoint(self):
        f = self.f
        f.params.update(scope=["PC", "手机"], integration="required")
        f.target.update(scope=f.params["scope"], acceptance=[CASE["rule"], "跨店限制"],
                        acceptanceScope={"跨店限制": ["手机"]})
        f.design["cases"].append(dict(CASE, id="C2", rule="跨店限制", expected=brief(DENIED)))
        f.start()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        pairs = [dict(case="C1", scope=target, actual=WITHDRAWN) for target in f.params["scope"]]
        pairs.append(dict(case="C2", scope="手机", actual=DENIED))
        for stage in ("integration", "test"):
            report = f.observations()
            report["observations"].append(dict(report["observations"][1], case="C2", **outcome(DENIED)))
            if stage == "test":
                milestone = dict(kind="acceptance", environment="隔离", actual=json.dumps(pairs), verdict="pass")
                report["milestones"] = [milestone]
            f.stage(stage, report)
            if stage == "integration":
                f.stage("post", PASS)
        self.assertEqual(f.cmd("resume", "T1")["status"]["acceptance"], "已通过")
        tools = f.tools["life"]["dispatcher"]()
        rd = self.task()["rounds"][0]
        for value in (brief(WITHDRAWN), [], pairs[:-1], pairs[1:], pairs + [pairs[0]],
                      pairs[:-1] + [dict(pairs[-1], scope="PC")], pairs[:-1] + [dict(pairs[-1], actual=WITHDRAWN)]):
            with self.subTest(value=value):
                text = value if isinstance(value, str) else json.dumps(value)
                self.assertFalse(tools["milestone_real"](dict(milestone, actual=text), rd))
        # An older case may itself have mistaken deployment for an operation.
        # Exact agreement with it cannot complete a multi-rule acceptance.
        for data, valid in (({"status": "已部署v1"}, False), ({"业务": {"工单": {"状态": "部署完成！"}}}, False),
                            ({"business": {"order": {"priority": 0}}}, True), ({"订单状态": "已撤回"}, True)):
            with self.subTest(data=data):
                rd["cases"]["cases"][1]["expected"] = brief(data)
                text = json.dumps(pairs[:-1] + [dict(pairs[-1], actual=data)])
                self.assertEqual(tools["milestone_real"](dict(milestone, actual=text), rd), valid)

    def test_old_unbound_observations_and_mock_deployment_stay_readable_without_new_credit(self):
        f = self.f
        f.start(req=None)
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        deployment = dict(kind="deployment", environment="隔离发布", actual="已部署", verdict="pass")
        f.stage("test", {**f.observations(), "milestones": [deployment]})
        for key in ("source", "sha256"):
            prior = f.model()
            task = prior["tasks"][0]
            old_report = task["rounds"][0]["reviews"][-1]["report"]
            for group in ("observations", "milestones"):
                old_report[group][0].pop(key)
            state = f.tools["life"]["summary"](prior, task)
            self.assertEqual((state["testing"], state["deployment"]), ("待复验", "待复验"))
        model = f.model()
        report = model["tasks"][0]["rounds"][0]["reviews"][-1]["report"]
        report["observations"][0]["actual"] = "已更新"
        report["milestones"][0].update(environment="mock", actual="模拟部署")
        old = f.tools["view"]()["render"](model, legacy="lw05")
        self.assertIn("测试 已通过 · 部署 已通过", old)
        f.file(".requirements/panorama/model.json", json.dumps(model))
        f.file(".requirements/panorama/handbook.html", old)
        before = f.snapshot()
        f.cmd("check")
        current = f.cmd("resume", "T1")
        self.assertEqual(current["gate"]["status"], "paused")
        self.assertEqual((current["status"]["testing"], current["status"]["deployment"]), ("待复验", "待复验"))
        self.assertEqual(f.snapshot(), before)
        f.cmd("repair", "--revision", model["revision"])
        self.assertEqual(f.model(), model)
        page = (f.card / "handbook.html").read_text(encoding="utf8")
        self.assertIn("测试 待复验 · 部署 待复验", page)
        self.assertIn("模拟部署", page)

    def test_joint_business_operation_and_independent_test(self):
        f = self.f
        f.params.update(scope=["界面", "服务端"], integration="required")
        f.target.update(scope=f.params["scope"])
        f.start_intent()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        for stage in ("integration", "test"):
            report = f.observations()
            for item in report["observations"]:
                item.update(operation=stage + "-451", input="撤回申请 451", request="POST /requests/451/withdraw")
            row = f.create("T1", stage, report)
            task = self.task()
            document = f.tools["life"]["dispatcher"]()["observation_document"]
            def reject(changes):
                bad = deepcopy(report)
                obs = bad["observations"][-1]
                obs.update(changes)
                value = document(task, task["rounds"][-1], row["template"], obs)
                obs.update(f.file("wrong.json", json.dumps(value)))
                self.reject_report(stage, bad, "业务操作|独立实测")
            reject({"operation": ""})
            reject({"operation": "other-451"})
            reject({"input": "撤回申请 452"})
            if stage == "integration":
                reject({"request": "POST /requests/452/withdraw"})
                f.assertTrue(row["linkedOperations"])
            else:
                reject({"operation": "integration-451"})
            self.answer(stage, report)
            if stage == "integration":
                f.stage("post", PASS)
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_mixed_scope_checks_only_applicable_pairs_for_integration_and_test(self):
        f = self.f
        f.params.update(scope=["PC", "手机"], integration="required")
        f.target.update(scope=f.params["scope"], acceptance=[CASE["rule"], "离线推送"],
                        acceptanceScope={"离线推送": ["手机"]})
        f.design["cases"].append({**CASE, "id": "C2", "rule": "离线推送"})
        f.start()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        for stage in ("integration", "test"):
            report = f.observations()
            report["observations"].append({**report["observations"][1], "case": "C2"})
            f.create("T1", stage, report)
            incomplete = deepcopy(report)
            incomplete["observations"].pop()
            self.reject_report(stage, incomplete, "未覆盖")
            incomplete["observations"].append({**report["observations"][-1], "scope": "PC"})
            self.reject_report(stage, incomplete, "适用端")
            self.answer(stage, report)
            if stage == "integration":
                f.stage("post", PASS)
        f.approved("archive", "T1", "task", "--round", 1)

    def failure(self):
        f = self.f
        report = {**f.observations(), **f.defect("B1")}
        obs = report["observations"][0]
        actual = {**DENIED, "申请状态": "已审核", "界面提示": "已审核禁止撤回"}
        obs.update(verdict="fail", **outcome(WITHDRAWN, actual))
        return report

    def repaired(self):
        return {**self.f.code(value="fixed"), "rootCause": "权限遗漏",
                "fixedAt": datetime.now(timezone.utc).isoformat()}

    def test_empty_inbox_is_a_real_failure_and_can_be_assigned_for_repair(self):
        self.check_empty_inbox("甲")

    def test_numeric_recipient_is_not_an_http_status_on_failed_notification(self):
        self.check_empty_inbox("101")

    def check_empty_inbox(self, recipient):
        f = self.f
        f.params.update(integration="required")
        expected = {"recipients": [recipient]}
        f.design["cases"] = [{**CASE, "expected": brief(expected)}]
        f.start(req=None)
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        report = {**f.observations(), **f.defect("B1")}
        obs = report["observations"][0]
        obs.update(verdict="fail", **outcome(expected, {"recipients": []}))
        f.stage("integration", report)
        task = self.task()
        self.assertEqual(task["bugs"][0]["status"], "open")
        saved = task["rounds"][0]["reviews"][-1]["report"]["observations"][0]
        self.assertEqual(saved["assertion"], obs["assertion"])
        f.create("T1", "fix", self.repaired, more=("--bug", "B1"))
        self.assertEqual(self.task()["bugs"][0]["status"], "fixing")

    def test_failed_integration_registers_code_bug_and_requires_full_recheck(self):
        f = self.f
        f.params.update(integration="required")
        f.start()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        f.stage("integration", self.failure())
        self.assertEqual(self.task()["bugs"][0]["findings"][0]["stage"], "integration")
        with self.assertRaisesRegex(ValueError, "未通过"):
            f.dispatch("T1", "post", request="skip")
        f.create("T1", "fix", self.repaired, more=("--bug", "B1"))
        self.assertEqual(len(self.task()["batches"]), 1)
        f.reject("prepare", "T1", "--round", 2, data=f.params, message="在途")
        report = f.threads["t" + str(f.n)]["answer"]["report"]
        f.dispatch("T1", "fix", action="receipt", data=report)
        f.reject("prepare", "T1", "--round", 2, data=f.params, message="在途")
        f.dispatch("T1", "fix", action="ack")
        self.assertEqual(len(self.task()["batches"]), 1)
        for missing in ("pre", "integration", "post"):
            with self.assertRaisesRegex(ValueError, "缺少当前版本"):
                f.dispatch("T1", "test", request="skip-" + missing)
            f.stage(missing, f.observations() if missing == "integration" else PASS)
        f.stage("test", {**f.observations(), "regression": "跨店仍拒绝", "retested": ["B1"]})
        self.assertEqual(self.task()["bugs"][0]["status"], "closed")
        self.assertEqual(f.cmd("resume", "T1")["status"]["used"], 1)

    def test_two_failed_endpoints_need_both_findings_and_each_original_input_after_repair(self):
        f = self.f
        f.params.update(scope=["PC", "手机"], integration="required")
        f.target.update(scope=f.params["scope"])
        f.design["cases"] = [{**CASE, "precondition": "他店待审单", "steps": "跨店确认撤回", "expected": brief(DENIED)}]

        def observations(*, failed=False):
            report = f.observations()
            for o in report["observations"]:
                o.update(input="跨店撤回", verdict="fail" if failed else "pass",
                         **outcome(DENIED, WITHDRAWN if failed else DENIED))
            return report

        f.start()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", PASS)
        f.stage("integration", observations())
        f.stage("post", PASS)
        failed = {**observations(failed=True), **f.defect("B1")}
        failed["bugs"].append({**f.defect("B2")["bugs"][0], "scope": "手机"})
        f.create("T1", "test", failed)
        self.reject_report("test", {**failed, "bugs": failed["bugs"][:1]}, "逐端")
        duplicate = [failed["bugs"][0], {**failed["bugs"][1], "id": "B1"}]
        self.reject_report("test", {**failed, "bugs": duplicate}, "标识")
        self.answer("test", failed)
        f.stage("fix", self.repaired, more=("--bug", "B1", "--bug", "B2", "--owner", "t" + str(f.n),
                                            "--owner-role", "lw-tester"))
        f.stage("pre", PASS)
        for stage in ("integration", "test"):
            report = observations()
            if stage == "test":
                report.update(regression="同店已审核也拒绝", retested=["B1", "B2"])
            row = f.create("T1", stage, report)
            task = self.task()
            document = f.tools["life"]["dispatcher"]()["observation_document"]
            for index in (0, 1):
                wrong = deepcopy(report)
                o = wrong["observations"][index]
                o.update(input=o["scope"] + "同店已审核")
                payload = document(task, task["rounds"][0], row["template"], o)
                o.update(f.file("wrong.json", json.dumps(payload)))
                self.reject_report(stage, wrong, "原失败场景.*" + o["scope"])
                self.assertEqual([b["status"] for b in self.task()["bugs"]], ["recheck", "recheck"])
            self.answer(stage, report)
            if stage == "integration":
                f.stage("post", PASS)
        task = self.task()
        self.assertEqual([b["status"] for b in task["bugs"]], ["closed", "closed"])
        self.assertEqual(len(task["batches"]), 1)
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "verified")

    def test_cross_round_retest_needs_new_authorization_original_coverage_and_affected_integration(self):
        f = self.f
        f.params.update(integration="required")
        f.target.update(scope=["PC", "手机"], acceptance=[CASE["rule"], "提醒"])
        f.params["acceptance"] = [CASE["rule"]]
        f.start()
        f.plan_round()
        f.stage("develop", f.code())
        f.stage("pre", f.defect("B1"))
        f.stage("fix", self.repaired, more=("--bug", "B1"))
        fixer = f.threads["t" + str(f.n)]
        f.stage("pre", {"verdict": "fail", "kind": "environment", "issues": ["断网"], "basis": "连接中断"})
        f.round = 2
        for change in ({"integration": "single"}, {"scope": ["手机"]}, {"acceptance": ["提醒"]}):
            f.reject("prepare", "T1", "--round", 2, data={**f.params, **change}, message="跨轮")
        f.plan_round(authorize=False)
        with self.assertRaisesRegex(ValueError, "尚缺人工"):
            f.dispatch("T1", "develop", request="unapproved")
        f.approved("approve", "T1", "both", "--round", 2)
        f.stage("develop", f.code(value="revalidated"))
        f.stage("pre", PASS)
        f.stage("integration", f.observations())
        f.stage("post", PASS)
        answer = fixer.pop("answer")
        with self.assertRaisesRegex(ValueError, "回执失效"):
            f.dispatch("T1", "test", request="missing-repair")
        fixer["answer"] = answer
        report = {**f.observations(), "regression": "跨店仍拒绝", "retested": ["B1"]}
        f.create("T1", "test", report)
        self.reject_report("test", {**report, "retested": ["B2"]}, "各批缺陷")
        self.assertEqual(self.task()["bugs"][0]["status"], "recheck")
        self.answer("test", report)
        saved = self.task()
        self.assertEqual(saved["bugs"][0]["verification"], saved["rounds"][1]["delivery"]["test"])
        self.assertEqual([b["status"] for b in saved["batches"]], ["failed"])
        self.assertEqual(f.cmd("resume", "T1")["status"]["used"], 1)
        f.approved("archive", "T1", "task", "--round", 2)

    def test_dependency_redelivery_invalidates_previous_test_even_after_fresh_approval(self):
        f = self.f
        f.start(req=None)
        f.plan_round()
        f.deliver()
        f.add("T2", req=None)
        f.cmd("draft", "T2", "--revision", 0, data=f.target)
        f.stage("requirements", DUAL, "T2")
        f.params["dependencies"] = ["T1"]
        f.plan_round("T2")
        f.deliver("T2")
        rd = f.model()["tasks"][1]["rounds"][0]
        self.assertEqual(rd["dependencyProof"]["T1"], self.task()["rounds"][0]["delivery"]["sha256"])
        self.assertEqual(f.cmd("resume", "T2")["gate"]["status"], "verified")
        f.round = 2
        del f.params["dependencies"]
        f.plan_round()
        f.deliver()
        self.assertEqual(f.cmd("resume", "T1")["gate"]["status"], "verified")
        self.assertIn("前置交付已变化", f.cmd("resume", "T2")["gate"]["reason"])
        f.reject("archive", "T2", "task", "--round", 1, "--preview", message="前置交付已变化")

    def test_first_restricted_repair_waits_without_writing_or_spending_twice(self):
        f = self.f
        f.use_prefix(type(f).review_prefix)
        f.stage("pre", PASS)
        f.stage("test", self.failure())
        tester = "t" + str(f.n)
        command = ("dispatch", "T1", "fix", "--round", 1, "--request", "repair", "--action")
        flags = ("--owner", tester, "--owner-role", "lw-tester", "--bug", "B1")
        preview = f.cmd(*command, "open", *flags, "--preview")["selected"]["request"]
        refusal = f.tools["life"]["dispatcher"]()["refusal"](preview)
        start = dict(type="subAgentActivity", id="start", kind="started", agentThreadId="unknown",
                     agentPath="/root/tester/other", startedAtMs=int(datetime.now(timezone.utc).timestamp() * 1000))
        f.events[tester] = [("refusal", dict(type="agentMessage", id="no", phase="final_answer", text=refusal)),
                            ("earlier", start)]

        @contextmanager
        def session(project):
            with f.session(project) as read:
                yield lambda method, args: ({"thread": None} if method == "thread/read"
                                            and args["threadId"] == "unknown" else read(method, args))

        f.host["session"] = session
        proxy = (*command, "proxy-open", *flags)
        file = f.root / "T1.py"
        before = file.read_bytes()
        f.reject(*proxy, message="待查")
        self.assertNotIn("repair", self.task()["dispatches"])
        self.assertFalse(self.task().get("batches"))
        self.assertEqual(file.read_bytes(), before)
        start["prompt"] = "LW-REQUEST other " + preview["version"]
        issued = f.cmd(*proxy)
        self.assertEqual(issued["effect"], "create")
        self.assertEqual(f.cmd(*proxy)["effect"], "lookup")
        self.assertFalse(self.task().get("batches"))
        f.threads["fixer"] = dict(thread="fixer", parent="main", role="lw-bugfix", status="active",
                                  created=f.creation(issued), isolation="fork_turns=none")
        f.code(value="already-written")
        written = file.read_bytes()
        for _ in range(2):
            self.assertEqual(f.cmd(*command, "created", "--thread", "fixer")["effect"], "lookup")
            self.assertEqual([b["request"] for b in self.task()["batches"]], ["repair"])
            self.assertEqual(file.read_bytes(), written)

    def test_tester_must_request_repair_of_own_finding(self):
        f = self.f
        f.use_prefix(type(f).review_prefix)
        f.stage("pre", PASS)
        f.stage("test", self.failure())
        tester = "t" + str(f.n)
        args = ("dispatch", "T1", "fix", "--round", 1, "--request", "no", "--action", "open", "--bug", "B1")
        f.reject(*args, message="发起人")
        f.reject(*args, "--owner", "t4", "--owner-role", "lw-tester", message="实际交付人")
        f.stage("fix", self.repaired, more=("--bug", "B1", "--owner", tester, "--owner-role", "lw-tester"))
        self.assertEqual(self.task()["bugs"][0]["status"], "recheck")


def load_tests(loader, tests, pattern):
    from suite_workers import isolated
    return isolated(tests, __name__, first=(
        RecoveryTest.test_changed_dependency_after_completed_handover,
        RecoveryTest.test_changed_dependency_after_interrupted_handover,
        RecoveryTest.test_previous_draft_stays_invalid_after_interruption_and_dependency_change,
    ))


if __name__ == "__main__":
    unittest.main()
