"""Build a new Harmony 510 configuration from your backup and a plan file.

Offline: it reads a backup (.EZHex) and a plan (.json) and writes a new .EZHex.
Nothing here opens USB; write the result with Concordance yourself. The steps,
and why they are in this order, are in docs/HARMONY-510.md.

    python build_510.py backup.EZHex plan.json new.EZHex

The plan names the devices you want, where their codes come from (a Flipper
.ir file, or codes typed into the plan), which key sends what, the soft-key
pages, the power codes and the activities. build_510.example.json is a filled
in example with made-up devices.

It follows the order that worked on a real 510 (firmware 3.4):

  1. new devices are added, each with its power state;
  2. a device you no longer need is reused (renamed, given the new codes,
     keys and pages) instead of deleted: delete_device made the 510 freeze
     after the write (issue #57), so this script never calls it;
  3. the new activities are added, built like one the remote already has;
  4. the old activities are deleted, then everything is placed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import _paths  # noqa: F401
import analyze_525_ir as ir
import compose525 as c
import flipper_ir
import pronto

# keys that repeat while held; everything else sends once a press
REPEAT = {"VolumeUp", "VolumeDown", "ChannelUp", "ChannelDown",
          "Up", "Down", "Left", "Right", "Rewind", "FastForward"}


class PlanError(ValueError):
    pass


def _int(v):
    return int(v, 0) if isinstance(v, str) else int(v)


def load_signals(dev: dict, base: Path) -> dict:
    """Signal name -> signal, from the device's `ir_file` (a Flipper .ir file)
    and its `signals` (typed into the plan; these win on a name clash)."""
    out = {}
    if dev.get("ir_file"):
        for s in flipper_ir.parse((base / dev["ir_file"]).read_text()):
            out.setdefault(s["name"], s)
    for name, s in dev.get("signals", {}).items():
        s = dict(s, name=name)
        if "pronto" not in s:
            s.setdefault("type", "parsed")
            if s["type"] == "parsed":
                s["address"], s["command"] = _int(s["address"]), _int(s["command"])
        out[name] = s
    return out


def used_names(dev: dict) -> list:
    """Every signal the device's keys, pages and power use, once, in order."""
    names = list(dev.get("keys", {}).values())
    names += [item[1] for page in dev.get("lcd", []) for item in page if item]
    power = dev.get("power") or {}
    names += [power[k] for k in ("toggle", "on", "off") if power.get(k)]
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    return out


def commands(dev: dict, base: Path) -> tuple[list, list]:
    """(names, Commands) for the signals the device uses."""
    signals = load_signals(dev, base)
    held = {dev["keys"][k] for k in dev.get("repeat", REPEAT) if k in dev.get("keys", {})}
    names, cmds = used_names(dev), []
    for n in names:
        if n not in signals:
            raise PlanError(f"{dev['name']}: no signal named {n!r} "
                            f"(have: {', '.join(sorted(signals))})")
        s = signals[n]
        if "pronto" in s:
            cmds.append(pronto.command(n, s["pronto"], repeat=n in held))
        else:
            cmds.append(flipper_ir.command(n, s, repeat=n in held))
    return names, cmds


def lcd_of(dev: dict) -> list:
    return [[tuple(item) if item else None for item in page] for page in dev.get("lcd", [])]


def mode_of(raw: bytes, name: str) -> int:
    found = [d.mode for d in c.devices(raw) if d.name == name]
    if len(found) != 1:
        raise PlanError(f"no single device named {name!r}: {[d.name for d in c.devices(raw)]}")
    return found[0]


def power_args(dev: dict, names: list, offset: int = 0):
    """(on, off, delay) as add_power takes them, or None without power codes."""
    power = dev.get("power")
    if not power:
        return None
    on = power.get("on") or power.get("toggle")
    off = power.get("off") or power.get("toggle")
    if not on:
        raise PlanError(f"{dev['name']}: power needs 'toggle' or 'on' (and 'off')")
    return offset + names.index(on), offset + names.index(off), int(power.get("delay_tenths", 10))


