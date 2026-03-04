import streamlit as st
import pandas as pd
from datetime import datetime, date, timedelta
from database import run_query, execute_query, safe_rerun


# ==============================================================================
# TIỆN ÍCH TÌM KIẾM — TÍCH HỢP TRỰC TIẾP
# ==============================================================================
def _highlight_df(df, kw, cols):
    if not kw.strip() or df.empty:
        return df
    k = kw.strip().lower()
    mask = pd.Series([False] * len(df), index=df.index)
    for c in cols:
        if c in df.columns:
            mask |= df[c].astype(str).str.lower().str.contains(k, na=False)
    return df[mask]


def _render_search_m4():
    with st.expander("🔍 Tìm kiếm Báo ban theo Điều kiện", expanded=False):
        st.markdown(
            "<div style='background:#0D47A1;color:#fff;padding:8px 14px;"
            "border-radius:8px;margin-bottom:10px;'>"
            "<b>🔍 Tìm kiếm Báo ban Huấn luyện</b></div>",
            unsafe_allow_html=True,
        )
        search_bb = st.radio(
            "Tìm trong:",
            ["🏫 Báo ban Khối Khoa", "🪖 Báo ban Khối Hệ", "🔴 Vắng học viên"],
            horizontal=True, key="sk_m4_type",
        )
        col1, col2, col3 = st.columns(3)
        with col1:
            _c1, _c2 = st.columns(2)
            with _c1: d_from = st.date_input("📅 Từ:", key="sk_m4_from", format="DD/MM/YYYY")
            with _c2: d_to   = st.date_input("📅 Đến:", key="sk_m4_to",   format="DD/MM/YYYY")
        with col2:
            df_cls = run_query("SELECT id, name FROM classes ORDER BY name")
            cls_f = st.selectbox("🏫 Lớp:", ["Tất cả"] + (df_cls["name"].tolist() if not df_cls.empty else []), key="sk_m4_cls")
        with col3:
            extra = {}
            if search_bb == "🏫 Báo ban Khối Khoa":
                extra["match"] = st.selectbox("Đối soát M3:", ["Tất cả", "Khớp", "Không khớp", "Pending"], key="sk_m4_match")
                df_gv = run_query("SELECT id, name FROM instructors ORDER BY name")
                extra["gv"] = st.selectbox("Giảng viên:", ["Tất cả"] + (df_gv["name"].tolist() if not df_gv.empty else []), key="sk_m4_gv")
            elif search_bb == "🪖 Báo ban Khối Hệ":
                extra["absent_only"] = st.checkbox("Chỉ hiện ngày có HV vắng", key="sk_m4_absent_only")
            elif search_bb == "🔴 Vắng học viên":
                extra["kw_sv"] = st.text_input("Tên/Mã HV:", key="sk_m4_sv_kw", placeholder="VD: Nguyễn Văn A")
                extra["ab_type"] = st.selectbox("Loại vắng:", ["Tất cả", "Có lý do", "Không phép"], key="sk_m4_abtype")

        if st.button("🔍 Tìm kiếm Báo ban", key="sk_m4_btn", type="primary", use_container_width=True):
            _do_search_m4(search_bb, d_from, d_to, cls_f, extra)


