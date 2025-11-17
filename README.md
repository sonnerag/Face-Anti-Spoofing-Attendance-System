# 🛡️ Multi-Face Anti-Spoofing & Attendance Management System

A comprehensive face recognition and anti-spoofing system that combines advanced computer vision technology with secure attendance tracking. This project provides both a standalone anti-spoofing detection system and a complete attendance management solution.

## ✨ Features

### 🔒 Security Features
- **Multi-Face Anti-Spoofing Detection**: Prevents fake photos, videos, or masks from being used
- **Real-time Face Recognition**: Identifies registered students instantly
- **High Accuracy Models**: Uses pre-trained MiniFASNet models for reliable detection
- **Always-On Detection**: Continuous monitoring without manual start/stop

### 👥 Student Management
- **Easy Registration**: Capture student photos directly with webcam
- **Student Database**: Store student information with face encodings
- **Bulk Management**: Organize students into classes
- **SQLite Database**: Lightweight, efficient data storage

### 📊 Attendance Tracking
- **Automatic Recording**: Takes attendance when recognized students appear
- **Real-time Updates**: Live display of attendance status
- **Historical Records**: View attendance history by date
- **Confidence Scoring**: Track recognition accuracy

### 🏫 Class Management
- **Class Creation**: Organize students into different classes
- **Flexible Grouping**: Add/remove students from classes
- **Class-based Reports**: Generate attendance reports per class

### 🌐 Web Interface
- **Modern UI**: Clean, responsive web interface
- **Real-time Video Feed**: Live camera feed with face detection
- **Interactive Controls**: Adjustable settings for detection parameters
- **RESTful API**: Complete API for integration with other systems

## 🚀 Quick Start

### Prerequisites
- Python 3.7+
- Webcam/Camera
- Modern web browser
- 4GB+ RAM recommended

### Installation

1. **Clone the repository:**
   ```bash
   git clone <repository-url>
   cd bes/Multi-Face-Anti-Spoof-Clear
   ```

2. **Create and activate virtual environment:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Start the Attendance System:**
   ```bash
   ./start_attendance_system.sh
   ```
   Or manually:
   ```bash
   python3 attendance_system.py
   ```

5. **Start the Hybrid Anti-Spoofing App:**
   ```bash
   ./start_hybrid_app.sh
   ```
   Or manually:
   ```bash
   python3 webcam_multi_face_with_api.py
   ```

6. **Access the Web Interface:**
   Open your browser and go to: `http://localhost:5000`

## 📁 Project Structure

```
Multi-Face-Anti-Spoof-Clear/
├── attendance_system.py          # Main attendance management system
├── webcam_multi_face_with_api.py # Hybrid anti-spoofing web app
├── start_attendance_system.sh    # Attendance system startup script
├── start_hybrid_app.sh           # Hybrid app startup script
├── requirements.txt              # Python dependencies
├── config/
│   └── settings.py              # Configuration settings
├── core/
│   └── src/                     # Core anti-spoofing algorithms
│       ├── anti_spoof_predict.py
│       ├── generate_patches.py
│       ├── model_lib/
│       └── utility.py
├── models/
│   └── resources/               # Pre-trained models
│       ├── anti_spoof_models/
│       └── detection_model/
├── templates/                   # HTML templates
│   ├── index.html
│   ├── live.html
│   ├── students.html
│   ├── attendance.html
│   └── classes.html
├── static/                      # Static web assets
│   └── web_app_simple.html
├── utils/                       # Utility functions
│   └── helpers.py
└── database_schema.sql          # Database schema

```

## 🖥️ Web Interface

### 📹 Live Detection Tab
- Real-time camera feed with face detection
- Live statistics (faces detected, recognized, attendance taken)
- Visual indicators for real/fake faces
- Recognition results with student names

### 👥 Manage Students Tab
- Add new students with photo capture
- View all registered students
- Student database management

### 📊 Attendance Records Tab
- View attendance records by date
- See who attended and when
- Confidence scores for each attendance

### 🏫 Manage Classes Tab
- Create new classes
- Assign students to classes
- View existing classes

## 🔧 API Endpoints

### Attendance System API
- `GET /` - Web interface
- `GET /api/health` - System health check
- `GET /api/current_frame` - Live camera feed
- `GET /api/faces` - Current detection results
- `GET /api/students` - List all students
- `POST /api/students` - Add new student
- `GET /api/attendance` - Get attendance records
- `GET /api/classes` - List all classes
- `POST /api/classes` - Create new class

### Hybrid App API
- `GET /api/health` - Check backend status
- `GET /api/current_frame` - Get current camera frame
- `GET /api/faces` - Get current detection results
- `POST /api/start_detection` - Start detection
- `POST /api/stop_detection` - Stop detection
- `GET /api/settings` - Get current settings
- `POST /api/settings` - Update settings

## 🛡️ Security Features

### Anti-Spoofing Protection
- Detects printed photos
- Identifies video replays
- Recognizes 3D masks
- Prevents spoofing attacks

### Recognition Accuracy
- High-confidence face matching
- Multiple model ensemble
- Real-time processing
- Confidence scoring

## 📱 Usage Examples

### For Teachers/Administrators
1. **Setup**: Register all students at the beginning of the semester
2. **Daily Use**: System runs automatically during class
3. **Monitoring**: Check attendance records in real-time
4. **Reports**: Generate attendance reports for grading

### For Students
1. **Registration**: Get photo taken during enrollment
2. **Attendance**: Simply look at the camera when present
3. **Verification**: System confirms attendance automatically

## 🔍 Troubleshooting

### Common Issues
- **Camera not working**: Check camera permissions in browser
- **Low recognition**: Ensure good lighting and clear face view
- **System not starting**: Check if port 5000 is available
- **Database errors**: Delete `attendance.db` to reset

### Performance Tips
- Ensure good lighting for better recognition
- Keep faces centered in camera view
- Avoid multiple people in frame simultaneously
- Use high-resolution camera for better accuracy

## 🛠️ Technical Details

### Dependencies
- **PyTorch**: Deep learning framework for anti-spoofing models
- **OpenCV**: Computer vision and image processing
- **Flask**: Web framework for API and web interface
- **face_recognition**: Face recognition library
- **SQLite**: Database for data storage
- **NumPy, Pillow**: Image and numerical processing

### Models
- **MiniFASNetV2**: Anti-spoofing detection model
- **MiniFASNetV1SE**: Alternative anti-spoofing model
- **RetinaFace**: Face detection model

## 📈 Future Enhancements

- **Mobile App**: Native mobile application
- **Cloud Sync**: Cloud-based data synchronization
- **Analytics**: Advanced attendance analytics
- **Notifications**: Email/SMS notifications
- **Integration**: LMS integration capabilities
- **Multi-language Support**: Internationalization

## 📄 License

This project is provided as-is for educational and research purposes.

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## 📞 Support

For technical support or feature requests, please check the system logs and ensure all dependencies are properly installed.

---

**Note**: This system is designed for educational environments and provides a secure, automated solution for attendance management using cutting-edge computer vision technology.

