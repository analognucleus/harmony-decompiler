# Setting up a Harmony 510 with your own devices

The Harmony 510 runs the same arch 9 firmware as the 525, so `tools/compose525.py`
can change its config too. This page is the recipe that worked on a real 510:
new devices with their own codes, keys, soft-key pages and power state, and an
activity that switches them on. It also lists what froze the remote and how to
get it back.

`tools/build_510.py` does the build from a plan file you write. Your devices go
in that file. Nothing in this page or the script is tied to one person's TV.

> **Tried on one remote only:** a Harmony 510, skin 68, firmware 3.4, hardware
> 1.0.0, in November 2026. It wrote, read back byte for byte and worked. Writing
> can still leave a remote unusable; the recovery below brought this one back,
> but nothing guarantees it will for yours. Same warning as the README.

## What worked, and what did not

Each step was tried as its own write, built from the same backup:

| operation | on the 510 |
|---|---|
| `add_device` | works |
| `add_power` | works |
| `delete_activity` (all of them) | works |
| `rename_device` + `rekey_device` (reuse an old device) | works |
| `add_activity` (built like an existing one) | works |
| `place_device`, `place_activity` | works |
| `delete_device` | **froze the remote after the write** (issue #57) |

So **never delete a device on a 510.** Reuse one you no longer need instead: give
it a new name, new codes, keys and pages. Devices you can't reuse just stay on
the Devices screen. `build_510.py` never calls `delete_device`.

The web page has a delete button for devices. It calls the same function, so
don't use it on a 510. The page's other features have not been tried on a 510.

## What you need

* Python 3 (standard library only) and this repository.
* [Concordance](https://github.com/jaymzh/concordance) to read and write the
  remote. On Fedora and Debian it is packaged as `concordance`. Its udev rule
  only applies when the remote is plugged in, so unplug and replug it after
  installing.
* Codes for your devices. Any of these works:
  * a Flipper `.ir` file, e.g. from
    [Flipper-IRDB](https://github.com/Lucaslhm/Flipper-IRDB);
  * Logitech's own codes as Pronto hex, from the
    [harmony-ir-archive](https://github.com/harmonic-afterglow/harmony-ir-archive);
  * a protocol, address and command you already know (NEC, Samsung32, SIRC, RC5,
    RC6 and the others `tools/flipper_ir.py` lists);
  * codes learned from the original remote, as raw durations.

## 1. Back up the remote

```sh
concordance --no-web --dump-config backup.EZHex
```

Keep this file. It is how you get the remote back if anything goes wrong.
Note the names of the devices and activities on it: the build prints them too.

## 2. Find the codes

For each device, collect the codes for every key you want, plus power. Discrete
**Power On** and **Power Off** codes are best: the remote keeps track of what is
on, and a toggle code gets out of step when someone uses the TV's own remote.

* **Flipper file:** point the plan's `ir_file` at it. The names on its `name:`
  lines are the names you use in the plan.
* **Typed codes:** put them in the plan's `signals`, as
  `{"protocol": "NEC", "address": "0x04", "command": "0x08"}`.
* **Pronto hex:** `{"pronto": "0000 006D ..."}`. Logitech's database entries in
  harmony-ir-archive come this way. If a TV's entry gives you a protocol and code
  instead (Sony SIRC 12/15 bit, NEC), use those.
* **Learned:** `{"type": "raw", "frequency": 38000, "data": [mark, space, ...]}`
  in microseconds. libconcord's `learn_from_remote` captures them with the 510
  itself.

Some newer TVs answer only **Power** over infrared and take every other key over
Bluetooth. For those, use the database codes for the model: they still work over
infrared, even if the TV's own remote doesn't send them that way.

## 3. Write the plan

Copy `tools/build_510.example.json` and change it. One entry per device:

| field | meaning |
|---|---|
| `name` | what the Devices screen shows (see the name rule below) |
| `ir_file`, `signals` | where the codes come from (step 2) |
| `keys` | 510 key -> signal name. The key names are `compose525.KEYS`: `VolumeUp`, `ChannelDown`, `Up`, `OK`, `Menu`, `Exit`, `Guide`, `Info`, `Prev`, `Play`, `Red`, `0`-`9`, `Star`, `Hash` and the rest |
| `lcd` | one to six pages of four soft keys beside the screen, each `["LABEL", "signal"]` or `null`, in reading order: top left, top right, bottom left, bottom right |
| `power` | `{"on": ..., "off": ..., "delay_tenths": 50}` or `{"toggle": ...}`. The delay is how long the remote waits for the device to wake up, in tenths of a second |
| `reuse` | the name of an existing device to turn into this one, instead of adding a new device |
| `place` | `[page, corner]` on the Devices screen, both counted from 0 |
| `repeat` | the keys that repeat while held; the default is volume, channel, arrows, rewind and fast forward |

Then the activities:

| field | meaning |
|---|---|
| `name` | what the Activities screen shows |
| `on` | the devices it switches on; every other device with a power state is switched off |
| `show` | the device whose screen and keys you get once it has started |
| `like` | the old activity it is copied from (default: the first one) |
| `place` | `[page, corner]` on the Activities screen |

`delete_activities` is `"all"` (the old activities go once the new ones exist) or
a list of names.

Rules that came from the 510:

* **Device names are drawn on two short lines**, each about 47 pixels wide. A
  name with a space splits over both (`Den TV`, `Sony A95L`); one long word
  without a space can be too wide and is refused.
* **Labels** are uppercase in Logitech's configs; labels of up to ten characters
  (`PLAY STORE`) fitted.
  The build refuses a character the remote's font can't draw.
* **Add new devices while the old ones still exist.** `add_power` needs the
  config's "all off" list, and a config with a single device has none.
* **A reused device keeps its power state** if it already had one: the old
  device's power code stays. Reuse one whose power code is a plain toggle or
  doesn't matter, or give the new device's power to a new device instead.
* **Keep one old activity until the new one is added.** New activities are
  copied from an old one. `build_510.py` adds yours first, then deletes the
  old ones. A config with no activities at all has not been tried on a 510.

## 4. Build

```sh
cd tools
python build_510.py ../backup.EZHex my-plan.json ../new.EZHex
```

It prints each step, then the devices, activities and power states of the new
config. Every compose operation checks its own result and refuses rather than
guessing. A refusal says what was wrong; fix the plan and build again. The
backup is never changed.

## 5. Look at it before writing

Open `new.EZHex` in the web page (**Open .EZHex**; nothing is sent to a remote) and press through the drawn remote: Devices, each device's pages,
the activity. Or draw every screen to files:

```sh
python render_525_screens.py ../new.EZHex --out rendered
```

## 6. Write it and read it back

Close the web page first (Concordance can't find the remote while the page
holds it).

```sh
concordance --no-web --write-config new.EZHex
concordance --no-web --dump-config readback.EZHex
cmp new.EZHex readback.EZHex && echo identical
```

Then try it on the TV: the activity, then each device's keys and soft keys.

## If the remote freezes

That is what `delete_device` did: after the write and restart, the remote showed
the activity screen, then froze and stopped showing up over USB. This brought it
back:

1. **Safe mode:** take the batteries out, hold **Off** while putting them back
   in. The screen says Safe Mode, and USB shows "Harmony Remote 4-3.4.0".
2. **Write the backup:**
   `concordance --no-web --write-config backup.EZHex`.
   In safe mode Concordance always ends with *"Error while verifying flash"*,
   even when the write is correct (Concordance issue #109: in safe mode the
   remote reports protocol 0 but answers with protocol 9 packets). To check the
   write, read the flash back with the protocol 9 packet lengths and compare it
   to the backup.
3. **Leave safe mode:** batteries out, hold **2** while putting them back in. The
   screen says UPGRADE SUCCESS and the remote starts normally ("0-3.4.0").
   Resetting it over USB just restarts it in safe mode again.
4. `concordance --no-web --dump-config check.EZHex` should match the backup.

Then build again without whatever froze it.
