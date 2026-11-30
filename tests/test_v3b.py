"""V3B：按基础规则重写的判定核心。"""

from __future__ import annotations

import dataclasses
import unittest

from Body.v3b import (ZONES, Ard, Judgment, Method, MethodBook, Raw, Rec,
                      Record, run_cycle, ZONE_SPECS, ZoneSpec, Whole,
                      SensorRing, ActuatorRing, Scheduler, runtime_demo)


class TestArd(unittest.TestCase):
    def test_zones(self) -> None:
        # 七区：六个感知模态 + R（感知自己的记录）
        self.assertEqual(ZONES, ("S", "F", "M", "P", "H", "T", "R"))
        ard = Ard()
        for z in ZONES:
            ard.add(z, 0, z.encode(), owner="A:X")
        self.assertEqual(len(ard.data), 7)

    def test_unknown_zone_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Ard().add("UQ", 0, b"x", owner="A:X")

    def test_content_addressed(self) -> None:
        ard = Ard()
        a = ard.add("F", 0, b"same", owner="A:1")
        b = ard.add("F", 0, b"same", owner="A:2")
        self.assertEqual(a, b)            # 同内容同 t 同区 → 同一条
        self.assertEqual(ard.by_owner["A:1"], {a})
        self.assertEqual(ard.by_owner["A:2"], {a})   # 一份从可被多个属索引

    def test_owner_compression(self) -> None:
        """属给统一标签，标签下所有从作为一个整体。"""
        ard = Ard()
        ard.add("F", 2, b"b", owner="A:box")
        ard.add("F", 1, b"a", owner="A:box")
        self.assertEqual(ard.compressed("A:box"), b"ab")   # 按 raw_id 排序后拼接
        self.assertEqual(len(ard.digest("A:box")), 16)
        self.assertEqual(ard.refs("A:box"), sorted(ard.by_owner["A:box"]))

    def test_ard_is_not_judged(self) -> None:
        """原始数据属于 A 区：存在即被肯定，没有"这条数据是否成立"的判断。"""
        fields = {f.name for f in dataclasses.fields(Raw)}
        self.assertNotIn("kind", fields)
        self.assertNotIn("claim_id", fields)


class TestJudgment(unittest.TestCase):
    def setUp(self) -> None:
        self.ard = Ard()
        self.rec = Record()
        self.j = Judgment(self.ard, self.rec)

    def test_match_reuses_existing_raw(self) -> None:
        self.j.judge_part("F", 0, "F_0_cell0", b"same")
        kind, target = self.j.judge_part("F", 1, "F_1_cell0", b"same")
        self.assertEqual(kind, "A")
        self.assertIn("A", self.j.ard.indexed_by(target))

    def test_miss_opens_gap_in_a_zone(self) -> None:
        kind, gap = self.j.judge_part("F", 0, "F_0_cell0", b"x")
        self.assertEqual(kind, "gap")
        self.assertTrue(gap.gap)
        self.assertEqual(gap.kind, "A")
        self.assertNotEqual(gap.kind, "N")

    def test_gap_is_not_a_zone(self) -> None:
        self.assertNotIn("UQ", ZONES)
        _, gap = self.j.judge_part("F", 0, "F_0_cell0", b"x")
        self.assertIn(gap.zone, ZONES)

    def test_gap_closed_by_later_match(self) -> None:
        """方案 A：同一份数据后来匹配上了，缺口迁入 N。"""
        _, gap = self.j.judge_part("F", 0, "F_0_cell0", b"x")
        self.j.judge_part("F", 1, "F_1_cell0", b"x")
        self.assertEqual(gap.kind, "N")
        self.assertIsNotNone(gap.claim_id)
        self.assertEqual(self.j.open_gaps(), [])

    def test_bidirectional_index(self) -> None:
        _, gap = self.j.judge_part("F", 0, "F_0_cell0", b"x")
        _, target = self.j.judge_part("F", 1, "F_1_cell0", b"x")
        claim = self.j.claim_of(gap)
        self.assertIsNotNone(claim)
        self.assertIn(target, self.j.raw_of(gap))

    def test_negate_keeps_object_where_it_is(self) -> None:
        _, gap = self.j.judge_part("F", 0, "F_0_cell0", b"x")
        before = gap.id
        self.j.judge_part("F", 1, "F_1_cell0", b"x")
        self.assertEqual(gap.id, before)
        self.assertEqual(gap.kind, "N")

    def test_no_stability_quantification(self) -> None:
        fields = {f.name for f in dataclasses.fields(Rec)}
        for banned in ("count", "confidence", "stability", "score"):
            self.assertNotIn(banned, fields)
        self.assertFalse(hasattr(self.j, "stability"))



