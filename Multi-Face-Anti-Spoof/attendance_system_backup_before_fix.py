#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Attendance Management System with Multi-Face Anti-Spoofing
Combines face recognition with anti-spoofing for secure attendance tracking
"""

import cv2
import numpy as np
import time
import os
import sys
import json
import threading
import sqlite3
import base64
from datetime import datetime, date, timedelta
from flask import Flask, jsonify, request, render_template, send_from_directory
from flask_cors import CORS
from io import BytesIO
from PIL import Image
import face_recognition
import pickle

# Add project root to path for imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from core.src.anti_spoof_predict import AntiSpoofPredict
from core.src.generate_patches import CropImage
from core.src.utility import parse_model_name
from config.settings import *

class AttendanceSystem:
    def __init__(self, model_dir=None, device_id=None, max_faces=None):
        # Use default values from config if not provided
        self.model_dir = model_dir or MODEL_DIR
        self.device_id = device_id if device_id is not None else DEFAULT_DEVICE_ID
        self.max_faces = max_faces or DEFAULT_MAX_FACES
        self.threshold = DEFAULT_SPOOF_THRESHOLD
        
        # Initialize components
        self.model_test = AntiSpoofPredict(self.device_id)
        self.image_cropper = CropImage()
        
        # Load models
        self.models = []
        for model_name in os.listdir(self.model_dir):
            if model_name.endswith('.pth'):
                self.models.append(model_name)
        
        print(f"Loaded {len(self.models)} models: {self.models}")
        print(f"Max faces to detect: {self.max_faces}")
        print(f"Using device: {'GPU' if self.device_id > 0 else 'CPU'}")
        
        # Camera setup - will be initialized when needed
        self.cap = None
        self.camera_initialized = False
        
        # Initialize database
        self.init_database()
        
        # Load face encodings
        self.known_face_encodings = []
        self.known_face_names = []
        self.known_face_ids = []
        self.load_face_encodings()
        
        # Detection state
        self.running = True
        self.detection_paused = False
        self.current_frame = None
        self.current_faces = []
        self.detection_stats = {
            'total_faces': 0,
            'real_faces': 0,
            'fake_faces': 0,
            'recognized_faces': 0,
            'attendance_taken': 0,
            'fps': 0
        }
        
        # Attendance tracking
        self.attendance_today = set()  # Track who has already taken attendance today
        self.last_attendance_time = {}  # Track last attendance time per student
        
        # Flask app setup
        self.app = Flask(__name__)
        CORS(self.app)
        self.setup_api_routes()
        
        # Detection thread will be started when camera is initialized
        self.detection_thread = None

    def init_database(self):
        """Initialize SQLite database for students and attendance"""
        self.db_path = "attendance.db"
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Create students table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                face_encoding BLOB,
                photo_path TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create attendance table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                date DATE NOT NULL,
                time TIME NOT NULL,
                status TEXT DEFAULT 'present',
                confidence REAL,
                class_name TEXT DEFAULT 'No Class',
                FOREIGN KEY (student_id) REFERENCES students (student_id)
            )
        ''')
        
        # Create classes table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS classes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                class_name TEXT NOT NULL,
                student_ids TEXT,  -- JSON array of student IDs
                class_date TEXT,
                class_time TEXT,
                duration_minutes INTEGER DEFAULT 60,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Add missing columns if they don't exist
        try:
            cursor.execute('ALTER TABLE attendance ADD COLUMN class_name TEXT DEFAULT "No Class"')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        try:
            cursor.execute('ALTER TABLE classes ADD COLUMN class_date TEXT')
        except sqlite3.OperationalError:
            pass  # Column already exists
            
        try:
            cursor.execute('ALTER TABLE classes ADD COLUMN class_time TEXT')
        except sqlite3.OperationalError:
            pass  # Column already exists
            
        try:
            cursor.execute('ALTER TABLE classes ADD COLUMN duration_minutes INTEGER DEFAULT 60')
        except sqlite3.OperationalError:
            pass  # Column already exists
        
        conn.commit()
        conn.close()
        print("✅ Database initialized")

    def init_camera(self):
        """Initialize camera for detection"""
        if self.camera_initialized:
            return True
            
        try:
            self.cap = cv2.VideoCapture(DEFAULT_CAMERA_ID)
            if not self.cap.isOpened():
                print(f"Could not open camera {DEFAULT_CAMERA_ID}")
                return False
            
            # Set camera properties
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            self.cap.set(cv2.CAP_PROP_FPS, 30)
            
            self.camera_initialized = True
            print(f"✅ Camera {DEFAULT_CAMERA_ID} initialized successfully")
            
            # Start detection thread if not already running
            if self.detection_thread is None or not self.detection_thread.is_alive():
                self.detection_thread = threading.Thread(target=self.detection_loop)
                self.detection_thread.daemon = True
                self.detection_thread.start()
                print("✅ Detection loop started")
            
            return True
        except Exception as e:
            print(f"Error initializing camera: {e}")
            return False

    def release_camera(self):
        """Release camera resources"""
        if self.cap is not None:
            self.cap.release()
            self.cap = None
            self.camera_initialized = False
            print("✅ Camera released")

    def load_face_encodings(self):
        """Load face encodings from database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('SELECT student_id, name, face_encoding FROM students WHERE face_encoding IS NOT NULL')
        students = cursor.fetchall()
        
        self.known_face_encodings = []
        self.known_face_names = []
        self.known_face_ids = []
        
        for student_id, name, face_encoding_blob in students:
            try:
                face_encoding = pickle.loads(face_encoding_blob)
                self.known_face_encodings.append(face_encoding)
                self.known_face_names.append(name)
                self.known_face_ids.append(student_id)
            except Exception as e:
                print(f"Error loading face encoding for {name}: {e}")
        
        conn.close()
        print(f"✅ Loaded {len(self.known_face_encodings)} face encodings")

    def get_student_class_info(self, student_id):
        """Get class information for a student"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT class_name, class_date, class_time, duration_minutes
            FROM classes 
            WHERE student_ids LIKE ?
        ''', (f'%"{student_id}"%',))
        
        classes = cursor.fetchall()
        conn.close()
        
        if not classes:
            return None
        
        # Check if current time is within any class time
        now = datetime.now()
        current_time = now.strftime('%H:%M:%S')
        current_date = now.strftime('%Y-%m-%d')
        
        for class_name, class_date, class_time, duration_minutes in classes:
            if class_date == current_date and class_time:
                try:
                    # Parse class time (handle different formats)
                    if ':' in class_time:
                        if len(class_time.split(':')) == 2:
                            class_time_obj = datetime.strptime(f"{class_time}:00", '%H:%M:%S').time()
                        else:
                            class_time_obj = datetime.strptime(class_time, '%H:%M:%S').time()
                    else:
                        continue
                    
                    current_time_obj = datetime.strptime(current_time, '%H:%M:%S').time()
                    
                    # Calculate end time
                    class_datetime = datetime.combine(now.date(), class_time_obj)
                    end_datetime = class_datetime + timedelta(minutes=duration_minutes)
                    end_time_obj = end_datetime.time()
                    
                    # Check if current time is within class time
                    if class_time_obj <= current_time_obj <= end_time_obj:
                        return {
                            'class_name': class_name,
                            'class_date': class_date,
                            'class_time': class_time,
                            'duration_minutes': duration_minutes
                        }
                except Exception as e:
                    print(f"Error parsing class time {class_time}: {e}")
                    continue
        
        return None

    def recognize_face(self, face_encoding):
        """Recognize a face and return student info"""
        if not self.known_face_encodings:
            return None, None, None
        
        # Compare with known faces
        matches = face_recognition.compare_faces(self.known_face_encodings, face_encoding, tolerance=0.8)
        face_distances = face_recognition.face_distance(self.known_face_encodings, face_encoding)
        
        print(f"🔍 Face recognition: {self.known_face_names[np.argmin(face_distances)] if face_distances.size > 0 else 'Unknown'} (ID: {self.known_face_ids[np.argmin(face_distances)] if face_distances.size > 0 else 'Unknown'}) - Distance: {face_distances[np.argmin(face_distances)] if face_distances.size > 0 else 'N/A'}")
        
        if True in matches:
            best_match_index = np.argmin(face_distances)
            if face_distances[best_match_index] < 0.8:  # Recognition threshold
                recognized_name = self.known_face_names[best_match_index]
                recognized_id = self.known_face_ids[best_match_index]
                
                # Get class info
                class_info = self.get_student_class_info(recognized_id)
                print(f"🔍 Checking class for student {recognized_id} at {datetime.now()}")
                if class_info:
                    print(f"✅ Active class found: {class_info['class_name']}")
                else:
                    print(f"❌ No active class found for student {recognized_id}")
                
                return recognized_id, recognized_name, class_info
        
        return None, None, None

    def record_attendance(self, student_id, student_name, confidence, class_name="No Class"):
        """Record attendance for a student"""
        today = date.today().isoformat()
        now = datetime.now().strftime('%H:%M:%S')
        
        # Check if already took attendance today for this class
        attendance_key = f"{student_id}_{today}_{class_name}"
        if attendance_key in self.attendance_today:
            return False
        
        # Check if enough time has passed since last attendance (prevent spam)
        if student_id in self.last_attendance_time:
            last_time = self.last_attendance_time[student_id]
            if (datetime.now() - last_time).seconds < 30:  # 30 seconds cooldown
                return False
        
        try:
            # Save to database
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO attendance (student_id, date, time, status, confidence, class_name)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (student_id, today, now, 'present', confidence, class_name))
            
            conn.commit()
            conn.close()
            
            # Update tracking
            self.attendance_today.add(attendance_key)
            self.last_attendance_time[student_id] = datetime.now()
            self.detection_stats['attendance_taken'] += 1
            
            print(f"✅ Attendance recorded: {student_name} (ID: {student_id}) for class: {class_name} at {now}")
            return True
            
        except Exception as e:
            print(f"Error recording attendance for {student_name}: {e}")
            return False

    def predict_faces(self, image):
        """Predict if faces are real or fake for multiple faces"""
        try:
            # Get multiple face bounding boxes
            face_detections = self.model_test.get_multiple_bboxes(image, self.max_faces)
            
            if not face_detections:
                return []
            
            results = []
            
            for bbox, detection_conf in face_detections:
                prediction = np.zeros((1, 3))
                
                # Process through each model
                for model_name in self.models:
                    model_path = os.path.join(self.model_dir, model_name)
                    
                    # Crop image for this model
                    h_input, w_input, model_type, scale = parse_model_name(model_name)
                    param = {
                        "org_img": image,
                        "bbox": bbox,
                        "scale": scale,
                        "out_w": w_input,
                        "out_h": h_input,
                        "crop": True,
                    }
                    if scale is None:
                        param["crop"] = False
                    
                    img_crop = self.image_cropper.crop(**param)
                    prediction += self.model_test.predict(img_crop, model_path)
                
                # Average predictions
                prediction /= len(self.models)
                
                # Determine if face is real or fake
                is_real = prediction[0][1] > self.threshold
                spoof_confidence = prediction[0][1] if is_real else prediction[0][0]
                
                # Extract face for recognition if real
                face_encoding = None
                recognized_name = None
                recognized_id = None
                class_info = None
                
                if is_real:
                    # Extract face region for recognition
                    x, y, w, h = bbox
                    face_image = image[y:y+h, x:x+w]
                    
                    # Convert to RGB for face_recognition
                    face_rgb = cv2.cvtColor(face_image, cv2.COLOR_BGR2RGB)
                    
                    # Get face encodings
                    face_encodings = face_recognition.face_encodings(face_rgb)
                    
                    if face_encodings:
                        face_encoding = face_encodings[0]
                        
                        # Recognize face
                        recognized_id, recognized_name, class_info = self.recognize_face(face_encoding)
                        
                        # Record attendance if recognized and in valid class
                        if recognized_id and recognized_name:
                            if class_info:
                                self.record_attendance(recognized_id, recognized_name, spoof_confidence, class_info['class_name'])
                            else:
                                # Student not in any active class
                                pass
                
                results.append({
                    'bbox': bbox.tolist() if hasattr(bbox, 'tolist') else bbox,
                    'isReal': bool(is_real),
                    'confidence': float(spoof_confidence),
                    'detectionConfidence': float(detection_conf),
                    'recognizedName': recognized_name,
                    'recognizedId': recognized_id,
                    'classInfo': class_info
                })
            
            return results
            
        except Exception as e:
            print(f"Error in predict_faces: {e}")
            return []

    def detection_loop(self):
        """Main detection loop running in separate thread"""
        frame_count = 0
        start_time = time.time()
        
        while self.running and self.camera_initialized:
            # Skip processing if detection is paused
            if self.detection_paused:
                time.sleep(0.1)
                continue
                
            if self.cap is None:
                break
                
            ret, frame = self.cap.read()
            if not ret:
                print("Failed to read frame from camera")
                break
            
            # Store current frame
            self.current_frame = frame.copy()
            
            # Run detection every few frames for performance
            if frame_count % 2 == 0:  # Process every 2nd frame
                faces = self.predict_faces(frame)
                self.current_faces = faces
                
                # Update stats
                self.detection_stats['total_faces'] = len(faces)
                self.detection_stats['real_faces'] = len([f for f in faces if f['isReal']])
                self.detection_stats['fake_faces'] = len([f for f in faces if not f['isReal']])
                self.detection_stats['recognized_faces'] = len([f for f in faces if f['recognizedName']])
            
            frame_count += 1
            
            # Calculate FPS
            if frame_count % 30 == 0:
                elapsed = time.time() - start_time
                self.detection_stats['fps'] = frame_count / elapsed
                frame_count = 0
                start_time = time.time()
            
            time.sleep(0.033)  # ~30 FPS

    def pause_detection(self):
        """Pause the detection loop"""
        self.detection_paused = True
        print("⏸️ Detection paused - camera available for other uses")

    def resume_detection(self):
        """Resume the detection loop"""
        self.detection_paused = False
        print("▶️ Detection resumed")

    def capture_photo(self):
        """Capture a photo from the current camera frame"""
        try:
            if self.current_frame is not None:
                # Encode frame as JPEG
                _, buffer = cv2.imencode('.jpg', self.current_frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
                frame_base64 = base64.b64encode(buffer).decode('utf-8')
                return f'data:image/jpeg;base64,{frame_base64}'
            else:
                return None
        except Exception as e:
            print(f"Error capturing photo: {e}")
            return None

    def setup_api_routes(self):
        """Setup Flask API routes"""
        
        @self.app.route('/')
        def index():
            return render_template('index.html')
        
        @self.app.route('/live')
        def live_detection():
            # Initialize camera when accessing live detection
            if not self.camera_initialized:
                self.init_camera()
            return render_template('live.html')
        
        @self.app.route('/students')
        def manage_students():
            return render_template('students.html')
        
        @self.app.route('/attendance')
        def attendance_records():
            return render_template('attendance.html')
        
        @self.app.route('/classes')
        def manage_classes():
            return render_template('classes.html')
        
        @self.app.route('/api/health')
        def health():
            return jsonify({
                'status': 'healthy',
                'system': 'attendance_management',
                'detection_active': self.running and not self.detection_paused and self.camera_initialized,
                'detection_paused': self.detection_paused,
                'students_loaded': len(self.known_face_encodings)
            })
        
        @self.app.route('/api/start_detection', methods=['POST'])
        def start_detection():
            if not self.camera_initialized:
                self.init_camera()
            self.resume_detection()
            return jsonify({'success': True, 'message': 'Detection started'})
        
        @self.app.route('/api/stop_detection', methods=['POST'])
        def stop_detection():
            self.pause_detection()
            self.release_camera()
            return jsonify({'success': True, 'message': 'Detection stopped and camera released'})
        
        @self.app.route('/api/current_frame')
        def current_frame():
            if self.current_frame is not None:
                _, buffer = cv2.imencode('.jpg', self.current_frame)
                frame_base64 = base64.b64encode(buffer).decode('utf-8')
                return jsonify({
                    'success': True,
                    'frame': f'data:image/jpeg;base64,{frame_base64}'
                })
            return jsonify({'success': False, 'error': 'No frame available'})
        
        @self.app.route('/api/faces')
        def get_faces():
            return jsonify({
                'success': True,
                'faces': self.current_faces,
                'stats': self.detection_stats
            })
        
        @self.app.route('/api/capture_photo', methods=['POST'])
        def capture_photo_endpoint():
            try:
                photo_data = self.capture_photo()
                if photo_data:
                    return jsonify({
                        'success': True,
                        'photo': photo_data
                    })
                else:
                    return jsonify({
                        'success': False,
                        'error': 'Could not capture photo'
                    })
            except Exception as e:
                return jsonify({
                    'success': False,
                    'error': str(e)
                })
        
        @self.app.route('/api/students', methods=['GET'])
        def get_students():
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('SELECT student_id, name, created_at FROM students ORDER BY name')
            students = cursor.fetchall()
            conn.close()
            
            return jsonify({
                'success': True,
                'students': [{'id': s[0], 'name': s[1], 'created_at': s[2]} for s in students]
            })
        
        @self.app.route('/api/students', methods=['POST'])
        def add_student():
            data = request.get_json()
            student_id = data.get('student_id')
            name = data.get('name')
            photo_data = data.get('photo')  # Base64 encoded image
            
            if not all([student_id, name, photo_data]):
                return jsonify({'success': False, 'error': 'Missing required fields'})
            
            try:
                # Decode and process photo
                photo_bytes = base64.b64decode(photo_data.split(',')[1])
                photo_image = Image.open(BytesIO(photo_bytes))
                photo_rgb = cv2.cvtColor(np.array(photo_image), cv2.COLOR_RGB2BGR)
                
                # Get face encodings
                face_encodings = face_recognition.face_encodings(photo_rgb)
                
                if not face_encodings:
                    return jsonify({'success': False, 'error': 'No face detected in photo'})
                
                face_encoding = face_encodings[0]
                
                # Save to database
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO students (student_id, name, face_encoding)
                    VALUES (?, ?, ?)
                ''', (student_id, name, pickle.dumps(face_encoding)))
                
                conn.commit()
                conn.close()
                
                # Reload face encodings
                self.load_face_encodings()
                
                return jsonify({'success': True, 'message': 'Student added successfully'})
                
            except Exception as e:
                return jsonify({'success': False, 'error': str(e)})
        
        @self.app.route('/api/attendance', methods=['GET'])
        def get_attendance():
            date_filter = request.args.get('date', date.today().isoformat())
            
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT s.name, s.student_id, a.time, a.class_name
                FROM attendance a
                JOIN students s ON a.student_id = s.student_id
                WHERE a.date = ?
                ORDER BY a.time DESC
            ''', (date_filter,))
            
            records = cursor.fetchall()
            conn.close()
            
            return jsonify({
                'success': True,
                'attendance': [{
                    'name': r[0],
                    'student_id': r[1],
                    'time': r[2],
                    'class': r[3]
                } for r in records]
            })
        
        @self.app.route('/api/classes', methods=['GET'])
        def get_classes():
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('SELECT id, class_name, student_ids, class_date, class_time, duration_minutes FROM classes')
            classes = cursor.fetchall()
            conn.close()
            
            return jsonify({
                'success': True,
                'classes': [{
                    'id': c[0],
                    'name': c[1],
                    'student_ids': json.loads(c[2]) if c[2] else [],
                    'class_date': c[3],
                    'class_time': c[4],
                    'duration_minutes': c[5]
                } for c in classes]
            })
        
        @self.app.route('/api/classes/<int:class_id>', methods=['GET'])
        def get_class(class_id):
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('SELECT id, class_name, student_ids, class_date, class_time, duration_minutes FROM classes WHERE id = ?', (class_id,))
            class_data = cursor.fetchone()
            conn.close()
            
            if not class_data:
                return jsonify({'success': False, 'error': 'Class not found'})
            
            return jsonify({
                'success': True,
                'class': {
                    'id': class_data[0],
                    'name': class_data[1],
                    'student_ids': json.loads(class_data[2]) if class_data[2] else [],
                    'class_date': class_data[3],
                    'class_time': class_data[4],
                    'duration_minutes': class_data[5]
                }
            })
        
        @self.app.route('/api/classes', methods=['POST'])
        def create_class():
            data = request.get_json()
            class_name = data.get('name')
            student_ids = data.get('student_ids', [])
            class_date = data.get('class_date')
            class_time = data.get('class_time')
            duration_minutes = data.get('duration_minutes', 60)
            
            if not class_name:
                return jsonify({'success': False, 'error': 'Class name required'})
            
            try:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO classes (class_name, student_ids, class_date, class_time, duration_minutes)
                    VALUES (?, ?, ?, ?, ?)
                ''', (class_name, json.dumps(student_ids), class_date, class_time, duration_minutes))
                
                conn.commit()
                conn.close()
                
                return jsonify({'success': True, 'message': 'Class created successfully'})
                
            except Exception as e:
                return jsonify({'success': False, 'error': str(e)})
        
        @self.app.route('/api/classes/<int:class_id>', methods=['PUT'])
        def update_class(class_id):
            data = request.get_json()
            class_name = data.get('name')
            student_ids = data.get('student_ids', [])
            class_date = data.get('class_date')
            class_time = data.get('class_time')
            duration_minutes = data.get('duration_minutes', 60)
            
            try:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE classes 
                    SET class_name = ?, student_ids = ?, class_date = ?, class_time = ?, duration_minutes = ?
                    WHERE id = ?
                ''', (class_name, json.dumps(student_ids), class_date, class_time, duration_minutes, class_id))
                
                if cursor.rowcount == 0:
                    conn.close()
                    return jsonify({'success': False, 'error': 'Class not found'})
                
                conn.commit()
                conn.close()
                
                return jsonify({'success': True, 'message': 'Class updated successfully'})
                
            except Exception as e:
                return jsonify({'success': False, 'error': str(e)})
        
        @self.app.route('/api/classes/<int:class_id>', methods=['DELETE'])
        def delete_class(class_id):
            try:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                cursor.execute('DELETE FROM classes WHERE id = ?', (class_id,))
                
                if cursor.rowcount == 0:
                    conn.close()
                    return jsonify({'success': False, 'error': 'Class not found'})
                
                conn.commit()
                conn.close()
                
                return jsonify({'success': True, 'message': 'Class deleted successfully'})
                
            except Exception as e:
                return jsonify({'success': False, 'error': str(e)})

    def run_api_server(self, host='0.0.0.0', port=5000):
        """Run the Flask API server"""
        print(f"🌐 Starting Attendance Management System on http://{host}:{port}")
        print("📡 Available pages:")
        print("  GET  / - Home page")
        print("  GET  /live - Live detection page")
        print("  GET  /students - Manage students page")
        print("  GET  /attendance - Attendance records page")
        print("  GET  /classes - Manage classes page")
        print()
        print("📡 Available API endpoints:")
        print("  GET  /api/health - Health check")
        print("  POST /api/start_detection - Start detection")
        print("  POST /api/stop_detection - Stop detection")
        print("  GET  /api/current_frame - Get current camera frame")
        print("  GET  /api/faces - Get current detection results")
        print("  POST /api/capture_photo - Capture photo from live camera")
        print("  GET  /api/students - Get all students")
        print("  POST /api/students - Add new student")
        print("  GET  /api/attendance - Get attendance records")
        print("  GET  /api/classes - Get all classes")
        print("  GET  /api/classes/<id> - Get class details")
        print("  POST /api/classes - Create new class")
        print("  PUT  /api/classes/<id> - Update class")
        print("  DELETE /api/classes/<id> - Delete class")
        print()
        print("🎯 Detection starts OFF - camera is completely free for other uses!")
        
        try:
            self.app.run(host=host, port=port, debug=False, threaded=True)
        except KeyboardInterrupt:
            print("\n🛑 Shutting down...")
            self.running = False
            self.release_camera()
            print("✅ Shutdown complete")

def main():
    try:
        # Create the attendance management system
        system = AttendanceSystem()
        
        # Run the API server
        system.run_api_server()
        
    except Exception as e:
        print(f"Error: {e}")
        return 1
    
    return 0

if __name__ == "__main__":
    exit(main())
