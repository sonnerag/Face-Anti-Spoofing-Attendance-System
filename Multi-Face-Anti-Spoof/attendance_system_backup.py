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
from datetime import datetime, date, time as dt_time, timedelta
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
        
        # Camera setup - start with no camera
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
        self.detection_active = False  # Start with detection off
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
        self.recent_attendance_messages = []  # Store recent attendance messages
        
        # Flask app setup
        self.app = Flask(__name__)
        CORS(self.app)
        self.setup_api_routes()
        
        # Start detection thread (but not active by default)
        self.detection_thread = threading.Thread(target=self.detection_loop)
        self.detection_thread.daemon = True
        self.detection_thread.start()
        print("✅ Attendance system started - detection is OFF by default")

    def init_camera(self):
        """Initialize camera for detection"""
        if self.cap is not None:
            self.cap.release()
        
        self.cap = cv2.VideoCapture(DEFAULT_CAMERA_ID)
        if not self.cap.isOpened():
            print(f"Could not open camera {DEFAULT_CAMERA_ID}")
            return False
        
        # Set camera properties
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        self.cap.set(cv2.CAP_PROP_FPS, 30)
        
        self.camera_initialized = True
        print(f"Camera {DEFAULT_CAMERA_ID} initialized successfully")
        return True

    def release_camera(self):
        """Release camera resources"""
        if self.cap is not None:
            self.cap.release()
            self.cap = None
            self.camera_initialized = False
            print("Camera released")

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
                class_name TEXT,
                FOREIGN KEY (student_id) REFERENCES students (student_id)
            )
        ''')
        
        # Create classes table with scheduling
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS classes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                class_name TEXT NOT NULL,
                student_ids TEXT,  -- JSON array of student IDs
                class_date DATE NOT NULL,
                class_time TIME NOT NULL,
                duration_minutes INTEGER DEFAULT 60,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        conn.commit()
        conn.close()
        print("✅ Database initialized")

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

    def normalize_time(self, time_str):
        """Normalize time string to HH:MM:SS format"""
        if not time_str:
            return None
        
        # Handle different time formats
        if ':' in time_str:
            parts = time_str.split(':')
            if len(parts) == 2:  # HH:MM
                return f"{parts[0]}:{parts[1]}:00"
            elif len(parts) == 3:  # HH:MM:SS
                return time_str
        return None

    def get_student_class_info(self, student_id):
        """Get the class information for a student"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Get current date and time
        now = datetime.now()
        current_date = now.date()
        current_time = now.time()
        
        print(f"🔍 Checking class for student {student_id} at {current_date} {current_time}")
        
        # Find active class for this student
        cursor.execute('''
            SELECT class_name, class_date, class_time, duration_minutes
            FROM classes 
            WHERE student_ids LIKE ? 
            AND class_date = ?
        ''', (f'%"{student_id}"%', current_date))
        
        classes = cursor.fetchall()
        conn.close()
        
        for class_name, class_date, class_time, duration in classes:
            # Normalize time formats
            normalized_class_time = self.normalize_time(class_time)
            if not normalized_class_time:
                continue
                
            # Parse class time
            try:
                class_time_obj = datetime.strptime(normalized_class_time, '%H:%M:%S').time()
                
                # Calculate class end time
                class_start = datetime.combine(current_date, class_time_obj)
                class_end = class_start + timedelta(minutes=duration)
                class_end_time = class_end.time()
                
                print(f"📅 Class: {class_name}, Start: {class_time_obj}, End: {class_end_time}, Current: {current_time}")
                
                # Check if current time is within class time
                if class_time_obj <= current_time <= class_end_time:
                    print(f"✅ Student {student_id} is in active class: {class_name}")
                    return {
                        'class_name': class_name,
                        'class_date': class_date,
                        'class_time': class_time,
                        'duration': duration
                    }
                else:
                    print(f"❌ Student {student_id} is outside class time")
            except Exception as e:
                print(f"Error parsing time for class {class_name}: {e}")
                continue
        
        print(f"❌ No active class found for student {student_id}")
        return None

    def has_taken_attendance_for_class(self, student_id, class_name, class_date):
        """Check if student has already taken attendance for this class"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT COUNT(*) FROM attendance 
            WHERE student_id = ? AND class_name = ? AND date = ?
        ''', (student_id, class_name, class_date))
        
        count = cursor.fetchone()[0]
        conn.close()
        
        return count > 0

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
                        
                        # Compare with known faces
                        matches = face_recognition.compare_faces(self.known_face_encodings, face_encoding)
                        face_distances = face_recognition.face_distance(self.known_face_encodings, face_encoding)
                        
                        if True in matches:
                            best_match_index = np.argmin(face_distances)
                            if face_distances[best_match_index] < 0.8:  # Recognition threshold
                                print(f"🔍 Face recognition: {self.known_face_names[best_match_index]} (ID: {self.known_face_ids[best_match_index]}) - Distance: {face_distances[best_match_index]:.3f}")
                                recognized_name = self.known_face_names[best_match_index]
                                recognized_id = self.known_face_ids[best_match_index]
                                
                                # Get class information for this student
                                class_info = self.get_student_class_info(recognized_id)
                                
                                # Take attendance if conditions are met
                                self.take_attendance(recognized_id, recognized_name, spoof_confidence, class_info)
                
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

    def take_attendance(self, student_id, student_name, confidence, class_info):
        """Take attendance for a recognized student"""
        today = date.today().isoformat()
        now = datetime.now().strftime('%H:%M:%S')
        
        # Check if student has a valid class
        if not class_info:
            message = f"Student {student_name} ID {student_id} does not belong to class"
            self.add_attendance_message(message, now, student_name, student_id, None, False)
            return False
        
        # Check if already took attendance for this class today
        if self.has_taken_attendance_for_class(student_id, class_info['class_name'], today):
            print(f"⚠️ Student {student_name} already took attendance for class {class_info['class_name']} today")
            return False
        
        # Check if enough time has passed since last attendance (prevent spam)
        if student_id in self.last_attendance_time:
            last_time = self.last_attendance_time[student_id]
            if (datetime.now() - last_time).seconds < 30:  # 30 seconds cooldown
                print(f"⚠️ Student {student_name} in cooldown period")
                return False
        
        try:
            # Save to database
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO attendance (student_id, date, time, status, class_name)
                VALUES (?, ?, ?, ?, ?)
            ''', (student_id, today, now, 'present', class_info['class_name']))
            
            conn.commit()
            conn.close()
            
            # Update tracking
            self.last_attendance_time[student_id] = datetime.now()
            self.detection_stats['attendance_taken'] += 1
            
            # Create attendance message
            message = f"Student {student_name} ID {student_id} did attendance checking successfully for the class: {class_info['class_name']}"
            self.add_attendance_message(message, now, student_name, student_id, class_info['class_name'], True)
            
            print(f"✅ {message}")
            return True
            
        except Exception as e:
            print(f"Error taking attendance for {student_name}: {e}")
            return False

    def add_attendance_message(self, message, timestamp, student_name, student_id, class_name, is_success):
        """Add attendance message to recent messages"""
        self.recent_attendance_messages.append({
            'message': message,
            'timestamp': timestamp,
            'student_name': student_name,
            'student_id': student_id,
            'class_name': class_name,
            'is_success': is_success
        })
        
        # Keep only last 10 messages
        if len(self.recent_attendance_messages) > 10:
            self.recent_attendance_messages.pop(0)

    def detection_loop(self):
        """Main detection loop running in separate thread"""
        frame_count = 0
        start_time = time.time()
        
        while self.running:
            # Only process if detection is active and camera is initialized
            if not self.detection_active or not self.camera_initialized:
                time.sleep(0.1)
                continue
                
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

    def start_detection(self):
        """Start the detection loop"""
        if not self.camera_initialized:
            if not self.init_camera():
                return False
        self.detection_active = True
        print("▶️ Detection started")
        return True

    def stop_detection(self):
        """Stop the detection loop and release camera"""
        self.detection_active = False
        self.release_camera()
        print("⏸️ Detection stopped and camera released")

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
        def live():
            return render_template('live.html')
        
        @self.app.route('/students')
        def students():
            return render_template('students.html')
        
        @self.app.route('/attendance')
        def attendance():
            return render_template('attendance.html')
        
        @self.app.route('/classes')
        def classes():
            return render_template('classes.html')
        
        @self.app.route('/api/health')
        def health():
            return jsonify({
                'status': 'healthy',
                'system': 'attendance_management',
                'detection_active': self.detection_active,
                'camera_initialized': self.camera_initialized,
                'students_loaded': len(self.known_face_encodings)
            })
        
        @self.app.route('/api/start_detection', methods=['POST'])
        def start_detection_endpoint():
            success = self.start_detection()
            return jsonify({
                'success': success, 
                'message': 'Detection started' if success else 'Failed to start detection'
            })
        
        @self.app.route('/api/stop_detection', methods=['POST'])
        def stop_detection_endpoint():
            self.stop_detection()
            return jsonify({'success': True, 'message': 'Detection stopped'})
        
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
                'stats': self.detection_stats,
                'recent_attendance': self.recent_attendance_messages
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
                    'class': r[3] or 'No Class'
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
        def get_class_details(class_id):
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get class info
            cursor.execute('SELECT class_name, student_ids, class_date, class_time, duration_minutes FROM classes WHERE id = ?', (class_id,))
            class_data = cursor.fetchone()
            
            if not class_data:
                conn.close()
                return jsonify({'success': False, 'error': 'Class not found'})
            
            class_name, student_ids_json, class_date, class_time, duration = class_data
            student_ids = json.loads(student_ids_json) if student_ids_json else []
            
            # Get student names
            student_names = []
            if student_ids:
                placeholders = ','.join(['?' for _ in student_ids])
                cursor.execute(f'SELECT name FROM students WHERE student_id IN ({placeholders})', student_ids)
                student_names = [row[0] for row in cursor.fetchall()]
            
            conn.close()
            
            return jsonify({
                'success': True,
                'class': {
                    'id': class_id,
                    'name': class_name,
                    'student_ids': student_ids,
                    'student_names': student_names,
                    'class_date': class_date,
                    'class_time': class_time,
                    'duration_minutes': duration
                }
            })
        
        @self.app.route('/api/classes', methods=['POST'])
        @self.app.route("/api/classes/<int:class_id>", methods=["PUT"])
        def update_class(class_id):
            data = request.get_json()
            class_name = data.get("name")
            student_ids = data.get("student_ids", [])
            class_date = data.get("class_date")
            class_time = data.get("class_time")
            duration_minutes = data.get("duration_minutes", 60)
            
            if not all([class_name, class_date, class_time]):
                return jsonify({"success": False, "error": "Class name, date, and time are required"})
            
            try:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                # Update the class
                cursor.execute("""
                    UPDATE classes 
                    SET class_name = ?, student_ids = ?, class_date = ?, class_time = ?, duration_minutes = ?
                    WHERE id = ?
                """, (class_name, json.dumps(student_ids), class_date, class_time, duration_minutes, class_id))
                
                if cursor.rowcount == 0:
                    conn.close()
                    return jsonify({"success": False, "error": "Class not found"})
                
                conn.commit()
                conn.close()
                
                return jsonify({"success": True, "message": f"Class \"{class_name}\" updated successfully"})
                
            except Exception as e:
                return jsonify({"success": False, "error": str(e)})
        
        @self.app.route("/api/classes/<int:class_id>", methods=["DELETE"])
        def delete_class(class_id):
            try:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                # Get class name for confirmation
                cursor.execute("SELECT class_name FROM classes WHERE id = ?", (class_id,))
                class_data = cursor.fetchone()
                
                if not class_data:
                    conn.close()
                    return jsonify({"success": False, "error": "Class not found"})
                
                # Delete the class
                cursor.execute("DELETE FROM classes WHERE id = ?", (class_id,))
                
                conn.commit()
                conn.close()
                
                return jsonify({"success": True, "message": f"Class \"{class_data[0]}\" deleted successfully"})
                
            except Exception as e:
                return jsonify({"success": False, "error": str(e)})
        def create_class():
            data = request.get_json()
            class_name = data.get('name')
            student_ids = data.get('student_ids', [])
            class_date = data.get('class_date')
            class_time = data.get('class_time')
            duration_minutes = data.get('duration_minutes', 60)
            
            if not all([class_name, class_date, class_time]):
                return jsonify({'success': False, 'error': 'Class name, date, and time are required'})
            
            if not student_ids:
                return jsonify({'success': False, 'error': 'At least one student must be selected'})
            
            try:
                # Validate that all student IDs exist
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                
                placeholders = ','.join(['?' for _ in student_ids])
                cursor.execute(f'SELECT student_id FROM students WHERE student_id IN ({placeholders})', student_ids)
                existing_students = [row[0] for row in cursor.fetchall()]
                
                if len(existing_students) != len(student_ids):
                    missing_students = set(student_ids) - set(existing_students)
                    conn.close()
                    return jsonify({'success': False, 'error': f'Students not found: {", ".join(missing_students)}'})
                
                # Create the class
                cursor.execute('''
                    INSERT INTO classes (class_name, student_ids, class_date, class_time, duration_minutes)
                    VALUES (?, ?, ?, ?, ?)
                ''', (class_name, json.dumps(student_ids), class_date, class_time, duration_minutes))
                
                conn.commit()
                conn.close()
                
                return jsonify({'success': True, 'message': f'Class "{class_name}" created successfully with {len(student_ids)} students'})
                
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
        print("�� Available API endpoints:")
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
        print()
        print("�� Detection starts OFF - camera is completely free for other uses!")
        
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
