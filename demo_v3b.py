"""V3B 复刻 SparkOS 的启动报告。

输出形状对齐 SparkOS 的 S4-U 日志，便于两边对照。
"""

from __future__ import annotations

from Body.v3b import runtime_demo


def main() -> dict:
    r = runtime_demo()

    print(f"V3B zones={r['zones']}")
    print(f"V3B method={r['method'][0]} score={r['method'][1]:.0f} "
          f"candidates={r['candidates']}")
    print(f"V3B A={r['A']} N={r['N']} N2C={r['N2C']} GND={r['GND']} "
          f"CLAIM={r['CLAIM']} SHORT={r['SHORT']} R={r['R']} ARD={r['ARD']}")
    print(f"V3B whole A={r['whole']['label']} area={r['whole']['area']} "
          f"bbox={r['whole']['bbox']}")
    print(f"V3B safety clamp={r['clamped']}")
    st = r["statement"]
    print(f"V3B said {st['statement']} subject={st['subject']} "
          f"was={st['was']} now={st['now']} reason={st['reason']}")
    print("V3B done")
    return r


if __name__ == "__main__":
    main()
