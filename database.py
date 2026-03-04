import streamlit as st
from datetime import datetime, date
import pandas as pd
import sqlite3
import io
import os
import shutil

# --- CÁC HÀM QUẢN LÝ NĂM HỌC ---
def get_available_years():
    if os.path.exists('lan_training_system.db') and not os.path.exists('lan_training_system_2024.db'):
        os.rename('lan_training_system.db', 'lan_training_system_2024.db')
    years = []
    for f in os.listdir('.'):
        if f.startswith('lan_training_system_') and f.endswith('.db'):
            year = f.replace('lan_training_system_', '').replace('.db', '')
            years.append(year)
    if not years: years = ['2024']
    return sorted(years, reverse=True)

def get_db_path():
    year = st.session_state.get('current_year', '2024')
    return f'lan_training_system_{year}.db'

def create_new_year(old_year, new_year):
    old_db = f'lan_training_system_{old_year}.db'
    new_db = f'lan_training_system_{new_year}.db'
    if os.path.exists(new_db): return False, "⚠️ Năm học này đã tồn tại!"
    if not os.path.exists(old_db): return False, "⚠️ Dữ liệu năm cũ không tồn tại!"
    shutil.copy2(old_db, new_db)
    conn = sqlite3.connect(new_db, timeout=10, check_same_thread=False)
    c = conn.cursor()
    c.execute("DELETE FROM schedules")
    try: c.execute("DELETE FROM grades")
    except: pass
    try: c.execute("DELETE FROM grade_locks")
    except: pass
    # Xóa báo ban của năm cũ khi tạo năm mới
    try: c.execute("DELETE FROM daily_reports_dept")
    except: pass
    try: c.execute("DELETE FROM daily_reports_unit")
    except: pass
    try: c.execute("DELETE FROM student_absences")
    except: pass
    try: c.execute("DELETE FROM student_scores")
    except: pass
    try:
        c.execute("DELETE FROM students WHERE class_id IN (SELECT id FROM classes WHERE end_date IS NOT NULL AND substr(end_date, 1, 4) < ?)", (new_year,))
        c.execute("DELETE FROM classes WHERE end_date IS NOT NULL AND substr(end_date, 1, 4) < ?", (new_year,))
    except:
        c.execute("DELETE FROM students")
        c.execute("DELETE FROM classes")
    conn.commit()
    conn.close()
    return True, f"🎉 Đã tạo thành công Năm {new_year}. Đã giữ lại các Lớp học liên khóa!"

