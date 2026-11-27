"""Webcam + face detection/recognition engine (OpenCV YuNet detector + SFace embeddings).
Runs the camera in a background thread and serves annotated MJPEG frames."""
import os, time, threading, urllib.request
import cv2
import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.path.join(BASE, "models")
DET = "face_detection_yunet_2023mar.onnx"
REC = "face_recognition_sface_2021dec.onnx"
ASSETS = {
    DET: "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/" + DET,
    REC: "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/" + REC,
}
CHART = (os.path.join(BASE, "static", "vendor", "chart.umd.min.js"),
         "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js")
GREEN, RED, ORANGE, BLUE = (60, 160, 40), (50, 50, 210), (0, 140, 230), (190, 110, 30)


def ensure_assets():
    """Download the two ONNX models and Chart.js on first run (internet needed once)."""
    os.makedirs(MODEL_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(CHART[0]), exist_ok=True)
    items = [(os.path.join(MODEL_DIR, n), u) for n, u in ASSETS.items()] + [CHART]
    for path, url in items:
        if os.path.exists(path) and os.path.getsize(path) > 10000:
            continue
        try:
            print(f"Downloading {os.path.basename(path)} ...")
            urllib.request.urlretrieve(url, path)
        except Exception as e:
            print(f"  could not download {os.path.basename(path)}: {e}")
            if os.path.exists(path):
                os.remove(path)


def models_ready():
    return all(os.path.exists(os.path.join(MODEL_DIR, n)) for n in ASSETS)


def put(img, text, x, y, color):
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
    y0 = max(y - th - 8, 0)
    cv2.rectangle(img, (x, y0), (x + tw + 8, y0 + th + 8), color, -1)
    cv2.putText(img, text, (x + 4, y0 + th + 2), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)


