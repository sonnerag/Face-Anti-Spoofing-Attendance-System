# Multi-Face Anti-Spoofing Attendance System - Database Schema

## Entity Relationship Diagram

```mermaid
erDiagram
    STUDENTS {
        int id PK "Primary Key, Auto Increment"
        string student_id UK "Unique Student ID"
        string name "Student Full Name"
        blob face_encoding "128D Face Embedding"
        string photo_path "Photo File Path"
        timestamp created_at "Record Creation Time"
    }
    
    ATTENDANCE {
        int id PK "Primary Key, Auto Increment"
        string student_id FK "Foreign Key to Students"
        date date "Attendance Date"
        time time "Attendance Time"
        string status "present/absent/late"
        real confidence "Recognition Confidence"
        string class_name "Associated Class"
    }
    
    CLASSES {
        int id PK "Primary Key, Auto Increment"
        string class_name "Class Name"
        string student_ids "JSON Array of Student IDs"
        date class_date "Scheduled Date"
        time class_time "Scheduled Time"
        int duration_minutes "Class Duration"
        timestamp created_at "Record Creation Time"
    }
    
    STUDENTS ||--o{ ATTENDANCE : "has attendance records"
    CLASSES ||--o{ ATTENDANCE : "contains attendance"
    STUDENTS }o--o{ CLASSES : "enrolled in classes"
```

## Database Schema Summary

### Tables Overview

| Table | Purpose | Key Features |
|-------|---------|--------------|
| **students** | Student information and face data | Face encodings (BLOB), unique student IDs |
| **attendance** | Daily attendance records | Date/time tracking, confidence scores |
| **classes** | Class management and scheduling | JSON student lists, flexible enrollment |

### Key Relationships

1. **Students → Attendance**: One-to-Many
   - Each student can have multiple attendance records
   - Foreign key: `attendance.student_id` → `students.student_id`

2. **Classes → Attendance**: One-to-Many (via class_name)
   - Each class can have multiple attendance records
   - Relationship through `class_name` field

3. **Students ↔ Classes**: Many-to-Many
   - Students can be enrolled in multiple classes
   - Classes can have multiple students
   - Implemented via JSON array in `classes.student_ids`

### Technical Features

- **Face Recognition**: 128-dimensional face encodings stored as BLOB
- **Anti-Spoofing**: Confidence scores for reliability filtering
- **Flexible Scheduling**: JSON-based student enrollment
- **Audit Trail**: Timestamps for record tracking
- **Data Integrity**: Foreign key constraints

### Usage in Application

- Face encodings generated using `face_recognition` library
- Real-time face matching against stored encodings
- Confidence scores help filter spoofing attempts
- JSON parsing required for class-student relationships
- Supports concurrent access for real-time operations
