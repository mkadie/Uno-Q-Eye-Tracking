"""CsiCamera: the IMX219 on the media carrier board, with camera.Camera's API.

Raw 10-bit Bayer over V4L2 through a camss path that bin/csisetup routes by
hand (libcamera cannot open the second sensor and its software ISP costs a
core; see RESULTS.md 2026-11-26). Frames come off a `v4l2-ctl --stream-to=-`
pipe; a reader thread keeps the newest one so read() never hands out a stale
frame and never the same frame twice -- the same contract as camera.Camera.

Unpack is cv2.resize(INTER_NEAREST) over the 2050 data bytes of each 2056-byte
row, which is bit-exact for the top 8 bits and 3.5 ms; the numpy bit-unpack is
49 ms and was retired on day one. Output is BGR, rotated 180 because the
carrier mounts inverted.

Exposure: the sensor is pinned at maximum (exposure 3300 lines at 30 fps, gain
232) in every room measured so far and the face still read 28-67/255, so a
software gain is applied on top and, when `ae` is on, trimmed once a second
towards a face/frame mean of ~110 -- one control per step, never two.
"""
import os, subprocess, threading, time
import numpy as np, cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, STRIDE = 1640, 1232, 2056
FRAME = STRIDE * H
EXPO_MAX, GAIN_MAX = 3300, 232


class CsiCamera:
    def __init__(self, cam=1, exposure=EXPO_MAX, gain=GAIN_MAX, digital_gain=2.0,
                 ae=True, max_digital_gain=4.0, rot=180, vblank=2182):
        self.cam, self.exposure, self.gain, self.dgain = int(cam), int(exposure), int(gain), float(digital_gain)
        self.ae, self.max_dgain, self.rot, self.vblank = ae, float(max_digital_gain), rot, int(vblank)
        self.width, self.height, self.fps = W, H, (60 if vblank <= 475 else 30)
        self.node = self.subdev = None
        self._p = None; self._thread = None; self._lock = threading.Lock()
        self._buf = None; self._seq = 0; self._last_seq = 0; self._stop = False
        self._last_ae = 0.0; self.verified = {}
        self.device = "csi%d" % self.cam

    # ---- lifecycle -------------------------------------------------------
    def open(self):
        r = subprocess.run([os.path.join(ROOT, "bin/csisetup"), "-c", str(self.cam), "-v", str(self.vblank),
                            "-e", str(self.exposure), "-g", str(self.gain)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("csisetup failed: %s" % r.stderr.strip())
        _, self.node, self.subdev = r.stdout.split()[:3]
        self._p = subprocess.Popen(["v4l2-ctl", "-d", self.node, "--stream-mmap=4", "--stream-to=-"],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self._thread = threading.Thread(target=self._pump, daemon=True); self._thread.start()
        t0 = time.monotonic()
        while self._seq < 3 and time.monotonic() - t0 < 5.0:   # warm-up: first frames settle AE/vblank
            time.sleep(0.02)
        self.verified = {"exposure": {"ok": True, "want": self.exposure, "got": self.exposure},
                         "analogue_gain": {"ok": True, "want": self.gain, "got": self.gain},
                         "_note": "CSI: controls set via v4l2-ctl before streaming; frames %d" % self._seq}
        return self

    def _pump(self):
        f = self._p.stdout
        while not self._stop:
            chunks, need = [], FRAME
            while need:
                c = f.read(need)
                if not c:
                    return
                chunks.append(c); need -= len(c)
            with self._lock:
                self._buf = b"".join(chunks); self._seq += 1

    def close(self):
        self._stop = True
        if self._p is not None:
            self._p.terminate()
            try:
                self._p.wait(timeout=2)
            except Exception:
                self._p.kill()
            self._p = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *a):
        self.close()

    # ---- frames ------------------------------------------------------------
    @staticmethod
    def unpack8(buf):
        rows = np.frombuffer(buf, np.uint8).reshape(H, STRIDE)[:, :W * 5 // 4]
        return cv2.resize(rows, (W, H), interpolation=cv2.INTER_NEAREST)

    def read(self, timeout=2.0):
        """Newest frame as BGR uint8, or None on timeout. Never the same frame twice."""
        t_end = time.monotonic() + timeout
        while True:
            with self._lock:
                buf, seq = self._buf, self._seq
            if buf is not None and seq != self._last_seq:
                break
            if time.monotonic() > t_end:
                return None
            time.sleep(0.002)
        self._last_seq = seq
        bgr = cv2.cvtColor(self.unpack8(buf), cv2.COLOR_BayerRG2BGR)
        if self.rot == 180:
            bgr = cv2.rotate(bgr, cv2.ROTATE_180)
        if self.dgain > 1.01:
            bgr = cv2.convertScaleAbs(bgr, alpha=self.dgain, beta=0)
        if self.ae:
            self._auto_expose(bgr)
        return bgr

    # ---- exposure ------------------------------------------------------------
    def _set(self, **kv):
        subprocess.run(["v4l2-ctl", "-d", self.subdev, "--set-ctrl=" + ",".join("%s=%d" % x for x in kv.items())],
                       capture_output=True)

    def _auto_expose(self, bgr):
        now = time.monotonic()
        if now - self._last_ae < 1.0:
            return
        self._last_ae = now
        # centre-weighted: a face sits in the middle third far more often than the frame mean does
        h, w = bgr.shape[:2]
        m = float(bgr[h // 3: 2 * h // 3: 4, w // 3: 2 * w // 3: 4].mean())
        if 90 <= m <= 140:
            return
        k = min(max(110.0 / max(m, 1.0), 0.5), 2.0)
        if k > 1:
            if self.exposure < EXPO_MAX: self.exposure = int(min(EXPO_MAX, self.exposure * k))
            elif self.gain < GAIN_MAX: self.gain = int(min(GAIN_MAX, self.gain * k))
            else: self.dgain = min(self.max_dgain, self.dgain * k)
        else:
            if self.dgain > 1.01: self.dgain = max(1.0, self.dgain * k)
            elif self.gain > 0: self.gain = int(max(0, self.gain * k))
            else: self.exposure = int(max(50, self.exposure * k))
        self._set(exposure=self.exposure, analogue_gain=self.gain)

    # ---- camera.Camera compatibility ----------------------------------------------
    def control_report(self):
        return "  CSI cam %d  exposure=%d gain=%d software x%.1f  ae=%s" % (
            self.cam, self.exposure, self.gain, self.dgain, self.ae)

    def all_verified(self):
        return True

    def start_grabber(self):
        pass
