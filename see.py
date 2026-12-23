#!/usr/bin/python3
"""Minimal Qualcomm SEE (Sensor Execution Environment) client: raw QRTR + QMI SSC + protobuf, stdlib only.

see.py                 list every known data type the SLPI advertises, with attributes
see.py TYPE [HZ] [S]   stream TYPE for S seconds (HZ 0 = on-change request)
"""
import socket, struct, sys, time

SSC = 400
MAGIC_LOOKUP = 0xabababababababab
TYPES = """registry suid timer interrupt async_com_port accel gyro mag accel_cal gyro_cal mag_cal
motion_detect amd rmd sig_motion pedometer pedometer_wrist step_detect tilt tilt_to_wake wrist_tilt_gesture
device_orient bring_to_ear facing basic_gestures multishake pickup oem1 op_motion_detect pocket offbody_detect
stationary_detect psmd aont dpc cmc cm activity_recognition ccd ccd_walk free_fall double_tap gravity linear_acceleration rotv
game_rv geomag_rv gyro_rot_matrix fmv mag_fusion resampler threshold data_acquisition_engine device_mode direct_channel
ambient_light proximity rgb sar pressure hall humidity ambient_temperature sensor_temperature diag_sensor remote_proc_state
distance_bound heart_rate ppg thermopile ultra_violet hinge_angle signal_generator da_test persist_test""".split()


def varint(n):
    out = b""
    while n > 0x7f:
        out += bytes([n & 0x7f | 0x80])
        n >>= 7
    return out + bytes([n])


def blob(field, data):
    return varint(field << 3 | 2) + varint(len(data)) + data


def parse(buf):
    """protobuf message -> list of (field, value); fixed32/64 stay raw bytes."""
    out, i = [], 0

    def rd():
        nonlocal i
        n = s = 0
        while True:
            b = buf[i]
            i += 1
            n |= (b & 0x7f) << s
            s += 7
            if b < 0x80:
                return n
    while i < len(buf):
        key = rd()
        wire = key & 7
        if wire == 0:
            val = rd()
        else:
            size = {1: 8, 5: 4}.get(wire) or (rd() if wire == 2 else None)
            if size is None or i + size > len(buf):
                raise ValueError("bad protobuf")
            val = buf[i:i + size]
            i += size
        out.append((key >> 3, val))
    return out


def floats(pb, field=1):
    """repeated float, packed or not."""
    raw = b"".join(v for f, v in pb if f == field)
    return struct.unpack(f"<{len(raw) // 4}f", raw)


