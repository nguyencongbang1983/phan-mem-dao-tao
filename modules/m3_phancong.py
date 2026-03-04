import streamlit as st
import pandas as pd
from datetime import datetime, date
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


def _render_search_m3(suffix="1"):
    with st.expander("🔍 Tìm kiếm Phân công Giảng viên theo Điều kiện", expanded=False):
        st.markdown(
            "<div style='background:#0D47A1;color:#fff;padding:8px 14px;"
            "border-radius:8px;margin-bottom:10px;'>"
            "<b>🔍 Tìm kiếm Phân công Giảng viên</b></div>",
            unsafe_allow_html=True,
        )
        col1, col2, col3 = st.columns(3)
        with col1:
            df_gv = run_query("SELECT id, name FROM instructors ORDER BY name")
            gv_f = st.selectbox("👨‍🏫 Giảng viên:", ["Tất cả"] + (df_gv["name"].tolist() if not df_gv.empty else []), key=f"sk_m3_gv_{suffix}")
            df_dep = run_query("SELECT id, name FROM departments")
            dep_f = st.selectbox("🏢 Khoa:", ["Tất cả"] + (df_dep["name"].tolist() if not df_dep.empty else []), key=f"sk_m3_dep_{suffix}")
        with col2:
            df_cls = run_query("SELECT id, name FROM classes ORDER BY name")
            cls_f = st.selectbox("🏫 Lớp:", ["Tất cả"] + (df_cls["name"].tolist() if not df_cls.empty else []), key=f"sk_m3_cls_{suffix}")
            st_f = st.selectbox("📋 Trạng thái nộp:", ["Tất cả", "Draft", "Submitted"], key=f"sk_m3_status_{suffix}")
        with col3:
            _c1, _c2 = st.columns(2)
            with _c1: d_from = st.date_input("📅 Từ:", key=f"sk_m3_from_{suffix}", format="DD/MM/YYYY")
            with _c2: d_to   = st.date_input("📅 Đến:", key=f"sk_m3_to_{suffix}",   format="DD/MM/YYYY")
            assign_f = st.radio("Lọc phân công:", ["Tất cả", "Chưa phân công", "Đã phân công"], horizontal=True, key=f"sk_m3_assign_{suffix}")

        if st.button("🔍 Tìm kiếm Phân công", key=f"sk_m3_btn_{suffix}", type="primary", use_container_width=True):
            q = """
                SELECT s.id AS schedule_id,
                       s.training_date AS 'Ngày', s.shift AS 'Ca học',
                       c.name AS 'Lớp', IFNULL(d.name,'—') AS 'Khoa',
                       IFNULL(m.code||' - '||m.name,'') AS 'Học phần',
                       IFNULL(t.name,'Tự học') AS 'Chuyên đề',
                       IFNULL(s.session_type,'Lý thuyết') AS 'Hình thức',
                       IFNULL(s.location,'') AS 'Phòng',
                       IFNULL(s.dept_submission_status,'Draft') AS 'Trạng thái nộp',
                       (SELECT GROUP_CONCAT(i2.name||' ('||IFNULL(si2.role,'GV')||')', ' | ')
                        FROM schedule_instructors si2 JOIN instructors i2 ON si2.instructor_id=i2.id
                        WHERE si2.schedule_id=s.id) AS 'Danh sách GV'
                FROM schedules s
                LEFT JOIN classes     c ON s.class_id     = c.id
                LEFT JOIN topics      t ON s.topic_id     = t.id
                LEFT JOIN modules     m ON t.module_id    = m.id
                LEFT JOIN departments d ON m.department_id = d.id
                WHERE s.training_date BETWEEN ? AND ?
            """
            params = [d_from.strftime("%Y-%m-%d"), d_to.strftime("%Y-%m-%d")]
            if cls_f != "Tất cả": q += " AND c.name=?";           params.append(cls_f)
            if dep_f != "Tất cả": q += " AND d.name=?";           params.append(dep_f)
            if st_f  != "Tất cả": q += " AND s.dept_submission_status=?"; params.append(st_f)
            if gv_f  != "Tất cả":
                q += """ AND s.id IN (SELECT si.schedule_id FROM schedule_instructors si
                                       JOIN instructors i ON si.instructor_id=i.id WHERE i.name=?)"""
                params.append(gv_f)
            q += " ORDER BY s.training_date ASC, s.shift ASC"
            df = run_query(q, tuple(params))
            if assign_f == "Chưa phân công": df = df[df["Danh sách GV"].isna() | (df["Danh sách GV"] == "")]
            elif assign_f == "Đã phân công":  df = df[df["Danh sách GV"].notna() & (df["Danh sách GV"] != "")]
            if "Ngày" in df.columns and not df.empty:
                try: df["Ngày"] = pd.to_datetime(df["Ngày"]).dt.strftime("%d/%m/%Y")
                except: pass
            st.markdown(f"**📋 Kết quả: {len(df)} buổi**")
            if df.empty:
                st.info("🔍 Không tìm thấy kết quả phù hợp.")
            else:
                mc1, mc2, mc3 = st.columns(3)
                mc1.metric("📅 Tổng buổi", len(df))
                chua = int((df["Danh sách GV"].isna() | (df["Danh sách GV"] == "")).sum())
                mc2.metric("⚠️ Chưa phân công", chua)
                mc3.metric("✅ Đã phân công", len(df) - chua)
                df["Danh sách GV"] = df["Danh sách GV"].fillna("⏳ Chưa phân công")
                st.dataframe(df.drop(columns=["schedule_id"], errors="ignore"), use_container_width=True, hide_index=True)


