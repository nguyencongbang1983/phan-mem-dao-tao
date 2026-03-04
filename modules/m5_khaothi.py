# modules/m5_khaothi.py
import streamlit as st
import pandas as pd
import random
import string
import io
import sqlite3
from datetime import datetime, date
from database import run_query, execute_query, safe_rerun, get_db_path


# ==============================================================================
# KHỞI TẠO BẢNG DỮ LIỆU
# ==============================================================================
def init_grades_db():
    conn = sqlite3.connect(get_db_path())
    c = conn.cursor()

    # Bảng điểm gốc
    c.execute('''CREATE TABLE IF NOT EXISTS grades (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL, module_id INTEGER NOT NULL,
        diem_qt REAL, diem_gk REAL, diem_kt REAL, diem_tk REAL,
        is_passed INTEGER DEFAULT 1, ghi_chu TEXT,
        UNIQUE(student_id, module_id),
        FOREIGN KEY (student_id) REFERENCES students(id),
        FOREIGN KEY (module_id)  REFERENCES modules(id))''')

    c.execute('''CREATE TABLE IF NOT EXISTS grade_locks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER NOT NULL, module_id INTEGER NOT NULL,
        locked_by TEXT, locked_at TEXT,
        UNIQUE(class_id, module_id))''')

    # Ngân hàng câu hỏi
    c.execute('''CREATE TABLE IF NOT EXISTS question_bank (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        module_id INTEGER NOT NULL,
        question_type TEXT NOT NULL,
        chapter TEXT, difficulty TEXT DEFAULT 'Trung bình',
        content TEXT NOT NULL,
        option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT,
        correct_answer TEXT, score_weight REAL DEFAULT 1.0,
        created_by TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        is_active INTEGER DEFAULT 1)''')

    # Đề thi đã bốc
    c.execute('''CREATE TABLE IF NOT EXISTS exam_papers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        module_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
        exam_date TEXT NOT NULL, exam_format TEXT NOT NULL,
        duration_minutes INTEGER DEFAULT 90,
        question_ids TEXT NOT NULL,
        paper_code TEXT UNIQUE,
        created_by TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        status TEXT DEFAULT 'Draft')''')

    # Phòng thi
    c.execute('''CREATE TABLE IF NOT EXISTS exam_rooms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_paper_id INTEGER NOT NULL,
        room_id INTEGER, room_name TEXT,
        student_ids TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')

    # Phách thi
    c.execute('''CREATE TABLE IF NOT EXISTS exam_ballots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_paper_id INTEGER NOT NULL,
        student_id INTEGER NOT NULL,
        student_name TEXT,
        ballot_number TEXT NOT NULL,
        room_name TEXT, seat_number INTEGER,
        submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(exam_paper_id, ballot_number))''')

    # Điểm thi 2 vòng
    c.execute('''CREATE TABLE IF NOT EXISTS exam_scores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        exam_paper_id INTEGER NOT NULL,
        ballot_number TEXT NOT NULL,
        student_id INTEGER,
        round1_score REAL, round1_grader TEXT, round1_at TIMESTAMP,
        round2_score REAL, round2_grader TEXT, round2_at TIMESTAMP,
        final_score REAL,
        discrepancy_flag INTEGER DEFAULT 0,
        status TEXT DEFAULT 'Pending',
        UNIQUE(exam_paper_id, ballot_number))''')

    # Bảng điểm tổng kết (workflow duyệt)
    c.execute('''CREATE TABLE IF NOT EXISTS module_final_scores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        module_id INTEGER NOT NULL, class_id INTEGER NOT NULL,
        student_id INTEGER NOT NULL,
        score_qt1 REAL, score_qt2 REAL, score_exam REAL,
        final_score REAL, grade TEXT, grade_type TEXT,
        submitted_by TEXT, submitted_at TIMESTAMP,
        reviewed_by TEXT, reviewed_at TIMESTAMP,
        status TEXT DEFAULT 'Draft',
        reject_reason TEXT,
        UNIQUE(module_id, class_id, student_id))''')

    conn.commit()
    conn.close()


# ==============================================================================
# HELPER
# ==============================================================================
def calc_diem_tk_3(qt, gk, kt):
    try: return round((float(qt)*1 + float(gk)*2 + float(kt)*3) / 6, 1)
    except: return None

def grade_to_xeploai(gpa):
    if gpa is None: return "—"
    if gpa >= 9.0: return "Xuất sắc"
    if gpa >= 8.0: return "Giỏi"
    if gpa >= 7.0: return "Khá"
    if gpa >= 5.0: return "Trung bình"
    return "Yếu"

def is_locked(class_id, module_id):
    return not run_query("SELECT id FROM grade_locks WHERE class_id=? AND module_id=?",
                         (class_id, module_id)).empty

def get_grade_type(module_id):
    df = run_query("SELECT grade_type FROM modules WHERE id=?", (module_id,))
    if df.empty: return "3_thanh_phan"
    return df.iloc[0]['grade_type'] or "3_thanh_phan"

def _score_to_grade(score):
    if score is None: return "—"
    if score >= 9.0: return "Xuất sắc"
    if score >= 8.0: return "Giỏi"
    if score >= 7.0: return "Khá"
    if score >= 5.0: return "Trung bình"
    return "Không đạt"


# ==============================================================================
# HÀM CHÍNH
# ==============================================================================
def render_khaothi():
    init_grades_db()
    role     = st.session_state.get('user_role', '')
    username = st.session_state.get('username', '')

    if role not in ["Admin", "Khảo thí", "Khoa/Phòng"]:
        st.error("🚫 Bạn không có quyền truy cập mô-đun này."); return

    st.markdown(
        '<div class="header-box"><h1>🎓 KHẢO THÍ & QUẢN LÝ ĐIỂM</h1>'
        '<p>Ngân hàng câu hỏi — Bốc đề — Tổ chức thi — Reo phách — Chấm 2 vòng — Duyệt điểm — Bảng điểm</p>'
        '</div>', unsafe_allow_html=True)

    badge = {"Admin": "🔵 Admin", "Khảo thí": "🟢 Khảo thí", "Khoa/Phòng": "🟡 Khoa/Phòng"}
    st.info(f"Đăng nhập với quyền: **{badge.get(role, role)}**")

    tabs = st.tabs([
        "📚 Ngân hàng Câu hỏi",
        "🎲 Bốc đề Thi",
        "🏛️ Tổ chức Thi",
        "🔀 Reo Phách",
        "✏️ Chấm thi (2 vòng)",
        "📝 Nhập điểm QT",
        "✅ Duyệt điểm",
        "📊 Bảng điểm lớp",
        "🏆 GPA & Xếp loại",
    ])

    with tabs[0]: _tab_question_bank(role, username)
    with tabs[1]: _tab_draw_exam(role, username)
    with tabs[2]: _tab_organize_exam(role, username)
    with tabs[3]: _tab_ballot(role, username)
    with tabs[4]: _tab_grading(role, username)
    with tabs[5]: render_tab_nhap_diem(role, username)
    with tabs[6]: _tab_review_scores(role, username)
    with tabs[7]: render_tab_bang_diem()
    with tabs[8]: render_tab_gpa()


# ==============================================================================
# TAB 1: NGÂN HÀNG CÂU HỎI
# ==============================================================================
def _tab_question_bank(role, username):
    st.markdown("### 📚 Quản lý Ngân hàng Câu hỏi")

    df_mods = run_query("""
        SELECT m.id, d.name||' — '||m.code||' - '||m.name AS hienthi, m.department_id
        FROM modules m JOIN departments d ON m.department_id=d.id ORDER BY d.name, m.name
    """)
    if df_mods.empty: st.warning("Chưa có Học phần nào."); return

    dict_mods = dict(zip(df_mods["hienthi"], df_mods["id"]))
    mod_sel = st.selectbox("📌 Chọn Học phần:", list(dict_mods.keys()), key="qb_mod")
    mod_id  = dict_mods[mod_sel]

    t_view, t_add, t_import = st.tabs(["📋 Danh sách", "➕ Thêm thủ công", "📥 Import Excel/CSV"])

    with t_view:
        q_type_f = st.selectbox("Lọc loại:", ["Tất cả","trac_nghiem","tu_luan","van_dap","thuc_hanh"], key="qb_type_f")
        q = "SELECT id, question_type AS 'Loại', chapter AS 'Chương', difficulty AS 'Độ khó', content AS 'Nội dung câu hỏi' FROM question_bank WHERE module_id=? AND is_active=1"
        p = [mod_id]
        if q_type_f != "Tất cả": q += " AND question_type=?"; p.append(q_type_f)
        df_q = run_query(q + " ORDER BY question_type, id", tuple(p))
        st.markdown(f"**Tổng: {len(df_q)} câu hỏi**")
        if not df_q.empty:
            st.dataframe(df_q, use_container_width=True, hide_index=True)

    with t_add:
        if role not in ["Admin", "Khảo thí"]:
            st.info("Chỉ Admin/Khảo thí mới được thêm câu hỏi."); return
        q_type = st.selectbox("Loại câu hỏi:", ["trac_nghiem","tu_luan","van_dap","thuc_hanh"], key="qb_add_type")
        c1, c2 = st.columns(2)
        with c1: chapter    = st.text_input("Chương/Phần:", key="qb_chap", placeholder="VD: Chương 1")
        with c2: difficulty = st.selectbox("Độ khó:", ["Dễ","Trung bình","Khó"], key="qb_diff")
        content = st.text_area("Nội dung câu hỏi:", key="qb_content", height=100,
                               placeholder="Nhập nội dung câu hỏi...")
        opt_a = opt_b = opt_c = opt_d = correct = None
        if q_type == "trac_nghiem":
            st.markdown("**Phương án trả lời:**")
            ca, cb, cc, cd = st.columns(4)
            with ca: opt_a = st.text_input("A.", key="qb_a")
            with cb: opt_b = st.text_input("B.", key="qb_b")
            with cc: opt_c = st.text_input("C.", key="qb_c")
            with cd: opt_d = st.text_input("D.", key="qb_d")
            correct = st.radio("Đáp án đúng:", ["A","B","C","D"], horizontal=True, key="qb_correct")
        if st.button("💾 Lưu câu hỏi", key="qb_save", type="primary"):
            if content.strip():
                execute_query("""INSERT INTO question_bank
                    (module_id, question_type, chapter, difficulty, content,
                     option_a, option_b, option_c, option_d, correct_answer, created_by)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (mod_id, q_type, chapter, difficulty, content.strip(),
                     opt_a, opt_b, opt_c, opt_d, correct, username))
                st.success("✅ Đã lưu câu hỏi!"); safe_rerun()
            else:
                st.warning("⚠️ Vui lòng nhập nội dung câu hỏi.")

    with t_import:
        if role not in ["Admin", "Khảo thí"]:
            st.info("Chỉ Admin/Khảo thí mới được import."); return
        st.info("📋 Định dạng file: Cột A=Loại (trac_nghiem/tu_luan/van_dap/thuc_hanh), B=Chương, C=Độ khó, D=Nội dung, E=Đáp án A, F=Đáp án B, G=Đáp án C, H=Đáp án D, I=Đúng (A/B/C/D)")
        up = st.file_uploader("Chọn file Excel hoặc CSV:", type=["xlsx","csv"], key="qb_up")
        if st.button("🚀 Import câu hỏi", key="qb_import_btn", type="primary") and up:
            try:
                df_imp = pd.read_excel(up) if up.name.endswith(".xlsx") else pd.read_csv(up)
                count = 0
                for _, row in df_imp.iterrows():
                    vals = [str(row.iloc[i]).strip() if i < len(row) and pd.notna(row.iloc[i]) else "" for i in range(9)]
                    if not vals[3]: continue
                    execute_query("""INSERT INTO question_bank
                        (module_id, question_type, chapter, difficulty, content,
                         option_a, option_b, option_c, option_d, correct_answer, created_by)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                        (mod_id, vals[0] or "tu_luan", vals[1], vals[2] or "Trung bình",
                         vals[3], vals[4], vals[5], vals[6], vals[7], vals[8], username))
                    count += 1
                st.success(f"✅ Đã import {count} câu hỏi!"); safe_rerun()
            except Exception as e:
                st.error(f"❌ Lỗi: {e}")


# ==============================================================================
# TAB 2: BỐC ĐỀ THI TỰ ĐỘNG
# ==============================================================================
def _tab_draw_exam(role, username):
    st.markdown("### 🎲 Bốc đề Thi Tự động")
    if role not in ["Admin", "Khảo thí"]:
        st.info("Chỉ Admin/Khảo thí mới được bốc đề."); return

    # Chọn lớp + học phần
    c1, c2 = st.columns(2)
    df_cls = run_query("SELECT id, name FROM classes ORDER BY name")
    if df_cls.empty: st.warning("Chưa có lớp nào."); return
    dict_cls = dict(zip(df_cls["name"], df_cls["id"]))
    with c1: cls_sel = st.selectbox("🏫 Lớp:", list(dict_cls.keys()), key="draw_cls")
    class_id = dict_cls[cls_sel]

    df_mods = run_query("SELECT id, code||' - '||name AS HT FROM modules ORDER BY name")
    if df_mods.empty: st.warning("Chưa có học phần."); return
    dict_mods = dict(zip(df_mods["HT"], df_mods["id"]))
    with c2: mod_sel = st.selectbox("📚 Học phần:", list(dict_mods.keys()), key="draw_mod")
    mod_id = dict_mods[mod_sel]

    # Kiểm tra đề đã bốc
    df_exist = run_query("SELECT id, paper_code, status FROM exam_papers WHERE module_id=? AND class_id=?",
                         (mod_id, class_id))
    if not df_exist.empty:
        st.warning(f"⚠️ Đã có đề: **{df_exist.iloc[0]['paper_code']}** (Trạng thái: {df_exist.iloc[0]['status']})")
        col_r, col_v = st.columns(2)
        with col_r:
            if st.button("🔄 Bốc lại đề mới (hủy đề cũ)", key="draw_redo"):
                execute_query("DELETE FROM exam_papers WHERE module_id=? AND class_id=?",
                              (mod_id, class_id)); safe_rerun()
        with col_v:
            # Xem đề hiện tại
            paper_id_cur = int(df_exist.iloc[0]["id"])
            import json
            df_paper = run_query("SELECT question_ids FROM exam_papers WHERE id=?", (paper_id_cur,))
            if not df_paper.empty:
                q_ids = json.loads(df_paper.iloc[0]["question_ids"])
                if q_ids:
                    df_qs = run_query(f"""SELECT question_type AS 'Loại', chapter AS 'Chương',
                        content AS 'Nội dung', option_a AS 'A', option_b AS 'B',
                        option_c AS 'C', option_d AS 'D', correct_answer AS 'ĐA'
                        FROM question_bank WHERE id IN ({','.join(['?']*len(q_ids))})""",
                        tuple(q_ids))
                    with st.expander("📄 Xem đề thi hiện tại"):
                        st.dataframe(df_qs, use_container_width=True, hide_index=True)
        return

    st.markdown("---")
    st.markdown("**⚙️ Cấu hình Hình thức Thi:**")
    fmt = st.selectbox("Hình thức thi:", [
        "tu_luan_90 — Tự luận 90 phút (Trắc nghiệm + 1 câu Tự luận)",
        "tu_luan_120 — Tự luận 120 phút (2 câu Tự luận từ 2 nhóm độc lập)",
        "van_dap — Vấn đáp",
        "thuc_hanh — Thực hành",
        "trac_nghiem — Trắc nghiệm thuần túy",
    ], key="draw_fmt")
    fmt_code = fmt.split(" — ")[0]

    c1, c2 = st.columns(2)
    with c1: duration = st.number_input("Thời gian làm bài (phút):", min_value=15, value=90, step=15, key="draw_dur")
    with c2: diff_f   = st.selectbox("Ưu tiên độ khó:", ["Tất cả","Dễ","Trung bình","Khó"], key="draw_diff")

    exam_date = st.date_input("📅 Ngày thi:", value=date.today(), format="DD/MM/YYYY", key="draw_date")

    # Cấu hình số câu theo hình thức
    num_mc = num_oral = num_prac = 0
    chap1 = chap2 = "Tất cả"

    if fmt_code in ["tu_luan_90", "trac_nghiem"]:
        num_mc = st.number_input("Số câu Trắc nghiệm:", min_value=0, value=12, key="draw_mc")
        if fmt_code == "tu_luan_90":
            st.info("📝 Đề gồm: **Phần I** — Trắc nghiệm + **Phần II** — 1 câu Tự luận")

    elif fmt_code == "tu_luan_120":
        st.info("📝 Đề gồm **2 câu Tự luận** từ 2 nhóm/chương khác nhau")
        df_chaps = run_query("""SELECT DISTINCT chapter FROM question_bank
            WHERE module_id=? AND question_type='tu_luan' AND chapter IS NOT NULL AND chapter!=''""", (mod_id,))
        chap_opts = ["Tất cả"] + (df_chaps["chapter"].tolist() if not df_chaps.empty else [])
        c1, c2 = st.columns(2)
        with c1: chap1 = st.selectbox("📖 Nhóm câu TL1 (từ chương):", chap_opts, key="draw_c1")
        with c2: chap2 = st.selectbox("📖 Nhóm câu TL2 (từ chương):", chap_opts, key="draw_c2")

    elif fmt_code == "van_dap":
        num_oral = st.number_input("Số câu Vấn đáp:", min_value=1, value=2, key="draw_oral")
    elif fmt_code == "thuc_hanh":
        num_prac = st.number_input("Số câu Thực hành:", min_value=1, value=1, key="draw_prac")

    if st.button("🎲 BỐC ĐỀ NGẪU NHIÊN", key="draw_btn", type="primary", use_container_width=True):
        selected_ids = []; errors = []

        def _pool(qtype, chapter=None, exclude=[]):
            q = "SELECT id FROM question_bank WHERE module_id=? AND question_type=? AND is_active=1"
            p = [mod_id, qtype]
            if diff_f != "Tất cả": q += " AND difficulty=?"; p.append(diff_f)
            if chapter and chapter != "Tất cả": q += " AND chapter=?"; p.append(chapter)
            if exclude: q += f" AND id NOT IN ({','.join(['?']*len(exclude))})"; p += exclude
            return run_query(q, tuple(p))

        # Lấy câu trắc nghiệm
        if num_mc > 0:
            pool = _pool("trac_nghiem")
            if len(pool) < num_mc:
                errors.append(f"Ngân hàng chỉ có {len(pool)} câu TN, cần {int(num_mc)}.")
            else:
                selected_ids += random.sample(pool["id"].tolist(), int(num_mc))

        # Lấy câu tự luận
        if fmt_code == "tu_luan_90":
            pool = _pool("tu_luan", exclude=selected_ids)
            if pool.empty: errors.append("Ngân hàng chưa có câu Tự luận.")
            else: selected_ids += random.sample(pool["id"].tolist(), 1)

        elif fmt_code == "tu_luan_120":
            for chap, label in [(chap1, "TL câu 1"), (chap2, "TL câu 2")]:
                pool = _pool("tu_luan", chapter=chap, exclude=selected_ids)
                if pool.empty: errors.append(f"Không có câu TL cho {label} (chương: {chap}).")
                else: selected_ids += random.sample(pool["id"].tolist(), 1)

        elif fmt_code == "van_dap":
            pool = _pool("van_dap")
            if len(pool) < num_oral:
                errors.append(f"Cần {int(num_oral)} câu vấn đáp, chỉ có {len(pool)}.")
            else:
                selected_ids += random.sample(pool["id"].tolist(), int(num_oral))

        elif fmt_code == "thuc_hanh":
            pool = _pool("thuc_hanh")
            if len(pool) < num_prac:
                errors.append(f"Cần {int(num_prac)} câu thực hành, chỉ có {len(pool)}.")
            else:
                selected_ids += random.sample(pool["id"].tolist(), int(num_prac))

        if errors:
            for e in errors: st.error(f"❌ {e}")
        elif selected_ids:
            import json
            code = "ĐT-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + "".join(random.choices(string.ascii_uppercase, k=3))
            execute_query("""INSERT INTO exam_papers
                (module_id, class_id, exam_date, exam_format, duration_minutes,
                 question_ids, paper_code, created_by, status)
                VALUES (?,?,?,?,?,?,?,?,'Draft')""",
                (mod_id, class_id, exam_date.strftime("%Y-%m-%d"),
                 fmt_code, duration, json.dumps(selected_ids), code, username))

            st.success(f"✅ Bốc đề thành công! **Mã đề: {code}**")
            df_qs = run_query(f"""SELECT question_type AS 'Loại', chapter AS 'Chương',
                difficulty AS 'Độ khó', content AS 'Nội dung',
                option_a AS 'A', option_b AS 'B', option_c AS 'C', option_d AS 'D',
                correct_answer AS 'Đáp án'
                FROM question_bank WHERE id IN ({','.join(['?']*len(selected_ids))})""",
                tuple(selected_ids))
            with st.expander(f"📄 Xem đề thi — {len(selected_ids)} câu"):
                st.dataframe(df_qs, use_container_width=True, hide_index=True)
            safe_rerun()


# ==============================================================================
# TAB 3: TỔ CHỨC THI — PHÂN CHIA PHÒNG
# ==============================================================================
def _tab_organize_exam(role, username):
    st.markdown("### 🏛️ Tổ chức Thi — Phân chia Phòng thi")
    if role not in ["Admin", "Khảo thí"]:
        st.info("Chỉ Admin/Khảo thí mới được tổ chức thi."); return

    df_papers = run_query("""
        SELECT ep.id, ep.paper_code||' | '||c.name||' | '||m.name AS HT,
               ep.class_id, ep.module_id, ep.exam_date
        FROM exam_papers ep
        JOIN modules m ON ep.module_id=m.id JOIN classes c ON ep.class_id=c.id
        WHERE ep.status IN ('Draft','Confirmed') ORDER BY ep.created_at DESC
    """)
    if df_papers.empty: st.info("Chưa có đề thi nào. Bốc đề ở Tab 2 trước."); return

    dict_p = dict(zip(df_papers["HT"], df_papers["id"]))
    p_sel    = st.selectbox("📌 Chọn đề thi:", list(dict_p.keys()), key="org_p")
    paper_id = dict_p[p_sel]
    row_p    = df_papers[df_papers["id"] == paper_id].iloc[0]

    # Danh sách HV
    df_sv = run_query("""
        SELECT s.id, s.stt, s.ho||' '||s.dem||' '||s.ten AS ho_ten,
               IFNULL(s.cap_bac,'') AS cap_bac, IFNULL(s.don_vi,'') AS don_vi
        FROM students s WHERE s.class_id=? AND s.status='Đang học'
        ORDER BY CAST(s.stt AS INTEGER)
    """, (int(row_p["class_id"]),))
    st.info(f"👥 Tổng học viên: **{len(df_sv)}**")

    df_rooms = run_query("SELECT id, name, capacity FROM rooms ORDER BY name")
    if df_rooms.empty: st.warning("Chưa có phòng học nào trong Danh mục (M1)."); return

    c1, c2 = st.columns(2)
    with c1: sv_per_room = st.number_input("Số HV tối đa / phòng:", min_value=1, value=25, key="org_svr")
    with c2:
        n_needed = -(-len(df_sv) // sv_per_room) if len(df_sv) > 0 else 1
        st.metric("Số phòng cần thiết", n_needed)

    df_rooms["HT"] = df_rooms["name"] + " (Sức chứa: " + df_rooms["capacity"].astype(str) + ")"
    room_choices = st.multiselect(
        "Chọn phòng thi:", df_rooms["HT"].tolist(),
        default=df_rooms["HT"].tolist()[:n_needed], key="org_rms")

    if st.button("📋 Tạo danh sách phòng thi (xáo ngẫu nhiên)", key="org_btn", type="primary"):
        if len(room_choices) < n_needed:
            st.error(f"❌ Cần ít nhất {n_needed} phòng!"); return
        if df_sv.empty:
            st.error("❌ Lớp chưa có học viên!"); return

        import json
        execute_query("DELETE FROM exam_rooms WHERE exam_paper_id=?", (paper_id,))
        sv_list = df_sv["id"].tolist()
        random.shuffle(sv_list)  # Xáo trộn ngẫu nhiên
        chunks = [sv_list[i:i+sv_per_room] for i in range(0, len(sv_list), sv_per_room)]
        for room_ht, chunk in zip(room_choices, chunks):
            rname  = room_ht.split(" (Sức chứa")[0]
            rid_df = df_rooms[df_rooms["name"] == rname]
            rid    = int(rid_df.iloc[0]["id"]) if not rid_df.empty else None
            execute_query("INSERT INTO exam_rooms (exam_paper_id, room_id, room_name, student_ids) VALUES (?,?,?,?)",
                (paper_id, rid, rname, json.dumps(chunk)))
        execute_query("UPDATE exam_papers SET status='Confirmed' WHERE id=?", (paper_id,))
        st.success(f"✅ Đã phân {len(df_sv)} học viên vào {len(chunks)} phòng!"); safe_rerun()

    # Hiển thị danh sách phòng
    df_er = run_query("SELECT id, room_name, student_ids FROM exam_rooms WHERE exam_paper_id=?", (paper_id,))
    if not df_er.empty:
        import json
        st.markdown("---"); st.markdown("**📋 Danh sách phòng thi đã phân:**")
        for _, er in df_er.iterrows():
            sv_ids = json.loads(er["student_ids"])
            if not sv_ids: continue
            df_r = run_query(f"""
                SELECT CAST(stt AS TEXT) AS 'STT',
                       ho||' '||dem||' '||ten AS 'Họ Tên',
                       IFNULL(cap_bac,'') AS 'Cấp bậc',
                       IFNULL(don_vi,'') AS 'Đơn vị'
                FROM students WHERE id IN ({','.join(['?']*len(sv_ids))})
                ORDER BY CAST(stt AS INTEGER)
            """, tuple(sv_ids))
            with st.expander(f"🏛️ **{er['room_name']}** — {len(sv_ids)} học viên"):
                if not df_r.empty:
                    st.dataframe(df_r, use_container_width=True, hide_index=True)


# ==============================================================================
# TAB 4: REO PHÁCH TỰ ĐỘNG
# ==============================================================================
def _tab_ballot(role, username):
    st.markdown("### 🔀 Reo Phách Tự động")
    st.info("**Quy trình:** Khảo thí nhận bài thi → Tách bìa → Reo phách ngẫu nhiên → In biên bản số phách → Chuyển GV chấm bài")
    if role not in ["Admin", "Khảo thí"]:
        st.info("Chỉ Admin/Khảo thí mới được reo phách."); return

    df_papers = run_query("""
        SELECT ep.id, ep.paper_code||' | '||c.name||' | '||m.name AS HT
        FROM exam_papers ep
        JOIN modules m ON ep.module_id=m.id JOIN classes c ON ep.class_id=c.id
        WHERE ep.status='Confirmed' ORDER BY ep.created_at DESC
    """)
    if df_papers.empty: st.info("Chưa có đề nào ở trạng thái Confirmed (đã phân phòng)."); return

    dict_p   = dict(zip(df_papers["HT"], df_papers["id"]))
    p_sel    = st.selectbox("📌 Chọn đề thi:", list(dict_p.keys()), key="ballot_p")
    paper_id = dict_p[p_sel]

    # Kiểm tra đã reo chưa
    df_exist = run_query("SELECT COUNT(*) AS cnt FROM exam_ballots WHERE exam_paper_id=?", (paper_id,))
    existing = int(df_exist.iloc[0]["cnt"]) if not df_exist.empty else 0

    if existing > 0:
        st.success(f"✅ Đã reo phách cho **{existing}** học viên.")
        df_bv = run_query("""
            SELECT ballot_number AS 'Số Phách', student_name AS 'Học viên',
                   room_name AS 'Phòng thi', seat_number AS 'Số thứ tự'
            FROM exam_ballots WHERE exam_paper_id=?
            ORDER BY CAST(ballot_number AS INTEGER)
        """, (paper_id,))
        st.dataframe(df_bv, use_container_width=True, hide_index=True)

        c1, c2 = st.columns(2)
        with c1:
            csv = df_bv.to_csv(index=False, encoding="utf-8-sig")
            st.download_button("📥 Xuất Biên bản Số phách (CSV)",
                csv.encode("utf-8-sig"), f"BienBan_SoPhach_{paper_id}.csv", "text/csv")
        with c2:
            if st.button("🔄 Reo phách lại (hủy phách cũ)", key="ballot_redo"):
                execute_query("DELETE FROM exam_ballots WHERE exam_paper_id=?", (paper_id,))
                safe_rerun()
        return

    # Lấy HV từ phòng thi
    df_er = run_query("SELECT room_name, student_ids FROM exam_rooms WHERE exam_paper_id=?", (paper_id,))
    if df_er.empty: st.warning("⚠️ Chưa phân phòng thi. Vào Tab 3 trước."); return

    import json
    all_sv = []
    for _, er in df_er.iterrows():
        for sv_id in json.loads(er["student_ids"]):
            all_sv.append({"sv_id": sv_id, "room": er["room_name"]})

    if not all_sv: st.warning("Không có học viên nào."); return

    sv_ids   = [x["sv_id"] for x in all_sv]
    df_names = run_query(f"""
        SELECT id, ho||' '||dem||' '||ten AS ht FROM students
        WHERE id IN ({','.join(['?']*len(sv_ids))})
    """, tuple(sv_ids))
    nm_dict = dict(zip(df_names["id"].tolist(), df_names["ht"].tolist())) if not df_names.empty else {}

    st.info(f"Sẵn sàng reo phách cho **{len(all_sv)}** học viên.")
    if st.button("🔀 REO PHÁCH NGẪU NHIÊN", key="ballot_draw", type="primary", use_container_width=True):
        total       = len(all_sv)
        phach_pool  = random.sample(range(1000, 9999), total)
        random.shuffle(all_sv)
        for i, (sv_item, phach) in enumerate(zip(all_sv, phach_pool)):
            execute_query("""INSERT OR IGNORE INTO exam_ballots
                (exam_paper_id, student_id, student_name, ballot_number, room_name, seat_number)
                VALUES (?,?,?,?,?,?)""",
                (paper_id, sv_item["sv_id"],
                 nm_dict.get(sv_item["sv_id"], "?"),
                 str(phach).zfill(4), sv_item["room"], i + 1))
        st.success(f"✅ Đã reo phách thành công cho {total} học viên!"); safe_rerun()


# ==============================================================================
# TAB 5: CHẤM THI 2 VÒNG ĐỘC LẬP
# ==============================================================================
def _tab_grading(role, username):
    st.markdown("### ✏️ Chấm thi — 2 Vòng Độc lập")
    st.info("**Quy trình:** GV chấm Vòng 1 theo số phách → GV khác chấm Vòng 2 → Nếu lệch > ngưỡng: cảnh báo → Chốt = Trung bình 2 vòng")
    if role not in ["Admin", "Khảo thí"]:
        st.info("Chỉ Admin/Khảo thí mới được nhập điểm chấm thi."); return

    df_papers = run_query("""
        SELECT ep.id, ep.paper_code||' | '||c.name||' | '||m.name AS HT
        FROM exam_papers ep
        JOIN modules m ON ep.module_id=m.id JOIN classes c ON ep.class_id=c.id
        WHERE ep.status='Confirmed' ORDER BY ep.created_at DESC
    """)
    if df_papers.empty: st.info("Chưa có đề thi nào ở trạng thái Confirmed."); return

    dict_p   = dict(zip(df_papers["HT"], df_papers["id"]))
    p_sel    = st.selectbox("📌 Chọn đề thi:", list(dict_p.keys()), key="grade_p")
    paper_id = dict_p[p_sel]

    threshold = st.number_input(
        "Ngưỡng lệch điểm tối đa giữa 2 vòng:",
        min_value=0.0, max_value=5.0, value=1.0, step=0.5, key="grade_thr")

    t1, t2, t3 = st.tabs(["📝 Vòng 1", "📝 Vòng 2", "✅ Kết quả & Chốt điểm"])
    with t1: _input_round(paper_id, 1, username)
    with t2: _input_round(paper_id, 2, username)
    with t3: _finalize_scores(paper_id, threshold, username)


def _input_round(paper_id, rn, username):
    df_b = run_query("""
        SELECT b.ballot_number, b.room_name,
               sc.round1_score AS r1, sc.round2_score AS r2
        FROM exam_ballots b
        LEFT JOIN exam_scores sc
            ON sc.ballot_number=b.ballot_number AND sc.exam_paper_id=b.exam_paper_id
        WHERE b.exam_paper_id=? ORDER BY CAST(b.ballot_number AS INTEGER)
    """, (paper_id,))

    if df_b.empty: st.warning("Chưa có phách nào. Reo phách ở Tab 4 trước."); return

    rc   = f"r{rn}"
    done = df_b[rc].notna()
    st.markdown(f"**Vòng {rn}: {done.sum()}/{len(df_b)} phách đã chấm**")
    st.progress(int(done.sum()) / len(df_b))

    df_pending = df_b[~done].head(20)  # Nhập từng batch 20 phách
    if df_pending.empty:
        st.success(f"✅ Đã hoàn thành chấm Vòng {rn}!"); return

    st.markdown(f"*Nhập điểm theo số phách (hiển thị {len(df_pending)}/{(~done).sum()} phách chưa chấm):*")
    with st.form(key=f"gf_r{rn}_{paper_id}"):
        inputs = {}
        cols_n  = 4
        batches = [df_pending.iloc[i:i+cols_n] for i in range(0, len(df_pending), cols_n)]
        for batch in batches:
            cols = st.columns(cols_n)
            for col, (_, row) in zip(cols, batch.iterrows()):
                with col:
                    inputs[row["ballot_number"]] = st.number_input(
                        f"Phách **{row['ballot_number']}**:",
                        min_value=0.0, max_value=10.0, value=0.0, step=0.1,
                        key=f"sc_r{rn}_{row['ballot_number']}")

        if st.form_submit_button(f"💾 Lưu điểm Vòng {rn}", type="primary"):
            for phach, score in inputs.items():
                ex = run_query("SELECT id FROM exam_scores WHERE exam_paper_id=? AND ballot_number=?",
                               (paper_id, phach))
                if ex.empty:
                    if rn == 1:
                        execute_query("""INSERT INTO exam_scores
                            (exam_paper_id, ballot_number, round1_score, round1_grader, round1_at, status)
                            VALUES (?,?,?,?,CURRENT_TIMESTAMP,'Round1')""",
                            (paper_id, phach, score, username))
                    else:
                        execute_query("""INSERT INTO exam_scores
                            (exam_paper_id, ballot_number, round2_score, round2_grader, round2_at, status)
                            VALUES (?,?,?,?,CURRENT_TIMESTAMP,'Round2')""",
                            (paper_id, phach, score, username))
                else:
                    if rn == 1:
                        execute_query("""UPDATE exam_scores SET
                            round1_score=?, round1_grader=?, round1_at=CURRENT_TIMESTAMP, status='Round1'
                            WHERE exam_paper_id=? AND ballot_number=?""",
                            (score, username, paper_id, phach))
                    else:
                        execute_query("""UPDATE exam_scores SET
                            round2_score=?, round2_grader=?, round2_at=CURRENT_TIMESTAMP, status='Round2'
                            WHERE exam_paper_id=? AND ballot_number=?""",
                            (score, username, paper_id, phach))
            st.success(f"✅ Đã lưu {len(inputs)} điểm Vòng {rn}!"); safe_rerun()


def _finalize_scores(paper_id, threshold, username):
    df_sc = run_query("""
        SELECT sc.ballot_number AS 'Số Phách',
               sc.round1_score AS 'Điểm V1', sc.round1_grader AS 'GV V1',
               sc.round2_score AS 'Điểm V2', sc.round2_grader AS 'GV V2',
               sc.final_score  AS 'Điểm KQ',
               sc.status AS 'Trạng thái'
        FROM exam_scores sc WHERE sc.exam_paper_id=?
        ORDER BY CAST(sc.ballot_number AS INTEGER)
    """, (paper_id,))

    if df_sc.empty: st.info("Chưa có điểm nào được nhập."); return

    df_sc["Lệch"] = (df_sc["Điểm V1"] - df_sc["Điểm V2"]).abs().round(2)
    alert = df_sc[df_sc["Lệch"] > threshold]

    mc1, mc2, mc3 = st.columns(3)
    mc1.metric("📋 Tổng phách", len(df_sc))
    mc2.metric("✅ Có đủ 2 vòng", int(df_sc[["Điểm V1","Điểm V2"]].notna().all(axis=1).sum()))
    mc3.metric("⚠️ Lệch cần xem lại", len(alert))

    if not alert.empty:
        st.error(f"⚠️ **{len(alert)} phách lệch điểm > {threshold}** — Cần chấm lại hoặc Khảo thí xử lý!")
        st.dataframe(alert[["Số Phách","Điểm V1","GV V1","Điểm V2","GV V2","Lệch"]],
                     use_container_width=True, hide_index=True)
        st.markdown("---")

    df_ready = df_sc[
        df_sc[["Điểm V1","Điểm V2"]].notna().all(axis=1) &
        (df_sc["Lệch"] <= threshold) &
        (df_sc["Trạng thái"] != "Finalized")
    ]

    if not df_ready.empty:
        st.markdown(f"**{len(df_ready)} phách sẵn sàng chốt điểm** (lấy trung bình 2 vòng):")
        if st.button("✅ CHỐT ĐIỂM — Trung bình (V1 + V2) / 2", key="finalize_btn", type="primary"):
            for _, row in df_ready.iterrows():
                final = round((row["Điểm V1"] + row["Điểm V2"]) / 2, 1)
                execute_query("""UPDATE exam_scores SET
                    final_score=?, status='Finalized'
                    WHERE exam_paper_id=? AND ballot_number=?""",
                    (final, paper_id, str(row["Số Phách"])))

                # Ghi điểm thi vào bảng grades qua phách → student
                df_bal = run_query("SELECT student_id FROM exam_ballots WHERE exam_paper_id=? AND ballot_number=?",
                                   (paper_id, str(row["Số Phách"])))
                if not df_bal.empty:
                    sv_id = int(df_bal.iloc[0]["student_id"])
                    df_ep = run_query("SELECT module_id FROM exam_papers WHERE id=?", (paper_id,))
                    if not df_ep.empty:
                        mod_id = int(df_ep.iloc[0]["module_id"])
                        execute_query("""INSERT INTO exam_scores (exam_paper_id, ballot_number, student_id, final_score)
                            VALUES (?,?,?,?) ON CONFLICT(exam_paper_id, ballot_number)
                            DO UPDATE SET final_score=excluded.final_score, status='Finalized'""",
                            (paper_id, str(row["Số Phách"]), sv_id, final))

            st.success(f"✅ Đã chốt {len(df_ready)} điểm thi!"); safe_rerun()

    st.markdown("---")
    st.dataframe(df_sc, use_container_width=True, hide_index=True)


# ==============================================================================
# TAB 6: NHẬP ĐIỂM QUÁ TRÌNH (GIỮ NGUYÊN TỪ CODE GỐC)
# ==============================================================================
def render_tab_nhap_diem(role, username):
    st.markdown("### 📝 Nhập điểm Quá trình theo Lớp & Học phần")
    col1, col2 = st.columns(2)

    df_lop = run_query("SELECT id, name FROM classes ORDER BY name")
    if df_lop.empty: st.warning("Chưa có lớp nào trong hệ thống."); return
    lop_dict = dict(zip(df_lop['name'], df_lop['id']))
    lop_chon = col1.selectbox("📚 Chọn Lớp:", list(lop_dict.keys()), key="nhap_lop")
    lop_id   = lop_dict[lop_chon]

    df_module = run_query("""
        SELECT m.id, m.code, m.name, m.credits, m.grade_type, d.name AS khoa
        FROM modules m LEFT JOIN departments d ON m.department_id = d.id ORDER BY m.name
    """)
    if df_module.empty: st.warning("Chưa có học phần nào."); return
    df_module['_label'] = (
        df_module['code'].fillna('') + " | " + df_module['name'] +
        " (" + df_module['credits'].astype(str) + " TC)" +
        df_module['grade_type'].map({'3_thanh_phan': ' [3 TP]', '1_thanh_phan': ' [1 TP]'}).fillna('')
    )
    module_dict = dict(zip(df_module['_label'], df_module['id']))
    mod_chon = col2.selectbox("📖 Chọn Học phần:", list(module_dict.keys()), key="nhap_mod")
    mod_id   = module_dict[mod_chon]
    grade_type = get_grade_type(mod_id)

    if grade_type == "3_thanh_phan":
        st.info("📊 Học phần này dùng **3 thành phần**: QT (×1) + GK (×2) + KT (×3) → TK = (QT+GK×2+KT×3)/6")
    else:
        st.info("📊 Học phần này dùng **1 thành phần**: Nhập điểm tổng kết duy nhất")

    locked = is_locked(lop_id, mod_id)
    if locked:
        st.error("🔒 Bảng điểm này đã bị **KHÓA**. Chỉ Admin mới có thể mở khóa.")

    df_sv = run_query("""
        SELECT s.id, s.stt, s.ho, s.dem, s.ten, s.cap_bac,
               g.diem_qt, g.diem_gk, g.diem_kt, g.diem_tk, g.is_passed, g.ghi_chu
        FROM students s
        LEFT JOIN grades g ON g.student_id = s.id AND g.module_id = ?
        WHERE s.class_id = ? AND s.status = 'Đang học'
        ORDER BY s.stt
    """, (mod_id, lop_id))
    if df_sv.empty: st.info("Lớp này chưa có học viên nào đang học."); return

    st.markdown(f"**Tổng số học viên:** {len(df_sv)} | {'🔒 Đã khóa' if locked else '🔓 Chưa khóa'}")

    if role in ["Khảo thí", "Admin"] and not locked:
        st.markdown("---")
        st.markdown("#### Bảng nhập điểm Quá trình")
        with st.form(f"form_diem_{lop_id}_{mod_id}"):
            rows = []
            if grade_type == "3_thanh_phan":
                header_cols = st.columns([0.5, 2.5, 1, 1, 1, 1, 1.5])
                for h, t in zip(header_cols, ["STT","Họ tên","QT (×1)","GK (×2)","KT (×3)","TK","Ghi chú"]):
                    h.markdown(f"**{t}**")
            else:
                header_cols = st.columns([0.5, 2.5, 1.5, 1.5])
                for h, t in zip(header_cols, ["STT","Họ tên","Điểm tổng kết","Ghi chú"]):
                    h.markdown(f"**{t}**")

            for _, sv in df_sv.iterrows():
                ho_ten = f"{sv['cap_bac']} {sv['ho']} {sv['dem']} {sv['ten']}".strip()
                if grade_type == "3_thanh_phan":
                    c0,c1,c2,c3,c4,c5,c6 = st.columns([0.5,2.5,1,1,1,1,1.5])
                    c0.write(sv['stt']); c1.write(ho_ten)
                    qt = c2.number_input("", 0.0, 10.0, float(sv['diem_qt']) if pd.notna(sv['diem_qt']) else 0.0, 0.1, key=f"qt_{sv['id']}", label_visibility="collapsed")
                    gk = c3.number_input("", 0.0, 10.0, float(sv['diem_gk']) if pd.notna(sv['diem_gk']) else 0.0, 0.1, key=f"gk_{sv['id']}", label_visibility="collapsed")
                    kt = c4.number_input("", 0.0, 10.0, float(sv['diem_kt']) if pd.notna(sv['diem_kt']) else 0.0, 0.1, key=f"kt_{sv['id']}", label_visibility="collapsed")
                    tk = calc_diem_tk_3(qt, gk, kt)
                    c5.metric("", f"{tk}" if tk is not None else "—")
                    chu = c6.text_input("", value=sv['ghi_chu'] if pd.notna(sv['ghi_chu']) else "", key=f"chu_{sv['id']}", label_visibility="collapsed")
                    rows.append({"student_id": int(sv['id']), "qt": qt, "gk": gk, "kt": kt, "tk": tk,
                                 "is_passed": 1 if kt >= 5 else 0, "ghi_chu": chu})
                else:
                    c0,c1,c2,c3 = st.columns([0.5,2.5,1.5,1.5])
                    c0.write(sv['stt']); c1.write(ho_ten)
                    cur_tk = sv['diem_tk'] if pd.notna(sv['diem_tk']) else (sv['diem_kt'] if pd.notna(sv['diem_kt']) else 0.0)
                    tk  = c2.number_input("", 0.0, 10.0, float(cur_tk), 0.1, key=f"tk1_{sv['id']}", label_visibility="collapsed")
                    chu = c3.text_input("", value=sv['ghi_chu'] if pd.notna(sv['ghi_chu']) else "", key=f"chu_{sv['id']}", label_visibility="collapsed")
                    rows.append({"student_id": int(sv['id']), "qt": None, "gk": None, "kt": tk, "tk": tk,
                                 "is_passed": 1 if tk >= 5 else 0, "ghi_chu": chu})

            if st.form_submit_button("💾 Lưu toàn bộ điểm QT", type="primary", use_container_width=True):
                conn = sqlite3.connect(get_db_path())
                cur  = conn.cursor()
                for r in rows:
                    cur.execute("""
                        INSERT INTO grades (student_id, module_id, diem_qt, diem_gk, diem_kt, diem_tk, is_passed, ghi_chu)
                        VALUES (?,?,?,?,?,?,?,?)
                        ON CONFLICT(student_id, module_id) DO UPDATE SET
                            diem_qt=excluded.diem_qt, diem_gk=excluded.diem_gk,
                            diem_kt=excluded.diem_kt, diem_tk=excluded.diem_tk,
                            is_passed=excluded.is_passed, ghi_chu=excluded.ghi_chu
                    """, (r['student_id'], mod_id, r['qt'], r['gk'], r['kt'], r['tk'], r['is_passed'], r['ghi_chu']))
                conn.commit(); conn.close()
                st.success(f"✅ Đã lưu điểm {len(rows)} học viên!"); safe_rerun()

        st.markdown("---")
        if st.button("🔒 Khóa điểm học phần này", key="lock_btn", type="primary"):
            execute_query("INSERT OR IGNORE INTO grade_locks (class_id, module_id, locked_by, locked_at) VALUES (?,?,?,?)",
                          (lop_id, mod_id, username, datetime.now().strftime("%Y-%m-%d %H:%M")))
            st.success("Đã khóa điểm thành công!"); safe_rerun()
    else:
        st.markdown("#### 👁️ Xem điểm (chỉ đọc)")
        if grade_type == "3_thanh_phan":
            df_view = df_sv[['stt','ho','dem','ten','cap_bac','diem_qt','diem_gk','diem_kt','diem_tk','is_passed']].copy()
            df_view.columns = ['STT','Họ','Đệm','Tên','Cấp bậc','QT','GK','KT','TK','Đạt']
        else:
            df_view = df_sv[['stt','ho','dem','ten','cap_bac','diem_tk','is_passed']].copy()
            df_view.columns = ['STT','Họ','Đệm','Tên','Cấp bậc','TK','Đạt']
        df_view['Đạt'] = df_view['Đạt'].map({1: '✅', 0: '❌ Trượt'}).fillna('—')
        st.dataframe(df_view, use_container_width=True, hide_index=True)

    if role == "Admin" and locked:
        st.markdown("---")
        if st.button("🔓 Mở khóa điểm (Admin)", key="unlock_btn", type="secondary"):
            execute_query("DELETE FROM grade_locks WHERE class_id=? AND module_id=?", (lop_id, mod_id))
            st.success("Đã mở khóa. Khảo thí có thể chỉnh sửa lại."); safe_rerun()


# ==============================================================================
# TAB 7: DUYỆT ĐIỂM — KHẢO THÍ KIỂM TRA VÀ PHÊ DUYỆT
# ==============================================================================
def _tab_review_scores(role, username):
    st.markdown("### ✅ Duyệt Điểm — Khảo thí kiểm tra & Phê duyệt bảng điểm")
    st.info("**Quy trình:** Khoa nhập điểm QT ở Tab 6 → Nộp → Khảo thí kiểm tra → Duyệt hoặc Trả về có lý do → Chốt → Gửi các bên")

    t_khoa, t_duyet, t_chot = st.tabs(["📤 Khoa nộp bảng điểm", "🔍 Khảo thí duyệt", "📋 Bảng điểm chính thức"])

    with t_khoa:
        _sub_dept_submit(role, username)

    with t_duyet:
        if role not in ["Admin", "Khảo thí"]:
            st.info("Chỉ Admin/Khảo thí mới có quyền duyệt điểm."); return
        _sub_review(role, username)

    with t_chot:
        _sub_official(role)


def _sub_dept_submit(role, username):
    """Khoa tổng hợp điểm QT + Thi → tính điểm tổng kết → Nộp lên Khảo thí"""
    st.markdown("**Tổng hợp Điểm QT + Điểm Thi → Tính Điểm Tổng kết → Nộp lên Khảo thí**")

    if role == "Admin":
        df_dep = run_query("SELECT id, name FROM departments")
        if df_dep.empty: st.warning("Chưa có Khoa nào."); return
        dict_dep = dict(zip(df_dep["name"], df_dep["id"]))
        dept_id = dict_dep[st.selectbox("Thao tác với Khoa:", list(dict_dep.keys()), key="rv_dep")]
    elif role == "Khoa/Phòng":
        dept_id = st.session_state.get("department_id")
        if not dept_id: st.error("Tài khoản chưa được gán Khoa!"); return
    elif role == "Khảo thí":
        df_dep = run_query("SELECT id, name FROM departments")
        if df_dep.empty: st.warning("Chưa có Khoa nào."); return
        dict_dep = dict(zip(df_dep["name"], df_dep["id"]))
        dept_id = dict_dep[st.selectbox("Xem Khoa:", list(dict_dep.keys()), key="rv_dep_kt")]
    else:
        st.info("Bạn không có quyền truy cập."); return

    df_mods = run_query("SELECT id, code||' - '||name AS HT, grade_type FROM modules WHERE department_id=?", (dept_id,))
    if df_mods.empty: st.info("Khoa chưa có Học phần."); return
    dict_mods = dict(zip(df_mods["HT"], df_mods["id"]))
    mod_sel  = st.selectbox("📚 Học phần:", list(dict_mods.keys()), key="rv_mod")
    mod_id   = dict_mods[mod_sel]
    row_mod  = df_mods[df_mods["id"] == mod_id].iloc[0]
    grade_type = row_mod["grade_type"] or "3_thanh_phan"

    df_cls = run_query("""
        SELECT DISTINCT c.id, c.name FROM classes c
        JOIN schedules s ON s.class_id=c.id
        JOIN topics t ON s.topic_id=t.id
        WHERE t.module_id=?
    """, (mod_id,))
    if df_cls.empty: st.info("Học phần chưa có lịch lớp nào."); return
    dict_cls = dict(zip(df_cls["name"], df_cls["id"]))
    cls_sel  = st.selectbox("🏫 Lớp:", list(dict_cls.keys()), key="rv_cls")
    class_id = dict_cls[cls_sel]

    # Lấy điểm thi đã chốt từ bảng exam_scores qua exam_ballots
    df_exam_sc = run_query("""
        SELECT eb.student_id, es.final_score AS diem_thi
        FROM exam_ballots eb
        JOIN exam_scores es ON es.ballot_number=eb.ballot_number AND es.exam_paper_id=eb.exam_paper_id
        JOIN exam_papers ep ON ep.id=eb.exam_paper_id
        WHERE ep.class_id=? AND ep.module_id=? AND es.status='Finalized'
    """, (class_id, mod_id))
    exam_dict = dict(zip(df_exam_sc["student_id"].tolist(), df_exam_sc["diem_thi"].tolist())) \
        if not df_exam_sc.empty else {}

    # Lấy điểm QT từ bảng grades
    df_sv = run_query("""
        SELECT s.id, s.stt, s.ho||' '||s.dem||' '||s.ten AS ho_ten,
               IFNULL(g.diem_qt, 0) AS qt1,
               IFNULL(g.diem_gk, 0) AS qt2
        FROM students s
        LEFT JOIN grades g ON g.student_id=s.id AND g.module_id=?
        WHERE s.class_id=? AND s.status='Đang học'
        ORDER BY CAST(s.stt AS INTEGER)
    """, (mod_id, class_id))
    if df_sv.empty: st.info("Lớp chưa có học viên."); return

    df_existing = run_query("SELECT student_id, score_qt1, score_qt2, score_exam, final_score, status, reject_reason FROM module_final_scores WHERE module_id=? AND class_id=?",
                            (mod_id, class_id))
    ex_dict = {int(r["student_id"]): r for _, r in df_existing.iterrows()} if not df_existing.empty else {}

    # Kiểm tra trạng thái
    cur_status = None
    if ex_dict:
        statuses = list({r["status"] for r in ex_dict.values()})
        cur_status = statuses[0] if statuses else None

    if cur_status == "Rejected":
        df_reason = run_query("SELECT DISTINCT reject_reason FROM module_final_scores WHERE module_id=? AND class_id=?", (mod_id, class_id))
        st.error(f"❌ Bảng điểm bị trả về! Lý do: **{df_reason.iloc[0]['reject_reason'] if not df_reason.empty else '?'}**")
        st.info("Vui lòng kiểm tra lại điểm và nộp lại.")
    elif cur_status == "Submitted":
        st.info("⏳ Bảng điểm đã nộp — đang chờ Khảo thí duyệt.")
    elif cur_status == "Approved":
        st.success("✅ Bảng điểm đã được Khảo thí duyệt và chốt!")

    st.info(f"**Loại điểm:** {'3 thành phần (QT×1 + GK×2 + Thi×3) / 6' if grade_type=='3_thanh_phan' else '1 thành phần (điểm thi)'} | **Điểm thi đã chốt:** {len(exam_dict)}/{len(df_sv)} HV")

    # Bảng điểm
    st.markdown("**📝 Bảng tổng hợp điểm (QT từ Tab 6 + Thi từ Tab 5):**")
    rows_data = []
    hdr = st.columns([0.5, 2.5, 1, 1, 1.5, 1.5, 1.5])
    for col, lbl in zip(hdr, ["STT","Học viên","QT1","QT2","Điểm Thi","Điểm TK","Xếp loại"]):
        col.markdown(f"**{lbl}**")

    for _, sv in df_sv.iterrows():
        sv_id = int(sv["id"])
        ex    = ex_dict.get(sv_id, {})
        qt1   = float(ex.get("score_qt1") or sv["qt1"] or 0)
        qt2   = float(ex.get("score_qt2") or sv["qt2"] or 0)
        thi   = float(exam_dict.get(sv_id, ex.get("score_exam") or 0))

        if grade_type == "3_thanh_phan": final = round((qt1*1 + qt2*2 + thi*3) / 6, 1)
        else: final = thi
        grade = _score_to_grade(final)

        cols = st.columns([0.5, 2.5, 1, 1, 1.5, 1.5, 1.5])
        with cols[0]: st.write(sv["stt"])
        with cols[1]: st.write(sv["ho_ten"])
        with cols[2]:
            qt1 = st.number_input("", 0.0, 10.0, qt1, 0.1, key=f"rv_qt1_{sv_id}", label_visibility="collapsed",
                                   disabled=(cur_status in ["Submitted","Approved"]))
        with cols[3]:
            qt2 = st.number_input("", 0.0, 10.0, qt2, 0.1, key=f"rv_qt2_{sv_id}", label_visibility="collapsed",
                                   disabled=(cur_status in ["Submitted","Approved"]))
        with cols[4]: st.write(f"**{thi}**")
        with cols[5]:
            if grade_type == "3_thanh_phan": disp = round((qt1*1 + qt2*2 + thi*3) / 6, 1)
            else: disp = thi
            st.write(f"**{disp}**")
        with cols[6]: st.write(grade)
        rows_data.append({"sv_id": sv_id, "qt1": qt1, "qt2": qt2, "thi": thi, "final": final, "grade": grade})

    if cur_status not in ["Submitted", "Approved"]:
        c_save, c_submit = st.columns(2)
        with c_save:
            if st.button("💾 Lưu nháp", key="rv_save"):
                for r in rows_data:
                    _upsert_final_score(r, mod_id, class_id, grade_type, username, "Draft")
                st.success("✅ Đã lưu nháp!"); safe_rerun()
        with c_submit:
            if st.button("📤 NỘP BẢNG ĐIỂM LÊN KHẢO THÍ", key="rv_submit", type="primary"):
                for r in rows_data:
                    _upsert_final_score(r, mod_id, class_id, grade_type, username, "Submitted")
                st.success("✅ Đã nộp! Chờ Khảo thí duyệt."); safe_rerun()


def _upsert_final_score(r, mod_id, class_id, grade_type, username, status):
    sv_id = r["sv_id"]; qt1 = r["qt1"]; qt2 = r["qt2"]; thi = r["thi"]
    if grade_type == "3_thanh_phan": final = round((qt1*1 + qt2*2 + thi*3) / 6, 1)
    else: final = thi
    grade = _score_to_grade(final)
    ex = run_query("SELECT id FROM module_final_scores WHERE module_id=? AND class_id=? AND student_id=?",
                   (mod_id, class_id, sv_id))
    if not ex.empty:
        execute_query("""UPDATE module_final_scores SET
            score_qt1=?, score_qt2=?, score_exam=?, final_score=?, grade=?,
            grade_type=?, submitted_by=?, submitted_at=CURRENT_TIMESTAMP, status=?, reject_reason=NULL
            WHERE module_id=? AND class_id=? AND student_id=?""",
            (qt1, qt2, thi, final, grade, grade_type, username, status, mod_id, class_id, sv_id))
    else:
        execute_query("""INSERT INTO module_final_scores
            (module_id, class_id, student_id, score_qt1, score_qt2, score_exam,
             final_score, grade, grade_type, submitted_by, submitted_at, status)
            VALUES (?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,?)""",
            (mod_id, class_id, sv_id, qt1, qt2, thi, final, grade, grade_type, username, status))


def _sub_review(role, username):
    """Khảo thí xem danh sách đang chờ duyệt và thực hiện duyệt/trả về"""
    df_pend = run_query("""
        SELECT mfs.module_id, mfs.class_id,
               m.name AS 'Học phần', c.name AS 'Lớp', d.name AS 'Khoa',
               COUNT(*) AS 'Số HV', mfs.submitted_by AS 'Người nộp',
               mfs.submitted_at AS 'Thời gian nộp'
        FROM module_final_scores mfs
        JOIN modules m ON mfs.module_id=m.id
        JOIN classes c ON mfs.class_id=c.id
        JOIN departments d ON m.department_id=d.id
        WHERE mfs.status='Submitted'
        GROUP BY mfs.module_id, mfs.class_id
        ORDER BY mfs.submitted_at DESC
    """)
    if df_pend.empty: st.info("Không có bảng điểm nào đang chờ duyệt."); return

    st.markdown(f"**{len(df_pend)} bảng điểm đang chờ duyệt:**")
    st.dataframe(df_pend, use_container_width=True, hide_index=True)

    df_pend["KEY"] = df_pend["Khoa"] + " | " + df_pend["Học phần"] + " | " + df_pend["Lớp"]
    dict_pend = {r["KEY"]: (int(r["module_id"]), int(r["class_id"])) for _, r in df_pend.iterrows()}
    sel = st.selectbox("Chọn bảng điểm để duyệt:", list(dict_pend.keys()), key="rvw_sel")
    mid_r, cid_r = dict_pend[sel]

    df_det = run_query("""
        SELECT s.stt AS 'STT', s.ho||' '||s.dem||' '||s.ten AS 'Học viên',
               mfs.score_qt1 AS 'QT1', mfs.score_qt2 AS 'QT2',
               mfs.score_exam AS 'Điểm Thi',
               mfs.final_score AS 'Điểm TK', mfs.grade AS 'Xếp loại'
        FROM module_final_scores mfs
        JOIN students s ON mfs.student_id=s.id
        WHERE mfs.module_id=? AND mfs.class_id=?
        ORDER BY CAST(s.stt AS INTEGER)
    """, (mid_r, cid_r))
    st.dataframe(df_det, use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        if st.button("✅ PHÊ DUYỆT bảng điểm", key="rvw_ap", type="primary"):
            execute_query("""UPDATE module_final_scores SET
                status='Approved', reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP
                WHERE module_id=? AND class_id=?""",
                (username, mid_r, cid_r))
            # Đồng bộ về bảng grades
            for _, r in df_det.iterrows():
                pass  # grades đã cập nhật từ tab nhập điểm
            st.success("✅ Đã duyệt! Bảng điểm tự động gửi đến: Khoa, Khảo thí, CQĐT, Hệ quản lý lớp.")
            safe_rerun()
    with c2:
        rj_reason = st.text_input("Lý do trả về Khoa:", key="rvw_reason",
                                   placeholder="VD: Sai điểm QT học viên số 5...")
        if st.button("❌ TRẢ VỀ Khoa làm lại", key="rvw_rj"):
            if rj_reason.strip():
                execute_query("""UPDATE module_final_scores SET
                    status='Rejected', reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP, reject_reason=?
                    WHERE module_id=? AND class_id=?""",
                    (username, rj_reason.strip(), mid_r, cid_r))
                st.warning(f"⚠️ Đã trả về với lý do: **{rj_reason}**"); safe_rerun()
            else:
                st.warning("⚠️ Vui lòng nhập lý do trả về.")


def _sub_official(role):
    """Bảng điểm chính thức đã được duyệt"""
    st.markdown("**📋 Bảng điểm chính thức — Tự động gửi đến: Khoa | Khảo thí | CQĐT | Hệ quản lý lớp**")

    df_app = run_query("""
        SELECT m.name AS 'Học phần', c.name AS 'Lớp', d.name AS 'Khoa',
               COUNT(*) AS 'Số HV',
               ROUND(AVG(mfs.final_score), 2) AS 'Điểm TB lớp',
               SUM(CASE WHEN mfs.grade='Xuất sắc' THEN 1 ELSE 0 END) AS 'XS',
               SUM(CASE WHEN mfs.grade='Giỏi'     THEN 1 ELSE 0 END) AS 'Giỏi',
               SUM(CASE WHEN mfs.grade='Khá'       THEN 1 ELSE 0 END) AS 'Khá',
               SUM(CASE WHEN mfs.grade='Trung bình'THEN 1 ELSE 0 END) AS 'TB',
               SUM(CASE WHEN mfs.grade='Không đạt' THEN 1 ELSE 0 END) AS 'KĐ',
               mfs.reviewed_by AS 'Người duyệt',
               mfs.reviewed_at AS 'Ngày duyệt',
               mfs.module_id, mfs.class_id
        FROM module_final_scores mfs
        JOIN modules m ON mfs.module_id=m.id
        JOIN classes c ON mfs.class_id=c.id
        JOIN departments d ON m.department_id=d.id
        WHERE mfs.status='Approved'
        GROUP BY mfs.module_id, mfs.class_id
        ORDER BY mfs.reviewed_at DESC
    """)
    if df_app.empty: st.info("Chưa có bảng điểm nào được duyệt."); return

    st.dataframe(df_app.drop(columns=["module_id","class_id"], errors="ignore"),
                 use_container_width=True, hide_index=True)

    df_app["KEY"] = df_app["Học phần"] + " | " + df_app["Lớp"]
    dict_app = {r["KEY"]: (int(r["module_id"]), int(r["class_id"])) for _, r in df_app.iterrows()}
    sel = st.selectbox("Xem chi tiết bảng điểm:", list(dict_app.keys()), key="off_sel")
    mid_a, cid_a = dict_app[sel]

    df_d = run_query("""
        SELECT s.stt AS 'STT', s.ho||' '||s.dem||' '||s.ten AS 'Học viên',
               IFNULL(s.cap_bac,'') AS 'Cấp bậc',
               mfs.score_qt1 AS 'QT1', mfs.score_qt2 AS 'QT2',
               mfs.score_exam AS 'Điểm Thi',
               mfs.final_score AS 'Điểm TK', mfs.grade AS 'Xếp loại'
        FROM module_final_scores mfs
        JOIN students s ON mfs.student_id=s.id
        WHERE mfs.module_id=? AND mfs.class_id=?
        ORDER BY CAST(s.stt AS INTEGER)
    """, (mid_a, cid_a))

    def _color_grade(val):
        return {
            "Xuất sắc": "background-color:#1a9e3f;color:white",
            "Giỏi":      "background-color:#2196F3;color:white",
            "Khá":       "background-color:#FF9800;color:white",
            "Trung bình":"background-color:#9E9E9E;color:white",
            "Không đạt": "background-color:#f44336;color:white",
        }.get(val, "")

    try:
        st.dataframe(df_d.style.applymap(_color_grade, subset=["Xếp loại"]),
                     use_container_width=True, hide_index=True)
    except:
        st.dataframe(df_d, use_container_width=True, hide_index=True)

    c_dl, c_info = st.columns(2)
    with c_dl:
        csv = df_d.to_csv(index=False, encoding="utf-8-sig")
        st.download_button("📥 Xuất bảng điểm (CSV)",
            csv.encode("utf-8-sig"),
            file_name=f"BangDiem_{sel.replace(' | ','_')}.csv",
            mime="text/csv")
    with c_info:
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df_d.to_excel(writer, index=False, sheet_name='BangDiem')
        st.download_button("📥 Xuất bảng điểm (Excel)",
            output.getvalue(),
            file_name=f"BangDiem_{sel.replace(' | ','_')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ==============================================================================
# TAB 8: BẢNG ĐIỂM LỚP (GIỮ NGUYÊN TỪ CODE GỐC)
# ==============================================================================
def render_tab_bang_diem():
    st.markdown("### 📊 Bảng điểm tổng hợp theo Lớp")
    df_lop = run_query("SELECT id, name FROM classes ORDER BY name")
    if df_lop.empty: st.warning("Chưa có lớp nào."); return
    lop_dict = dict(zip(df_lop['name'], df_lop['id']))
    lop_chon = st.selectbox("📚 Chọn Lớp:", list(lop_dict.keys()), key="tab2_lop")
    lop_id   = lop_dict[lop_chon]

    df = run_query("""
        SELECT s.stt, s.cap_bac, s.ho, s.dem, s.ten,
               m.name AS hoc_phan, m.credits, m.grade_type,
               g.diem_qt, g.diem_gk, g.diem_kt, g.diem_tk, g.is_passed
        FROM students s
        JOIN grades g ON g.student_id = s.id
        JOIN modules m ON m.id = g.module_id
        WHERE s.class_id = ? AND s.status = 'Đang học'
        ORDER BY s.stt, m.name
    """, (lop_id,))
    if df.empty: st.info("Lớp này chưa có dữ liệu điểm."); return

    df['ho_ten'] = df['cap_bac'] + " " + df['ho'] + " " + df['dem'] + " " + df['ten']
    pivot = df.pivot_table(index=['stt','ho_ten'], columns='hoc_phan', values='diem_tk', aggfunc='first')
    pivot.columns.name = None
    pivot = pivot.reset_index()
    pivot.columns = ['STT','Họ tên'] + list(pivot.columns[2:])
    st.dataframe(pivot, use_container_width=True, hide_index=True)


# ==============================================================================
# TAB 9: GPA & XẾP LOẠI (GIỮ NGUYÊN TỪ CODE GỐC)
# ==============================================================================
def render_tab_gpa():
    st.markdown("### 🏆 Bảng GPA & Xếp loại tốt nghiệp")
    df_lop = run_query("SELECT id, name FROM classes ORDER BY name")
    if df_lop.empty: st.warning("Chưa có lớp nào."); return
    lop_dict = dict(zip(df_lop['name'], df_lop['id']))
    lop_chon = st.selectbox("📚 Chọn Lớp:", list(lop_dict.keys()), key="tab3_lop")
    lop_id   = lop_dict[lop_chon]

    df = run_query("""
        SELECT s.id, s.stt, s.cap_bac, s.ho, s.dem, s.ten,
               m.credits, g.diem_tk
        FROM students s
        JOIN grades g ON g.student_id = s.id
        JOIN modules m ON m.id = g.module_id
        WHERE s.class_id = ? AND s.status = 'Đang học' AND g.diem_tk IS NOT NULL
    """, (lop_id,))
    if df.empty: st.info("Chưa có dữ liệu điểm để tính GPA."); return

    gpa_rows = []
    for sv_id, grp in df.groupby('id'):
        row = grp.iloc[0]
        tong_tc   = grp['credits'].sum()
        tong_diem = (grp['diem_tk'] * grp['credits']).sum()
        gpa       = round(tong_diem / tong_tc, 2) if tong_tc > 0 else 0
        gpa_rows.append({
            "STT"      : row['stt'],
            "Họ tên"   : f"{row['cap_bac']} {row['ho']} {row['dem']} {row['ten']}".strip(),
            "Tổng TC"  : tong_tc,
            "GPA (10)" : gpa,
            "Xếp loại" : grade_to_xeploai(gpa),
            "Môn trượt": int((grp['diem_tk'] < 5).sum()),
        })

    df_gpa = pd.DataFrame(gpa_rows).sort_values("STT").reset_index(drop=True)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tổng học viên", len(df_gpa))
    c2.metric("GPA TB lớp", round(df_gpa['GPA (10)'].mean(), 2))
    c3.metric("Xuất sắc + Giỏi", len(df_gpa[df_gpa['Xếp loại'].isin(['Xuất sắc','Giỏi'])]))
    c4.metric("Có môn trượt", len(df_gpa[df_gpa['Môn trượt'] > 0]))

    def color_xeploai(val):
        return {
            "Xuất sắc"  : "background-color:#1a9e3f;color:white",
            "Giỏi"      : "background-color:#2196F3;color:white",
            "Khá"       : "background-color:#FF9800;color:white",
            "Trung bình": "background-color:#9E9E9E;color:white",
            "Yếu"       : "background-color:#f44336;color:white",
        }.get(val, "")

    try:
        st.dataframe(df_gpa.style.applymap(color_xeploai, subset=['Xếp loại']),
                     use_container_width=True, hide_index=True)
    except:
        st.dataframe(df_gpa, use_container_width=True, hide_index=True)

    st.markdown("---")
    if st.button("📥 Xuất Excel Bảng GPA", type="primary", key="gpa_export"):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df_gpa.to_excel(writer, index=False, sheet_name='Bang_GPA')
        st.download_button(
            label="⬇️ Tải file Excel", data=output.getvalue(),
            file_name=f"GPA_{lop_chon}_{datetime.now().strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="gpa_dl")