def _do_search_m4(search_bb, d_from, d_to, cls_f, extra):
    f_str = d_from.strftime("%Y-%m-%d")
    t_str = d_to.strftime("%Y-%m-%d")

    if search_bb == "🏫 Báo ban Khối Khoa":
        q = """
            SELECT dr.report_date AS 'Ngày', c.name AS 'Lớp',
                   i.name AS 'Giảng viên', IFNULL(i.rank,'') AS 'Cấp bậc',
                   dr.lesson_count AS 'Số tiết', IFNULL(dr.location,'') AS 'Địa điểm',
                   dr.match_status AS 'Đối soát M3',
                   IFNULL(dr.mismatch_reason,'') AS 'Lý do lệch',
                   dr.reported_by AS 'Người báo'
            FROM daily_reports_dept dr
            JOIN instructors i ON dr.instructor_id=i.id
            JOIN classes     c ON dr.class_id=c.id
            WHERE dr.report_date BETWEEN ? AND ?
        """
        params = [f_str, t_str]
        if cls_f != "Tất cả": q += " AND c.name=?"; params.append(cls_f)
        if extra.get("match","Tất cả") != "Tất cả": q += " AND dr.match_status=?"; params.append(extra["match"])
        if extra.get("gv","Tất cả") != "Tất cả": q += " AND i.name=?"; params.append(extra["gv"])
        q += " ORDER BY dr.report_date DESC, c.name"
        df = run_query(q, tuple(params))
        if "Ngày" in df.columns and not df.empty:
            try: df["Ngày"] = pd.to_datetime(df["Ngày"]).dt.strftime("%d/%m/%Y")
            except: pass
        st.markdown(f"**📋 Kết quả: {len(df)} báo ban**")
        if df.empty: st.info("🔍 Không tìm thấy kết quả phù hợp."); return
        mc1, mc2, mc3 = st.columns(3)
        mc1.metric("📋 Tổng", len(df))
        mc2.metric("✅ Khớp", len(df[df["Đối soát M3"] == "Khớp"]))
        mc3.metric("❌ Không khớp", len(df[df["Đối soát M3"] == "Không khớp"]))
        def _hl(row):
            v = str(row.get("Đối soát M3",""))
            if v == "Không khớp": return ["background:#C62828;color:#FFF;font-weight:bold"] * len(row)
            if v == "Khớp":       return ["background:#1B5E20;color:#FFF"] * len(row)
            return [""] * len(row)
        try: st.dataframe(df.style.apply(_hl, axis=1), use_container_width=True, hide_index=True)
        except: st.dataframe(df, use_container_width=True, hide_index=True)

    elif search_bb == "🪖 Báo ban Khối Hệ":
        q = """
            SELECT dr.report_date AS 'Ngày', c.name AS 'Lớp',
                   dr.total_students AS 'Tổng QS', dr.present_count AS 'Có mặt',
                   dr.absent_count AS 'Vắng', dr.reported_by AS 'Người báo',
                   IFNULL(dr.note,'') AS 'Ghi chú'
            FROM daily_reports_unit dr
            JOIN classes c ON dr.class_id=c.id
            WHERE dr.report_date BETWEEN ? AND ?
        """
        params = [f_str, t_str]
        if cls_f != "Tất cả": q += " AND c.name=?"; params.append(cls_f)
        if extra.get("absent_only", False): q += " AND dr.absent_count > 0"
        q += " ORDER BY dr.report_date DESC, c.name"
        df = run_query(q, tuple(params))
        if "Ngày" in df.columns and not df.empty:
            try: df["Ngày"] = pd.to_datetime(df["Ngày"]).dt.strftime("%d/%m/%Y")
            except: pass
        st.markdown(f"**📋 Kết quả: {len(df)} báo cáo**")
        if df.empty: st.info("🔍 Không tìm thấy kết quả phù hợp."); return
        mc1, mc2, mc3 = st.columns(3)
        mc1.metric("📅 Số ngày báo", len(df))
        mc2.metric("✅ Có mặt TB", f"{df['Có mặt'].mean():.0f}")
        mc3.metric("🔴 Vắng tổng", int(df["Vắng"].sum()))
        st.dataframe(df, use_container_width=True, hide_index=True)

    elif search_bb == "🔴 Vắng học viên":
        q = """
            SELECT sa.report_date AS 'Ngày', c.name AS 'Lớp',
                   sa.student_name AS 'Học viên',
                   IFNULL(sa.student_code,'') AS 'Mã số',
                   sa.absent_lessons AS 'Tiết vắng',
                   sa.absence_reason AS 'Lý do',
                   sa.absence_type   AS 'Loại vắng',
                   IFNULL(sa.note,'') AS 'Ghi chú'
            FROM student_absences sa
            JOIN classes c ON sa.class_id=c.id
            WHERE sa.report_date BETWEEN ? AND ?
        """
        params = [f_str, t_str]
        if cls_f != "Tất cả": q += " AND c.name=?"; params.append(cls_f)
        if extra.get("ab_type","Tất cả") != "Tất cả": q += " AND sa.absence_type=?"; params.append(extra["ab_type"])
        q += " ORDER BY sa.report_date DESC, c.name, sa.student_name"
        df = run_query(q, tuple(params))
        df = _highlight_df(df, extra.get("kw_sv",""), ["Học viên","Mã số"])
        if "Ngày" in df.columns and not df.empty:
            try: df["Ngày"] = pd.to_datetime(df["Ngày"]).dt.strftime("%d/%m/%Y")
            except: pass
        st.markdown(f"**📋 Kết quả: {len(df)} lần vắng**")
        if df.empty: st.info("🔍 Không tìm thấy kết quả phù hợp."); return
        mc1, mc2, mc3 = st.columns(3)
        mc1.metric("📋 Tổng lần vắng", len(df))
        mc2.metric("⏱️ Tổng tiết vắng", int(df["Tiết vắng"].sum()))
        mc3.metric("👤 Số HV", df["Học viên"].nunique())
        def _hl_ab(row):
            if row.get("Loại vắng") == "Không phép": return ["background:#C62828;color:#FFF;font-weight:bold"] * len(row)
            return [""] * len(row)
        try: st.dataframe(df.style.apply(_hl_ab, axis=1), use_container_width=True, hide_index=True)
        except: st.dataframe(df, use_container_width=True, hide_index=True)


# ==============================================================================
# HÀM CHÍNH render_m4 (NGUYÊN GỐC + TÍCH HỢP TÌM KIẾM)
# ==============================================================================
def render_m4_baoban():
    render_m4()


