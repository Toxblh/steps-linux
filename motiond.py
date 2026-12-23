#!/usr/bin/python3
"""Lift-to-wake and step counter for OnePlus 6T. The SLPI does the detection (SEE sensors
"pickup" by OnePlus and "pedometer" by Qualcomm), this process only sleeps on the QRTR socket.

motiond              daemon (root: /dev/uinput)
motiond steps [N]    steps for the last N days (default 1: just today's number)
motiond --selftest   check the logic without hardware
Knobs via env: MOTION_LIFT=0 (no lift-to-wake), MOTION_STEPS=0 (no steps), MOTION_BATCH_S, MOTION_PROX_S,
MOTION_DPMS, MOTION_FILE.
"""
import fcntl, os, struct, sys, time

sys.path.insert(0, "/usr/local/lib/motiond")
import see

BATCH_S = int(os.environ.get("MOTION_BATCH_S", 30))    # how long the SLPI may hold step events
PROX_S = float(os.environ.get("MOTION_PROX_S", 1.0))   # how long after a pickup "far" still counts
DPMS = os.environ.get("MOTION_DPMS", "/sys/class/drm/card0-DSI-1/dpms")
FILE = os.environ.get("MOTION_FILE", "/var/lib/motiond/steps.csv")  # "YYYY-MM-DD,steps" per line
ON_CHANGE, DISABLE = 514, 10
EV_KEY, KEY_WAKEUP = 1, 143


def load():
    try:
        with open(FILE) as f:
            return {d: int(n) for d, n in (line.split(",") for line in f if line.strip())}
    except FileNotFoundError:
        return {}


def add_steps(n):
    days, today = load(), time.strftime("%F")
    days[today] = days.get(today, 0) + n
    with open(FILE + ".new", "w") as f:
        f.writelines(f"{d},{c}\n" for d, c in sorted(days.items()))
        f.flush()
        os.fsync(f.fileno())
    os.replace(FILE + ".new", FILE)


class Logic:
    """handle() takes SEE events; tick() must run at self.deadline."""

    def __init__(self, prox, screen_off, wake, steps):
        self.prox, self.screen_off, self.wake, self.steps = prox, screen_off, wake, steps
        self.count = 0          # last cumulative value from the pedometer
        self.deadline = None    # proximity is on until then
        self.lifted = False

    def handle(self, kind, mid, payload, now):
        pb = see.parse(payload)
        if kind == "pedometer" and mid in (775, 1028):   # config event carries the base value
            n = dict(pb)[1]
            if mid == 1028 and n != self.count:
                self.steps(n - self.count if n > self.count else n)
            self.count = n
        elif kind == "pickup" and mid == 1028:
            up = see.floats(pb)[0] > 0
            if up and not self.lifted and self.deadline is None and self.screen_off():
                self.deadline = now + PROX_S
                self.prox(True)
            self.lifted = up
        elif kind == "proximity" and mid == 769 and self.deadline and dict(pb)[1] == 0:
            self.stop()
            if self.screen_off():
                self.wake()

    def tick(self, now):
        if self.deadline and now >= self.deadline:
            print("motiond: lifted, but proximity is covered", flush=True)
            self.stop()

    def stop(self):
        self.deadline = None
        self.prox(False)


def make_uinput():  # same device as in dt2w
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    fcntl.ioctl(fd, 0x40045564, EV_KEY)       # UI_SET_EVBIT
    fcntl.ioctl(fd, 0x40045565, KEY_WAKEUP)   # UI_SET_KEYBIT
    fcntl.ioctl(fd, 0x405c5503, struct.pack("HHHH80sI", 0x06, 1, 2, 1, b"motiond", 0))  # UI_DEV_SETUP
    fcntl.ioctl(fd, 0x5501)                   # UI_DEV_CREATE
    return fd


def screen_off():
    try:
        with open(DPMS) as f:
            return f.read().strip() == "Off"
    except OSError:
        return False


def main():
    want = ["pickup", "proximity"] if os.environ.get("MOTION_LIFT") != "0" else []
    want += ["pedometer"] if os.environ.get("MOTION_STEPS") != "0" else []
    ufd = make_uinput()
    s = see.See()
    uid = {t: u[0] for t, u in s.lookup(want).items() if u}
    if len(uid) < len(want):
        sys.exit(f"motiond: SLPI does not advertise {set(want) - set(uid)}")
    kind = {u: t for t, u in uid.items()}

    def wake():
        print("motiond: lifted -> KEY_WAKEUP", flush=True)
        for c, v in ((KEY_WAKEUP, 1), (0, 0), (KEY_WAKEUP, 0), (0, 0)):
            os.write(ufd, struct.pack("llHHi", 0, 0, EV_KEY if c else 0, c, v))

    logic = Logic(lambda on: s.request(uid["proximity"], ON_CHANGE if on else DISABLE), screen_off, wake, add_steps)
    if "pickup" in uid:
        s.request(uid["pickup"], ON_CHANGE, wakeup=True)
    if "pedometer" in uid:
        s.request(uid["pedometer"], ON_CHANGE, batch_us=BATCH_S * 1_000_000)
    print("motiond: watching", *want, flush=True)
    while True:
        left = None if logic.deadline is None else max(0.01, logic.deadline - time.monotonic())
        for u, mid, _, payload in s.recv(left) or []:
            if u in kind:
                logic.handle(kind[u], mid, payload, time.monotonic())
        logic.tick(time.monotonic())


def selftest():
    log, off = [], [True]
    lg = Logic(lambda on: log.append(("prox", on)), lambda: off[0], lambda: log.append("wake"),
               lambda n: log.append(n))

    def pick(v, t):
        lg.handle("pickup", 1028, struct.pack("<BfBfBfBB", 13, v, 13, 0, 13, 0, 16, 3), t)

    def prox(near, t):
        lg.handle("proximity", 769, bytes([8, near, 16, 5]), t)

    def got():
        out, log[:] = log[:], []
        return out
    pick(0, 0); assert got() == []
    pick(1, 1); prox(0, 1.1); assert got() == [("prox", True), ("prox", False), "wake"], "lift wakes"
    pick(1, 2); assert got() == [], "still lifted"
    pick(0, 3); pick(1, 4); prox(1, 4.1); lg.tick(4.5); prox(0, 4.6)
    assert got() == [("prox", True), ("prox", False), "wake"], "out of the pocket in time"
    pick(0, 5); pick(1, 6); prox(1, 6.1); lg.tick(7.1); prox(0, 7.2)
    assert got() == [("prox", True), ("prox", False)], "in the pocket"
    off[0] = False; pick(0, 8); pick(1, 9); assert got() == [], "screen is on"
    for mid, n in ((775, 0), (1028, 3), (1028, 10), (1028, 2)):
        lg.handle("pedometer", mid, b"\x08" + bytes([n]), 0)
    assert got() == [3, 7, 2], "cumulative count, survives a counter reset"
    import tempfile
    global FILE
    with tempfile.TemporaryDirectory() as d:
        FILE = d + "/s.csv"
        add_steps(5); add_steps(6)
        assert list(load().values()) == [11]
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:2] == ["steps"]:
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 1
        if n == 1:
            print(load().get(time.strftime("%F"), 0))
        else:
            for d, c in sorted(load().items())[-n:]:
                print(d, c)
    elif sys.argv[1:] == ["--selftest"]:
        selftest()
    elif sys.argv[1:]:
        sys.exit(__doc__)
    else:
        main()