class See:
    """One QRTR socket = one SEE client; closing it drops every request."""

    def __init__(self):
        self.s = socket.socket(socket.AF_QIPCRTR, socket.SOCK_DGRAM)
        self.txn = 0
        self.addr = self._lookup()

    def fileno(self):
        return self.s.fileno()

    def _lookup(self):
        node = self.s.getsockname()[0]
        self.s.settimeout(3)
        self.s.sendto(struct.pack("<5I", 10, SSC, 0, 0, 0), (node, 0xfffffffe))  # NEW_LOOKUP
        while True:
            try:
                cmd, svc, _, n, port = struct.unpack("<5I", self.s.recvfrom(64)[0][:20])
            except TimeoutError:
                raise OSError("no SSC service on QRTR (SLPI down?)")
            if cmd == 4 and svc == SSC:
                return n, port
            if cmd == 4 and svc == 0:
                raise OSError("no SSC service on QRTR (SLPI down?)")

    def request(self, uid, msg_id, payload=b"", wakeup=False, batch_us=0):
        std = (blob(1, b"\x08" + varint(batch_us)) if batch_us else b"") + blob(2, payload)
        msg = (blob(1, b"\x09" + uid[:8] + b"\x11" + uid[8:]) + b"\x15" + struct.pack("<I", msg_id)
               + blob(3, b"\x08\x01\x10" + (b"\x00" if wakeup else b"\x01")) + blob(4, std))
        tlv = struct.pack("<BHH", 1, len(msg) + 2, len(msg)) + msg + struct.pack("<BHB", 0x10, 1, 1)
        self.txn = self.txn % 0xffff + 1
        self.s.sendto(struct.pack("<BHHH", 0, self.txn, 0x20, len(tlv)) + tlv, self.addr)

    def recv(self, timeout=None):
        """-> list of (uid, msg_id, timestamp, payload); [] for QMI replies, None on timeout."""
        self.s.settimeout(timeout)
        try:
            pkt, addr = self.s.recvfrom(65536)
        except TimeoutError:
            return None
        if addr != self.addr:
            # DEL_SERVER from the name service: SLPI went away
            if len(pkt) >= 8 and struct.unpack_from("<2I", pkt) == (5, SSC):
                raise OSError("SSC service gone")
            return []
        out, i = [], 7
        typ, _, mid, _ = struct.unpack_from("<BHHH", pkt)
        while i + 3 <= len(pkt):
            t, n = struct.unpack_from("<BH", pkt, i)
            v = pkt[i + 3:i + 3 + n]
            i += 3 + n
            if typ == 2 and t == 2 and v[:2] != b"\0\0":
                raise OSError(f"QMI error {struct.unpack('<HH', v)[1]}")
            if typ == 4 and mid in (0x21, 0x22) and t == 2:
                top = parse(v[2:])
                uid = b"".join(x for f, x in parse(top[0][1]) if f in (1, 2))
                for f, ev in top[1:]:
                    if f == 2:
                        d = dict(parse(ev))
                        out.append((uid, int.from_bytes(d[1], "little"), int.from_bytes(d[2], "little"), d.get(3, b"")))
        return out

    def lookup(self, types):
        """data types -> {type: [uid, ...]}; one at a time, the SLPI drops part of a burst."""
        suid = struct.pack("<QQ", MAGIC_LOOKUP, MAGIC_LOOKUP)
        found = {}
        for t in types:
            self.request(suid, 512, blob(1, t.encode()))
            end = time.monotonic() + 2
            while t not in found and time.monotonic() < end:
                for _, mid, _, p in self.recv(max(0.01, end - time.monotonic())) or []:
                    if mid == 768:
                        p = parse(p)
                        found[p[0][1].decode()] = [b"".join(x for f, x in parse(v) if f in (1, 2))
                                                   for f, v in p[1:] if f == 2]
        return found

    def attrs(self, uid):
        self.request(uid, 1)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            for u, mid, _, p in self.recv(1) or []:
                if u == uid and mid == 128:
                    return {dict(parse(a))[1]: attr_vals(dict(parse(a)).get(2, b"")) for _, a in parse(p)}
        return {}


def attr_vals(buf):
    conv = {1: attr_vals, 2: lambda v: v.decode(errors="replace").rstrip("\0"), 3: lambda v: round(struct.unpack("<f", v)[0], 4),
            4: lambda v: int.from_bytes(v, "little", signed=True), 5: bool}
    return [conv[f](v) for _, el in parse(buf) for f, v in parse(el) if f in conv]


def main(a):
    see = See()
    if not a:
        found = see.lookup(TYPES)
        print("not advertised:", *(t for t in TYPES if not found.get(t)))
        for t, uids in found.items():
            for u in uids:
                at = see.attrs(u)
                print(f"{t:24}", {k: at.get(i) for i, k in ((0, "name"), (1, "vendor"), (3, "avail"), (4, "ver"),
                      (6, "rates"), (9, "uA"), (16, "stream"))})
        return
    hz, secs = float(a[1]) if len(a) > 1 else 0, float(a[2]) if len(a) > 2 else 10
    uids = see.lookup([a[0]]).get(a[0])
    if not uids:
        sys.exit(f"{a[0]}: not advertised")
    see.request(uids[0], *((513, b"\x0d" + struct.pack("<f", hz)) if hz else (514, b"")))
    end = time.monotonic() + secs
    while time.monotonic() < end:
        for _, mid, ts, p in see.recv(max(0.01, end - time.monotonic())) or []:
            f = floats(parse(p)) if mid == 1025 and p else p.hex()
            print(f"{ts / 19.2e6:.3f} msg={mid} {f}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