# ==============================================================================
# HÀM CHÍNH render_m3 (NGUYÊN GỐC + TÍCH HỢP TÌM KIẾM)
# ==============================================================================
def render_m3_phancong():
    render_m3()


def render_m3():
    # Khởi tạo bảng nếu chưa có
    execute_query("""CREATE TABLE IF NOT EXISTS schedule_instructors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        schedule_id INTEGER NOT NULL,
        instructor_id INTEGER NOT NULL,
        role TEXT DEFAULT 'GV',
        FOREIGN KEY (schedule_id) REFERENCES schedules(id),
        FOREIGN KEY (instructor_id) REFERENCES instructors(id))""")
    try: execute_query("ALTER TABLE schedules ADD COLUMN dept_submission_status TEXT DEFAULT 'Draft'")
    except: pass
    execute_query("""CREATE TABLE IF NOT EXISTS assignment_change_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        schedule_id INTEGER NOT NULL,
        requested_by TEXT,
        old_instructor_ids TEXT,
        new_instructor_ids TEXT,
        reason TEXT,
        status TEXT DEFAULT 'Pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        reviewed_at TIMESTAMP,
        reviewed_by TEXT)""")

    st.markdown('<div class="header-box"><h1>📋 MÔ-ĐUN 3: PHÂN CÔNG GIẢNG VIÊN</h1><p>Điều phối nguồn lực giảng dạy theo từng buổi học</p></div>', unsafe_allow_html=True)

    user_role = st.session_state.get("role", "")
    user_dept_id = st.session_state.get("department_id", None)

    tab_view, tab_dept, tab_stats, tab_changes = st.tabs([
        "🏫 Toàn Trường", "📤 Khoa Nộp", "📊 Thống kê", "🔄 Yêu cầu Điều chỉnh"
    ])

    with tab_view:
        _render_tab_view_all(user_role)

    with tab_dept:
        _render_tab_dept(user_role, user_dept_id)

    with tab_stats:
        _render_tab_stats()

    with tab_changes:
        _render_tab_changes(user_role, user_dept_id)


