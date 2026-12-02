CREATE TABLE IF NOT EXISTS faculty (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    department VARCHAR(100) NOT NULL,
    phone VARCHAR(20) NULL,
    designation VARCHAR(100) NOT NULL,
    owner_hod_id INT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(80) UNIQUE NOT NULL,
    email VARCHAR(254) NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('HOD','Faculty') NOT NULL,
    faculty_id INT NULL,
    status ENUM('pending','approved','rejected') NOT NULL DEFAULT 'approved',
    FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE SET NULL
);

ALTER TABLE faculty
    ADD CONSTRAINT fk_faculty_owner_hod
    FOREIGN KEY (owner_hod_id) REFERENCES users(id)
    ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS password_reset_codes (
    user_id INT PRIMARY KEY,
    code_hash VARCHAR(255) NULL,
    expires_at DATETIME NOT NULL,
    created_at DATETIME NOT NULL,
    attempts INT NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS workload (
    id INT AUTO_INCREMENT PRIMARY KEY,
    faculty_id INT NOT NULL,
    subject VARCHAR(150) NOT NULL,
    class_name VARCHAR(80) NOT NULL,
    semester VARCHAR(40) NOT NULL,
    hours INT NOT NULL,
    FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS timetable (
    id INT AUTO_INCREMENT PRIMARY KEY,
    faculty_id INT NOT NULL,
    subject VARCHAR(150) NOT NULL,
    class_name VARCHAR(80) NOT NULL,
    semester VARCHAR(40) NOT NULL,
    day VARCHAR(20) NOT NULL,
    period VARCHAR(30) NOT NULL,
    start_time VARCHAR(20) NOT NULL,
    end_time VARCHAR(20) NOT NULL,
    room VARCHAR(80) DEFAULT '',
    FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS duties (
    id INT AUTO_INCREMENT PRIMARY KEY,
    faculty_id INT NOT NULL,
    duty VARCHAR(150) NOT NULL,
    details TEXT,
    FOREIGN KEY (faculty_id) REFERENCES faculty(id) ON DELETE CASCADE
);