def add_new(raw: bytes, dev: dict, base: Path) -> bytes:
    names, cmds = commands(dev, base)
    out, _ = c.add_device(raw, dev["name"], cmds, dev.get("keys", {}), lcd_of(dev))
    print(f"added device {dev['name']!r}: {len(cmds)} commands")
    p = power_args(dev, names)
    if p:
        out = c.add_power(out, mode_of(out, dev["name"]), p[0], p[1], delay_tenths=p[2])
        print(f"  power state added (on {names[p[0]]!r}, off {names[p[1]]!r})")
    return out


def reuse(raw: bytes, dev: dict, base: Path) -> bytes:
    old = dev["reuse"]
    out = raw
    if old != dev["name"]:
        out = c.rename_device(out, mode_of(out, old), dev["name"])
        print(f"reused device {old!r} as {dev['name']!r}")
    mode = mode_of(out, dev["name"])
    d = c._Doc(out)
    group = next(x.group for x in c.devices(out) if x.mode == mode)
    before = len(ir.ir_groups(d.blob, d.S)[group])
    names, cmds = commands(dev, base)
    out = c.rekey_device(out, mode, dict(zip(names, cmds)), dev.get("keys", {}),
                         lcd_of(dev) or None)
    print(f"  {len(cmds)} commands added, keys and pages rebound")
    if dev.get("power"):
        if dev["name"] in c.power_variables(out):
            print("  it already has a power state; that one is kept (see the guide)")
        else:
            p = power_args(dev, names, offset=before)
            out = c.add_power(out, mode, p[0], p[1], delay_tenths=p[2])
            print("  power state added")
    return out


def main() -> None:
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    src, plan_path, dst = (Path(a) for a in sys.argv[1:])
    if dst.resolve() == src.resolve():
        sys.exit("refusing to overwrite the backup")
    plan = json.loads(plan_path.read_text())
    base = plan_path.resolve().parent
    out = src.read_bytes()
    old_acts = [a.name for a in c.activities(out)]
    print("devices in the backup:", [d.name for d in c.devices(out)])
    print("activities in the backup:", old_acts)

    devs = plan.get("devices", [])
    for dev in devs:
        if not dev.get("reuse"):
            out = add_new(out, dev, base)
    for dev in devs:
        if dev.get("reuse"):
            out = reuse(out, dev, base)

    drop = plan.get("delete_activities", "all")
    drop = old_acts if drop == "all" else list(drop)
    for act in plan.get("activities", []):
        on = act.get("on", [])
        show = mode_of(out, act["show"]) if act.get("show") else None
        if old_acts:
            like = act.get("like", old_acts[0])
            out = c.add_activity(out, act["name"], like, on, writes=act.get("writes", {}), show=show)
        else:
            # not yet tried on a 510: the working build always had one to copy
            out = c.add_first_activity(out, act["name"], on, show, writes=act.get("writes", {}))
            old_acts = [act["name"]]
        print(f"added activity {act['name']!r}: on {on}")
    for name in drop:
        out = c.delete_activity(out, name)
        print(f"deleted activity {name!r}")

    for dev in devs:
        if dev.get("place"):
            out = c.place_device(out, mode_of(out, dev["name"]), *dev["place"])
    for act in plan.get("activities", []):
        if act.get("place"):
            out = c.place_activity(out, act["name"], *act["place"])

    dst.write_bytes(out)
    print("\ndevices:", [(d.name, f"page {d.page} corner {d.corner}") for d in c.devices(out)])
    print("activities:", [(a.name, f"page {a.page} corner {a.corner}") for a in c.activities(out)])
    print("power states:", c.power_variables(out))
    print(f"wrote {dst}, {len(out)} bytes. Nothing was sent to the remote.")


if __name__ == "__main__":
    try:
        main()
    except (PlanError, c.ComposeError, flipper_ir.FlipperError) as e:
        sys.exit(f"error: {e}")