def render_m4():
    # Khởi tạo bảng
    execute_query("""CREATE TABLE IF NOT EXISTS daily_reports_dept (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date TEXT NOT NULL, class_id INTEGER, instructor_id INTEGER,
        schedule_id INTEGER, lesson_count INTEGER DEFAULT 0,
        location TEXT, match_status TEXT DEFAULT 'Pending',
        mismatch_reason TEXT, reported_by TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    execute_query("""CREATE TABLE IF NOT EXISTS daily_reports_unit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date TEXT NOT NULL, class_id INTEGER,
        total_students INTEGER DEFAULT 0, present_count INTEGER DEFAULT 0,
        absent_count INTEGER DEFAULT 0, reported_by TEXT,
        note TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    execute_query("""CREATE TABLE IF NOT EXISTS student_absences (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        report_date TEXT NOT NULL, class_id INTEGER,
        student_id INTEGER, student_name TEXT, student_code TEXT,
        absent_lessons INTEGER DEFAULT 0,
        absence_reason TEXT, absence_type TEXT DEFAULT 'Không phép',
        note TEXT, unit_report_id INTEGER,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    execute_query("""CREATE TABLE IF NOT EXISTS exam_eligibility (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        class_id INTEGER, module_id INTEGER, student_id INTEGER,
        total_lessons INTEGER DEFAULT 0, absent_lessons INTEGER DEFAULT 0,
        attendance_ratio REAL DEFAULT 0,
        midterm_score REAL, process_score REAL,
        is_eligible INTEGER DEFAULT 0,
        ineligible_reason TEXT,
        submitted_at TIMESTAMP, submitted_by TEXT,
        status TEXT DEFAULT 'Draft')""")

    st.markdown('<div class="header-box"><h1>📊 MÔ-ĐUN 4: BÁO BAN & ĐỦ ĐIỀU KIỆN DỰ THI</h1><p>Quản lý Báo ban Huấn luyện theo QĐ 1666 — Phụ lục XII</p></div>', unsafe_allow_html=True)

    user_role    = st.session_state.get("role", "")
    user_dept_id = st.session_state.get("department_id", None)
    user_name    = st.session_state.get("username", "?")

    tab_bb_khoa, tab_bb_he, tab_dieukien, tab_history = st.tabs([
        "🏫 Báo ban Khối Khoa", "🪖 Báo ban Khối Hệ",
        "📋 Đủ ĐK Dự thi", "🔍 Tra cứu Lịch sử"
    ])

    with tab_bb_khoa:
        _render_tab_bb_khoa(user_role, user_dept_id, user_name)

    with tab_bb_he:
        _render_tab_bb_he(user_role, user_dept_id, user_name)

    with tab_dieukien:
        _render_tab_dieukien(user_role, user_dept_id, user_name)

    with tab_history:
        # ── TÌM KIẾM ──────────────────────────────────────────────────────────
        st.subheader("🔍 Tra cứu & Tìm kiếm Báo ban")
        _render_search_m4()


# ==============================================================================
# TAB 1: BÁO BAN KHỐI KHOA
# ==============================================================================
def _render_tab_bb_khoa(user_role, user_dept_id, user_name):
    st.subheader("🏫 Báo ban Khối Khoa — Nộp Kết quả Giảng dạy")
    st.info("**Quy trình:** Giảng viên dạy xong → Khoa báo lên CQĐT → Hệ thống tự đối soát với M3 → Hiển thị kết quả khớp/không khớp")

    today_str = date.today().strftime("%Y-%m-%d")

    # Xác định khoa
    if user_role == "Admin":
        df_dep = run_query("SELECT id, name FROM departments")
        if df_dep.empty: st.warning("Chưa có Khoa nào."); return
        dict_dep = dict(zip(df_dep["name"], df_dep["id"]))
        dep_sel = st.selectbox("Báo ban với danh nghĩa Khoa:", list(dict_dep.keys()), key="m4_bbk_dep")
        dept_id = dict_dep[dep_sel]
    elif user_role == "Khoa/Phòng":
        dept_id = user_dept_id
        if not dept_id: st.error("Tài khoản chưa được gán Khoa!"); return
        df_dep_nm = run_query("SELECT name FROM departments WHERE id=?", (dept_id,))
        dep_sel = df_dep_nm.iloc[0]["name"] if not df_dep_nm.empty else "?"
        st.info(f"Đang báo ban với danh nghĩa **Khoa: {dep_sel}**")
    else:
        st.warning("Tính năng này dành cho Khoa/Phòng hoặc Admin."); return

    # Lấy lịch hôm nay của khoa
    ngay_bao = st.date_input("📅 Ngày báo ban:", value=date.today(), format="DD/MM/YYYY", key="m4_bbk_date")
    ngay_str = ngay_bao.strftime("%Y-%m-%d")

    q_today = """
        SELECT s.id AS schedule_id, c.name AS lop,
               IFNULL(t.name,'Tự học') AS chuyen_de,
               m.code||' - '||m.name AS hoc_phan,
               s.shift AS ca_hoc, IFNULL(s.location,'') AS phong,
               s.lesson_count AS so_tiet,
               IFNULL(s.session_type,'Lý thuyết') AS hinh_thuc,
               (SELECT GROUP_CONCAT(i2.name, ', ')
                FROM schedule_instructors si2 JOIN instructors i2 ON si2.instructor_id=i2.id
                WHERE si2.schedule_id=s.id) AS ds_gv
        FROM schedules s JOIN classes c ON s.class_id=c.id
        JOIN topics t ON s.topic_id=t.id JOIN modules m ON t.module_id=m.id
        WHERE m.department_id=? AND s.training_date=?
        ORDER BY s.shift ASC
    """
    df_today = run_query(q_today, (dept_id, ngay_str))

    if df_today.empty:
        st.info(f"Ngày {ngay_bao.strftime('%d/%m/%Y')} không có buổi học nào thuộc Khoa này trong lịch."); return

    st.markdown(f"**📋 Có {len(df_today)} buổi học cần báo ban ngày {ngay_bao.strftime('%d/%m/%Y')}:**")
    st.dataframe(df_today.rename(columns={'lop':'Lớp','chuyen_de':'Chuyên đề','hoc_phan':'Học phần',
                                           'ca_hoc':'Ca học','phong':'Phòng','so_tiet':'Số tiết',
                                           'hinh_thuc':'Hình thức','ds_gv':'GV Phân công'}),
                 use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("**✏️ Nộp Báo ban cho từng buổi:**")

    dict_buoi_k = {f"{row['ca_hoc']} | {row['lop']} | {row['chuyen_de']}": row["schedule_id"]
                   for _, row in df_today.iterrows()}
    buoi_sel_k = st.selectbox("Chọn buổi báo ban:", list(dict_buoi_k.keys()), key="m4_bbk_buoi")
    sch_id_k = dict_buoi_k[buoi_sel_k]
    row_sch = df_today[df_today["schedule_id"] == sch_id_k].iloc[0]

    # Lấy GV của khoa
    df_gv_k = run_query("""
        SELECT i.id, IFNULL(i.rank,'')||' '||i.name AS HT
        FROM instructors i JOIN subjects s ON i.subject_id=s.id
        WHERE s.department_id=? ORDER BY i.name
    """, (dept_id,))
    dict_gv_k = dict(zip(df_gv_k["HT"], df_gv_k["id"])) if not df_gv_k.empty else {}

    with st.container(border=True):
        gv_bao = st.selectbox("👨‍🏫 GV thực tế đã dạy:", list(dict_gv_k.keys()), key="m4_bbk_gv") if dict_gv_k else None
        col_tiet, col_phong = st.columns(2)
        with col_tiet:
            tiet_thuc = st.number_input("Số tiết thực giảng:", min_value=0, value=int(row_sch["so_tiet"] or 0), key="m4_bbk_tiet")
        with col_phong:
            phong_thuc = st.text_input("Địa điểm thực tế:", value=str(row_sch["phong"]), key="m4_bbk_phong")

        if st.button("📤 Nộp Báo ban", key="m4_bbk_submit", type="primary", use_container_width=True):
            if not gv_bao:
                st.warning("⚠️ Vui lòng chọn Giảng viên."); return
            gv_id_k = dict_gv_k[gv_bao]
            class_id_k = int(run_query("SELECT class_id FROM schedules WHERE id=?", (sch_id_k,)).iloc[0]["class_id"])

            # Đối soát với M3
            df_m3_check = run_query("""
                SELECT si.instructor_id FROM schedule_instructors si WHERE si.schedule_id=?
            """, (sch_id_k,))
            m3_ids = set(df_m3_check["instructor_id"].tolist()) if not df_m3_check.empty else set()
            if gv_id_k in m3_ids:
                match_st = "Khớp"; mismatch_r = ""
            elif not m3_ids:
                match_st = "Pending"; mismatch_r = "M3 chưa phân công GV"
            else:
                match_st = "Không khớp"
                df_m3_gv = run_query(f"SELECT name FROM instructors WHERE id IN ({','.join(['?']*len(m3_ids))})", tuple(m3_ids))
                mismatch_r = f"M3 giao cho: {', '.join(df_m3_gv['name'].tolist())}"

            # Kiểm tra trùng
            df_exist = run_query("SELECT id FROM daily_reports_dept WHERE schedule_id=? AND instructor_id=?", (sch_id_k, gv_id_k))
            if not df_exist.empty:
                execute_query("UPDATE daily_reports_dept SET lesson_count=?, location=?, match_status=?, mismatch_reason=?, reported_by=? WHERE schedule_id=? AND instructor_id=?",
                              (tiet_thuc, phong_thuc, match_st, mismatch_r, user_name, sch_id_k, gv_id_k))
            else:
                execute_query("INSERT INTO daily_reports_dept (report_date, class_id, instructor_id, schedule_id, lesson_count, location, match_status, mismatch_reason, reported_by) VALUES (?,?,?,?,?,?,?,?,?)",
                              (ngay_str, class_id_k, gv_id_k, sch_id_k, tiet_thuc, phong_thuc, match_st, mismatch_r, user_name))

            if match_st == "Khớp":
                st.success(f"✅ Báo ban thành công! Kết quả đối soát: **Khớp** với M3.")
            elif match_st == "Không khớp":
                st.warning(f"⚠️ Báo ban thành công nhưng **Không khớp** M3. {mismatch_r}")
            else:
                st.info("📝 Đã lưu báo ban. Trạng thái: Pending (M3 chưa phân công).")
            safe_rerun()

    # Xem lịch sử báo ban hôm nay
    df_hist_k = run_query("""
        SELECT i.name AS 'GV', dr.lesson_count AS 'Tiết', dr.location AS 'Địa điểm',
               dr.match_status AS 'Đối soát', IFNULL(dr.mismatch_reason,'') AS 'Ghi chú'
        FROM daily_reports_dept dr JOIN instructors i ON dr.instructor_id=i.id
        WHERE dr.report_date=? AND dr.schedule_id=?
    """, (ngay_str, sch_id_k))
    if not df_hist_k.empty:
        st.markdown("**📋 Đã nộp báo ban cho buổi này:**")
        st.dataframe(df_hist_k, use_container_width=True, hide_index=True)


# ==============================================================================
# TAB 2: BÁO BAN KHỐI HỆ
# ==============================================================================
def _render_tab_bb_he(user_role, user_dept_id, user_name):
    st.subheader("🪖 Báo ban Khối Hệ — Báo cáo Quân số")
    st.info("**Quy trình:** Hệ báo quân số có mặt từng buổi → Ghi nhận vắng từng học viên → Hệ thống theo dõi tỷ lệ chuyên cần → Cảnh báo nguy cơ không đủ ĐK dự thi")

    ngay_he = st.date_input("📅 Ngày báo ban:", value=date.today(), format="DD/MM/YYYY", key="m4_bbh_date")
    ngay_str_h = ngay_he.strftime("%Y-%m-%d")

    df_cls = run_query("SELECT id, name, student_count FROM classes ORDER BY name")
    if df_cls.empty: st.warning("Chưa có dữ liệu lớp học."); return

    dict_cls = {f"{row['name']} (QS: {row['student_count']})": row["id"] for _, row in df_cls.iterrows()}
    lop_sel_h = st.selectbox("📌 Chọn Lớp báo ban:", list(dict_cls.keys()), key="m4_bbh_cls")
    class_id_h = dict_cls[lop_sel_h]
    qs_total = int(df_cls[df_cls["id"] == class_id_h]["student_count"].values[0])

    # Lấy danh sách học viên đang học
    df_sv = run_query("""
        SELECT id, CAST(stt AS INTEGER) AS stt_int, stt,
               ho||' '||dem||' '||ten AS ho_ten,
               IFNULL(cap_bac,'') AS cap_bac, IFNULL(don_vi,'') AS don_vi
        FROM students WHERE class_id=? AND status='Đang học'
        ORDER BY stt_int
    """, (class_id_h,))

    if df_sv.empty: st.info("Lớp này chưa có danh sách học viên."); return

    # Tính thống kê vắng hiện tại
    _show_absence_stats(class_id_h)

    st.markdown("---")
    st.markdown("**📝 Nộp Báo quân số buổi học:**")

    with st.container(border=True):
        co_mat = st.number_input("✅ Số HV có mặt:", min_value=0, max_value=qs_total, value=qs_total, key="m4_bbh_present")
    vang = qs_total - co_mat

    # Ghi nhận học viên vắng
    st.markdown(f"**🔴 {vang} học viên vắng — Ghi nhận chi tiết:**")
    dict_sv = dict(zip(df_sv["ho_ten"] + " (" + df_sv["cap_bac"] + ")", df_sv["id"]))
    sv_vang_list = st.multiselect("Chọn học viên vắng:", list(dict_sv.keys()), key="m4_bbh_vang")

    tiet_vang = st.number_input("Số tiết vắng (mỗi HV vắng trong buổi):", min_value=1, value=2, key="m4_bbh_tiet")
    ly_do_vang = st.text_input("Lý do vắng (chung):", key="m4_bbh_lydo", placeholder="VD: Bệnh, Công tác, Không phép...")
    loai_vang = st.radio("Loại vắng:", ["Không phép", "Có lý do"], horizontal=True, key="m4_bbh_type")
    ghi_chu_h = st.text_input("Ghi chú thêm:", key="m4_bbh_note")

    if st.button("📤 Nộp Báo quân số", key="m4_bbh_submit", type="primary", use_container_width=True):
        # Lưu báo ban đơn vị
        df_exist_h = run_query("SELECT id FROM daily_reports_unit WHERE report_date=? AND class_id=?", (ngay_str_h, class_id_h))
        if not df_exist_h.empty:
            execute_query("UPDATE daily_reports_unit SET total_students=?, present_count=?, absent_count=?, reported_by=?, note=? WHERE report_date=? AND class_id=?",
                          (qs_total, co_mat, vang, user_name, ghi_chu_h, ngay_str_h, class_id_h))
            unit_report_id = int(df_exist_h.iloc[0]["id"])
        else:
            ok, _ = execute_query("INSERT INTO daily_reports_unit (report_date, class_id, total_students, present_count, absent_count, reported_by, note) VALUES (?,?,?,?,?,?,?)",
                                  (ngay_str_h, class_id_h, qs_total, co_mat, vang, user_name, ghi_chu_h))
            df_new_id = run_query("SELECT id FROM daily_reports_unit WHERE report_date=? AND class_id=? ORDER BY id DESC LIMIT 1", (ngay_str_h, class_id_h))
            unit_report_id = int(df_new_id.iloc[0]["id"]) if not df_new_id.empty else None

        # Lưu chi tiết vắng
        if sv_vang_list and unit_report_id:
            execute_query("DELETE FROM student_absences WHERE report_date=? AND class_id=?", (ngay_str_h, class_id_h))
            for sv_ht in sv_vang_list:
                sv_id = dict_sv[sv_ht]
                sv_name = sv_ht.split(" (")[0]
                execute_query("INSERT INTO student_absences (report_date, class_id, student_id, student_name, absent_lessons, absence_reason, absence_type, note, unit_report_id) VALUES (?,?,?,?,?,?,?,?,?)",
                              (ngay_str_h, class_id_h, sv_id, sv_name, tiet_vang, ly_do_vang, loai_vang, ghi_chu_h, unit_report_id))

        st.success(f"✅ Đã nộp báo quân số: Có mặt {co_mat}/{qs_total}, Vắng {vang} HV.")
        if sv_vang_list: st.info(f"Đã ghi nhận {len(sv_vang_list)} học viên vắng.")
        safe_rerun()

    # Cảnh báo HV gần ngưỡng
    _check_absence_warnings(class_id_h)


def _show_absence_stats(class_id):
    """Hiển thị thống kê vắng tổng hợp cho lớp."""
    df_abs = run_query("""
        SELECT s.ho||' '||s.dem||' '||s.ten AS 'Học viên',
               IFNULL(SUM(sa.absent_lessons),0) AS 'Tổng tiết vắng',
               IFNULL(SUM(CASE WHEN sa.absence_type='Không phép' THEN sa.absent_lessons ELSE 0 END),0) AS 'Vắng không phép'
        FROM students s
        LEFT JOIN student_absences sa ON sa.student_id=s.id AND sa.class_id=?
        WHERE s.class_id=? AND s.status='Đang học'
        GROUP BY s.id
        HAVING SUM(sa.absent_lessons) > 0
        ORDER BY SUM(sa.absent_lessons) DESC
        LIMIT 10
    """, (class_id, class_id))
    if not df_abs.empty:
        with st.expander(f"📊 Top {len(df_abs)} học viên vắng nhiều nhất"):
            st.dataframe(df_abs, use_container_width=True, hide_index=True)


def _check_absence_warnings(class_id):
    """Cảnh báo học viên gần vượt ngưỡng 20% vắng."""
    # Lấy tổng tiết của các môn đang học
    df_total = run_query("""
        SELECT SUM(t.lesson_count) as total
        FROM schedules s JOIN topics t ON s.topic_id=t.id
        WHERE s.class_id=?
    """, (class_id,))
    total_lessons = int(df_total.iloc[0]["total"] or 0) if not df_total.empty else 0
    if total_lessons == 0: return

    threshold_20 = total_lessons * 0.20
    df_warn = run_query("""
        SELECT s.ho||' '||s.dem||' '||s.ten AS 'Học viên',
               IFNULL(SUM(sa.absent_lessons),0) AS 'Tổng tiết vắng'
        FROM students s
        LEFT JOIN student_absences sa ON sa.student_id=s.id AND sa.class_id=?
        WHERE s.class_id=? AND s.status='Đang học'
        GROUP BY s.id
        HAVING SUM(sa.absent_lessons) >= ?
        ORDER BY SUM(sa.absent_lessons) DESC
    """, (class_id, class_id, threshold_20 * 0.75))

    if not df_warn.empty:
        st.markdown("---")
        st.warning(f"⚠️ **CẢNH BÁO:** Có {len(df_warn)} học viên đang tiếp cận/vượt ngưỡng 20% tiết vắng (tổng {total_lessons} tiết):")
        df_warn["Tỷ lệ vắng"] = (df_warn["Tổng tiết vắng"] / total_lessons * 100).round(1).astype(str) + "%"
        df_warn["⚠️"] = df_warn["Tổng tiết vắng"].apply(
            lambda x: "🔴 VƯỢT NGƯỠNG" if x >= threshold_20 else "🟡 Gần ngưỡng"
        )
        st.dataframe(df_warn, use_container_width=True, hide_index=True)


# ==============================================================================
# TAB 3: ĐỦ ĐIỀU KIỆN DỰ THI (QĐ 1666)
# ==============================================================================
def _render_tab_dieukien(user_role, user_dept_id, user_name):
    st.subheader("📋 Đủ Điều kiện Dự thi — QĐ 1666/BQP")
    st.info("""
    **Tiêu chí đủ ĐK dự thi (Điều 2, QĐ 1666/BQP):**
    - ✅ **Điều kiện 1:** Tỷ lệ chuyên cần ≥ **80%** tổng số tiết học phần
    - ✅ **Điều kiện 2:** Điểm quá trình / điểm giữa kỳ ≥ **5.0**
    - Phải đồng thời thỏa mãn cả 2 điều kiện. Khoa nộp danh sách trước kỳ thi **3 ngày làm việc**.
    """)

    df_cls = run_query("SELECT id, name FROM classes ORDER BY name")
    if df_cls.empty: st.warning("Chưa có dữ liệu lớp."); return

    dict_cls = dict(zip(df_cls["name"], df_cls["id"]))
    lop_sel_e = st.selectbox("📌 Chọn Lớp:", list(dict_cls.keys()), key="m4_eli_cls")
    class_id_e = dict_cls[lop_sel_e]

    df_mods = run_query("""
        SELECT DISTINCT m.id, m.code||' - '||m.name AS hienthi
        FROM modules m JOIN topics t ON t.module_id=m.id
        JOIN schedules s ON s.topic_id=t.id
        WHERE s.class_id=? ORDER BY m.name
    """, (class_id_e,))

    if df_mods.empty: st.info("Lớp này chưa có môn học nào trong lịch."); return

    dict_mods = dict(zip(df_mods["hienthi"], df_mods["id"]))
    mod_sel_e = st.selectbox("📚 Chọn Học phần:", list(dict_mods.keys()), key="m4_eli_mod")
    mod_id_e = dict_mods[mod_sel_e]

    # Lấy tổng tiết học phần
    df_total_e = run_query("SELECT SUM(s.lesson_count) as total FROM schedules s JOIN topics t ON s.topic_id=t.id WHERE s.class_id=? AND t.module_id=?", (class_id_e, mod_id_e))
    total_e = int(df_total_e.iloc[0]["total"] or 0) if not df_total_e.empty else 0

    if total_e == 0:
        st.warning("Học phần này chưa có dữ liệu tiết học."); return

    st.info(f"📊 Tổng số tiết Học phần: **{total_e} tiết** | Ngưỡng 80%: **{int(total_e * 0.8)} tiết** có mặt tối thiểu")

    # Lấy danh sách học viên và tính chuyên cần
    df_sv_e = run_query("""
        SELECT s.id, s.stt, s.ho||' '||s.dem||' '||s.ten AS ho_ten,
               IFNULL(s.cap_bac,'') AS cap_bac,
               IFNULL(SUM(sa.absent_lessons),0) AS tiet_vang
        FROM students s
        LEFT JOIN student_absences sa ON sa.student_id=s.id AND sa.class_id=?
        WHERE s.class_id=? AND s.status='Đang học'
        GROUP BY s.id
        ORDER BY CAST(s.stt AS INTEGER)
    """, (class_id_e, class_id_e))

    if df_sv_e.empty:
        st.info("Lớp chưa có danh sách học viên."); return

    df_sv_e["tiet_co_mat"] = total_e - df_sv_e["tiet_vang"]
    df_sv_e["ty_le"] = (df_sv_e["tiet_co_mat"] / total_e * 100).round(1)
    df_sv_e["dk1"] = df_sv_e["ty_le"] >= 80

    # Nhập điểm quá trình
    st.markdown("---")
    st.markdown("**📝 Nhập điểm Quá trình / Giữa kỳ:**")

    # Kiểm tra đã nhập điểm chưa
    df_existing_scores = run_query("""
        SELECT student_id, midterm_score, process_score, is_eligible, ineligible_reason, status
        FROM exam_eligibility WHERE class_id=? AND module_id=?
    """, (class_id_e, mod_id_e))
    score_dict = {}
    if not df_existing_scores.empty:
        score_dict = {int(row["student_id"]): row for _, row in df_existing_scores.iterrows()}

    rows_display = []
    for _, sv in df_sv_e.iterrows():
        sv_id = int(sv["id"])
        existing = score_dict.get(sv_id)
        midterm = float(existing["midterm_score"]) if existing and existing["midterm_score"] is not None else 0.0
        process = float(existing["process_score"]) if existing and existing["process_score"] is not None else 0.0
        dk2 = process >= 5.0 or midterm >= 5.0
        is_eligible = bool(sv["dk1"]) and dk2
        reason = ""
        if not sv["dk1"]: reason += f"Vắng {sv['tiet_vang']} tiết (tỷ lệ {sv['ty_le']}% < 80%). "
        if not dk2: reason += f"Điểm QT/GK = {max(midterm, process):.1f} < 5.0. "
        rows_display.append({
            "id": sv_id,
            "STT": sv["stt"],
            "Họ và Tên": sv["ho_ten"],
            "Cấp bậc": sv["cap_bac"],
            "Tiết vắng": int(sv["tiet_vang"]),
            "Tỷ lệ CC%": sv["ty_le"],
            "ĐK1 (≥80%)": "✅" if sv["dk1"] else "❌",
            "Đ.QT/GK": process or midterm,
            "ĐK2 (≥5.0)": "✅" if dk2 else "❌",
            "Kết quả": "✅ Đủ ĐK" if is_eligible else "❌ Không ĐK",
            "Lý do": reason.strip(),
        })

    df_result = pd.DataFrame(rows_display)

    # Nhập điểm hàng loạt
    with st.expander("📥 Nhập / Cập nhật Điểm QT/GK", expanded=False):
        df_sv_score = df_sv_e[["id","stt","ho_ten"]].copy()
        st.markdown("Nhập điểm Quá trình / Giữa kỳ cho từng học viên (thang điểm 10):")
        score_inputs = {}
        for _, sv_row in df_sv_score.iterrows():
            sv_id = int(sv_row["id"])
            existing = score_dict.get(sv_id)
            cur_score = float(existing["process_score"]) if existing and existing["process_score"] is not None else 0.0
            score_inputs[sv_id] = st.number_input(
                f"{sv_row['stt']}. {sv_row['ho_ten']}:",
                min_value=0.0, max_value=10.0, value=cur_score, step=0.5,
                key=f"m4_score_{sv_id}"
            )
        if st.button("💾 Lưu toàn bộ điểm", key="m4_eli_save_scores", type="primary"):
            for sv_id, score_val in score_inputs.items():
                dk1_sv = bool(df_sv_e[df_sv_e["id"] == sv_id]["dk1"].values[0])
                dk2_sv = score_val >= 5.0
                is_eli = dk1_sv and dk2_sv
                reason_sv = ""
                row_sv = df_sv_e[df_sv_e["id"] == sv_id].iloc[0]
                if not dk1_sv: reason_sv += f"Vắng {row_sv['tiet_vang']} tiết. "
                if not dk2_sv: reason_sv += f"Điểm {score_val:.1f} < 5.0. "
                if sv_id in [int(x) for x in score_dict.keys()]:
                    execute_query("UPDATE exam_eligibility SET process_score=?, midterm_score=?, is_eligible=?, ineligible_reason=? WHERE class_id=? AND module_id=? AND student_id=?",
                                  (score_val, score_val, 1 if is_eli else 0, reason_sv.strip(), class_id_e, mod_id_e, sv_id))
                else:
                    ab_sv = int(df_sv_e[df_sv_e["id"] == sv_id]["tiet_vang"].values[0])
                    att_r = float(df_sv_e[df_sv_e["id"] == sv_id]["ty_le"].values[0])
                    execute_query("INSERT INTO exam_eligibility (class_id, module_id, student_id, total_lessons, absent_lessons, attendance_ratio, process_score, midterm_score, is_eligible, ineligible_reason) VALUES (?,?,?,?,?,?,?,?,?,?)",
                                  (class_id_e, mod_id_e, sv_id, total_e, ab_sv, att_r, score_val, score_val, 1 if is_eli else 0, reason_sv.strip()))
            st.success(f"✅ Đã lưu điểm cho {len(score_inputs)} học viên!"); safe_rerun()

    # Hiển thị kết quả
    st.markdown("---")
    st.markdown("**📋 Bảng kết quả Đủ điều kiện Dự thi:**")
    du_dk = len(df_result[df_result["Kết quả"] == "✅ Đủ ĐK"])
    khong_dk = len(df_result) - du_dk
    mc1, mc2, mc3 = st.columns(3)
    mc1.metric("👥 Tổng HV", len(df_result))
    mc2.metric("✅ Đủ ĐK", du_dk)
    mc3.metric("❌ Không ĐK", khong_dk)

    def _color_eli(row):
        if row.get("Kết quả") == "✅ Đủ ĐK":
            return ["background:#1B5E20;color:#FFF"] * len(row)
        return ["background:#C62828;color:#FFF;font-weight:bold"] * len(row)

    try:
        st.dataframe(df_result.drop(columns=["id"]).style.apply(_color_eli, axis=1),
                     use_container_width=True, hide_index=True)
    except:
        st.dataframe(df_result.drop(columns=["id"]), use_container_width=True, hide_index=True)

    # Xuất CSV (Phụ lục XII)
    df_export = df_result[df_result["Kết quả"] == "✅ Đủ ĐK"].copy()
    if not df_export.empty:
        st.markdown("---")
        col_sub, col_dl = st.columns(2)
        with col_dl:
            csv_data = df_export.drop(columns=["id"]).to_csv(index=False, encoding="utf-8-sig")
            st.download_button(
                "📥 Xuất danh sách Đủ ĐK (CSV - Phụ lục XII)",
                data=csv_data.encode("utf-8-sig"),
                file_name=f"DuDK_DuThi_{lop_sel_e}_{mod_sel_e.split(' - ')[0]}_{date.today().strftime('%Y%m%d')}.csv",
                mime="text/csv"
            )
        with col_sub:
            st.info(f"⚠️ Hạn nộp: phải nộp danh sách trước kỳ thi **3 ngày làm việc** theo QĐ 1666.")
            if st.button("📤 Nộp danh sách lên CQĐT", key="m4_eli_submit", type="primary"):
                execute_query("""UPDATE exam_eligibility SET status='Submitted', submitted_by=?, submitted_at=CURRENT_TIMESTAMP
                               WHERE class_id=? AND module_id=?""", (user_name, class_id_e, mod_id_e))
                st.success("✅ Đã nộp danh sách đủ ĐK dự thi lên CQĐT!"); safe_rerun()