# --- HÀM KHỞI TẠO VÀ XỬ LÝ DATABASE ---
def init_db():
    os.makedirs(os.path.join("uploads", "decisions"), exist_ok=True)
    conn = sqlite3.connect(get_db_path(), timeout=30, check_same_thread=False)
    c = conn.cursor()
    # WAL mode: cho phép đọc/ghi đồng thời, tránh database is locked
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=30000")  # chờ tối đa 30 giây

    c.execute('''CREATE TABLE IF NOT EXISTS student_systems (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE, he_truong TEXT, he_truong_sdt TEXT,
        ctv TEXT, ctv_sdt TEXT, pho_he TEXT, pho_sdt TEXT)''')

    c.execute('''CREATE TABLE IF NOT EXISTS departments (
        id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE, name TEXT UNIQUE)''')
    try: c.execute('''ALTER TABLE departments ADD COLUMN code TEXT''')
    except: pass

    c.execute('''CREATE TABLE IF NOT EXISTS subjects (
        id INTEGER PRIMARY KEY AUTOINCREMENT, department_id INTEGER, name TEXT,
        FOREIGN KEY (department_id) REFERENCES departments (id))''')

    # ── BẢNG GIẢNG VIÊN (có đầy đủ các cột mới) ─────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS instructors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject_id INTEGER,
        name TEXT,
        quota_hours INTEGER,
        rank TEXT,
        position TEXT,
        hoc_ham TEXT DEFAULT '',
        hoc_vi TEXT DEFAULT '',
        chuc_danh_cmkt TEXT DEFAULT '',
        FOREIGN KEY (subject_id) REFERENCES subjects (id))''')
    # Migrate an toàn cho DB cũ chưa có các cột này
    try: c.execute('''ALTER TABLE instructors ADD COLUMN rank TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE instructors ADD COLUMN position TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE instructors ADD COLUMN hoc_ham TEXT DEFAULT '' ''')
    except: pass
    try: c.execute('''ALTER TABLE instructors ADD COLUMN hoc_vi TEXT DEFAULT '' ''')
    except: pass
    try: c.execute('''ALTER TABLE instructors ADD COLUMN chuc_danh_cmkt TEXT DEFAULT '' ''')
    except: pass

    c.execute('''CREATE TABLE IF NOT EXISTS rooms (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        capacity INTEGER NOT NULL, camera_ip TEXT,
        room_type TEXT DEFAULT '')''')
    try: c.execute("ALTER TABLE rooms ADD COLUMN room_type TEXT DEFAULT '' ")
    except: pass

    c.execute('''CREATE TABLE IF NOT EXISTS classes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, student_count INTEGER)''')
    try: c.execute('''ALTER TABLE classes ADD COLUMN system_id INTEGER''')
    except: pass
    try: c.execute('''ALTER TABLE classes ADD COLUMN start_date TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE classes ADD COLUMN end_date TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE classes ADD COLUMN note TEXT''')
    except: pass

    c.execute('''CREATE TABLE IF NOT EXISTS programs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, total_lessons INTEGER)''')

    # grade_type: '3_thanh_phan' = QT+GK+KT | '1_thanh_phan' = 1 điểm duy nhất
    c.execute('''CREATE TABLE IF NOT EXISTS modules (
        id INTEGER PRIMARY KEY AUTOINCREMENT, program_id INTEGER,
        code TEXT, name TEXT, credits REAL, lesson_count INTEGER,
        department_id INTEGER,
        grade_type TEXT DEFAULT '3_thanh_phan',
        FOREIGN KEY (program_id) REFERENCES programs (id),
        FOREIGN KEY (department_id) REFERENCES departments (id))''')
    try: c.execute('''ALTER TABLE modules ADD COLUMN code TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE modules ADD COLUMN credits REAL''')
    except: pass
    try: c.execute('''ALTER TABLE modules ADD COLUMN lesson_count INTEGER''')
    except: pass
    try: c.execute('''ALTER TABLE modules ADD COLUMN department_id INTEGER''')
    except: pass
    try: c.execute('''ALTER TABLE modules ADD COLUMN grade_type TEXT DEFAULT '3_thanh_phan' ''')
    except: pass
    try: c.execute("UPDATE modules SET grade_type = '3_thanh_phan' WHERE grade_type IS NULL")
    except: pass

    c.execute('''CREATE TABLE IF NOT EXISTS topics (
        id INTEGER PRIMARY KEY AUTOINCREMENT, module_id INTEGER,
        code TEXT, name TEXT, lesson_count INTEGER,
        FOREIGN KEY (module_id) REFERENCES modules (id))''')
    try: c.execute('''ALTER TABLE topics ADD COLUMN code TEXT''')
    except: pass

    c.execute('''CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT, class_id INTEGER,
        stt INTEGER, ho TEXT, dem TEXT, ten TEXT, cap_bac TEXT, don_vi TEXT,
        ngay_sinh TEXT, que_quan TEXT, gioi_tinh TEXT, dan_toc TEXT, quoc_tich TEXT,
        nganh_dao_tao TEXT, nam_tn TEXT, xep_loai_tn TEXT, so_hieu_bang TEXT, so_vao_so TEXT,
        FOREIGN KEY (class_id) REFERENCES classes (id))''')
    try: c.execute('''ALTER TABLE students ADD COLUMN status TEXT DEFAULT 'Đang học' ''')
    except: pass
    try: c.execute('''ALTER TABLE students ADD COLUMN note TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE students ADD COLUMN decision_file TEXT''')
    except: pass
    c.execute("UPDATE students SET status = 'Đang học' WHERE status IS NULL")

    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE,
        password TEXT, full_name TEXT, role TEXT, department_id INTEGER,
        FOREIGN KEY (department_id) REFERENCES departments (id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS schedules (
        id INTEGER PRIMARY KEY AUTOINCREMENT, class_id INTEGER, topic_id INTEGER,
        training_date TEXT, shift TEXT, lesson_count INTEGER, location TEXT,
        FOREIGN KEY (class_id) REFERENCES classes (id),
        FOREIGN KEY (topic_id) REFERENCES topics (id))''')
    try: c.execute('''ALTER TABLE schedules ADD COLUMN instructor_id INTEGER''')
    except: pass
    try: c.execute('''ALTER TABLE schedules ADD COLUMN periods TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE schedules ADD COLUMN room_id INTEGER''')
    except: pass
    # Các cột M3 bổ sung
    try: c.execute('''ALTER TABLE schedules ADD COLUMN proposed_instructor_id INTEGER''')
    except: pass
    try: c.execute('''ALTER TABLE schedules ADD COLUMN adjustment_reason TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE schedules ADD COLUMN adjustment_status TEXT''')
    except: pass
    try: c.execute('''ALTER TABLE schedules ADD COLUMN dept_submission_status TEXT DEFAULT 'Draft' ''')
    except: pass
    try: c.execute('''ALTER TABLE schedules ADD COLUMN session_type TEXT''')
    except: pass

    # ── BẢNG PHÂN CÔNG GV (M3) ───────────────────────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS schedule_instructors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        schedule_id INTEGER NOT NULL,
        instructor_id INTEGER NOT NULL,
        role TEXT DEFAULT 'GV chính',
        FOREIGN KEY (schedule_id) REFERENCES schedules(id) ON DELETE CASCADE,
        FOREIGN KEY (instructor_id) REFERENCES instructors(id),
        UNIQUE(schedule_id, instructor_id))''')

    # ── BẢNG ĐIỂM (M4 Khảo thí) ─────────────────────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS grades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL, module_id INTEGER NOT NULL,
        diem_qt REAL, diem_gk REAL, diem_kt REAL, diem_tk REAL,
        is_passed INTEGER DEFAULT 1, ghi_chu TEXT,
        UNIQUE(student_id, module_id),
        FOREIGN KEY (student_id) REFERENCES students(id),
        FOREIGN KEY (module_id)  REFERENCES modules(id))''')

    # ── BẢNG KHÓA ĐIỂM ───────────────────────────────────────────────────────
    c.execute('''CREATE TABLE IF NOT EXISTS grade_locks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER NOT NULL, module_id INTEGER NOT NULL,
        locked_by TEXT, locked_at TEXT,
        UNIQUE(class_id, module_id))''')

    # ==========================================================================
    # ── MÔ-ĐUN 5 (BÁO BAN): CÁC BẢNG MỚI ────────────────────────────────────
    # ==========================================================================

    # Báo ban Khối Khoa — GV báo bài giảng hằng ngày
    c.execute('''CREATE TABLE IF NOT EXISTS daily_reports_dept (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date     TEXT NOT NULL,
        schedule_id     INTEGER,
        instructor_id   INTEGER NOT NULL,
        class_id        INTEGER NOT NULL,
        topic_id        INTEGER NOT NULL,
        lesson_count    INTEGER NOT NULL DEFAULT 1,
        location        TEXT,
        reported_by     TEXT,
        match_status    TEXT DEFAULT 'Pending',
        mismatch_reason TEXT,
        note            TEXT,
        created_at      TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (schedule_id)   REFERENCES schedules(id),
        FOREIGN KEY (instructor_id) REFERENCES instructors(id),
        FOREIGN KEY (class_id)      REFERENCES classes(id),
        FOREIGN KEY (topic_id)      REFERENCES topics(id))''')

    # Báo ban Khối Hệ — quân số tham gia học
    c.execute('''CREATE TABLE IF NOT EXISTS daily_reports_unit (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date     TEXT NOT NULL,
        class_id        INTEGER NOT NULL,
        total_students  INTEGER NOT NULL DEFAULT 0,
        present_count   INTEGER NOT NULL DEFAULT 0,
        absent_count    INTEGER NOT NULL DEFAULT 0,
        reported_by     TEXT,
        note            TEXT,
        created_at      TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (class_id) REFERENCES classes(id))''')

    # Vắng học viên chi tiết — cơ sở xét ĐK dự thi (QĐ 1666 khoản 2a)
    c.execute('''CREATE TABLE IF NOT EXISTS student_absences (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date     TEXT NOT NULL,
        class_id        INTEGER NOT NULL,
        student_name    TEXT NOT NULL,
        student_code    TEXT,
        absence_reason  TEXT NOT NULL,
        absence_type    TEXT DEFAULT 'Có lý do',
        absent_lessons  INTEGER DEFAULT 1,
        schedule_id     INTEGER,
        note            TEXT,
        created_at      TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (class_id)    REFERENCES classes(id),
        FOREIGN KEY (schedule_id) REFERENCES schedules(id))''')

    # Điểm quá trình / KTHP — tiêu chí ② xét ĐK dự thi (QĐ 1666 khoản 2a)
    c.execute('''CREATE TABLE IF NOT EXISTS student_scores (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id      INTEGER NOT NULL,
        module_id     INTEGER,
        student_name  TEXT NOT NULL,
        student_code  TEXT,
        midterm_score REAL,
        process_score REAL,
        updated_at    TEXT DEFAULT (datetime('now','localtime')),
        FOREIGN KEY (class_id)  REFERENCES classes(id),
        FOREIGN KEY (module_id) REFERENCES modules(id))''')

    # ── Bảng thông báo báo ban → Cơ quan Đào tạo ────────────────────────────
    # Mỗi lần nộp (Khối Khoa / Khối Hệ) tạo 1 bản ghi để Admin/TLĐT xử lý
    c.execute('''CREATE TABLE IF NOT EXISTS baoban_notifications (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date  TEXT NOT NULL,
        report_type  TEXT NOT NULL,
        source_id    INTEGER NOT NULL,
        class_name   TEXT,
        dept_name    TEXT,
        summary      TEXT,
        match_status TEXT,
        submitted_by TEXT,
        read_status  TEXT DEFAULT "Chua doc",
        read_by      TEXT,
        read_at      TEXT,
        created_at   TEXT DEFAULT (datetime('now','localtime'))
    )''')

    # Bổ sung cột nếu bảng cũ thiếu (chạy migrate an toàn)
    _safe_add_column(c, "student_absences",   "absent_lessons", "INTEGER DEFAULT 1")
    _safe_add_column(c, "student_absences",   "note",           "TEXT")
    _safe_add_column(c, "daily_reports_dept", "note",           "TEXT")
    _safe_add_column(c, "daily_reports_dept", "submit_status",  "TEXT DEFAULT 'Da nop CQDT'")
    _safe_add_column(c, "daily_reports_unit", "submit_status",  "TEXT DEFAULT 'Da nop CQDT'")

    # ==========================================================================

    c.execute("SELECT * FROM users WHERE username='admin'")
    if not c.fetchone():
        c.execute("INSERT INTO users (username, password, full_name, role) VALUES ('admin', 'admin123', 'Quản trị viên Hệ thống', 'Admin')")
    conn.commit()
    conn.close()


