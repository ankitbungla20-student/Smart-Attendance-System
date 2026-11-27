# Smart Attendance System Using Face Recognition

Flask + OpenCV + SQLite + Chart.js. Runs locally on Windows 11.

## 1. Setup (Windows 11, Python 3.10 - 3.12)

```bat
cd smart_attendance
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5000**. Login: **admin / admin123**.

**First run needs internet once**: the app downloads two small ONNX face models (YuNet detector, SFace recognizer, about 40 MB total) into `models/` and Chart.js into `static/vendor/`. After that it works fully offline.
If the download is blocked, manually save these two files into `models/`:
- https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
- https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx

No dlib/CMake needed. Everything installs with `pip`.

## 2. Change the login
Sign in, open **Settings > Change password**. (To reset a forgotten password, delete `attendance.db` - this wipes data - or ask for a reset script.)

## 3. Demo flow
1. **Subjects** > Add subject (e.g. CS301 Java Programming).
2. **Students** > Add student, tick the subject(s), keep "Register face" ticked.
3. **Face Registration** > Start camera > capture 5-10 samples (or *Auto-capture 5*), turning your head slightly.
4. **Subjects** > *Enrol students* to bulk-enrol anyone else.
5. **Take Attendance** > choose subject + date + mode > Start. Faces get boxes: green = present, red = UNKNOWN STUDENT, orange = not enrolled / move closer.
6. **End attendance** > remaining enrolled students become ABSENT in one database transaction; the final sheet appears.
7. **Attendance Records** to edit (every change is audit-logged), **Reports** for CSV / PDF / print.

## 4. How it works
- **Detection**: OpenCV YuNet. **Embeddings**: OpenCV SFace (128-d), stored as float32 BLOBs in `face_embeddings`; no photos are saved.
- **Matching**: cosine similarity against all stored samples; accepted if >= threshold (Settings, default 0.363). A face must match in N consecutive frames (default 3) before marking.
- **Mode A (multiple)** recognises every face in the frame. **Mode B (one by one)** only considers the largest/nearest face. Switchable live.
- Present students are written to the DB as they are recognised, but **nobody is marked absent until End attendance**. *Cancel* deletes the unfinished session and marks no one absent. A restart discards unfinished sessions the same way.
- Duplicate session for the same subject + date asks for confirmation before creating another.
- Attendance % = present / conducted x 100, where "conducted" = completed sessions in which the student had a record (enrolled at the time).
- Duplicate face registration under a different student is blocked.

## 5. Honest limitations
- **Liveness is basic**: a texture/sharpness filter plus multi-frame confirmation. It can reject some phone/print spoofs but is **not** reliable spoof protection (a high-quality video replay may pass). Do not claim otherwise in your viva.
- Accuracy depends on lighting and sample quality. If real students aren't recognised, lower the threshold slightly (0.30-0.34); if wrong people match, raise it (0.40+).
- If the liveness check rejects real faces on your camera, lower "Liveness sharpness threshold" or untick it in Settings.
- Built for a single teacher laptop session (server-side webcam), not multi-user deployment.

## 6. Troubleshooting
| Problem | Fix |
|---|---|
| "Webcam not available" | Close Zoom/Teams/Camera app; Windows Settings > Privacy > Camera > allow desktop apps; try camera index 1 in Settings |
| "Face models are missing" | Run once with internet, or place the two .onnx files in `models/` |
| Charts empty / not loading | Needs Chart.js in `static/vendor/` (auto-downloaded) |
| Port in use | Change `port=5000` at the bottom of `app.py` |

## 7. Files
`app.py` (routes, DB, reports) | `face_engine.py` (camera + recognition) | `templates/` | `static/app.js`, `static/style.css` | `attendance.db` (created on first run)
