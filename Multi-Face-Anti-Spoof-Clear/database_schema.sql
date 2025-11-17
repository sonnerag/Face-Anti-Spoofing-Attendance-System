-- =====================================================
-- Multi-Face Anti-Spoofing Attendance System Database Schema
-- =====================================================
-- This file contains the complete SQLite database schema
-- for the attendance management system with face recognition
-- and anti-spoofing capabilities.

-- =====================================================
-- Table: students
-- =====================================================
-- Stores student information and face encodings
-- Primary table for user management
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT UNIQUE NOT NULL,           -- Unique student identifier
    name TEXT NOT NULL,                        -- Student's full name
    face_encoding BLOB,                        -- 128-dimensional face encoding (binary data)
    photo_path TEXT,                           -- Path to student's photo file
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP  -- Record creation timestamp
);

-- =====================================================
-- Table: attendance
-- =====================================================
-- Records daily attendance for each student
-- Links to students table via student_id
CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,                  -- Foreign key to students.student_id
    date DATE NOT NULL,                        -- Attendance date
    time TIME NOT NULL,                        -- Attendance time
    status TEXT DEFAULT 'present',             -- Attendance status (present/absent/late)
    confidence REAL,                           -- Face recognition confidence score
    class_name TEXT,                           -- Associated class name
    FOREIGN KEY (student_id) REFERENCES students (student_id)
);

-- =====================================================
-- Table: classes
-- =====================================================
-- Manages class information and scheduling
-- Contains class metadata and student assignments
CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    class_name TEXT NOT NULL,                  -- Name of the class
    student_ids TEXT,                          -- JSON array of enrolled student IDs
    class_date DATE,                           -- Scheduled class date
    class_time TIME,                           -- Scheduled class time
    duration_minutes INTEGER DEFAULT 60,       -- Class duration in minutes
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP  -- Record creation timestamp
);

-- =====================================================
-- Indexes
-- =====================================================
-- Automatic index on students.student_id (UNIQUE constraint)
-- sqlite_autoindex_students_1

-- =====================================================
-- Sample Data (Optional - for testing)
-- =====================================================

-- Sample student records
INSERT OR IGNORE INTO students (student_id, name, photo_path) VALUES
('STU001', 'John Doe', 'photos/john_doe.jpg'),
('STU002', 'Jane Smith', 'photos/jane_smith.jpg'),
('STU003', 'Bob Johnson', 'photos/bob_johnson.jpg');

-- Sample class records
INSERT OR IGNORE INTO classes (class_name, student_ids, class_date, class_time, duration_minutes) VALUES
('Computer Science 101', '["STU001", "STU002", "STU003"]', '2024-01-15', '09:00:00', 90),
('Mathematics 201', '["STU001", "STU003"]', '2024-01-15', '11:00:00', 60);

-- Sample attendance records
INSERT OR IGNORE INTO attendance (student_id, date, time, status, confidence, class_name) VALUES
('STU001', '2024-01-15', '09:05:00', 'present', 0.95, 'Computer Science 101'),
('STU002', '2024-01-15', '09:03:00', 'present', 0.92, 'Computer Science 101'),
('STU003', '2024-01-15', '09:07:00', 'present', 0.88, 'Computer Science 101');

-- =====================================================
-- Database Relationships
-- =====================================================
-- 
-- students (1) -----> (many) attendance
--   student_id (PK)     student_id (FK)
--
-- classes (1) -----> (many) attendance (via class_name)
--   class_name          class_name
--
-- students (many) <----> (many) classes (via JSON array in student_ids)
--   student_id          student_ids (JSON)
--
-- =====================================================
-- Key Features
-- =====================================================
-- 
-- 1. Face Recognition Storage:
--    - face_encoding BLOB stores 128-dimensional face embeddings
--    - Used for real-time face matching and identification
--
-- 2. Anti-Spoofing Integration:
--    - confidence REAL field stores recognition confidence scores
--    - Helps filter out low-confidence matches and potential spoofs
--
-- 3. Flexible Class Management:
--    - JSON array in student_ids allows dynamic class enrollment
--    - Supports multiple classes per student
--
-- 4. Comprehensive Attendance Tracking:
--    - Date and time separation for detailed reporting
--    - Status field for different attendance types
--    - Links to both students and classes
--
-- 5. Audit Trail:
--    - created_at timestamps for record tracking
--    - Foreign key constraints ensure data integrity
--
-- =====================================================
-- Usage Notes
-- =====================================================
-- 
-- - Face encodings are generated using face_recognition library
-- - BLOB data should be handled carefully in applications
-- - JSON student_ids array requires parsing in application code
-- - Confidence scores help filter unreliable face matches
-- - Database supports concurrent access for real-time operations
--