def _render_tab_view_all(user_role):
    st.subheader("🏫 Lịch Toàn Trường — Phân công Giảng viên")

    # ── TÌM KIẾM ──────────────────────────────────────────────────────────────
    _render_search_m3(suffix="tab1")
    st.markdown("---")

    df_cls = run_query("SELECT id, name FROM classes ORDER BY name")
    df_dep = run_query("SELECT id, name FROM departments")
    if df_cls.empty:
        st.info("Chưa có dữ liệu lớp học."); return

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        lop_opts = ["Tất cả"] + df_cls["name"].tolist()
        lop_f = st.selectbox("Lọc Lớp:", lop_opts, key="m3_view_cls")
    with col_f2:
        dep_opts = ["Tất cả"] + (df_dep["name"].tolist() if not df_dep.empty else [])
        dep_f2 = st.selectbox("Lọc Khoa:", dep_opts, key="m3_view_dep")
    with col_f3:
        tuần_opts = ["Tuần hiện tại", "Tuần tới", "Tháng này", "Tất cả"]
        tuan_f = st.selectbox("Khoảng thời gian:", tuần_opts, key="m3_view_week")

    today = date.today()
    if tuan_f == "Tuần hiện tại":
        d_from_v = today - pd.Timedelta(days=today.weekday())
        d_to_v   = d_from_v + pd.Timedelta(days=6)
    elif tuan_f == "Tuần tới":
        d_from_v = today - pd.Timedelta(days=today.weekday()) + pd.Timedelta(days=7)
        d_to_v   = d_from_v + pd.Timedelta(days=6)
    elif tuan_f == "Tháng này":
        d_from_v = today.replace(day=1)
        d_to_v   = (today.replace(day=28) + pd.Timedelta(days=4)).replace(day=1) - pd.Timedelta(days=1)
    else:
        d_from_v = date(2020, 1, 1); d_to_v = date(2099, 12, 31)

    q_view = """
        SELECT s.id AS schedule_id,
               s.training_date AS 'Ngày', s.shift AS 'Ca học',
               c.name AS 'Lớp', IFNULL(d.name,'—') AS 'Khoa',
               IFNULL(m.code||' - '||m.name,'') AS 'Học phần',
               IFNULL(t.name,'Tự học') AS 'Chuyên đề',
               IFNULL(s.session_type,'Lý thuyết') AS 'Hình thức',
               IFNULL(s.location,'') AS 'Phòng',
               IFNULL(s.dept_submission_status,'Draft') AS 'Trạng thái',
               (SELECT GROUP_CONCAT(i2.name||' ('||IFNULL(si2.role,'GV')||')', ' | ')
                FROM schedule_instructors si2 JOIN instructors i2 ON si2.instructor_id=i2.id
                WHERE si2.schedule_id=s.id) AS 'Giảng viên'
        FROM schedules s
        LEFT JOIN classes     c ON s.class_id     = c.id
        LEFT JOIN topics      t ON s.topic_id     = t.id
        LEFT JOIN modules     m ON t.module_id    = m.id
        LEFT JOIN departments d ON m.department_id = d.id
        WHERE s.training_date BETWEEN ? AND ?
    """
    p_view = [d_from_v.strftime("%Y-%m-%d"), d_to_v.strftime("%Y-%m-%d")]
    if lop_f != "Tất cả": q_view += " AND c.name=?"; p_view.append(lop_f)
    if dep_f2 != "Tất cả": q_view += " AND d.name=?"; p_view.append(dep_f2)
    q_view += " ORDER BY s.training_date ASC, s.shift ASC"
    df_view = run_query(q_view, tuple(p_view))

    if df_view.empty:
        st.info("Không có buổi học nào trong khoảng thời gian đã chọn."); return

    if "Ngày" in df_view.columns:
        try: df_view["Ngày"] = pd.to_datetime(df_view["Ngày"]).dt.strftime("%d/%m/%Y")
        except: pass
    df_view["Giảng viên"] = df_view["Giảng viên"].fillna("⏳ Chưa phân công")

    chua_pc = int((df_view["Giảng viên"] == "⏳ Chưa phân công").sum())
    mc1, mc2, mc3 = st.columns(3)
    mc1.metric("📅 Tổng buổi", len(df_view))
    mc2.metric("⚠️ Chưa phân công", chua_pc)
    mc3.metric("✅ Đã phân công", len(df_view) - chua_pc)

    st.dataframe(df_view.drop(columns=["schedule_id"], errors="ignore"), use_container_width=True, hide_index=True)

    # Nếu là Admin → cho phép gán GV thủ công
    if user_role == "Admin":
        st.markdown("---")
        st.markdown("**🔧 Gán Giảng viên thủ công (Admin):**")
        df_chua = df_view[df_view["Giảng viên"] == "⏳ Chưa phân công"]
        if not df_chua.empty:
            df_chua_orig = run_query(q_view.replace("s.training_date BETWEEN ? AND ?", "s.training_date BETWEEN ? AND ?") + "", tuple(p_view))
            df_chua_orig = df_chua_orig[df_chua_orig["Giảng viên"].isna() | (df_chua_orig["Giảng viên"] == "")]
            if not df_chua_orig.empty:
                dict_buoi = {f"{row['Ngày']} | {row['Ca học']} | {row['Lớp']} | {row['Chuyên đề']}": row["schedule_id"]
                             for _, row in df_view[df_view["Giảng viên"] == "⏳ Chưa phân công"].iterrows()}
                buoi_chon = st.selectbox("Chọn buổi cần gán GV:", list(dict_buoi.keys()), key="m3_admin_buoi")
                sch_id = dict_buoi[buoi_chon]
                df_all_gv = run_query("SELECT id, name, rank FROM instructors ORDER BY name")
                if not df_all_gv.empty:
                    df_all_gv["HT"] = df_all_gv["rank"].fillna("") + " " + df_all_gv["name"]
                    dict_gv_all = dict(zip(df_all_gv["HT"], df_all_gv["id"]))
                    gv_chon_list = st.multiselect("Chọn Giảng viên:", list(dict_gv_all.keys()), key="m3_admin_gv")
                    if st.button("💾 Lưu Phân công", key="m3_admin_save", type="primary"):
                        if gv_chon_list:
                            execute_query("DELETE FROM schedule_instructors WHERE schedule_id=?", (sch_id,))
                            for g in gv_chon_list:
                                execute_query("INSERT INTO schedule_instructors (schedule_id, instructor_id, role) VALUES (?,?,?)",
                                              (sch_id, dict_gv_all[g], "GV"))
                            st.success("✅ Đã lưu phân công!"); safe_rerun()
                        else:
                            st.warning("⚠️ Vui lòng chọn ít nhất 1 giảng viên.")