class TestMethods(unittest.TestCase):
    def setUp(self) -> None:
        self.rec = Record()
        self.j = Judgment(Ard(), self.rec)
        _, self.gap = self.j.judge_part("F", 0, "F_0_cell0", b"x")
        self.methods = self.j.propose(
            self.gap, ["look", "wait"],
            lambda a, g: a == "look")

    def test_methods_judged_a_n(self) -> None:
        roles = {m.action: m.judged for m in self.methods}
        self.assertEqual(roles, {"look": "A", "wait": "N"})

    def test_value_does_not_book(self) -> None:
        book = MethodBook(self.rec)
        before = len(self.rec.events)
        book.adopt(self.methods)
        book.value(book.methods["m0"])
        book.rank()
        self.assertEqual(len(self.rec.events), before)  # 算值、排序都不记账
        self.assertEqual(book.value(book.methods["m0"]), 2.0)

    def test_rank_by_expected(self) -> None:
        book = MethodBook(self.rec)
        book.adopt(self.methods)
        self.assertEqual(book.rank()[0][0], "m0")
        self.assertEqual(book.choose().action, "look")

    def test_value_is_reward_function(self) -> None:
        """分值就是奖励函数作用于预判的事件种类，没有第二套评分。"""
        from Body.v3b import reward
        book = MethodBook(self.rec)
        book.adopt(self.methods)
        for m in book.methods.values():
            self.assertEqual(book.value(m), reward(m.predicted, m.source))
        self.assertEqual(book.value(book.methods["m0"]), 2.0)     # resolution
        self.assertEqual(book.value(book.methods["m1"]), 0.0)     # 不做，没有事件

    def test_settle_is_only_a_trace(self) -> None:
        """执行本身不产生奖惩，奖惩由判定事件产生。"""
        book = MethodBook(self.rec)
        book.adopt(self.methods)
        before = len(self.rec.events)
        book.settle(book.methods["m0"])
        added = self.rec.events[before:]
        self.assertEqual([e.kind for e in added], ["execute"])
        self.assertEqual(added[0].value, None)


class TestGapStructure(unittest.TestCase):
    """缺口分成已知一半 / 未知一半；候选只针对未知那一部分。"""

    W, H = 16, 12

    def setUp(self) -> None:
        self.j = Judgment(Ard())
        flat = bytes([0] * (self.W * self.H))
        self.j.judge_frame("F", 0, flat, self.W, self.H)
        second = bytearray(flat)
        for y in range(self.H):
            for x in range(8, self.W):
                second[y * self.W + x] = 255 if (x % 2) else 0
        res = self.j.judge_frame("F", 1, bytes(second), self.W, self.H)
        self.gap = [r[1] for r in res if r[0] == "gap"][0]

    def test_known_and_unknown_parts(self) -> None:
        st = self.j.gap_structure(self.gap)
        self.assertGreater(len(st["known"]), 0)      # 有匹配上的部分
        self.assertIsNotNone(st["own"])              # 没匹配上的那一部分

    def test_propose_targets_only_unknown(self) -> None:
        methods = self.j.propose(self.gap)
        self.assertEqual(len(methods), 1)
        self.assertTrue(methods[0].action.startswith("recover:"))
        self.assertIn(str(self.gap.key), methods[0].action)

    def test_align_added_when_cross_zone_known(self) -> None:
        rid = self.j.ard.add("S", 1, b"audio", name="S_1")
        self.j.ard.add_index("A", "S_1", (rid,), 1)
        actions = [m.action for m in self.j.propose(self.gap)]
        self.assertTrue(any(a.startswith("align:") for a in actions))


