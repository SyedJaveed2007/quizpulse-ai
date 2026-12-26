-- =====================================================================
-- QuizPulse AI - Development Seed Reference (Roles, Achievements, Settings)
-- NOTE: For complete development demo data with properly hashed passwords,
-- subjects, topics, questions, and sample exam attempts, run:
--     python seed_dev.py
-- Never hardcode plain-text or production passwords in SQL files.
-- =====================================================================

USE quizpulse_db;

INSERT IGNORE INTO roles (name, description) VALUES
('super_admin', 'System administrator managing admins, settings, and global oversight'),
('admin', 'Faculty / Admin managing questions, exams, analytics, and students'),
('student', 'Learner attending exams, using AI tutor, roadmaps, and quiz battles');

INSERT IGNORE INTO achievements (code, name, description, icon, color, xp_reward) VALUES
('first_exam', 'First Pulse', 'Completed your first QuizPulse examination.', 'bi-lightning-charge-fill', 'primary', 50),
('perfect_score', 'Perfectionist', 'Achieved 100% score in an examination.', 'bi-trophy-fill', 'warning', 150),
('high_achiever', 'Honor Roll', 'Scored 85% or higher in an examination.', 'bi-star-fill', 'success', 100),
('streak_3', 'Consistent Learner', 'Maintained a 3-day learning streak.', 'bi-fire', 'danger', 75),
('streak_7', 'Unstoppable Week', 'Maintained a 7-day learning streak.', 'bi-calendar-check-fill', 'info', 150),
('calibrated', 'Self-Aware Scholar', 'Achieved strong confidence-to-accuracy alignment.', 'bi-bullseye', 'primary', 80),
('adaptive_master', 'Adaptive Challenger', 'Completed an adaptive difficulty examination.', 'bi-sliders', 'indigo', 100),
('five_exams', 'Dedicated Scholar', 'Completed 5 or more examinations.', 'bi-award-fill', 'success', 120);

INSERT IGNORE INTO system_settings (setting_key, setting_value, description) VALUES
('platform_name', 'QuizPulse AI', 'Displayed platform brand name'),
('integrity_monitoring_enabled', 'true', 'Display transparent warning-signal monitoring during exams'),
('allow_student_registration', 'true', 'Allow new students to self-register'),
('default_battle_timer_seconds', '20', 'Default countdown timer per question in Quiz Battle'),
('min_misconception_evidence', '2', 'Minimum repeated wrong answers on a topic before flagging a misconception'),
('ml_min_training_records', '20', 'Minimum real exam result rows required before enabling ML predictions');