def _render_tab_dept(user_role, user_dept_id):
    st.subheader("📤 Khoa Nộp Phân công Giảng viên")

    if user_role not in ["Khoa/Phòng", "Admin"]:
        st.warning("⚠️ Tính năng này dành cho tài khoản Khoa/Phòng hoặc Admin."); return

    # Xác định khoa đang thao tác
    if user_role == "Admin":
        df_dep = run_query("SELECT id, name FROM departments")
        if df_dep.empty: st.warning("Chưa có Khoa nào."); return
        dict_dep = dict(zip(df_dep["name"], df_dep["id"]))
        dep_sel = st.selectbox("Thao tác với Khoa:", list(dict_dep.keys()), key="m3_dept_sel")
        dept_id = dict_dep[dep_sel]
    else:
        dept_id = user_dept_id
        if not dept_id: st.error("Tài khoản chưa được gán Khoa!"); return
        df_dep_name = run_query("SELECT name FROM departments WHERE id=?", (dept_id,))
        dep_sel = df_dep_name.iloc[0]["name"] if not df_dep_name.empty else "?"
        st.info(f"Đang thao tác với **Khoa: {dep_sel}**")

    # Lấy lịch chưa phân công cho các môn của khoa này
    q_dept = """
        SELECT s.id AS schedule_id,
               s.training_date AS 'Ngày', s.shift AS 'Ca học',
               c.name AS 'Lớp',
               m.code||' - '||m.name AS 'Học phần',
               IFNULL(t.name,'') AS 'Chuyên đề',
               IFNULL(s.session_type,'Lý thuyết') AS 'Hình thức',
               IFNULL(s.location,'') AS 'Phòng',
               IFNULL(s.dept_submission_status,'Draft') AS 'Trạng thái',
               (SELECT GROUP_CONCAT(i2.name, ' | ')
                FROM schedule_instructors si2 JOIN instructors i2 ON si2.instructor_id=i2.id
                WHERE si2.schedule_id=s.id) AS 'GV Hiện tại'
        FROM schedules s
        LEFT JOIN classes c ON s.class_id=c.id
        LEFT JOIN topics  t ON s.topic_id=t.id
        JOIN modules m ON t.module_id=m.id
        WHERE m.department_id=?
        ORDER BY s.training_date ASC, s.shift ASC
    """
    df_dept_sched = run_query(q_dept, (dept_id,))

    if df_dept_sched.empty:
        st.info("Không có lịch học nào thuộc Khoa này."); return

    if "Ngày" in df_dept_sched.columns:
        try: df_dept_sched["Ngày"] = pd.to_datetime(df_dept_sched["Ngày"]).dt.strftime("%d/%m/%Y")
        except: pass

    df_dept_sched["GV Hiện tại"] = df_dept_sched["GV Hiện tại"].fillna("⏳ Chưa phân công")
    st.dataframe(df_dept_sched.drop(columns=["schedule_id"], errors="ignore"), use_container_width=True, hide_index=True)

    # Lấy GV của khoa
    df_gv_khoa = run_query("""
        SELECT i.id, i.name, IFNULL(i.rank,'') as rank
        FROM instructors i JOIN subjects s ON i.subject_id=s.id
        WHERE s.department_id=? ORDER BY i.name
    """, (dept_id,))

    if df_gv_khoa.empty:
        st.warning("Khoa này chưa có Giảng viên nào trong Danh mục."); return

    df_gv_khoa["HT"] = df_gv_khoa["rank"].str.strip() + " " + df_gv_khoa["name"]
    dict_gv_khoa = dict(zip(df_gv_khoa["HT"], df_gv_khoa["id"]))

    st.markdown("---")
    st.markdown("**✏️ Phân công Giảng viên cho buổi học:**")

    dict_buoi_dept = {
        f"{row['Ngày']} | {row['Ca học']} | {row['Lớp']} | {row['Chuyên đề']}": row["schedule_id"]
        for _, row in df_dept_sched.iterrows()
    }
    buoi_sel = st.selectbox("Chọn buổi:", list(dict_buoi_dept.keys()), key="m3_dept_buoi")
    sch_id = dict_buoi_dept[buoi_sel]

    # Hiển thị GV hiện tại của buổi này
    df_cur_gv = run_query("""
        SELECT i.name, IFNULL(si.role,'GV') as role
        FROM schedule_instructors si JOIN instructors i ON si.instructor_id=i.id
        WHERE si.schedule_id=?
    """, (sch_id,))
    if not df_cur_gv.empty:
        st.info(f"GV hiện tại: {', '.join(df_cur_gv['name'].tolist())}")

    gv_sel_list = st.multiselect("Phân công Giảng viên:", list(dict_gv_khoa.keys()), key="m3_dept_gv_sel")
    role_sel = st.selectbox("Vai trò:", ["GV", "GV Chính", "GV Phụ", "GV Coi thi", "Giám thị"], key="m3_dept_role")

    col_save, col_submit = st.columns(2)
    with col_save:
        if st.button("💾 Lưu Nháp", key="m3_dept_save"):
            if gv_sel_list:
                execute_query("DELETE FROM schedule_instructors WHERE schedule_id=?", (sch_id,))
                for g in gv_sel_list:
                    execute_query("INSERT INTO schedule_instructors (schedule_id, instructor_id, role) VALUES (?,?,?)",
                                  (sch_id, dict_gv_khoa[g], role_sel))
                st.success("✅ Đã lưu nháp!"); safe_rerun()
            else:
                st.warning("⚠️ Vui lòng chọn Giảng viên.")

    with col_submit:
        status_cur = df_dept_sched[df_dept_sched["schedule_id"] == sch_id]["Trạng thái"].values
        is_submitted = len(status_cur) > 0 and status_cur[0] == "Submitted"
        if not is_submitted:
            if st.button("📤 Nộp Chính thức", key="m3_dept_submit", type="primary"):
                if gv_sel_list:
                    execute_query("DELETE FROM schedule_instructors WHERE schedule_id=?", (sch_id,))
                    for g in gv_sel_list:
                        execute_query("INSERT INTO schedule_instructors (schedule_id, instructor_id, role) VALUES (?,?,?)",
                                      (sch_id, dict_gv_khoa[g], role_sel))
                    execute_query("UPDATE schedules SET dept_submission_status='Submitted' WHERE id=?", (sch_id,))
                    st.success("✅ Đã nộp phân công chính thức!"); safe_rerun()
                else:
                    st.warning("⚠️ Vui lòng chọn Giảng viên trước khi nộp.")
        else:
            st.success("✅ Buổi này đã được nộp chính thức. Liên hệ CQĐT nếu cần điều chỉnh.")