class TestMethodFromMappings(unittest.TestCase):
    """方法清单从带 M 映射的历史对象里来。"""

    def setUp(self) -> None:
        self.j = Judgment(Ard())
        # t=0: [a,b,c] 带 M1
        for x in (b"a", b"b", b"c"):
            self.j.ard.add("F", 0, x, name=f"F_0_{x.decode()}")
        self.m1 = self.j.ard.add("M", 0, b"m1", name="M_0")
        self.j.link_m(self.j.ard.by_name["F_0_a"], self.m1, 0)
        # t=1: [a,b] 带 M2
        for x in (b"a", b"b"):
            self.j.ard.add("F", 1, x, name=f"F_1_{x.decode()}")
        self.m2 = self.j.ard.add("M", 1, b"m2", name="M_1")
        self.j.link_m(self.j.ard.by_name["F_1_a"], self.m2, 1)
        # t=2: 问题 [a,b,c,d]
        for x in (b"a", b"b", b"c", b"d"):
            self.j.ard.add("F", 2, x, name=f"F_2_{x.decode()}")
        _, self.gap = self.j.judge_part("F", 2, "F_2_z", b"z")

    def test_candidates_require_mapping(self) -> None:
        cands = self.j.candidates_with_m()
        self.assertEqual(len(cands), 2)          # 只有带 M 的两个

    def test_top_similarity_included(self) -> None:
        out = self.j.propose_from_mappings(self.gap)
        ms = {r["m"] for r in out}
        self.assertIn(self.m1, ms)               # [a,b,c] 与问题最像

    def test_contained_included(self) -> None:
        out = self.j.propose_from_mappings(self.gap)
        ms = {r["m"] for r in out}
        self.assertIn(self.m2, ms)               # [a,b] 完全包含在问题里

    def test_no_duplicates(self) -> None:
        out = self.j.propose_from_mappings(self.gap)
        self.assertEqual(len({r["m"] for r in out}), len(out))

    def test_sorted_by_incremental_value(self) -> None:
        acc = {self.m2: 10.0, self.m1: 2.0}
        out = self.j.propose_from_mappings(self.gap, acc=acc)
        self.assertEqual(out[0]["m"], self.m2)   # 增量奖惩高的排前

    def test_value_reads_acc_not_history(self) -> None:
        acc = {self.m1: 7.0}
        out = self.j.propose_from_mappings(self.gap, acc=acc)
        got = {r["m"]: r["value"] for r in out}
        self.assertEqual(got[self.m1], 7.0)


