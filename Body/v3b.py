"""V3B：按基础规则重写的判定核心。

规则（设计者定稿，见 internal/设计原句_A-N-Ard-UQ-R.md）：

    A 区    肯定对象 · 肯定的理由 · 否定的理由
            "Ard 不足" 与 "Ard 不足已被知道" 这两类被肯定的认识及其理由
    N 区    被否定的判断本身
    R 区    "否定了某物"这件事的记录

    索引方向
        A 区的否定理由  → N 区的被否定对象   （不搬移对象）
        N 区的被否定判断 → A 区的否定理由   （回答"为什么否定它"）
        A 区的缺口认识  → Ard 坐标          （理由追溯到原始数据）

    运行顺序（六步，不可合并）
        缺口认识 → A/N 判定给方法 → 预期值 → 排序 → 执行 → 奖惩

三件不在架构里的事：
    不给结果定级或累计（没有 count / confidence / stability）
    不设长短期意向的类型
    不写"让系统追求更准的认识"
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, NamedTuple

ZONES = ("S", "F", "M", "P", "H", "T", "R")


def _hash(*parts: Any) -> str:
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, bytes):
            h.update(p)
        else:
            h.update(str(p).encode("utf-8", "replace"))
        h.update(b"\x00")
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- Ard
@dataclass(frozen=True)
class Raw:
    """一份原始数据。属于 A 区：存在本身即被肯定，不经判定。"""

    raw_id: str
    zone: str
    t: int
    payload: bytes
    owner: str = ""     # 属标签
    name: str = ""      # {区划}_{时间}[_后缀]
    sources: tuple = ()  # 构成它的从（向量场单元 → 原始像素）


@dataclass
class Index:
    """一条索引。匹配成功不移动原始数据，只加索引。"""

    kind: str           # "A" / "N" / "X"
    name: str
    targets: tuple
    t: int = 0
    label: str | None = None


class Ard:
    """原始数据区（属于 A 区）。

    属 / 从：
        从 = 原始数据，是索引源
        属 = 发起索引者，给被它索引的所有从一个统一标签
        以该标签，把标签下所有从作为一个整体压缩
    """

    def __init__(self) -> None:
        self.data: dict[str, Raw] = {}
        self.by_zone: dict[str, set[str]] = {z: set() for z in ZONES}
        self.by_owner: dict[str, set[str]] = {}
        self.by_token: dict[str, set[str]] = {}
        self.by_name: dict[str, str] = {}
        self.indexes: list[Index] = []
        # 内容索引：(区, 字节) -> raw 列表。判定用它代替全表扫。
        self.by_content: dict[tuple[str, bytes], list[str]] = {}
        # raw -> 它被哪些 kind 的索引指过。判定查它，O(1)。
        self.index_kinds: dict[str, set[str]] = {}
        self._units_cache: dict[tuple[str, int], set] = {}

    def add(self, zone: str, t: int, payload: bytes, owner: str = "",
            token: str | None = None, name: str = "",
            sources: tuple = ()) -> str:
        if zone not in ZONES:
            raise ValueError(f"unknown zone: {zone!r}")
        rid = _hash(zone, t, payload)
        if rid not in self.data:
            self.data[rid] = Raw(rid, zone, t, bytes(payload), owner,
                                 name, tuple(sources))
            self.by_zone[zone].add(rid)
            self.by_content.setdefault((zone, bytes(payload)), []).append(rid)
            self._units_cache.pop((zone, t), None)
        # 一条"从"可以被多个"属"索引；去重只影响存储，不影响索引
        if owner:
            self.by_owner.setdefault(owner, set()).add(rid)
        if token is not None:
            self.by_token.setdefault(token, set()).add(rid)
        if name and name not in self.by_name:
            self.by_name[name] = rid
        return rid

    # -- 索引：匹配成功不改动原始数据，只加一条索引 ----------------------
    def add_index(self, kind: str, name: str, targets, t: int = 0) -> "Index | None":
        # R 区的条目只被索引一次：已经有人索引过就不再打
        for target in targets:
            raw = self.data.get(target)
            if raw is not None and raw.zone == "R" and self.indexed_by(target):
                return None
        idx = Index(kind, name, tuple(targets), t)
        self.indexes.append(idx)
        for target in targets:
            self.index_kinds.setdefault(target, set()).add(kind)
        return idx

    def equal_in(self, zone: str, payload: bytes) -> list[str]:
        """同区、字节完全相等的已有原始数据。O(1) 查找，不全表扫。"""
        return self.by_content.get((zone, bytes(payload)), [])

    def of_kind(self, kind: str):
        return [i for i in self.indexes if i.kind == kind]

    def indexed_by(self, raw_id: str) -> set[str]:
        return self.index_kinds.get(raw_id, set())

    def name_of(self, raw_id: str) -> str:
        return self.data[raw_id].name if raw_id in self.data else ""

    def raw(self, rid: str) -> Raw:
        return self.data[rid]

    def zone_of(self, rid: str) -> str | None:
        r = self.data.get(rid)
        return r.zone if r else None

    # 属的压缩：同一标签下的所有从，作为一个整体
    def compressed(self, owner: str) -> bytes:
        ids = sorted(self.by_owner.get(owner, ()),
                     key=lambda i: (self.data[i].t, i))
        return b"".join(self.data[i].payload for i in ids)

    def digest(self, owner: str) -> str:
        return _hash(self.compressed(owner))

    def refs(self, owner: str) -> list[str]:
        return sorted(self.by_owner.get(owner, ()))

    # -- 落盘：Ard 要能保留下来 -------------------------------------------
    def dump(self, path: str) -> dict:
        """把原始数据原样写到磁盘：index.json + raw/<id>.bin。"""
        import json
        import os

        os.makedirs(os.path.join(path, "raw"), exist_ok=True)
        index = []
        for rid, r in self.data.items():
            fn = os.path.join("raw", rid + ".bin")
            with open(os.path.join(path, fn), "wb") as f:
                f.write(r.payload)
            index.append({"raw_id": rid, "zone": r.zone, "t": r.t,
                          "owner": r.owner, "file": fn, "size": len(r.payload)})
        meta = {"count": len(self.data),
                "per_zone": {z: len(ids) for z, ids in self.by_zone.items()},
                "per_owner": {o: len(ids) for o, ids in self.by_owner.items()}}
        with open(os.path.join(path, "index.json"), "w", encoding="utf-8") as f:
            json.dump({"meta": meta, "items": index}, f, ensure_ascii=False)
        return meta

    @classmethod
    def load(cls, path: str) -> "Ard":
        import json
        import os

        with open(os.path.join(path, "index.json"), encoding="utf-8") as f:
            data = json.load(f)
        ard = cls()
        for it in data["items"]:
            with open(os.path.join(path, it["file"]), "rb") as f:
                payload = f.read()
            ard.add(it["zone"], it["t"], payload, it["owner"])
        return ard


# ---------------------------------------------------------------- 认识
@dataclass
class Rec:
    """一条认识。kind="A" 在 A 区，kind="N" 在 N 区。"""

    id: str
    kind: str                       # "A" / "N"
    zone: str
    t: int
    key: Any = None                 # 这次认识的可比较表示
    gap: bool = False               # 缺口认识：关于 Ardd 不足的肯定
    grounds: list[str] = field(default_factory=list)   # Ard 的 raw id（从）
    owner: str | None = None        # 属标签
    claim_id: str | None = None     # N → 否定理由（反向索引）
    label: str | None = None        # 系统自己形成的标签（读法一）

    @property
    def in_a(self) -> bool:
        return self.kind == "A"


@dataclass
class Claim:
    """否定判断本身。它是一条 A 级知识，理由在 A 区。"""

    id: str
    target: str                 # 被否定的那条认识（N 区）
    reason: str                 # 否定理由的那条认识（A 区）
    t: int


class Judgment:
    """A/N 判定机制。三种输出都是高级认识：

        匹配上            → 复用已有的 A
        匹配不上          → 在 A 区开一条缺口认识（不是 N，不是第三种状态）
        认出但判不成立    → N（旧 A 迁入 N 区，理由在 A 区）
    """

    def __init__(self, ard: Ard | None = None, record: "Record" | None = None,
                 failure_mode: str = "one") -> None:
        self.ard = ard or Ard()
        self.record = record or Record(self.ard)
        self.record.ard = self.ard
        # 比对失败记几条 N 索引：one = 一条（默认）；each = 每次比对都记
        self.failure_mode = failure_mode
        self.recs: dict[str, Rec] = {}
        self.claims: dict[str, Claim] = {}

    # -- 惩罚与奖励：挂在判定事件上 ------------------------------------
    def _rwd(self, kind: str, ref: str) -> None:
        self.record.add("reward", ref, value=reward(kind), note=kind)

    # -- 肯定 --------------------------------------------------------
    def affirm(self, zone: str, t: int, key: Any = None,
               grounds: list[str] | None = None,
               owner: str | None = None) -> Rec:
        rid = _hash("A", zone, t, key)
        rec = Rec(rid, "A", zone, t, key, False,
                  list(grounds or ()), owner)
        self.recs[rid] = rec
        # A 区不绑定奖励：成立一条肯定认识本身不加分
        return rec

    # -- 部分判定：在 Ard 区内按字节相等比 ---------------------------------
    def judge_part(self, zone: str, t: int, name: str, payload: bytes,
                   sources: tuple = ()):
        """一个比对单位的判定。

        规则：
            匹配到被 A 非 Ard 索引的 → A 区加索引
            匹配到裸 Ard            → A 区加索引（Ard 匹配到了 Ard）
            匹配到被 N 区索引的     → N 区加索引
            每次比对不相等          → N 区加一条索引，名字 "原始数据=匹配对象"
            全都不匹配              → 建立"缺口存在"的肯定认识，索引该原始数据
        """
        from .field import cell_name  # 仅用于缺省命名，保持依赖单向
        rid = self.ard.add(zone, t, payload, name=name, sources=sources)
        others = [r for r in self.ard.equal_in(zone, payload) if r != rid]

        if not others:
            compared = [r for r in self.ard.by_zone[zone] if r != rid]
            if compared:
                if self.failure_mode == "each":
                    for r in compared:
                        self.ard.add_index(
                            "N", f"{name}={self.ard.name_of(r)}", (rid,), t)
                else:
                    r = compared[0]
                    self.ard.add_index(
                        "N", f"{name}={self.ard.name_of(r)}", (rid,), t)
            gap = self._open_gap_for(zone, t, name, rid)
            return ("gap", gap)

        a_hit = [r for r in others if "A" in self.ard.indexed_by(r)]
        n_hit = [r for r in others if "N" in self.ard.indexed_by(r)]
        bare = [r for r in others if not self.ard.indexed_by(r)]

        if a_hit or bare:
            target = (a_hit or bare)[0]
            self.ard.add_index("A", name, (target,), t)
            # 方案 A：这份原始数据此前被某条缺口认识索引着，
            # 现在匹配上了，那条"不足"不再成立 → 否定它
            self._close_gaps_on(target, zone, t)
            return ("A", target)
        target = n_hit[0]
        self.ard.add_index("N", name, (target,), t)
        return ("N", target)

    def judge_frame(self, zone: str, t: int, pixels: bytes, w: int, h: int,
                    cells: int = 16, bins: int = 4):
        """一帧的整体判定：像素进 Ard，向量场单元逐个判定。"""
        from .field import encode_frame, pixel_name, whole_name, cell_name
        px = self.ard.add(zone, t, pixels, name=pixel_name(zone, t))
        units = encode_frame(pixels, w, h, cells, bins)
        results = []
        for k, unit in enumerate(units):
            r = self.judge_part(zone, t, cell_name(zone, t, k), unit,
                                sources=(px,))
            results.append(r)
        matched = [r for r in results if r[0] != "gap"]
        if matched and len(matched) < len(results):
            # 整体索引：匹配上的部分 + 没匹配上的部分
            targets = tuple(self.ard.by_name.get(cell_name(zone, t, k))
                            for k, _ in enumerate(results))
            self.ard.add_index("A", whole_name(zone, t),
                               tuple(x for x in targets if x), t)
        return results

    def _close_gaps_on(self, raw_id: str, zone: str, t: int) -> None:
        """被这份原始数据索引着的缺口，现在匹配上了 → 迁入 N。"""
        for idx in list(self.ard.indexes):
            if not (idx.kind == "A" and raw_id in idx.targets):
                continue
            gap = self.recs.get(idx.name)
            if gap is None or not gap.gap or gap.kind != "A":
                continue
            reason = self.affirm(zone, t, key=f"covered:{raw_id}",
                                 grounds=[raw_id])
            self.negate(gap, reason, t=t)

    def link_cross(self, t: int) -> "Index | None":
        """跨区映射：同一内部时间、不同区划的数据挂在一起。

        这是"这段时间里同时有画面和声音"这条关系的落点。
        """
        raws = [r for z in ZONES if z != "R"
                for r in self.ard.by_zone[z] if self.ard.raw(r).t == t]
        if len({self.ard.raw(r).zone for r in raws}) < 2:
            return None
        return self.ard.add_index("X", f"X_{t}", tuple(raws), t)

    def _open_gap_for(self, zone: str, t: int, name: str, rid: str) -> Rec:
        gid = _hash("GAP", zone, t, name)
        partners = [r for z in ZONES if z != "R" and z != zone
                    for r in self.ard.by_zone[z] if self.ard.raw(r).t == t]
        gap = Rec(gid, "A", zone, t, name, True,
                  [rid] + partners[:2], None)
        self.recs[gid] = gap
        self.ard.add_index("A", gap.id, (rid,), t)
        self.record.add("gap_open", gid, t, f"zone={zone} unit={name}")
        self._rwd("contradiction", gid)      # 问题产生 −1
        return gap

    # -- 标签：由父级压缩产生，系统自己形成，不借人类符号 ------------------
    def compress(self, sources) -> bytes:
        """把一组从压成字节。从可以是原始数据、另一条认识、或一条记录。"""
        chunks = []
        for src in sources:
            if src in self.ard.data:
                chunks.append(self.ard.data[src].payload)
            elif src in self.recs:
                chunks.append(self.compress(self.recs[src].grounds))
            elif src in self.record.by_id:
                chunks.append(self.compress(self.record.by_id[src].sources))
            else:
                chunks.append(str(src).encode("utf-8", "replace"))
        return b"\x1f".join(chunks)

    def signature(self, sources, ref: str | None = None) -> str:
        """标签 = 自身身份的哈希 + 所有从的整体压缩。"""
        material = self.compress(sources)
        if ref:
            material = ref.encode("utf-8", "replace") + b"|" + material
        return "L" + _hash(material)

    def name(self, ref: str) -> str | None:
        """给一条认识或一条记录打标签。只在判定要求时调用。"""
        if ref in self.recs:
            rec = self.recs[ref]
            if rec.label is None:
                rec.label = self.signature(rec.grounds, ref=ref)
            return rec.label
        if ref in self.record.by_id:
            entry = self.record.by_id[ref]
            if entry.label is None:
                self.record.set_label(ref, self.signature(entry.sources, ref=ref))
            return self.record.by_id[ref].label
        return None

    def label_index(self, idx: "Index") -> str:
        """给一条索引打标签：它是它所有从的属。"""
        if idx.label is None:
            idx.label = self.signature(idx.targets, ref=idx.name or idx.kind)
        return idx.label

    def label_gap(self, gap: Rec) -> str:
        """缺口的标签：它索引的原始数据 + 同时刻跨区数据一起压。"""
        return self.signature(gap.grounds, ref=gap.id)

    def label_of(self, ref: str) -> str | None:
        if ref in self.recs:
            return self.recs[ref].label
        if ref in self.record.by_id:
            return self.record.by_id[ref].label
        return None

    # -- 说：说一句话，就是形成一条新的属 --------------------------------
    def say(self, sources, t: int = 0) -> str:
        labels = [self.label_of(s) or self.name(s) or s for s in sources]
        rid = self.record.add("say", sources[0] if sources else "", t,
                              value=list(labels), sources=list(sources))
        return self.record.set_label(rid, self.signature(list(sources), ref=rid))

    def history_statement(self, rec: Rec, t: int = 0) -> dict:
        """就"这条被否定的认识我原先是肯定它的"形成一条陈述。"""
        claim = self.claim_of(rec)
        if claim is None:
            return {}
        entry = self.record.find("negate", rec.id)
        sources = [rec.id, claim.reason] + ([entry.id] if entry else [])
        stmt = self.say(sources, t)
        return {
            "statement": stmt,
            "subject": self.name(rec.id),
            "reason": self.name(claim.reason),
            "event": self.name(entry.id) if entry else None,
            "was": "A",
            "now": rec.kind,
        }

    # -- 双向查询 ----------------------------------------------------
    def open_gaps(self) -> list[Rec]:
        return [r for r in self.recs.values() if r.kind == "A" and r.gap]

    # -- 否定 --------------------------------------------------------
    def negate(self, target: Rec, reason: Rec, t: int = 0) -> Claim:
        """把一条肯定认识判为不成立。

        对象留在 N 区（同一份记录，改 kind），理由留在 A 区，
        R 区记一笔"否定了某物"。
        """
        cid = _hash("CLAIM", target.id, reason.id)
        claim = Claim(cid, target.id, reason.id, t)
        self.claims[cid] = claim
        target.kind = "N"
        target.claim_id = cid
        self.record.add("negate", target.id, t, f"reason={reason.id}")
        if target.gap:
            self._rwd("resolution", target.id)   # 认识使问题减少 +2
        return claim

    def claim_of(self, rec: Rec) -> Claim | None:
        """N → 理由。直接跳，不扫数组。"""
        return self.claims.get(rec.claim_id) if rec.claim_id else None

    def why(self, rec: Rec) -> list:
        """回答"我为什么否定它"：N → 理由 → 理由的 Ard。
        再往下一跳由 reasons_raw() 完成。
        """
        claim = self.claim_of(rec)
        return [] if claim is None else [self.recs[claim.reason]]

    def raw_of(self, rec: Rec) -> list[str]:
        """认识的依据：直接 grounds，或经理由再跳一层。"""
        if rec.grounds:
            return list(rec.grounds)
        return [rid for r in self.why(rec) for rid in r.grounds]

    # -- 方法（A/N 判定给方法）---------------------------------------
    def gap_structure(self, gap: Rec) -> dict:
        """缺口的结构：同一个整体里，哪部分已知、哪部分未知、别的区知道什么。"""
        t = gap.t
        own = gap.grounds[0] if gap.grounds else None
        same = [r for r in self.ard.by_zone[gap.zone]
                if self.ard.raw(r).t == t and r != own]
        known = [r for r in same if "A" in self.ard.indexed_by(r)]
        unknown = [r for r in same if not self.ard.indexed_by(r)]
        cross = [r for z in ZONES if z not in ("R", gap.zone)
                 for r in self.ard.by_zone[z] if self.ard.raw(r).t == t]
        return {
            "own": own,
            "known": known,
            "unknown_peers": unknown,
            "cross": cross,
            "cross_known": [r for r in cross if "A" in self.ard.indexed_by(r)],
        }

    # -- M 区映射：方法从历史映射里来 ------------------------------------
    def link_m(self, raw_id: str, m_raw: str, t: int = 0):
        """把一份数据挂到造成它的 M 区数据上。"""
        return self.ard.add_index("M", f"M_{raw_id}", (raw_id, m_raw), t)

    def m_of(self, raw_id: str) -> list[str]:
        return [i.targets[1] for i in self.ard.indexes
                if i.kind == "M" and i.targets and i.targets[0] == raw_id]

    def units_at(self, zone: str, t: int) -> set:
        """某个时刻某个区的全部单元（作为可比较的集合）。带缓存。"""
        key = (zone, t)
        cached = self.ard._units_cache.get(key)
        if cached is None:
            cached = {self.ard.data[r].payload for r in self.ard.by_zone[zone]
                      if self.ard.data[r].t == t}
            self.ard._units_cache[key] = cached
        return cached

    def candidates_with_m(self) -> list[tuple[str, set]]:
        """所有带 M 映射的对象及其单元集。"""
        out = []
        for idx in self.ard.indexes:
            if idx.kind != "M" or not idx.targets:
                continue
            raw = idx.targets[0]
            if raw not in self.ard.data:
                continue
            r = self.ard.data[raw]
            out.append((raw, self.units_at(r.zone, r.t)))
        return out

    def propose_from_mappings(self, gap: Rec, acc=None, zone: str | None = None):
        """方法清单：从带 M 映射的候选里来。

        两条路：
            相似度最高（并列都算）        → 它的 M 映射进清单
            单元集完全包含在问题里        → 它的 M 映射也进清单
        排序：R 区增量奖惩总值，从高到低。
        """
        acc = acc or {}
        zone = zone or gap.zone
        problem = self.units_at(zone, gap.t)

        rows = []
        for raw, units in self.candidates_with_m():
            if not units:
                continue
            inter = len(units & problem)
            union = len(units | problem)
            rows.append({"raw": raw, "units": units,
                         "sim": inter / union if union else 0.0,
                         "contained": units <= problem,
                         "m": self.m_of(raw)})

        picked = []
        if rows:
            top = max(r["sim"] for r in rows)
            picked += [r for r in rows if r["sim"] == top]
        picked += [r for r in rows if r["contained"]]

        seen = set()
        out = []
        for r in picked:
            for m in r["m"]:
                if m in seen:
                    continue
                seen.add(m)
                out.append({"m": m, "from": r["raw"], "sim": r["sim"],
                            "value": acc.get(m, 0.0)})
        out.sort(key=lambda x: (-x["value"], -x["sim"]))
        return out

    def propose(self, gap: Rec, actions=None,
                feasible: Callable[[Any, Rec], bool] | None = None):
        """候选从缺口自身的结构产生；只针对未知的那一部分。

        actions 不给时由判定自己生成：
            recover:<缺口名>    只补这一个未匹配的部分
            align:<缺口名>      借助同一时刻已知的另一区数据去补
        """
        struct = self.gap_structure(gap)
        if actions is None:
            actions = [f"recover:{gap.key}"]
            if struct["cross_known"]:
                actions.append(f"align:{gap.key}")
        feasible = feasible or (lambda a, g: False)
        out = []
        for i, action in enumerate(actions):
            ok = bool(feasible(action, gap))
            m = Method(f"m{i}", action, gap.id)
            m.judged = "A" if ok else "N"
            # 判 A = 预计这次能消解这个缺口；判 N = 帮不上，不做，所以没有事件
            m.predicted = "resolution" if ok else None
            m.reason = None if ok else "cannot cover the gap"
            out.append(m)
        return out


# ---------------------------------------------------------------- 方法
@dataclass
class Method:
    """一个候选方法。它不带分数——分数由奖励函数现算。"""

    id: str
    action: Any
    gap_id: str
    judged: str = "proposed"        # proposed / A / N
    predicted: str | None = None    # 预判的事件种类：resolution / completion / contradiction
    reason: str | None = None
    source: str = "external"


# 奖励函数：只有这一张表，只有这一处定义（与 Body/reward.py 一致）
REWARD = {
    "resolution": 2.0,      # 认识使问题减少
    "contradiction": -1.0,  # 问题（Ard 缺口）产生
}
# 没有 completion：A 区不绑定奖励机制。
# None 也不绑定任何区：方案计算里，认识既不减少也不增多问题，就是 0。
SELF_DISCOUNT = 0.1         # 自己给自己发的奖励要打折


def reward(kind: str | None, source: str = "external") -> float:
    v = REWARD.get(kind, 0.0)
    return v * SELF_DISCOUNT if source == "self" else v


class MethodBook:
    """方法 → 奖励函数算值 → 取最高 → 执行 → 记账。

    没有单独的"预期值"层：预判的事件种类直接喂给 reward()，
    执行之后把实际的事件种类再喂给同一个 reward() 记账。
    """

    def __init__(self, record: "Record") -> None:
        self.record = record
        self.methods: dict[str, Method] = {}

    def adopt(self, methods) -> list[Method]:
        for m in methods:
            self.methods[m.id] = m
        return list(methods)

    def value(self, m: Method) -> float:
        """这个方法值多少：奖励函数作用在预判的事件种类上。"""
        return reward(m.predicted, m.source)

    def rank(self) -> list[tuple[str, float]]:
        return sorted(((m.id, self.value(m)) for m in self.methods.values()),
                      key=lambda x: -x[1])

    def choose(self) -> Method | None:
        ranked = self.rank()
        return self.methods[ranked[0][0]] if ranked else None

    def settle(self, m: Method, actual: str | None = None) -> None:
        """执行发生。

        奖惩不由"执行了这个动作"产生，而由执行引发的判定事件产生
        （新的肯定、缺口的关闭、矛盾的发现）。这里只留一条执行痕迹。
        """
        self.record.add("execute", m.id,
                        note=f"action={m.action} kind={actual or m.predicted}")


# ---------------------------------------------------------------- R
class RecordEntry(NamedTuple):
    """一条记录。它也是"属"：它的从是它引用的东西。"""

    kind: str
    ref: str
    t: int
    value: Any = None
    note: str = ""
    id: str = ""
    sources: tuple = ()
    label: str | None = None
    raw_id: str = ""


class Record:
    """记录区：数据的存在与调动经历。

    每条记录有 id 和 sources，因此可以被索引、被打标签、被谈论。
    """

    def __init__(self, ard: "Ard" | None = None) -> None:
        self.ard = ard
        self.events: list[RecordEntry] = []
        self.by_id: dict[str, RecordEntry] = {}
        self._seq = 0

    def add(self, kind: str, ref: str, t: int = 0, value: Any = None,
            note: str = "", sources=None) -> str:
        rid = _hash("R", kind, ref, t, len(self.events))
        src = tuple(sources) if sources is not None else ((ref,) if ref else ())
        entry = RecordEntry(kind, ref, t, value, note, rid, src, None, "")
        # R 也是 Ard 里的数据：整条记录按字节存进去
        if self.ard is not None:
            payload = f"{kind}|{ref}|{t}|{value}|{note}".encode("utf-8", "replace")
            raw = self.ard.add("R", t, payload, name=f"R_{self._seq}")
            entry = entry._replace(raw_id=raw)
            self._seq += 1
        self.events.append(entry)
        self.by_id[rid] = entry
        return rid

    def set_label(self, rid: str, label: str) -> str:
        e = self.by_id[rid]
        self.by_id[rid] = e._replace(label=label)
        self.events[self.events.index(e)] = self.by_id[rid]
        return label

    def of(self, kind: str) -> list[RecordEntry]:
        return [e for e in self.events if e.kind == kind]

    def find(self, kind: str, ref: str) -> RecordEntry | None:
        for e in reversed(self.events):
            if e.kind == kind and e.ref == ref:
                return e
        return None


# ---------------------------------------------------------------- 一条完整链路
def run_cycle(frame: bytes, w: int = 16, h: int = 12, t: int = 0,
              zone: str = "F", cells: int = 16, bins: int = 4,
              actions=None, feasible=None, acquire=None):
    """缺口 → A/N 判定给方法 → 奖励函数算值 → 取最高 → 执行 → 奖惩。

    输入是字节：一帧像素。判定在 Ard 内按字节相等做。
        frame     这一帧像素
        acquire   (action) -> (frame2, w2, h2) 或 None，执行结果
    """
    record = Record()
    ard = Ard()
    judge = Judgment(ard, record)

    results = judge.judge_frame(zone, t, frame, w, h, cells, bins)
    gaps = [r[1] for r in results if r[0] == "gap"]
    if not gaps:
        return {"gap": None, "results": results, "chosen": None,
                "record": record, "ard": ard}

    # 缺口按发现顺序处理（L2 撤回：缺口排序不做）
    gap = gaps[0]
    methods = judge.propose(gap, actions, feasible)
    book = MethodBook(record)
    book.adopt(methods)
    chosen = book.choose()

    got = acquire(chosen.action) if acquire and chosen else None
    if got is not None:
        frame2, w2, h2 = got
        judge.judge_frame(zone, t + 1, frame2, w2, h2, cells, bins)
        book.settle(chosen)

    return {
        "gap": gap,
        "results": results,
        "methods": methods,
        "rank": book.rank(),
        "chosen": chosen,
        "record": record,
        "ard": ard,
    }


# ---------------------------------------------------------------- 六区元信息
@dataclass(frozen=True)
class ZoneSpec:
    code: str
    name: str
    unit: str
    rate_hz: float
    qualities: tuple[str, ...]


ZONE_SPECS = {
    "S": ZoneSpec("S", "Sound", "sample", 48000.0,
                  ("音高", "音色", "音节边界", "说话人", "语气")),
    "F": ZoneSpec("F", "Frame", "pixel", 30.0,
                  ("亮度", "色温", "纹理", "遮挡", "运动视差")),
    "M": ZoneSpec("M", "Motion", "sample", 0.0,
                  ("加速度", "转向", "里程", "打滑", "接触冲击")),
    "P": ZoneSpec("P", "Pressure", "Pa", 0.0,
                  ("力度", "硬度", "摩擦", "滑移", "抓握稳定")),
    "H": ZoneSpec("H", "Humidity", "%RH", 0.0,
                  ("含水", "表面潮湿", "结露", "干燥")),
    "T": ZoneSpec("T", "Temperature", "°C", 0.0,
                  ("温度", "热流方向", "危险高温", "低温脆性")),
    # R 也是一种感知：感知到自己想了什么、做了什么
    "R": ZoneSpec("R", "Record", "record", 0.0,
                  ("经历", "迁移", "奖惩", "时间")),
}


# ---------------------------------------------------------------- 整体绑定
class Whole:
    """把一帧像素绑成一个整体：包围盒、面积、中心、标签。"""

    def __init__(self, width: int = 8, height: int = 8) -> None:
        self.width = width
        self.height = height

    def bind(self, frame) -> dict:
        w, h = self.width, self.height
        px = list(frame)[: w * h]
        xs, ys = [], []
        for i, v in enumerate(px):
            if v:
                xs.append(i % w)
                ys.append(i // w)
        if not xs:
            return {"area": 0, "bbox": None, "center": None, "label": None}
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        area = len(xs)
        center = (sum(xs) / area, sum(ys) / area)
        return {"area": area, "bbox": (x0, y0, x1, y1),
                "center": center, "label": f"W{area}"}


# ---------------------------------------------------------------- 传感器 / 执行器
class SensorRing:
    """传感器环形缓冲：值 + 时间戳。"""

    def __init__(self, capacity: int = 8) -> None:
        self.capacity = capacity
        self.items: list[tuple[float, int]] = []

    def push(self, value: float, tick: int) -> bool:
        if len(self.items) >= self.capacity:
            return False
        self.items.append((value, tick))
        return True

    def pop(self):
        return self.items.pop(0) if self.items else None


class ActuatorRing:
    """执行器环形缓冲 + 安全包络 [-100, 100]。"""

    LIMIT = 100

    def __init__(self, capacity: int = 8) -> None:
        self.capacity = capacity
        self.items: list[tuple[float, int]] = []
        self.clamped = 0

    def submit(self, value: float, deadline: int = 0) -> bool:
        v = float(value)
        if v > self.LIMIT:
            v = float(self.LIMIT)
            self.clamped += 1
        elif v < -self.LIMIT:
            v = float(-self.LIMIT)
            self.clamped += 1
        if len(self.items) >= self.capacity:
            return False
        self.items.append((v, deadline))
        return True

    def pop(self):
        return self.items.pop(0) if self.items else None

    def missed(self, now: int) -> int:
        return sum(1 for _, d in self.items if d and now > d)


# ---------------------------------------------------------------- 定时调度
class Scheduler:
    """周期计数器 + 三个周期行为（period / deadline 统计）。"""

    def __init__(self, periods=(1, 3, 5), deadlines=(1, 5, 10)) -> None:
        self.tick = 0
        self.periods = list(periods)
        self.deadlines = list(deadlines)
        self.runs = [0] * len(self.periods)
        self.misses = [0] * len(self.periods)
        self.last = [-99] * len(self.periods)

    def step(self) -> dict:
        self.tick += 1
        due = []
        for i, p in enumerate(self.periods):
            if self.tick - self.last[i] >= p:
                self.last[i] = self.tick
                self.runs[i] += 1
                if self.tick > self.deadlines[i]:
                    self.misses[i] += 1
                due.append(i)
        return {"tick": self.tick, "due": due}


# ---------------------------------------------------------------- 复刻 SparkOS 的启动报告
def _synth_frame(pattern: int, w: int, h: int) -> bytes:
    """造一帧：几种可区分的条纹图案，用来演示判定。"""
    out = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            if pattern == 0:
                out[y * w + x] = 255 if (x // 2) % 2 else 0
            elif pattern == 1:
                out[y * w + x] = 255 if (y // 2) % 2 else 0
            else:
                out[y * w + x] = 0
    return bytes(out)


def runtime_demo(ticks: int = 6) -> dict:
    """尽量对上 SparkOS S4-U 的日志形状。"""
    record = Record()
    ard = Ard()
    judge = Judgment(ard, record)
    w, h = 16, 12

    # 第一帧：全新的东西 → 开缺口
    f0 = _synth_frame(0, w, h)
    r0 = judge.judge_frame("F", 0, f0, w, h)
    gap = next((r[1] for r in r0 if r[0] == "gap"), None)

    # A/N 判定给方法
    methods = judge.propose(gap, ["look", "wait"], lambda a, g: a == "look")
    book = MethodBook(record)
    book.adopt(methods)
    chosen = book.choose()

    # 执行：世界给出同一帧 → 匹配成功 → 缺口按方案 A 迁入 N
    book.settle(chosen)
    r1 = judge.judge_frame("F", 1, f0, w, h)

    # 第二帧：换一种图案 → 新缺口
    f1 = _synth_frame(1, w, h)
    r2 = judge.judge_frame("F", 2, f1, w, h)

    # 就"这条被否定的认识我原先是肯定它的"形成一条陈述
    statement = judge.history_statement(gap, t=3) if gap is not None else {}

    # 传感器 / 执行器 / 调度
    sensor = SensorRing()
    actuator = ActuatorRing()
    sched = Scheduler()
    for _ in range(ticks):
        st = sched.step()
        raw = 80 - (st["tick"] - 1) * 10
        sensor.push(raw, st["tick"])
        actuator.submit(50 - raw, st["tick"])
    actuator.submit(150, 0)
    whole = Whole().bind([0] * 16 + [1] * 8 + [0] * 40)

    a_idx = [i for i in ard.indexes if i.kind == "A"]
    n_idx = [i for i in ard.indexes if i.kind == "N"]
    return {
        "zones": len(ZONE_SPECS),
        "method": book.rank()[0] if book.rank() else None,
        "candidates": len(methods),
        "A": len(a_idx),
        "N": len(n_idx),
        "N2C": sum(1 for r in judge.recs.values()
                   if not r.in_a and judge.claim_of(r) is not None),
        "GND": sum(1 for r in judge.recs.values()
                   if not r.in_a and bool(judge.raw_of(r))),
        "CLAIM": len(judge.claims),
        "SHORT": len(judge.open_gaps()),
        "R": len(record.events),
        "ARD": len(ard.data),
        "clamped": actuator.clamped,
        "whole": whole,
        "gap": gap,
        "statement": statement,
        "record": record,
        "ard": ard,
    }