def _render_tab_stats():
    st.subheader("📊 Thống kê Giờ dạy Giảng viên")

    # ── TÌM KIẾM ──────────────────────────────────────────────────────────────
    _render_search_m3(suffix="tab3")
    st.markdown("---")

    df_dep = run_query("SELECT id, name FROM departments")
    if df_dep.empty: st.info("Chưa có dữ liệu Khoa."); return

    col_s1, col_s2 = st.columns(2)
    with col_s1:
        dep_opts_s = ["Tất cả"] + df_dep["name"].tolist()
        dep_s = st.selectbox("Lọc theo Khoa:", dep_opts_s, key="m3_stats_dep")
    with col_s2:
        year_s = st.number_input("Năm học:", min_value=2020, max_value=2099,
                                  value=datetime.now().year, key="m3_stats_year")

    q_stats = """
        SELECT i.name AS 'Giảng viên',
               IFNULL(i.rank,'') AS 'Cấp bậc',
               d.name AS 'Khoa',
               IFNULL(i.quota_hours, 0) AS 'Định mức',
               IFNULL(SUM(s.lesson_count), 0) AS 'Đã dạy (tiết)',
               IFNULL(i.quota_hours,0) - IFNULL(SUM(s.lesson_count),0) AS 'Còn lại'
        FROM instructors i
        JOIN subjects sub ON i.subject_id = sub.id
        JOIN departments d ON sub.department_id = d.id
        LEFT JOIN schedule_instructors si ON si.instructor_id = i.id
        LEFT JOIN schedules s ON si.schedule_id = s.id
            AND strftime('%Y', s.training_date) = ?
    """
    params_s = [str(year_s)]
    if dep_s != "Tất cả":
        q_stats += " WHERE d.name=?"
        params_s.append(dep_s)
    q_stats += " GROUP BY i.id ORDER BY d.name, i.name"
    df_stats = run_query(q_stats, tuple(params_s))

    if df_stats.empty:
        st.info("Không có dữ liệu thống kê."); return

    # Tô màu
    def _color_stats(row):
        da_day = row.get("Đã dạy (tiết)", 0)
        dinh_muc = row.get("Định mức", 1) or 1
        ratio = da_day / dinh_muc
        if ratio >= 1.0:   return ["background:#C62828;color:#FFF"] * len(row)
        if ratio >= 0.85:  return ["background:#F57F17;color:#000"] * len(row)
        return [""] * len(row)

    mc1, mc2, mc3 = st.columns(3)
    mc1.metric("👨‍🏫 Tổng GV", len(df_stats))
    mc2.metric("⏱️ Tổng tiết đã dạy", int(df_stats["Đã dạy (tiết)"].sum()))
    mc3.metric("📋 GV đạt/vượt định mức",
               int((df_stats["Đã dạy (tiết)"] >= df_stats["Định mức"]).sum()))

    try:
        st.dataframe(df_stats.style.apply(_color_stats, axis=1),
                     use_container_width=True, hide_index=True)
    except:
        st.dataframe(df_stats, use_container_width=True, hide_index=True)


