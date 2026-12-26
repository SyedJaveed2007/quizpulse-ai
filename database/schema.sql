-- =====================================================================
-- QuizPulse AI - Normalized MySQL 8 Database Schema
-- Tagline: "Don't Just Measure Marks. Understand Learning."
-- Charset: utf8mb4 for full Unicode / math / emoji support
-- =====================================================================

CREATE DATABASE IF NOT EXISTS quizpulse_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE quizpulse_db;

-- 1. roles
CREATE TABLE roles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(40) NOT NULL UNIQUE,
    description VARCHAR(255) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. users
CREATE TABLE users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    role_id INT NOT NULL,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(160) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_login_at TIMESTAMP NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_users_role (role_id),
    CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES roles(id)
) ENGINE=InnoDB;

-- 3. students
CREATE TABLE students (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    roll_number VARCHAR(50) NULL UNIQUE,
    department VARCHAR(100) NULL,
    semester INT NULL,
    batch_year INT NULL,
    learning_streak INT NOT NULL DEFAULT 0,
    longest_streak INT NOT NULL DEFAULT 0,
    last_activity_date DATE NULL,
    xp_points INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_students_dept_sem (department, semester),
    CONSTRAINT fk_students_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 4. subjects
CREATE TABLE subjects (
    id INT AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(30) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    description TEXT NULL,
    created_by INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_subjects_creator FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 5. topics
CREATE TABLE topics (
    id INT AUTO_INCREMENT PRIMARY KEY,
    subject_id INT NOT NULL,
    name VARCHAR(120) NOT NULL,
    description TEXT NULL,
    level_order INT NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_subject_topic (subject_id, name),
    INDEX idx_topics_subject (subject_id),
    CONSTRAINT fk_topics_subject FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 6. topic_dependencies (Directed edges: prerequisite_topic_id -> topic_id)
CREATE TABLE topic_dependencies (
    id INT AUTO_INCREMENT PRIMARY KEY,
    topic_id INT NOT NULL,
    prerequisite_topic_id INT NOT NULL,
    weight DECIMAL(4,2) NOT NULL DEFAULT 1.00,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_topic_prereq (topic_id, prerequisite_topic_id),
    CONSTRAINT fk_td_topic FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE,
    CONSTRAINT fk_td_prereq FOREIGN KEY (prerequisite_topic_id) REFERENCES topics(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 7. questions
CREATE TABLE questions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    subject_id INT NOT NULL,
    topic_id INT NOT NULL,
    created_by INT NULL,
    question_text TEXT NOT NULL,
    normalized_hash VARCHAR(64) NULL,
    question_type ENUM('mcq', 'true_false') NOT NULL DEFAULT 'mcq',
    difficulty ENUM('easy', 'medium', 'hard') NOT NULL DEFAULT 'medium',
    marks DECIMAL(6,2) NOT NULL DEFAULT 1.00,
    negative_marks DECIMAL(6,2) NOT NULL DEFAULT 0.00,
    explanation TEXT NULL,
    misconception_tag VARCHAR(120) NULL,
    source ENUM('manual', 'ai_generated') NOT NULL DEFAULT 'manual',
    status ENUM('draft', 'approved', 'rejected', 'archived') NOT NULL DEFAULT 'approved',
    times_answered INT NOT NULL DEFAULT 0,
    times_correct INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_questions_subject_topic (subject_id, topic_id),
    INDEX idx_questions_difficulty_status (difficulty, status),
    INDEX idx_questions_hash (normalized_hash),
    CONSTRAINT fk_q_subject FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    CONSTRAINT fk_q_topic FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE,
    CONSTRAINT fk_q_creator FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 8. question_options
CREATE TABLE question_options (
    id INT AUTO_INCREMENT PRIMARY KEY,
    question_id INT NOT NULL,
    option_label VARCHAR(4) NOT NULL,
    option_text TEXT NOT NULL,
    is_correct BOOLEAN NOT NULL DEFAULT FALSE,
    misconception_hint VARCHAR(255) NULL,
    INDEX idx_options_question (question_id),
    CONSTRAINT fk_opt_question FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 9. quizzes
CREATE TABLE quizzes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    subject_id INT NOT NULL,
    created_by INT NULL,
    title VARCHAR(180) NOT NULL,
    description TEXT NULL,
    duration_minutes INT NOT NULL DEFAULT 20,
    total_marks DECIMAL(8,2) NOT NULL DEFAULT 0.00,
    passing_percentage DECIMAL(5,2) NOT NULL DEFAULT 40.00,
    negative_marking_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    negative_marks_per_wrong DECIMAL(6,2) NOT NULL DEFAULT 0.00,
    is_adaptive BOOLEAN NOT NULL DEFAULT FALSE,
    adaptive_question_count INT NOT NULL DEFAULT 10,
    shuffle_questions BOOLEAN NOT NULL DEFAULT TRUE,
    shuffle_options BOOLEAN NOT NULL DEFAULT TRUE,
    scheduled_at TIMESTAMP NULL,
    expires_at TIMESTAMP NULL,
    status ENUM('draft', 'published', 'closed') NOT NULL DEFAULT 'published',
    target_class VARCHAR(80) NULL,
    department VARCHAR(100) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_quizzes_subject_status (subject_id, status),
    INDEX idx_quizzes_department (department),
    CONSTRAINT fk_quiz_subject FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
    CONSTRAINT fk_quiz_creator FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 10. quiz_questions
CREATE TABLE quiz_questions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    quiz_id INT NOT NULL,
    question_id INT NOT NULL,
    question_order INT NOT NULL DEFAULT 0,
    marks_override DECIMAL(6,2) NULL,
    UNIQUE KEY uq_quiz_question (quiz_id, question_id),
    INDEX idx_qq_quiz (quiz_id),
    CONSTRAINT fk_qq_quiz FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
    CONSTRAINT fk_qq_question FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 11. quiz_attempts
CREATE TABLE quiz_attempts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    quiz_id INT NOT NULL,
    student_id INT NOT NULL,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    submitted_at TIMESTAMP NULL,
    deadline_at TIMESTAMP NULL,
    status ENUM('in_progress', 'submitted', 'auto_submitted') NOT NULL DEFAULT 'in_progress',
    current_difficulty ENUM('easy', 'medium', 'hard') NOT NULL DEFAULT 'medium',
    consecutive_correct INT NOT NULL DEFAULT 0,
    consecutive_wrong INT NOT NULL DEFAULT 0,
    adaptive_history_json TEXT NULL,
    question_order_json TEXT NULL,
    option_order_json TEXT NULL,
    integrity_warning_count INT NOT NULL DEFAULT 0,
    INDEX idx_attempts_quiz_student (quiz_id, student_id),
    INDEX idx_attempts_status (status),
    CONSTRAINT fk_att_quiz FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
    CONSTRAINT fk_att_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 12. student_answers
CREATE TABLE student_answers (
    id INT AUTO_INCREMENT PRIMARY KEY,
    attempt_id INT NOT NULL,
    question_id INT NOT NULL,
    selected_option_id INT NULL,
    is_correct BOOLEAN NULL,
    marks_awarded DECIMAL(6,2) NOT NULL DEFAULT 0.00,
    difficulty_at_answer ENUM('easy', 'medium', 'hard') NULL,
    sequence_number INT NOT NULL DEFAULT 0,
    time_spent_seconds INT NOT NULL DEFAULT 0,
    answered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_attempt_question (attempt_id, question_id),
    INDEX idx_sa_attempt (attempt_id),
    INDEX idx_sa_question (question_id),
    CONSTRAINT fk_sa_attempt FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
    CONSTRAINT fk_sa_question FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
    CONSTRAINT fk_sa_option FOREIGN KEY (selected_option_id) REFERENCES question_options(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 13. student_confidence
CREATE TABLE student_confidence (
    id INT AUTO_INCREMENT PRIMARY KEY,
    attempt_id INT NOT NULL,
    question_id INT NOT NULL,
    student_id INT NOT NULL,
    confidence_level ENUM('low', 'medium', 'high') NOT NULL DEFAULT 'medium',
    quadrant VARCHAR(40) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_conf_attempt_question (attempt_id, question_id),
    INDEX idx_conf_student (student_id),
    CONSTRAINT fk_sc_attempt FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
    CONSTRAINT fk_sc_question FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE,
    CONSTRAINT fk_sc_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 14. results
CREATE TABLE results (
    id INT AUTO_INCREMENT PRIMARY KEY,
    attempt_id INT NOT NULL UNIQUE,
    quiz_id INT NOT NULL,
    student_id INT NOT NULL,
    score DECIMAL(8,2) NOT NULL DEFAULT 0.00,
    max_score DECIMAL(8,2) NOT NULL DEFAULT 0.00,
    percentage DECIMAL(5,2) NOT NULL DEFAULT 0.00,
    correct_count INT NOT NULL DEFAULT 0,
    wrong_count INT NOT NULL DEFAULT 0,
    unanswered_count INT NOT NULL DEFAULT 0,
    negative_deductions DECIMAL(6,2) NOT NULL DEFAULT 0.00,
    passed BOOLEAN NOT NULL DEFAULT FALSE,
    time_taken_seconds INT NOT NULL DEFAULT 0,
    evaluated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_results_student (student_id),
    INDEX idx_results_quiz (quiz_id),
    INDEX idx_results_evaluated (evaluated_at),
    CONSTRAINT fk_res_attempt FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
    CONSTRAINT fk_res_quiz FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
    CONSTRAINT fk_res_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 15. performance_predictions
CREATE TABLE performance_predictions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    subject_id INT NULL,
    model_name VARCHAR(80) NOT NULL,
    status ENUM('available', 'insufficient_data') NOT NULL DEFAULT 'insufficient_data',
    predicted_score_low DECIMAL(5,2) NULL,
    predicted_score_high DECIMAL(5,2) NULL,
    predicted_category VARCHAR(40) NULL,
    risk_level ENUM('low', 'medium', 'high', 'unknown') NOT NULL DEFAULT 'unknown',
    confidence_note VARCHAR(255) NULL,
    factors_json TEXT NULL,
    training_sample_size INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_pp_student (student_id),
    CONSTRAINT fk_pp_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
    CONSTRAINT fk_pp_subject FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 16. learning_roadmaps
CREATE TABLE learning_roadmaps (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    subject_id INT NULL,
    title VARCHAR(180) NOT NULL,
    completion_percentage DECIMAL(5,2) NOT NULL DEFAULT 0.00,
    next_recommended_topic_id INT NULL,
    daily_practice_minutes INT NOT NULL DEFAULT 30,
    summary TEXT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_lr_student (student_id),
    CONSTRAINT fk_lr_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
    CONSTRAINT fk_lr_subject FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL,
    CONSTRAINT fk_lr_topic FOREIGN KEY (next_recommended_topic_id) REFERENCES topics(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 17. learning_progress
CREATE TABLE learning_progress (
    id INT AUTO_INCREMENT PRIMARY KEY,
    roadmap_id INT NOT NULL,
    student_id INT NOT NULL,
    topic_id INT NOT NULL,
    status ENUM('not_started', 'in_progress', 'needs_review', 'mastered') NOT NULL DEFAULT 'not_started',
    accuracy_percentage DECIMAL(5,2) NOT NULL DEFAULT 0.00,
    attempts_count INT NOT NULL DEFAULT 0,
    priority_order INT NOT NULL DEFAULT 1,
    reason VARCHAR(255) NULL,
    recommended_minutes INT NOT NULL DEFAULT 20,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_roadmap_topic (roadmap_id, topic_id),
    INDEX idx_lp_student (student_id),
    CONSTRAINT fk_lp_roadmap FOREIGN KEY (roadmap_id) REFERENCES learning_roadmaps(id) ON DELETE CASCADE,
    CONSTRAINT fk_lp_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
    CONSTRAINT fk_lp_topic FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 18. achievements
CREATE TABLE achievements (
    id INT AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(60) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    description VARCHAR(255) NOT NULL,
    icon VARCHAR(60) NOT NULL DEFAULT 'bi-award',
    color VARCHAR(30) NOT NULL DEFAULT 'primary',
    xp_reward INT NOT NULL DEFAULT 50
) ENGINE=InnoDB;

-- 19. student_achievements
CREATE TABLE student_achievements (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    achievement_id INT NOT NULL,
    earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_student_achievement (student_id, achievement_id),
    CONSTRAINT fk_sa_student_ach FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
    CONSTRAINT fk_sa_ach FOREIGN KEY (achievement_id) REFERENCES achievements(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 20. quiz_rooms
CREATE TABLE quiz_rooms (
    id INT AUTO_INCREMENT PRIMARY KEY,
    room_code VARCHAR(10) NOT NULL UNIQUE,
    host_user_id INT NOT NULL,
    subject_id INT NOT NULL,
    title VARCHAR(150) NOT NULL,
    question_ids_json TEXT NOT NULL,
    question_duration_seconds INT NOT NULL DEFAULT 20,
    current_question_index INT NOT NULL DEFAULT -1,
    current_question_started_at TIMESTAMP NULL,
    status ENUM('waiting', 'active', 'finished') NOT NULL DEFAULT 'waiting',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_qr_code (room_code),
    CONSTRAINT fk_qr_host FOREIGN KEY (host_user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_qr_subject FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 21. quiz_room_participants
CREATE TABLE quiz_room_participants (
    id INT AUTO_INCREMENT PRIMARY KEY,
    room_id INT NOT NULL,
    user_id INT NOT NULL,
    display_name VARCHAR(100) NOT NULL,
    score INT NOT NULL DEFAULT 0,
    correct_count INT NOT NULL DEFAULT 0,
    answered_indices_json TEXT NULL,
    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_room_user (room_id, user_id),
    CONSTRAINT fk_qrp_room FOREIGN KEY (room_id) REFERENCES quiz_rooms(id) ON DELETE CASCADE,
    CONSTRAINT fk_qrp_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 22. exam_activity_logs
CREATE TABLE exam_activity_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    attempt_id INT NOT NULL,
    student_id INT NOT NULL,
    quiz_id INT NOT NULL,
    event_type ENUM('tab_hidden', 'fullscreen_exit', 'page_reload', 'unusual_submit', 'started', 'submitted') NOT NULL,
    severity ENUM('info', 'low', 'medium') NOT NULL DEFAULT 'low',
    details VARCHAR(255) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_eal_attempt (attempt_id),
    INDEX idx_eal_quiz (quiz_id),
    CONSTRAINT fk_eal_attempt FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
    CONSTRAINT fk_eal_student FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
    CONSTRAINT fk_eal_quiz FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 23. notifications
CREATE TABLE notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    title VARCHAR(150) NOT NULL,
    message VARCHAR(500) NOT NULL,
    category VARCHAR(40) NOT NULL DEFAULT 'info',
    link_url VARCHAR(255) NULL,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_notif_user_read (user_id, is_read),
    CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 24. system_settings
CREATE TABLE system_settings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    setting_key VARCHAR(80) NOT NULL UNIQUE,
    setting_value VARCHAR(500) NOT NULL,
    description VARCHAR(255) NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;