class Engine:
    def __init__(self):
        self.lock = threading.RLock()
        self.running = False
        self.stop_flag = False
        self.thread = None
        self.jpeg = None
        self.raw = None
        self.raw_faces = []
        self.error = None
        self.mode = "idle"          # idle | register | attend
        self.cam_index = 0
        self.detector = None
        self.recognizer = None
        self.att = None             # active attendance state (dict)
        self.events = []
        self.event_id = 0

    # ---------- setup ----------
    def _load(self):
        if self.detector is not None:
            return
        if not models_ready():
            raise RuntimeError("Face models are missing. Connect to the internet once and restart the app "
                               "(it downloads them automatically), or see README.md.")
        self.detector = cv2.FaceDetectorYN.create(os.path.join(MODEL_DIR, DET), "", (640, 480), 0.85, 0.3, 50)
        self.recognizer = cv2.FaceRecognizerSF.create(os.path.join(MODEL_DIR, REC), "")

    def embed(self, frame, face_row):
        aligned = self.recognizer.alignCrop(frame, face_row)
        f = self.recognizer.feature(aligned).flatten().astype(np.float32)
        n = np.linalg.norm(f)
        return f / n if n else f

    @staticmethod
    def sharpness(frame, x, y, w, h):
        crop = frame[y:y + h, x:x + w]
        if crop.size == 0:
            return 0.0
        g = cv2.cvtColor(cv2.resize(crop, (100, 100)), cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(g, cv2.CV_64F).var())

    # ---------- camera lifecycle ----------
    def start(self, mode, cam_index=0):
        with self.lock:
            self._load()
            self.mode = mode
            self.cam_index = cam_index
            if self.running:
                return True, None
            self.error, self.jpeg, self.stop_flag, self.running = None, None, False, True
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()
        t = time.time()
        while time.time() - t < 8:
            if self.error:
                return False, self.error
            if self.jpeg is not None:
                return True, None
            time.sleep(0.1)
        return False, self.error or "Webcam timed out while starting."

    def stop(self):
        self.stop_flag = True
        th = self.thread
        if th and th.is_alive():
            th.join(timeout=3)
        self.mode, self.jpeg = "idle", None

    def _loop(self):
        cap = cv2.VideoCapture(self.cam_index, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(self.cam_index)
        if not cap.isOpened():
            self.error = ("Webcam not available. Make sure it is connected, not in use by another app "
                          "(Zoom/Teams/Camera), and that camera access is allowed in Windows Settings > Privacy.")
            self.running = False
            return
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        fails = 0
        try:
            while not self.stop_flag:
                ok, frame = cap.read()
                if not ok:
                    fails += 1
                    if fails > 40:
                        self.error = "Lost connection to the webcam."
                        break
                    time.sleep(0.03)
                    continue
                fails = 0
                frame = cv2.flip(frame, 1)
                h, w = frame.shape[:2]
                self.detector.setInputSize((w, h))
                _, faces = self.detector.detect(frame)
                faces = [] if faces is None else list(faces)
                self.raw, self.raw_faces = frame.copy(), faces
                if self.mode == "attend" and self.att is not None:
                    self._attend(frame, faces)
                else:
                    for f in faces:
                        x, y, fw, fh = [max(int(v), 0) for v in f[:4]]
                        cv2.rectangle(frame, (x, y), (x + fw, y + fh), GREEN, 2)
                    if self.mode == "register":
                        msg = ("Face detected - ready to capture" if len(faces) == 1 else
                               "No face detected" if not faces else "Only one person should be in frame")
                        put(frame, msg, 10, 30, GREEN if len(faces) == 1 else ORANGE)
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    self.jpeg = buf.tobytes()
        except Exception as e:  # keep the app alive on unexpected CV errors
            self.error = f"Camera processing error: {e}"
        finally:
            cap.release()
            self.running, self.jpeg = False, None

    # ---------- registration ----------
    def capture_face(self):
        """Return (embedding, error) for the single face in the latest frame."""
        if not self.running or self.raw is None:
            return None, "Camera is not running. Start the camera first."
        frame, faces = self.raw.copy(), list(self.raw_faces)
        if not faces:
            return None, "No face detected. Face the camera in good light."
        if len(faces) > 1:
            return None, "More than one face in frame. Only the student should be visible."
        f = faces[0]
        if f[2] < 90 or f[-1] < 0.9:
            return None, "Face too small or unclear. Move closer to the camera."
        return self.embed(frame, f), None

    # ---------- attendance ----------
    def event(self, kind, msg):
        with self.lock:
            self.event_id += 1
            self.events = (self.events + [{"id": self.event_id, "type": kind, "msg": msg}])[-50:]

    def _mark(self, a, sid):
        with self.lock:
            if a["closed"] or sid in a["present"]:
                return
            try:
                ts = a["on_mark"](sid)
            except Exception as e:
                self.event("error", f"Could not save attendance: {e}")
                return
            st = a["students"][sid]
            a["present"][sid] = {"student_id": sid, "name": st["name"], "roll": st["roll"], "time": ts}
            self.event("success", f"{st['name']} ({st['roll']}) marked PRESENT")

    def _attend(self, frame, faces):
        a = self.att
        faces = sorted(faces, key=lambda f: -(f[2] * f[3]))
        if a["mode"] == "single":          # one-by-one: only the nearest/largest face counts
            faces = faces[:1]
        seen = set()
        for f in faces:
            x, y, w, h = [max(int(v), 0) for v in f[:4]]
            label, color = "UNKNOWN STUDENT", RED
            if w < a["min_face"]:
                label, color = "MOVE CLOSER", ORANGE
            elif a["liveness"] and self.sharpness(frame, x, y, w, h) < a["min_sharp"]:
                label, color = "LIVENESS CHECK FAILED", ORANGE
            else:
                sims = a["gal_mat"] @ self.embed(frame, f)
                i = int(np.argmax(sims))
                if float(sims[i]) >= a["threshold"]:
                    sid = a["gal_ids"][i]
                    st = a["students"].get(sid)
                    if st is None or not st["enrolled"]:
                        label, color = f"NOT ENROLLED: {st['name'] if st else '?'}", ORANGE
                    else:
                        seen.add(sid)
                        if sid not in a["present"]:
                            a["votes"][sid] = a["votes"].get(sid, 0) + 1
                            if a["votes"][sid] >= a["confirm"]:
                                self._mark(a, sid)
                        if sid in a["present"]:
                            label, color = f"{st['name']} ({st['roll']}) - PRESENT", GREEN
                        else:
                            label, color = f"{st['name']} - verifying...", BLUE
            cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
            put(frame, label, x, y, color)
        for sid in list(a["votes"]):
            if sid not in seen:
                a["votes"].pop(sid, None)


ENGINE = Engine()