def _render_tab_changes(user_role, user_dept_id):
    st.subheader("🔄 Yêu cầu Điều chỉnh Phân công")

    tab_req, tab_review = st.tabs(["📝 Gửi yêu cầu (Khoa)", "✅ Duyệt yêu cầu (CQĐT)"])

    with tab_req:
        if user_role not in ["Khoa/Phòng", "Admin"]:
            st.info("Tính năng này dành cho Khoa/Phòng."); return

        dept_id = user_dept_id
        if user_role == "Admin":
            df_d = run_query("SELECT id, name FROM departments")
            if not df_d.empty:
                d_dict = dict(zip(df_d["name"], df_d["id"]))
                d_chon = st.selectbox("Gửi yêu cầu với danh nghĩa Khoa:", list(d_dict.keys()), key="m3_chg_dep")
                dept_id = d_dict[d_chon]

        if not dept_id: st.error("Chưa có thông tin Khoa."); return

        # Lấy lịch đã nộp của khoa
        df_submitted = run_query("""
            SELECT s.id AS schedule_id,
                   s.training_date||' | '||s.shift||' | '||c.name AS 'Buổi học'
            FROM schedules s JOIN classes c ON s.class_id=c.id
            JOIN topics t ON s.topic_id=t.id JOIN modules m ON t.module_id=m.id
            WHERE m.department_id=? AND s.dept_submission_status='Submitted'
            ORDER BY s.training_date DESC
        """, (dept_id,))

        if df_submitted.empty:
            st.info("Khoa chưa có buổi nào đã nộp chính thức."); return

        dict_sub = dict(zip(df_submitted["Buổi học"], df_submitted["schedule_id"]))
        buoi_chg = st.selectbox("Buổi cần điều chỉnh:", list(dict_sub.keys()), key="m3_chg_buoi")
        sch_id_chg = dict_sub[buoi_chg]

        df_gv_khoa_chg = run_query("""
            SELECT i.id, IFNULL(i.rank,'')||' '||i.name AS HT
            FROM instructors i JOIN subjects s ON i.subject_id=s.id
            WHERE s.department_id=? ORDER BY i.name
        """, (dept_id,))
        dict_gv_chg = dict(zip(df_gv_khoa_chg["HT"], df_gv_khoa_chg["id"])) if not df_gv_khoa_chg.empty else {}

        new_gv_list = st.multiselect("Giảng viên mới đề xuất:", list(dict_gv_chg.keys()), key="m3_chg_gv")
        reason_chg  = st.text_area("Lý do điều chỉnh:", key="m3_chg_reason", placeholder="VD: GV cũ bị bệnh, công tác đột xuất...")

        if st.button("📤 Gửi Yêu cầu Điều chỉnh", key="m3_chg_submit", type="primary"):
            if new_gv_list and reason_chg.strip():
                old_ids = run_query("SELECT instructor_id FROM schedule_instructors WHERE schedule_id=?", (sch_id_chg,))
                old_str = ",".join(old_ids["instructor_id"].astype(str).tolist()) if not old_ids.empty else ""
                new_str = ",".join([str(dict_gv_chg[g]) for g in new_gv_list])
                execute_query("""INSERT INTO assignment_change_requests
                    (schedule_id, requested_by, old_instructor_ids, new_instructor_ids, reason, status)
                    VALUES (?,?,?,?,?,'Pending')""",
                    (sch_id_chg, st.session_state.get("username","?"), old_str, new_str, reason_chg.strip()))
                st.success("✅ Đã gửi yêu cầu điều chỉnh! Chờ CQĐT phê duyệt."); safe_rerun()
            else:
                st.warning("⚠️ Vui lòng chọn GV mới và nhập lý do.")

    with tab_review:
        if user_role != "Admin":
            st.info("Chỉ Admin/CQĐT mới có quyền duyệt."); return

        df_pending = run_query("""
            SELECT r.id, s.training_date||' | '||s.shift AS 'Buổi',
                   c.name AS 'Lớp', r.requested_by AS 'Khoa gửi',
                   r.reason AS 'Lý do', r.status AS 'Trạng thái',
                   r.created_at AS 'Thời gian'
            FROM assignment_change_requests r
            JOIN schedules s ON r.schedule_id=s.id
            JOIN classes c ON s.class_id=c.id
            ORDER BY r.created_at DESC
        """)

        if df_pending.empty:
            st.info("Không có yêu cầu điều chỉnh nào."); return

        st.dataframe(df_pending, use_container_width=True, hide_index=True)

        df_pend_only = df_pending[df_pending["Trạng thái"] == "Pending"]
        if not df_pend_only.empty:
            st.markdown("---")
            dict_pend = dict(zip(
                df_pend_only["Buổi"] + " | " + df_pend_only["Khoa gửi"],
                df_pending[df_pending["Trạng thái"] == "Pending"]["id"].tolist()
            ))
            req_sel = st.selectbox("Chọn yêu cầu để xét duyệt:", list(dict_pend.keys()), key="m3_rev_sel")
            req_id = dict_pend[req_sel]

            req_info = run_query("SELECT * FROM assignment_change_requests WHERE id=?", (req_id,))
            if not req_info.empty:
                new_ids_str = req_info.iloc[0]["new_instructor_ids"]
                if new_ids_str:
                    try:
                        new_ids = [int(x) for x in new_ids_str.split(",") if x.strip()]
                        df_new_gv_names = run_query(f"SELECT name FROM instructors WHERE id IN ({','.join(['?']*len(new_ids))})", tuple(new_ids))
                        st.info(f"GV đề xuất mới: {', '.join(df_new_gv_names['name'].tolist())}")
                    except: pass

            col_ap, col_rj = st.columns(2)
            with col_ap:
                if st.button("✅ PHÊ DUYỆT", key="m3_rev_approve", type="primary"):
                    req = run_query("SELECT * FROM assignment_change_requests WHERE id=?", (req_id,))
                    if not req.empty:
                        sch_id_r = int(req.iloc[0]["schedule_id"])
                        new_ids_r = [int(x) for x in req.iloc[0]["new_instructor_ids"].split(",") if x.strip()]
                        execute_query("DELETE FROM schedule_instructors WHERE schedule_id=?", (sch_id_r,))
                        for nid in new_ids_r:
                            execute_query("INSERT INTO schedule_instructors (schedule_id, instructor_id, role) VALUES (?,?,?)", (sch_id_r, nid, "GV"))
                        execute_query("UPDATE assignment_change_requests SET status='Approved', reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                                      (st.session_state.get("username","Admin"), req_id))
                    st.success("✅ Đã phê duyệt và cập nhật phân công!"); safe_rerun()
            with col_rj:
                if st.button("❌ TỪ CHỐI", key="m3_rev_reject"):
                    execute_query("UPDATE assignment_change_requests SET status='Rejected', reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP WHERE id=?",
                                  (st.session_state.get("username","Admin"), req_id))
                    st.info("Đã từ chối yêu cầu."); safe_rerun()
