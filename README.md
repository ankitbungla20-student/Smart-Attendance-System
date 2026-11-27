# Smart Attendance System Using Face Recognition

An intelligent, Python-based attendance management system that uses real-time face recognition to automate student attendance.

Built using **Flask, OpenCV, SQLite and Chart.js**, this project provides face registration, automated attendance tracking, attendance reports and student management through a web-based interface.

## Features

- **Face Recognition:** Automatically identifies registered students using a webcam.
- **Multiple Face Detection:** Recognises multiple students in a single camera frame.
- **Single Face Mode:** Supports one-by-one face scanning.
- **Student Management:** Add and manage student records.
- **Subject Management:** Create subjects and enrol students.
- **Face Registration:** Register student faces using multiple samples.
- **Automated Attendance:** Marks recognised students as present.
- **Absent Management:** Marks remaining enrolled students absent when the session ends.
- **Attendance Records:** View and manually edit attendance records.
- **Audit Log:** Records manual attendance changes.
- **Reports:** Generate CSV and PDF reports and print attendance sheets.
- **Dashboard:** View attendance statistics and charts.
- **Offline Support:** Works offline after the initial model and library downloads.

## Technologies Used

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| Flask | Web application framework |
| OpenCV | Face detection and recognition |
| YuNet | Face detection model |
| SFace | Face recognition model |
| SQLite | Database management |
| HTML & CSS | User interface |
| JavaScript | Frontend functionality |
| Chart.js | Dashboard charts |

## Installation and Setup

### Requirements

- Windows 11
- Python 3.10–3.12
- Webcam
- Internet connection for initial downloads

### Step 1: Clone the repository

```bash
git clone https://github.com/ankitbungla20-student/Smart-Attendance-System.git
```

### Step 2: Open the project folder

```bash
cd Smart-Attendance-System
```

### Step 3: Create a virtual environment

```bash
python -m venv venv
```

### Step 4: Activate the environment

```bash
venv\Scripts\activate
```

### Step 5: Install dependencies

```bash
pip install -r requirements.txt
```

### Step 6: Run the application

```bash
python app.py
```

Open your browser and visit:

**http://127.0.0.1:5000**

**Default demo login:** `admin / admin123`

**Security:** Change the default password immediately after your first login. Do not use the default credentials for a publicly accessible deployment.

## How to Use

1. **Login:** Sign in to the application.
2. **Add Subject:** Create a subject, for example, CS301 – Java Programming.
3. **Add Students:** Enter student details and assign subjects.
4. **Register Faces:** Capture 5–10 face samples for each student.
5. **Enrol Students:** Enrol students into the selected subject.
6. **Take Attendance:** Select a subject, date and recognition mode, then start the camera.
7. **End Attendance:** Complete the session to mark remaining enrolled students absent.
8. **View Reports:** Check attendance records and export CSV or PDF reports.

## How Face Recognition Works

The application uses OpenCV's YuNet and SFace models.

**1. Face Detection**

YuNet detects faces in the webcam frame.

**2. Face Recognition**

SFace generates 128-dimensional face embeddings.

**3. Face Matching**

The system compares embeddings using cosine similarity. The default matching threshold is 0.363.

**4. Consecutive Frame Verification**

A face must match across multiple consecutive frames before attendance is marked.

**5. Attendance Storage**

Recognised students are marked present in the SQLite database. Remaining enrolled students are marked absent only after the attendance session is completed.

### Recognition Modes

- **Mode A – Multiple Faces:** Recognises all detected faces in the frame.
- **Mode B – One by One:** Processes only the largest/nearest detected face.

## Project Structure

```text
Smart-Attendance-System/
│
├── app.py
├── face_engine.py
├── requirements.txt
├── README.md
│
├── templates/
│   ├── app.html
│   └── login.html
│
├── static/
│   ├── app.js
│   ├── style.css
│   └── vendor/
│
├── models/          # Downloaded face models
└── attendance.db    # Created locally on first run
```

## Important Notes and Limitations

- The system uses basic liveness checks, including texture/sharpness filtering and multi-frame confirmation. It does not provide reliable protection against all spoofing attacks.
- Recognition accuracy depends on lighting, camera quality and face registration samples.
- High-quality video replay attacks may bypass basic liveness checks.
- The application is designed for a single teacher laptop session using a server-side webcam.
- Student face embeddings are stored as float32 BLOBs; original registration photos are not saved.
- Attendance is not marked absent until the session is completed. Cancelling an unfinished session does not mark students absent.

## Troubleshooting

| Problem | Possible Solution |
|---|---|
| Webcam not available | Close other camera applications and check Windows camera permissions. |
| Face models missing | Run the application with internet access once or place the required ONNX files in `models/`. |
| Charts not loading | Ensure Chart.js is available in `static/vendor/`. |
| Port already in use | Change the application port in `app.py`. |
| Face not recognised | Improve lighting and register better face samples. |

## Face Recognition Models

The application uses these OpenCV Zoo models:

- [YuNet – Face Detection](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
- [SFace – Face Recognition](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface)

The models are downloaded during the initial setup and stored locally.

## Future Improvements

- Mobile-based attendance scanning.
- Cloud database integration.
- Improved anti-spoofing and liveness detection.
- Multi-teacher access and role-based permissions.
- Advanced attendance analytics.

## Author

**Ankit Singh Bungla**

B.Tech – Computer Science and Engineering (AIML)

GitHub: [@ankitbungla20-student](https://github.com/ankitbungla20-student)

---

⭐ If you find this project useful, consider giving the repository a star!