class TestChain(unittest.TestCase):
    W, H = 16, 12

    def _frame(self, pattern: int) -> bytes:
        out = bytearray(self.W * self.H)
        for y in range(self.H):
            for x in range(self.W):
                if pattern == 0:
                    out[y * self.W + x] = 255 if (x // 2) % 2 else 0
                elif pattern == 1:
                    out[y * self.W + x] = 255 if (y // 2) % 2 else 0
        return bytes(out)

    def test_full_cycle(self) -> None:
        out = run_cycle(
            self._frame(0), self.W, self.H, t=0,
            actions=["look", "wait"],
            feasible=lambda a, g: a == "look",
            acquire=lambda a: (self._frame(0), self.W, self.H) if a == "look" else None,
        )
        self.assertIsNotNone(out["gap"])
        self.assertEqual(out["chosen"].action, "look")
        rewards = {e.note: e.value for e in out["record"].events
                   if e.kind == "reward"}
        self.assertEqual(rewards["contradiction"], -1.0)
        self.assertEqual(rewards["resolution"], 2.0)

    def test_cycle_without_acquire_keeps_gap(self) -> None:
        out = run_cycle(self._frame(0), self.W, self.H, t=0,
                        actions=["look"], feasible=lambda a, g: True,
                        acquire=lambda a: None)
        self.assertEqual(out["gap"].kind, "A")
        self.assertNotIn("execute", [e[0] for e in out["record"].events])

    def test_cycle_with_known_frame_opens_nothing(self) -> None:
        j = Judgment(Ard())
        f = self._frame(0)
        j.judge_frame("F", 0, f, self.W, self.H)
        res = j.judge_frame("F", 1, f, self.W, self.H)
        self.assertTrue(all(r[0] == "A" for r in res))



class TestLabels(unittest.TestCase):
    """读法一：标签由父级压缩产生，系统自己形成，不借人类符号。"""

    def setUp(self) -> None:
        self.j = Judgment(Ard())
        self.raw = self.j.ard.add("F", 0, b"frame", owner="A:x")

    def test_label_absent_until_asked(self) -> None:
        a = self.j.affirm("F", 0, ("cup",), grounds=[self.raw])
        self.assertIsNone(a.label)          # 判定没要求就不打
        self.assertTrue(self.j.name(a.id).startswith("L"))

    def test_label_depends_on_content(self) -> None:
        a = self.j.affirm("F", 0, ("cup",), grounds=[self.raw])
        b = self.j.affirm("F", 1, ("cup",), grounds=[self.raw])
        self.assertNotEqual(self.j.name(a.id), self.j.name(b.id))  # 身份不同

        other = self.j.ard.add("F", 2, b"other", owner="A:x")
        c = self.j.affirm("F", 2, ("cup",), grounds=[other])
        d = self.j.affirm("F", 3, ("cup",), grounds=[self.raw])
        self.assertNotEqual(self.j.compress([self.raw]), self.j.compress([other]))
        self.assertNotEqual(self.j.compress(c.grounds), self.j.compress(d.grounds))

    def test_nested_owner(self) -> None:
        """属下有属：下级的属作为上级的从，被一起压缩。"""
        a = self.j.affirm("F", 0, ("cup",), grounds=[self.raw])
        b = self.j.affirm("F", 1, ("cup", "top"), grounds=[a.id, self.raw])
        flat = self.j.compress([self.raw])
        nested = self.j.compress([b.id])
        self.assertNotEqual(flat, nested)
        self.assertIn(self.j.compress([a.id]), nested)   # 下级整体被包进来

    def test_empty_sources_get_distinct_labels(self) -> None:
        x = self.j.affirm("F", 0, ("a",))
        y = self.j.affirm("F", 1, ("b",))
        self.assertNotEqual(self.j.name(x.id), self.j.name(y.id))

    def test_record_entry_is_referable(self) -> None:
        rid = self.j.record.add("note", "x", 0)
        self.assertIn(rid, self.j.record.by_id)
        self.assertIsNotNone(self.j.name(rid))
        self.assertIsNotNone(self.j.label_of(rid))


class TestIndexLabels(unittest.TestCase):
    """标签接到索引层：一条索引是它所有从的属。"""

    def setUp(self) -> None:
        self.j = Judgment(Ard())
        self.j.ard.add("S", 0, b"audio", name="S_0")
        _, self.gap = self.j.judge_part("F", 0, "F_0_cell0", b"abcd")

    def test_index_gets_label(self) -> None:
        idx = self.j.ard.indexes[0]
        label = self.j.label_index(idx)
        self.assertTrue(label.startswith("L"))
        self.assertEqual(label, self.j.label_index(idx))     # 稳定

    def test_different_targets_different_labels(self) -> None:
        a = self.j.ard.add("F", 5, b"aaaa", name="F_5_a")
        b = self.j.ard.add("F", 6, b"bbbb", name="F_6_b")
        ia = self.j.ard.add_index("A", "i_a", (a,), 5)
        ib = self.j.ard.add_index("A", "i_b", (b,), 6)
        self.assertNotEqual(self.j.label_index(ia), self.j.label_index(ib))

    def test_gap_label_includes_cross_zone(self) -> None:
        label = self.j.label_gap(self.gap)
        self.assertTrue(label.startswith("L"))
        # 缺口标签和任何一条索引的标签都不同
        self.assertNotIn(label, [self.j.label_index(i) for i in self.j.ard.indexes])


class TestHistoryStatement(unittest.TestCase):
    def setUp(self) -> None:
        self.j = Judgment(Ard())
        _, self.gap = self.j.judge_part("F", 0, "F_0_cell0", b"x")
        self.j.judge_part("F", 1, "F_1_cell0", b"x")

    def test_statement_labels_are_distinct(self) -> None:
        st = self.j.history_statement(self.gap, t=2)
        labels = {st["subject"], st["reason"], st["event"], st["statement"]}
        self.assertEqual(len(labels), 4)

    def test_statement_reports_transition(self) -> None:
        st = self.j.history_statement(self.gap, t=2)
        self.assertEqual(st["was"], "A")
        self.assertEqual(st["now"], "N")
        self.assertTrue(any(e.kind == "say" and e.label == st["statement"]
                            for e in self.j.record.events))

    def test_no_statement_without_claim(self) -> None:
        rec = self.j.affirm("F", 9, ("x",))
        self.assertEqual(self.j.history_statement(rec), {})



class TestArdOnDisk(unittest.TestCase):
    def test_dump_and_load(self) -> None:
        import tempfile
        ard = Ard()
        raw_id = ard.add("F", 0, b"frame", owner="A:frame")
        ard.add("S", 0, b"audio", owner="A:audio")
        with tempfile.TemporaryDirectory() as tmp:
            meta = ard.dump(tmp)
            self.assertEqual(meta["count"], 2)
            back = Ard.load(tmp)
        self.assertEqual(sorted(back.data), sorted(ard.data))
        self.assertEqual(back.raw(raw_id).payload, b"frame")
        self.assertEqual(len(back.by_zone["S"]), 1)


class TestIngestKeys(unittest.TestCase):
    def test_encoding_is_deterministic(self) -> None:
        from Body.field import encode_frame
        px = bytes((i * 7) % 256 for i in range(16 * 12))
        self.assertEqual(encode_frame(px, 16, 12), encode_frame(px, 16, 12))


class TestField(unittest.TestCase):
    def test_unit_shape(self) -> None:
        from Body.field import encode_frame
        px = bytes([0] * (16 * 12))
        units = encode_frame(px, 16, 12, cells=16, bins=4)
        self.assertEqual(len(units), 16)
        self.assertEqual({len(u) for u in units}, {12})

    def test_resolution_independent_length(self) -> None:
        """输入端分辨率不同，单元字节长度不变。"""
        from Body.field import encode_frame
        a = encode_frame(bytes([9] * (16 * 12)), 16, 12)
        b = encode_frame(bytes([9] * (64 * 48)), 64, 48)
        self.assertEqual(len(a[0]), len(b[0]))

    def test_flat_frame_has_no_gradient(self) -> None:
        from Body.field import encode_frame
        units = encode_frame(bytes([7] * (16 * 12)), 16, 12)
        self.assertEqual(set(units[0]), {0})

    def test_cells_must_be_square(self) -> None:
        from Body.field import encode_frame
        with self.assertRaises(ValueError):
            encode_frame(bytes(16 * 12), 16, 12, cells=15)


class TestPartJudgment(unittest.TestCase):
    def setUp(self) -> None:
        self.j = Judgment(Ard())

    def test_first_occurrence_is_gap(self) -> None:
        kind, gap = self.j.judge_part("F", 0, "F_0_cell0", b"abcd")
        self.assertEqual(kind, "gap")
        self.assertTrue(gap.gap)

    def test_second_occurrence_matches_a(self) -> None:
        self.j.judge_part("F", 0, "F_0_cell0", b"abcd")
        kind, target = self.j.judge_part("F", 1, "F_1_cell0", b"abcd")
        self.assertEqual(kind, "A")          # 匹配到被 A 索引的原始数据
        self.assertIn("A", self.j.ard.indexed_by(target))

    def test_match_does_not_move_raw(self) -> None:
        """匹配成功只在 A 区加索引，原始数据仍留在 Ard。"""
        self.j.judge_part("F", 0, "F_0_cell0", b"abcd")
        kind, target = self.j.judge_part("F", 1, "F_1_cell0", b"abcd")
        self.assertIn(target, self.j.ard.by_zone["F"])
        self.assertEqual(self.j.ard.raw(target).zone, "F")

    def test_failure_records_n_index(self) -> None:
        self.j.judge_part("F", 0, "F_0_cell0", b"aaaa")
        self.j.judge_part("F", 1, "F_1_cell0", b"bbbb")
        n_idx = [i for i in self.j.ard.indexes if i.kind == "N"]
        self.assertTrue(n_idx)
        self.assertIn("=", n_idx[0].name)     # "原始数据=匹配对象"

    def test_failure_mode_each(self) -> None:
        j = Judgment(Ard(), failure_mode="each")
        j.judge_part("F", 0, "F_0_cell0", b"aaaa")
        j.judge_part("F", 0, "F_0_cell1", b"bbbb")
        j.judge_part("F", 1, "F_1_cell0", b"cccc")
        n_one = len([i for i in j.ard.indexes if i.kind == "N"])

        j2 = Judgment(Ard(), failure_mode="one")
        j2.judge_part("F", 0, "F_0_cell0", b"aaaa")
        j2.judge_part("F", 0, "F_0_cell1", b"bbbb")
        j2.judge_part("F", 1, "F_1_cell0", b"cccc")
        n_two = len([i for i in j2.ard.indexes if i.kind == "N"])
        self.assertGreater(n_one, n_two)

    def test_judge_frame_links_units_to_pixels(self) -> None:
        self.j.judge_frame("F", 0, bytes([3] * (16 * 12)), 16, 12)
        px = self.j.ard.by_name["F_0_px"]
        cell = self.j.ard.by_name["F_0_cell0"]
        self.assertEqual(self.j.ard.raw(cell).sources, (px,))

    def test_partial_match_creates_whole_index(self) -> None:
        """半帧匹配、半帧陌生 → 整体索引出现（缺口的结构来源）。"""
        w, h = 16, 12
        # 左半平坦、右半条纹
        frame_a = bytearray(w * h)
        for y in range(h):
            for x in range(8, w):
                frame_a[y * w + x] = 255 if (x % 2) else 0
        self.j.judge_frame("F", 0, bytes(frame_a), w, h)
        # 左半仍平坦（应匹配）、右半改成另一种条纹（应陌生）
        frame_b = bytearray(frame_a)
        for y in range(h):
            for x in range(8, w):
                frame_b[y * w + x] = 0 if (x % 2) else 255
        res = self.j.judge_frame("F", 1, bytes(frame_b), w, h)
        kinds = {r[0] for r in res}
        self.assertIn("A", kinds)
        self.assertIn("gap", kinds)
        self.assertIn("F_1", [i.name for i in self.j.ard.indexes])


class TestZones(unittest.TestCase):
    def test_specs_cover_zones(self) -> None:
        self.assertEqual(set(ZONE_SPECS), set(ZONES))
        for z in ZONES:
            self.assertIsInstance(ZONE_SPECS[z], ZoneSpec)
            self.assertTrue(ZONE_SPECS[z].qualities)


class TestWhole(unittest.TestCase):
    def test_bind_bbox(self) -> None:
        frame = [0] * 64
        frame[8 * 2 + 3] = 1          # (3,2)
        frame[8 * 5 + 6] = 1          # (6,5)
        out = Whole().bind(frame)
        self.assertEqual(out["area"], 2)
        self.assertEqual(out["bbox"], (3, 2, 6, 5))
        self.assertEqual(out["label"], "W2")

    def test_empty_frame(self) -> None:
        out = Whole().bind([0] * 64)
        self.assertIsNone(out["label"])
        self.assertEqual(out["area"], 0)


class TestRings(unittest.TestCase):
    def test_sensor_capacity(self) -> None:
        s = SensorRing(capacity=2)
        self.assertTrue(s.push(1.0, 1))
        self.assertTrue(s.push(2.0, 2))
        self.assertFalse(s.push(3.0, 3))
        self.assertEqual(s.pop(), (1.0, 1))

    def test_actuator_clamp(self) -> None:
        a = ActuatorRing()
        a.submit(150)
        a.submit(-150)
        self.assertEqual(a.items[0][0], 100.0)
        self.assertEqual(a.items[1][0], -100.0)
        self.assertEqual(a.clamped, 2)

    def test_actuator_deadline(self) -> None:
        a = ActuatorRing()
        a.submit(10, deadline=3)
        self.assertEqual(a.missed(5), 1)
        self.assertEqual(a.missed(2), 0)


class TestScheduler(unittest.TestCase):
    def test_periods(self) -> None:
        s = Scheduler()
        due = [s.step()["due"] for _ in range(4)]
        self.assertEqual(due[0], [0, 1, 2])    # 首拍全跑
        self.assertEqual(due[1], [0])          # period 1
        self.assertEqual(due[2], [0])          # period 1
        self.assertEqual(due[3], [0, 1])       # period 1 + period 3


class TestRuntime(unittest.TestCase):
    def test_report_shape(self) -> None:
        r = runtime_demo()
        self.assertEqual(r["zones"], 7)
        self.assertEqual(r["gap"].kind, "N")   # 第一帧的缺口已被后来的匹配关闭
        self.assertGreater(r["SHORT"], 0)      # 第二帧换了图案，新缺口仍开着
        self.assertGreaterEqual(r["GND"], 1)   # 理由能回到 Ard
        self.assertEqual(r["whole"]["label"], "W8")
        self.assertEqual(r["clamped"], 1)

    def test_no_uq_anywhere(self) -> None:
        r = runtime_demo()
        self.assertNotIn("UQ", r)
        self.assertNotIn("uq", {k.lower() for k in r})


if __name__ == "__main__":
    unittest.main()