def _safe_add_column(cursor, table: str, column: str, col_def: str):
    """Thêm cột vào bảng nếu chưa tồn tại (tránh lỗi DUPLICATE COLUMN)."""
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")
    except Exception:
        pass


# =============================================================================
# CÁC HÀM TIỆN ÍCH DÙNG CHUNG
# =============================================================================
def run_query(query, params=()):
    try:
        conn = sqlite3.connect(get_db_path(), timeout=30, check_same_thread=False)
        df = pd.read_sql_query(query, conn, params=params)
        conn.close()
        return df
    except Exception:
        return pd.DataFrame()

def execute_query(query, params=()):
    try:
        conn = sqlite3.connect(get_db_path(), timeout=30, check_same_thread=False)
        c = conn.cursor()
        c.execute(query, params)
        conn.commit()
        conn.close()
        return True, c.lastrowid
    except sqlite3.IntegrityError:
        return False, "Dữ liệu đã tồn tại!"
    except Exception as e:
        return False, str(e)

def safe_rerun():
    try: st.rerun()
    except AttributeError: st.experimental_rerun()
# =============================================================================
# TIỆN ÍCH NGÀY THÁNG — CHUẨN VIỆT NAM DD/MM/YYYY
# =============================================================================
def fmt_date(value) -> str:
    """Chuyển bất kỳ giá trị ngày nào → chuỗi DD/MM/YYYY để hiển thị."""
    if value is None or str(value).strip() in ("", "None", "nan"):
        return ""
    try:
        if hasattr(value, "strftime"):          # datetime.date / datetime.datetime
            return value.strftime("%d/%m/%Y")
        s = str(value).strip()[:10]            # lấy phần YYYY-MM-DD
        return datetime.strptime(s, "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        return str(value)

def parse_date(value) -> str:
    """Chuyển DD/MM/YYYY hoặc datetime.date → YYYY-MM-DD để lưu vào DB."""
    if value is None or str(value).strip() in ("", "None", "nan"):
        return ""
    try:
        if hasattr(value, "strftime"):          # datetime.date object (từ date_input)
            return value.strftime("%Y-%m-%d")
        s = str(value).strip()
        if "/" in s:                            # DD/MM/YYYY
            return datetime.strptime(s[:10], "%d/%m/%Y").strftime("%Y-%m-%d")
        return s[:10]                           # đã là YYYY-MM-DD
    except Exception:
        return str(value)

def fmt_datetime(value) -> str:
    """Chuyển datetime string DB → DD/MM/YYYY HH:MM để hiển thị."""
    if value is None or str(value).strip() in ("", "None", "nan"):
        return ""
    try:
        s = str(value).strip()
        dt = datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(value)

def fmt_date_df(df: "pd.DataFrame", cols: list) -> "pd.DataFrame":
    """
    Áp dụng fmt_date cho một hoặc nhiều cột trong DataFrame — dùng trước khi
    hiển thị bảng ra màn hình.
    Ví dụ: df = fmt_date_df(df, ["Ngày", "Ngày sinh"])
    """
    df = df.copy()
    for col in cols:
        if col in df.columns:
            df[col] = df[col].apply(fmt_date)
    return df


def build_edit_ui(table_name, df, id_col, display_col, fields_dict, title="Sửa thông tin"):
    with st.expander(f"✏️ {title}"):
        if not df.empty:
            df['_unique_display'] = "ID: " + df[id_col].astype(str) + " | " + df[display_col].astype(str)
            selected_display = st.selectbox("Chọn đối tượng để sửa/xóa:", df['_unique_display'].tolist(), key=f"sel_{table_name}")
            selected_row = df[df['_unique_display'] == selected_display].iloc[0]
            selected_id = int(selected_row[id_col])
            new_vals = {}
            for db_col, (label, field_type) in fields_dict.items():
                current_val = selected_row[db_col]
                if pd.isna(current_val): current_val = ""
                if field_type == 'text':
                    new_vals[db_col] = st.text_input(label, value=str(current_val), key=f"inp_{table_name}_{db_col}")
                elif field_type == 'number':
                    try: val_num = int(float(current_val))
                    except: val_num = 0
                    new_vals[db_col] = st.number_input(label, value=val_num, key=f"inp_{table_name}_{db_col}")
                elif field_type == 'float':
                    try: val_float = float(current_val)
                    except: val_float = 0.0
                    new_vals[db_col] = st.number_input(label, value=val_float, step=0.5, key=f"inp_{table_name}_{db_col}")
            c1, c2 = st.columns(2)
            if c1.button("💾 Lưu thay đổi", key=f"btn_save_{table_name}", type="primary"):
                set_clause = ", ".join([f"{k} = ?" for k in new_vals.keys()])
                query = f"UPDATE {table_name} SET {set_clause} WHERE id = ?"
                params = list(new_vals.values()) + [selected_id]
                success, msg = execute_query(query, tuple(params))
                if success: st.success("Cập nhật thành công!"); safe_rerun()
                else: st.error(msg)
            if c2.button("🗑️ Xóa dữ liệu", key=f"btn_del_{table_name}"):
                success, msg = execute_query(f"DELETE FROM {table_name} WHERE id = ?", (selected_id,))
                if success: st.success("Đã xóa!"); safe_rerun()

def to_excel(df):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='LichHuanLuyen')
    return output.getvalue()

def read_docx_table(file_bytes):
    try:
        from docx import Document
        doc = Document(io.BytesIO(file_bytes)); data = []
        for table in doc.tables:
            for row in table.rows: data.append([cell.text.strip() for cell in row.cells])
        if data: return pd.DataFrame(data), "OK"
        return pd.DataFrame(), "Không tìm thấy bảng nào."
    except ImportError: return pd.DataFrame(), "Chưa cài python-docx. Hãy gõ: pip install python-docx"
    except Exception as e: return pd.DataFrame(), f"Lỗi: {e}"
