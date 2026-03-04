import streamlit as st
import pandas as pd
import re
import os
from datetime import datetime
from database import run_query, execute_query, safe_rerun, build_edit_ui, read_docx_table

GRADE_TYPE_OPTIONS = {
    "3 thành phần: QT (×1) + GK (×2) + KT (×3)": "3_thanh_phan",
    "1 thành phần: Điểm tổng kết duy nhất":        "1_thanh_phan",
}
GRADE_TYPE_DISPLAY = {v: k for k, v in GRADE_TYPE_OPTIONS.items()}


def format_dob_vn(d_val):
    try:
        if pd.isna(d_val) or str(d_val).strip() in ['', 'nan']: return ""
        if isinstance(d_val, (pd.Timestamp, datetime)): return f"{d_val.day}/{d_val.month}/{d_val.year}"
        d_str = str(d_val).split(' ')[0].strip()
        if '-' in d_str:
            parts = d_str.split('-')
            if len(parts[0]) == 4: return f"{int(parts[2])}/{int(parts[1])}/{parts[0]}"
        return d_str
    except: return str(d_val).strip()


# ==============================================================================
# TIỆN ÍCH TÌM KIẾM — TÍCH HỢP TRỰC TIẾP
# ==============================================================================
def _kw_filter(df, kw, cols):
    """Lọc DataFrame theo từ khóa trên các cột chỉ định."""
    if not kw.strip() or df.empty:
        return df
    k = kw.strip().lower()
    mask = pd.Series([False] * len(df), index=df.index)
    for c in cols:
        if c in df.columns:
            mask |= df[c].astype(str).str.lower().str.contains(k, na=False)
    return df[mask]


def _search_m1():
    with st.expander("🔍 Tìm kiếm Danh mục (GV / Lớp / Học phần / Chuyên đề / Phòng / Học viên)", expanded=False):
        st.markdown(
            "<div style='background:#0D47A1;color:#fff;padding:8px 14px;"
            "border-radius:8px;margin-bottom:10px;'>"
            "<b>🔍 Tìm kiếm Danh mục Đầu vào</b></div>",
            unsafe_allow_html=True,
        )

        search_type = st.radio(
            "Tìm trong:",
            ["👨‍🏫 Giảng viên", "🏫 Lớp học", "📚 Học phần",
             "📖 Chuyên đề", "🏛️ Phòng học", "👤 Học viên"],
            horizontal=True, key="sk_m1_type",
        )
        kw = st.text_input("Từ khóa:", key="sk_m1_kw",
                           placeholder="Nhập tên, mã số, đơn vị... bất kỳ")

        extra = {}
        col_f1, col_f2 = st.columns(2)

        if search_type == "👨‍🏫 Giảng viên":
            df_deps = run_query("SELECT id, name FROM departments")
            if not df_deps.empty:
                with col_f1:
                    extra["dept"] = st.selectbox("Thuộc Khoa:", ["Tất cả"] + df_deps["name"].tolist(), key="sk_m1_gv_dept")

        elif search_type == "🏫 Lớp học":
            df_sys = run_query("SELECT id, name FROM student_systems")
            if not df_sys.empty:
                with col_f1:
                    extra["sys"] = st.selectbox("Thuộc Hệ:", ["Tất cả"] + df_sys["name"].tolist(), key="sk_m1_lop_sys")

        elif search_type == "📚 Học phần":
            df_progs = run_query("SELECT id, name FROM programs")
            df_deps2 = run_query("SELECT id, name FROM departments")
            if not df_progs.empty:
                with col_f1:
                    extra["prog"] = st.selectbox("Chương trình:", ["Tất cả"] + df_progs["name"].tolist(), key="sk_m1_hp_prog")
            if not df_deps2.empty:
                with col_f2:
                    extra["dept"] = st.selectbox("Khoa quản lý:", ["Tất cả"] + df_deps2["name"].tolist(), key="sk_m1_hp_dept")

        elif search_type == "👤 Học viên":
            df_cls = run_query("SELECT id, name FROM classes")
            with col_f1:
                cls_opts = ["Tất cả"] + (df_cls["name"].tolist() if not df_cls.empty else [])
                extra["class"] = st.selectbox("Thuộc Lớp:", cls_opts, key="sk_m1_sv_cls")
            with col_f2:
                extra["status"] = st.selectbox(
                    "Trạng thái:", ["Tất cả", "Đang học", "Thôi học", "Bảo lưu", "Đình chỉ", "Chuyển khóa"],
                    key="sk_m1_sv_status"
                )

        if st.button("🔍 Tìm kiếm", key="sk_m1_btn", type="primary", use_container_width=True):
            _do_search_m1(search_type, kw, extra)


def _do_search_m1(search_type, kw, extra):
    if search_type == "👨‍🏫 Giảng viên":
        params, conds = [], []
        dept_f = extra.get("dept", "Tất cả")
        q = """SELECT i.id, d.name AS 'Khoa', s.name AS 'Bộ môn', i.name AS 'Giảng viên',
                      IFNULL(i.rank,'') AS 'Cấp bậc', IFNULL(i.position,'') AS 'Chức vụ',
                      IFNULL(i.hoc_ham,'') AS 'Học hàm', IFNULL(i.hoc_vi,'') AS 'Học vị',
                      IFNULL(i.chuc_danh_cmkt,'') AS 'CD CMKT', i.quota_hours AS 'Định mức'
               FROM instructors i JOIN subjects s ON i.subject_id=s.id
               JOIN departments d ON s.department_id=d.id"""
        if dept_f != "Tất cả": conds.append("d.name=?"); params.append(dept_f)
        if conds: q += " WHERE " + " AND ".join(conds)
        df = run_query(q, tuple(params))
        df = _kw_filter(df, kw, ["Giảng viên","Cấp bậc","Chức vụ","Bộ môn","Khoa","Học hàm","Học vị","CD CMKT"])

    elif search_type == "🏫 Lớp học":
        params, conds = [], []
        q = """SELECT c.id, c.name AS 'Tên Lớp', IFNULL(ss.name,'⚠️ Chưa phân Hệ') AS 'Thuộc Hệ',
                      c.student_count AS 'Chỉ tiêu', IFNULL(c.start_date,'') AS 'Nhập học',
                      IFNULL(c.end_date,'') AS 'Kết thúc', IFNULL(c.note,'') AS 'Ghi chú'
               FROM classes c LEFT JOIN student_systems ss ON c.system_id=ss.id"""
        sys_f = extra.get("sys", "Tất cả")
        if sys_f != "Tất cả": conds.append("ss.name=?"); params.append(sys_f)
        if conds: q += " WHERE " + " AND ".join(conds)
        df = run_query(q, tuple(params))
        df = _kw_filter(df, kw, ["Tên Lớp","Thuộc Hệ","Ghi chú"])

    elif search_type == "📚 Học phần":
        params, conds = [], []
        q = """SELECT m.id, p.name AS 'Chương trình', m.code AS 'Mã HP', m.name AS 'Tên Học phần',
                      IFNULL(m.credits,0) AS 'Tín chỉ', IFNULL(m.lesson_count,0) AS 'Số tiết',
                      IFNULL(d.name,'⚠️ Chưa giao Khoa') AS 'Khoa quản lý',
                      IFNULL(m.grade_type,'3_thanh_phan') AS 'Loại điểm'
               FROM modules m JOIN programs p ON m.program_id=p.id
               LEFT JOIN departments d ON m.department_id=d.id"""
        if extra.get("prog","Tất cả") != "Tất cả": conds.append("p.name=?"); params.append(extra["prog"])
        if extra.get("dept","Tất cả") != "Tất cả": conds.append("d.name=?"); params.append(extra["dept"])
        if conds: q += " WHERE " + " AND ".join(conds)
        df = run_query(q, tuple(params))
        df = _kw_filter(df, kw, ["Mã HP","Tên Học phần","Chương trình","Khoa quản lý"])

    elif search_type == "📖 Chuyên đề":
        q = """SELECT t.id, p.name AS 'Chương trình', m.code AS 'Mã HP', m.name AS 'Học phần',
                      t.code AS 'Mã CĐ', t.name AS 'Tên chuyên đề', t.lesson_count AS 'Số tiết'
               FROM topics t JOIN modules m ON t.module_id=m.id JOIN programs p ON m.program_id=p.id"""
        df = run_query(q)
        df = _kw_filter(df, kw, ["Mã CĐ","Tên chuyên đề","Học phần","Mã HP"])

    elif search_type == "🏛️ Phòng học":
        q = """SELECT id, IFNULL(room_type,'') AS 'Loại phòng', name AS 'Tên Phòng',
                      capacity AS 'Sức chứa', IFNULL(camera_ip,'') AS 'IP Camera' FROM rooms"""
        df = run_query(q)
        df = _kw_filter(df, kw, ["Tên Phòng","Loại phòng","IP Camera"])

    elif search_type == "👤 Học viên":
        params, conds = [], []
        q = """SELECT s.id, c.name AS 'Lớp', s.stt AS 'STT',
                      s.ho||' '||s.dem||' '||s.ten AS 'Họ và Tên',
                      IFNULL(s.cap_bac,'') AS 'Cấp bậc', IFNULL(s.don_vi,'') AS 'Đơn vị',
                      IFNULL(s.ngay_sinh,'') AS 'Ngày sinh', IFNULL(s.que_quan,'') AS 'Quê quán',
                      IFNULL(s.status,'Đang học') AS 'Trạng thái', IFNULL(s.note,'') AS 'Ghi chú'
               FROM students s JOIN classes c ON s.class_id=c.id"""
        if extra.get("class","Tất cả") != "Tất cả": conds.append("c.name=?"); params.append(extra["class"])
        if extra.get("status","Tất cả") != "Tất cả": conds.append("s.status=?"); params.append(extra["status"])
        if conds: q += " WHERE " + " AND ".join(conds)
        q += " ORDER BY c.name, CAST(s.stt AS INTEGER)"
        df = run_query(q, tuple(params))
        df = _kw_filter(df, kw, ["Họ và Tên","Cấp bậc","Đơn vị","Quê quán","Ghi chú"])
    else:
        df = pd.DataFrame()

    st.markdown(f"**📋 Kết quả: {len(df)} bản ghi**")
    if df.empty:
        st.info("🔍 Không tìm thấy kết quả phù hợp.")
    else:
        st.dataframe(df.drop(columns=["id"], errors="ignore"), use_container_width=True, hide_index=True)


# ==============================================================================
# HÀM CHÍNH render_m1 (NGUYÊN GỐC + TÍCH HỢP TÌM KIẾM)
# ==============================================================================
def render_m1_danhmuc():
    render_m1()


def render_m1():
    st.markdown('<div class="header-box"><h1>🗂️ QUẢN TRỊ DANH MỤC ĐẦU VÀO</h1><p>Nơi khai báo dữ liệu gốc để hệ thống vận hành</p></div>', unsafe_allow_html=True)

    # ── TÌM KIẾM ──────────────────────────────────────────────────────────────
    _search_m1()
    st.markdown("---")

    tab_tochuc, tab_daotao, tab_giangduong = st.tabs(["🏛️ TAB 1: CƠ CẤU TỔ CHỨC & NHÂN SỰ", "🎓 TAB 2: KHUNG ĐÀO TẠO & LỚP HỌC", "🏫 TAB 3: GIẢNG ĐƯỜNG & CAMERA"])

    with tab_tochuc:
        c1, c2, c3 = st.columns(3, gap="large")
        with c1:
            st.markdown("### 🏢 1. Danh sách Khoa")
            df_khoa_raw = run_query("SELECT id, code, name FROM departments")
            st.dataframe(df_khoa_raw.rename(columns={'id':'ID', 'code':'Mã Khoa', 'name':'Tên Khoa'}), use_container_width=True, hide_index=True)
            build_edit_ui("departments", df_khoa_raw, "id", "name", {"code":("Mã Khoa mới","text"), "name":("Tên khoa mới","text")}, "Sửa/Xóa Khoa")
            with st.expander("➕ Thêm Khoa/Phòng mới"):
                with st.form("form_khoa", clear_on_submit=True):
                    ma_khoa = st.text_input("Mã Khoa (VD: K1):")
                    ten_khoa = st.text_input("Tên Khoa/Phòng:")
                    if st.form_submit_button("Thêm Khoa") and ten_khoa: execute_query("INSERT INTO departments (code, name) VALUES (?, ?)", (ma_khoa.strip().upper(), ten_khoa.strip())); safe_rerun()

        with c2:
            st.markdown("### 🔬 2. Bộ Môn")
            if not df_khoa_raw.empty:
                df_khoa_raw['HienThi'] = df_khoa_raw['code'].fillna('') + " - " + df_khoa_raw['name']
                dict_khoa = dict(zip(df_khoa_raw['HienThi'], df_khoa_raw['id']))
                khoa_chon = st.selectbox("📌 Chọn Khoa (Để xem & thêm):", options=list(dict_khoa.keys()), key="filter_khoa_bm")
                df_bm_raw = run_query("SELECT s.id, d.code as Khoa, s.name FROM subjects s JOIN departments d ON s.department_id = d.id WHERE d.id = ?", (dict_khoa[khoa_chon],))
                st.dataframe(df_bm_raw.rename(columns={'id':'ID', 'name':'Tên Bộ Môn'}), use_container_width=True, hide_index=True)
                build_edit_ui("subjects", df_bm_raw, "id", "name", {"name":("Tên Bộ môn mới","text")}, "Sửa/Xóa Bộ Môn")
                with st.expander(f"➕ Thêm Bộ Môn"):
                    with st.form("form_bomon", clear_on_submit=True):
                        ten_bomon = st.text_input("Tên Bộ môn mới:")
                        if st.form_submit_button("Thêm Bộ Môn") and ten_bomon: execute_query("INSERT INTO subjects (department_id, name) VALUES (?, ?)", (dict_khoa[khoa_chon], ten_bomon.strip())); safe_rerun()

        with c3:
            st.markdown("### 👨‍🏫 3. Giảng Viên")
            df_bm_all = run_query("SELECT s.id, d.code as Khoa, s.name FROM subjects s JOIN departments d ON s.department_id = d.id")
            if not df_bm_all.empty:
                df_bm_all['Khoa_BoMon'] = df_bm_all['Khoa'].fillna('') + " - " + df_bm_all['name']
                dict_bm = dict(zip(df_bm_all['Khoa_BoMon'], df_bm_all['id']))
                bomon_chon = st.selectbox("📌 Chọn Bộ môn:", options=list(dict_bm.keys()), key="filter_bm_gv")
                query_gv = """
                    SELECT i.id, s.name as Bomon, i.name, IFNULL(i.rank, '') as rank,
                           IFNULL(i.position, 'Giảng viên') as position, i.quota_hours,
                           IFNULL(i.hoc_ham, '') as hoc_ham,
                           IFNULL(i.hoc_vi, '') as hoc_vi,
                           IFNULL(i.chuc_danh_cmkt, '') as chuc_danh_cmkt
                    FROM instructors i JOIN subjects s ON i.subject_id = s.id WHERE s.id = ?
                """
                df_gv_raw = run_query(query_gv, (dict_bm[bomon_chon],))
                df_gv_display = df_gv_raw.copy()
                df_gv_display['hoc_ham_vi'] = df_gv_display.apply(
                    lambda r: ". ".join(filter(None, [r['hoc_ham'].strip(), r['hoc_vi'].strip()])), axis=1
                )
                st.dataframe(df_gv_display.drop(columns=['hoc_ham', 'hoc_vi']).rename(columns={
                    'id':'ID', 'Bomon':'Thuộc BM', 'name':'Giảng viên',
                    'rank':'Cấp bậc', 'position':'Chức vụ', 'quota_hours':'Định mức',
                    'hoc_ham_vi':'Học hàm / Học vị', 'chuc_danh_cmkt':'CD CMKT'
                }), use_container_width=True, hide_index=True)
                build_edit_ui("instructors", df_gv_raw, "id", "name", {
                    "name":("Tên Giảng viên","text"), "rank":("Cấp bậc","text"),
                    "position":("Chức vụ","text"), "quota_hours":("Định mức giờ","number"),
                    "hoc_ham":("Học hàm","text"), "hoc_vi":("Học vị","text"),
                    "chuc_danh_cmkt":("Chức danh CMKT","text")
                }, "Sửa/Xóa Giảng Viên")
                with st.expander(f"➕ Thêm Giảng viên"):
                    with st.form("form_gv", clear_on_submit=True):
                        ten_gv = st.text_input("Tên Giảng viên mới:", placeholder="Ví dụ: Nguyễn Văn A")
                        col_capbac, col_chucvu = st.columns(2)
                        with col_capbac: cap_bac = st.text_input("Cấp bậc:", placeholder="VD: Đại úy, Thiếu tá...")
                        with col_chucvu: chuc_vu = st.text_input("Chức vụ:", value="Giảng viên")
                        col_hh, col_hv = st.columns(2)
                        with col_hh: hoc_ham = st.text_input("Học hàm:", placeholder="VD: GS, PGS (để trống nếu không có)")
                        with col_hv: hoc_vi = st.text_input("Học vị:", placeholder="VD: Tiến sĩ, Thạc sĩ, Cử nhân...")
                        chuc_danh_cmkt = st.text_input("Chức danh chuyên môn kỹ thuật:", placeholder="VD: Giảng viên cao cấp, Giảng viên chính...")
                        dinh_muc = st.number_input("Định mức (Giờ/năm):", min_value=1, value=280)
                        if st.form_submit_button("Thêm Giảng Viên") and ten_gv:
                            execute_query(
                                "INSERT INTO instructors (subject_id, name, rank, position, quota_hours, hoc_ham, hoc_vi, chuc_danh_cmkt) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (dict_bm[bomon_chon], ten_gv.strip(), cap_bac.strip(), chuc_vu.strip(), dinh_muc, hoc_ham.strip(), hoc_vi.strip(), chuc_danh_cmkt.strip())
                            )
                            safe_rerun()

        st.markdown("<hr style='margin: 30px 0;'>", unsafe_allow_html=True)
        st.markdown("### 🏛️ 4. Danh sách Hệ Quản lý Học viên")
        df_he = run_query("SELECT id, name, he_truong || ' (' || IFNULL(he_truong_sdt,'') || ')' as he_truong, ctv || ' (' || IFNULL(ctv_sdt,'') || ')' as ctv, pho_he || ' (' || IFNULL(pho_sdt,'') || ')' as pho_he FROM student_systems")
        if not df_he.empty:
            st.dataframe(df_he.rename(columns={'id':'ID', 'name':'Tên Hệ', 'he_truong':'Hệ Trưởng (SĐT)', 'ctv':'Chính trị viên (SĐT)', 'pho_he':'Phó Hệ (SĐT)'}), use_container_width=True, hide_index=True)
            build_edit_ui("student_systems", df_he, "id", "name", {"name":("Tên Hệ","text")}, "Sửa/Xóa Hệ")
        else: st.info("Chưa có Hệ quản lý nào. Vui lòng khai báo bên dưới.")

        with st.expander("➕ Thêm Hệ Quản lý & Cập nhật Danh bạ Ban Chỉ Huy", expanded=True):
            with st.form("form_he_quan_ly", clear_on_submit=True):
                ten_he = st.text_input("Tên Hệ Quản lý (VD: Hệ 1, Hệ Sau Đại học...):", placeholder="Bắt buộc nhập")
                st.markdown("**Thông tin Ban Chỉ Huy Hệ:**")
                col_ht, col_ctv, col_ph = st.columns(3)
                with col_ht: ht_ten = st.text_input("👤 Hệ trưởng:"); ht_sdt = st.text_input("📞 SĐT Hệ trưởng:")
                with col_ctv: ctv_ten = st.text_input("👤 Chính trị viên:"); ctv_sdt = st.text_input("📞 SĐT Chính trị viên:")
                with col_ph: ph_ten = st.text_input("👤 Phó Hệ trưởng:"); ph_sdt = st.text_input("📞 SĐT Phó Hệ trưởng:")
                if st.form_submit_button("💾 Lưu Hệ Quản Lý", type="primary"):
                    if ten_he:
                        execute_query("INSERT INTO student_systems (name, he_truong, he_truong_sdt, ctv, ctv_sdt, pho_he, pho_sdt) VALUES (?, ?, ?, ?, ?, ?, ?)", (ten_he.strip(), ht_ten.strip(), ht_sdt.strip(), ctv_ten.strip(), ctv_sdt.strip(), ph_ten.strip(), ph_sdt.strip()))
                        safe_rerun()
                    else: st.warning("⚠️ Vui lòng nhập Tên Hệ!")

    with tab_daotao:
        st.markdown("<div class='section-title' style='font-size: 20px; font-weight: bold; color: white; background-color: #2a5298; padding: 10px; border-radius: 5px; margin-bottom: 15px;'>🎓 PHẦN A: QUẢN LÝ LỚP HỌC & HỌC VIÊN</div>", unsafe_allow_html=True)
        col_lop, col_hv = st.columns([1, 2], gap="large")

        with col_lop:
            st.markdown("### 1. Danh sách Lớp Học")
            query_lop = """
                SELECT c.id, c.name, IFNULL(ss.name, '⚠️ Chưa phân Hệ') as sys_name,
                       c.student_count, IFNULL(c.start_date, '') as start_date,
                       IFNULL(c.end_date, '') as end_date, IFNULL(c.note, '') as note
                FROM classes c LEFT JOIN student_systems ss ON c.system_id = ss.id
            """
            df_lop_raw = run_query(query_lop)
            st.dataframe(df_lop_raw.rename(columns={'id':'ID', 'name':'Tên Lớp', 'sys_name':'Thuộc Hệ', 'student_count':'Chỉ Tiêu', 'start_date':'Nhập Học', 'end_date':'Kết Thúc', 'note':'Ghi chú'}), use_container_width=True, hide_index=True)
            build_edit_ui("classes", df_lop_raw, "id", "name", {
                "name":("Tên Lớp mới","text"), "student_count":("Chỉ tiêu hiện tại","number"),
                "start_date":("Nhập học (YYYY-MM-DD)","text"), "end_date":("Kết thúc (YYYY-MM-DD)","text"),
                "note":("Ghi chú thay đổi quân số","text")
            }, "Sửa/Xóa Lớp")
            with st.expander("➕ Tạo Lớp Học mới (Thủ công)"):
                df_sys_list = run_query("SELECT id, name FROM student_systems")
                if not df_sys_list.empty:
                    sys_dict = dict(zip(df_sys_list['name'], df_sys_list['id']))
                    with st.form("form_lop", clear_on_submit=True):
                        he_chon_lop = st.selectbox("Thuộc Hệ quản lý:", list(sys_dict.keys()))
                        ten_lop = st.text_input("Tên Lớp:")
                        quan_so = st.number_input("Chỉ tiêu Quân số ban đầu:", min_value=1, value=30)
                        c_s, c_e = st.columns(2)
                        with c_s: start_date = st.date_input("Ngày Nhập học:", format="DD/MM/YYYY")
                        with c_e: end_date = st.date_input("Ngày Kết thúc dự kiến:", format="DD/MM/YYYY")
                        ghi_chu = st.text_input("Ghi chú (Tùy chọn):")
                        if st.form_submit_button("Thêm Lớp") and ten_lop:
                            execute_query("INSERT INTO classes (name, student_count, start_date, end_date, system_id, note) VALUES (?, ?, ?, ?, ?, ?)", (ten_lop.strip(), quan_so, start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d"), sys_dict[he_chon_lop], ghi_chu.strip()))
                            safe_rerun()
                else: st.warning("⚠️ Vui lòng sang Tab 1 tạo 'Hệ quản lý' trước khi tạo Lớp!")

        with col_hv:
            st.markdown("### 2. Quản lý & Import Học viên (Sổ Gốc)")
            if not df_lop_raw.empty:
                dict_lop = dict(zip(df_lop_raw['name'], df_lop_raw['id']))
                lop_chon = st.selectbox("📌 Chọn Lớp để xem hoặc Import học viên:", options=list(dict_lop.keys()))
                class_id = dict_lop[lop_chon]

                with st.container(border=True):
                    st.markdown(f"**📥 Tải lên danh sách học viên cho lớp: {lop_chon}**")
                    xoa_cu = st.checkbox("⚠️ Xóa toàn bộ danh sách cũ của lớp này trước khi Import đè?", value=False)
                    uploaded_file = st.file_uploader("Tải lên file Excel/CSV Sổ Gốc mẫu 43a", type=["csv", "xlsx"])
                    if st.button("🚀 Xử lý Import Học Viên", type="primary") and uploaded_file is not None:
                        try:
                            if uploaded_file.name.endswith('.csv'): df_raw = pd.read_csv(uploaded_file, header=None)
                            else: df_raw = pd.read_excel(uploaded_file, header=None)
                            for col_idx in range(16):
                                if col_idx not in df_raw.columns: df_raw[col_idx] = ""
                            start_idx = -1
                            for i, val in enumerate(df_raw[0]):
                                if str(val).strip() == '1': start_idx = i; break
                            if start_idx == -1: st.error("⚠️ Không tìm thấy dòng nào bắt đầu bằng STT '1'.")
                            else:
                                if xoa_cu: execute_query("DELETE FROM students WHERE class_id = ?", (class_id,))
                                df_data = df_raw.iloc[start_idx:].copy(); success_count = 0
                                for _, row in df_data.iterrows():
                                    stt_val = row[0]
                                    if pd.isna(stt_val) or str(stt_val).strip() == '': continue
                                    val = []
                                    for i in range(16):
                                        if i == 6: val.append(format_dob_vn(row[i]))
                                        else: val.append(str(row[i]).strip() if pd.notna(row[i]) else "")
                                    query_insert = "INSERT INTO students (class_id, stt, ho, dem, ten, cap_bac, don_vi, ngay_sinh, que_quan, gioi_tinh, dan_toc, quoc_tich, nganh_dao_tao, nam_tn, xep_loai_tn, so_hieu_bang, so_vao_so, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Đang học')"
                                    if execute_query(query_insert, (class_id, val[0], val[1], val[2], val[3], val[4], val[5], val[6], val[7], val[8], val[9], val[10], val[11], val[12], val[13], val[14], val[15]))[0]:
                                        success_count += 1
                                st.success(f"✅ Đã import thành công {success_count} học viên!"); safe_rerun()
                        except Exception as e: st.error(f"⚠️ Đã xảy ra lỗi: {e}")

                query_view = """
                    SELECT id, stt as 'STT', ho || ' ' || dem || ' ' || ten as 'Họ và Tên',
                    cap_bac as 'Cấp Bậc', don_vi as 'Đơn Vị', ngay_sinh as 'Ngày Sinh',
                    IFNULL(status, 'Đang học') as 'Trạng Thái',
                    IFNULL(note, '') as 'Lý do / Ghi chú', IFNULL(decision_file, '') as decision_file
                    FROM students WHERE class_id = ? ORDER BY CAST(stt AS INTEGER)
                """
                df_students = run_query(query_view, (class_id,))

                if not df_students.empty:
                    df_students['Ngày Sinh'] = df_students['Ngày Sinh'].apply(format_dob_vn)
                    df_students['Minh chứng'] = df_students['decision_file'].apply(lambda x: "📎 Đính kèm" if x != "" else "")
                    so_dang_hoc = len(df_students[df_students['Trạng Thái'] == 'Đang học'])
                    st.markdown(f"**📊 Quân số lớp:** Đang học: **{so_dang_hoc}** / Tổng DS: {len(df_students)} đ/c")

                    def color_status(val):
                        if val == 'Thôi học' or val == 'Đình chỉ': return 'background-color: #ffcccc; color: #d32f2f; font-weight: bold'
                        elif val == 'Bảo lưu': return 'background-color: #fff3cd; color: #f57f17; font-weight: bold'
                        return ''
                    df_display = df_students.drop(columns=['id', 'decision_file'])
                    try: st.dataframe(df_display.style.map(color_status, subset=['Trạng Thái']), use_container_width=True, hide_index=True)
                    except: st.dataframe(df_display.style.applymap(color_status, subset=['Trạng Thái']), use_container_width=True, hide_index=True)

                    with st.expander("🛠️ Cập nhật Biến động Quân số & Đính kèm Quyết định"):
                        df_students['HienThi'] = df_students['STT'].astype(str) + " - " + df_students['Họ và Tên'] + " (" + df_students['Trạng Thái'] + ")"
                        dict_sv = dict(zip(df_students['HienThi'], df_students['id']))
                        sv_chon = st.selectbox("1. Chọn Học viên:", list(dict_sv.keys()))
                        sv_id = dict_sv[sv_chon]
                        c_stat, c_note = st.columns([1, 2])
                        with c_stat: new_status = st.selectbox("2. Trạng thái mới:", ["Đang học", "Thôi học", "Bảo lưu", "Đình chỉ", "Chuyển khóa"])
                        with c_note: new_note = st.text_input("3. Lý do cụ thể (Số QĐ, Ngày tháng...):")
                        file_minh_chung = st.file_uploader("4. Tải lên Quyết định/Minh chứng (Tùy chọn):", type=["pdf", "doc", "docx", "jpg", "png", "jpeg"])
                        if st.button("💾 Lưu Trạng Thái & File", type="primary"):
                            if file_minh_chung is not None:
                                file_ext = os.path.splitext(file_minh_chung.name)[1]
                                file_name = f"QD_SV{sv_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}{file_ext}"
                                save_dir = os.path.join("uploads", "decisions")
                                os.makedirs(save_dir, exist_ok=True)
                                file_path = os.path.join(save_dir, file_name)
                                with open(file_path, "wb") as f: f.write(file_minh_chung.getbuffer())
                                execute_query("UPDATE students SET status = ?, note = ?, decision_file = ? WHERE id = ?", (new_status, new_note.strip(), file_path, sv_id))
                            else:
                                execute_query("UPDATE students SET status = ?, note = ? WHERE id = ?", (new_status, new_note.strip(), sv_id))
                            st.success("Đã cập nhật quân số và minh chứng thành công!"); safe_rerun()

                    df_has_file = df_students[df_students['decision_file'] != ""]
                    if not df_has_file.empty:
                        with st.expander("📂 Tải xuống các Quyết định/Minh chứng đã lưu"):
                            c_sel, c_btn = st.columns([3, 1])
                            with c_sel:
                                dl_dict = dict(zip(df_has_file['HienThi'], df_has_file['decision_file']))
                                dl_chon = st.selectbox("Chọn Học viên để tải file:", list(dl_dict.keys()), label_visibility="collapsed")
                            with c_btn:
                                if dl_chon:
                                    file_to_dl = dl_dict[dl_chon]
                                    if os.path.exists(file_to_dl):
                                        with open(file_to_dl, "rb") as f:
                                            st.download_button("📥 Tải File", f, file_name=os.path.basename(file_to_dl), use_container_width=True)
                                    else: st.error("File vật lý đã bị xóa khỏi máy chủ.")
                else: st.info("Lớp này hiện chưa có danh sách học viên.")
            else: st.warning("Vui lòng tạo lớp học bên trái trước để Import.")

        st.markdown("<br><div class='section-title' style='font-size: 20px; font-weight: bold; color: white; background-color: #2a5298; padding: 10px; border-radius: 5px; margin-bottom: 15px;'>📚 PHẦN B: KHUNG CHƯƠNG TRÌNH ĐÀO TẠO THEO BƯỚC</div>", unsafe_allow_html=True)

        df_ct_raw = run_query("SELECT id, name, total_lessons FROM programs")
        r1_c2, r2_c1, r2_c2 = st.columns(3, gap="large")

        with r1_c2:
            st.markdown("### 3. Chương Trình Đào Tạo")
            st.dataframe(df_ct_raw.rename(columns={'id':'ID', 'name':'Tên CT', 'total_lessons':'Tổng Số Tiết'}), use_container_width=True, hide_index=True)
            build_edit_ui("programs", df_ct_raw, "id", "name", {"name":("Tên Chương trình mới","text"), "total_lessons":("Tổng số tiết","number")}, "Sửa/Xóa Chương Trình")
            with st.expander("➕ Thêm Chương trình (Thủ công)"):
                with st.form("form_ct", clear_on_submit=True):
                    ten_ct = st.text_input("Tên Chương trình:")
                    so_tiet = st.number_input("Tổng số tiết:", min_value=1, value=100)
                    if st.form_submit_button("Thêm Chương trình") and ten_ct: execute_query("INSERT INTO programs (name, total_lessons) VALUES (?, ?)", (ten_ct.strip(), so_tiet)); safe_rerun()

        with r2_c1:
            st.markdown("### 4. Học Phần (Môn học)")
            if not df_ct_raw.empty:
                dict_ct = dict(zip(df_ct_raw['name'], df_ct_raw['id']))
                prog_chon_hp = st.selectbox("📌 Chọn Chương trình:", options=list(dict_ct.keys()), key="filter_prog_hp_unique")
                prog_id_hp = dict_ct[prog_chon_hp]
                df_deps = run_query("SELECT id, name FROM departments")
                dict_deps = dict(zip(df_deps['name'], df_deps['id'])) if not df_deps.empty else {}
                query_hp = """
                    SELECT m.id, p.name as prog_name, m.code, m.name,
                           IFNULL(m.credits, 0) as credits, IFNULL(m.lesson_count, 0) as lesson_count,
                           IFNULL(d.name, '⚠️ Chưa giao Khoa') as dep_name,
                           IFNULL(m.grade_type, '3_thanh_phan') as grade_type
                    FROM modules m JOIN programs p ON m.program_id = p.id
                    LEFT JOIN departments d ON m.department_id = d.id WHERE p.id = ?
                """
                df_hp_raw = run_query(query_hp, (prog_id_hp,))
                if not df_hp_raw.empty:
                    df_hp_raw['Loại điểm'] = df_hp_raw['grade_type'].map({'3_thanh_phan': '3 thành phần','1_thanh_phan': '1 thành phần'}).fillna('3 thành phần')
                st.dataframe(df_hp_raw.rename(columns={'id':'ID', 'prog_name':'Chương Trình', 'code':'Mã HP','name':'Tên Học Phần', 'credits':'Tín chỉ','lesson_count':'Số Tiết', 'dep_name':'Khoa Quản Lý'}).drop(columns=['grade_type'], errors='ignore'), use_container_width=True, hide_index=True)
                build_edit_ui("modules", df_hp_raw, "id", "name", {"code":("Mã HP mới","text"), "name":("Tên HP mới","text"),"credits":("Tín chỉ/Hệ số","float"), "lesson_count":("Số tiết","number")}, "Sửa/Xóa Học Phần")
                with st.expander("➕ Thêm Học Phần (Thủ công)"):
                    with st.form("form_hp", clear_on_submit=True):
                        ma_hp  = st.text_input("Mã Học phần (VD: MLN, HP01):")
                        ten_hp = st.text_input("Tên Học phần/Môn học:")
                        col_tc, col_st = st.columns(2)
                        with col_tc: tin_chi = st.number_input("Số tín chỉ / Hệ số:", min_value=0.0, value=2.0, step=0.5)
                        with col_st: tiet_hp = st.number_input("Số tiết:", min_value=1, value=30)
                        grade_type_label = st.selectbox("📊 Loại thang điểm:", list(GRADE_TYPE_OPTIONS.keys()))
                        grade_type_val = GRADE_TYPE_OPTIONS[grade_type_label]
                        if dict_deps: dep_chon_thu_cong = st.selectbox("Giao cho Khoa quản lý:", list(dict_deps.keys()))
                        else: st.warning("Vui lòng tạo Khoa trước."); dep_chon_thu_cong = None
                        if st.form_submit_button("Thêm Học Phần") and ten_hp and ma_hp and dict_deps:
                            execute_query("INSERT INTO modules (program_id, code, name, credits, lesson_count, department_id, grade_type) VALUES (?, ?, ?, ?, ?, ?, ?)",(prog_id_hp, ma_hp.strip().upper(), ten_hp.strip(), tin_chi, tiet_hp, dict_deps[dep_chon_thu_cong], grade_type_val)); safe_rerun()
                with st.expander("📥 Import Danh sách Học phần (Từ Word/Excel)"):
                    if dict_deps:
                        dep_chon_import = st.selectbox("Giao TẤT CẢ môn sắp bóc tách cho Khoa:", list(dict_deps.keys()), key="dep_import_unique")
                        grade_import_label = st.selectbox("📊 Loại thang điểm mặc định:", list(GRADE_TYPE_OPTIONS.keys()), key="grade_import_sel")
                        grade_import_val = GRADE_TYPE_OPTIONS[grade_import_label]
                        up_hp = st.file_uploader("Tải lên file Mã học phần", type=["docx", "xlsx", "csv"], key="up_hp_unique")
                        if st.button("🚀 Bóc tách Học Phần", type="primary") and up_hp is not None:
                            try:
                                df_import = pd.DataFrame()
                                if up_hp.name.endswith('.docx'): df_import, msg = read_docx_table(up_hp.read())
                                elif up_hp.name.endswith('.csv'): df_import = pd.read_csv(up_hp, header=None)
                                else: df_import = pd.read_excel(up_hp, header=None)
                                if not df_import.empty:
                                    count_hp = 0
                                    dep_id_import = dict_deps[dep_chon_import]
                                    for _, row in df_import.iterrows():
                                        vals = [str(x).strip() if pd.notna(x) else "" for x in row]
                                        if len(vals) < 3: continue
                                        if len(vals) >= 4 and vals[0] == "" and "." in vals[1] and vals[2] != "":
                                            ma_hp_i = vals[1].upper(); ten_hp_i = vals[2]
                                            try: tc_i = float(vals[3]) if len(vals) > 3 and vals[3] != "" else 2.0
                                            except: tc_i = 2.0
                                            try: tiet_i = int(float(vals[4])) if len(vals) > 4 and vals[4] != "" else 30
                                            except: tiet_i = 30
                                            if execute_query("INSERT INTO modules (program_id, code, name, credits, lesson_count, department_id, grade_type) VALUES (?, ?, ?, ?, ?, ?, ?)",(prog_id_hp, ma_hp_i, ten_hp_i, tc_i, tiet_i, dep_id_import, grade_import_val))[0]: count_hp += 1
                                    st.success(f"🎉 Đã bóc tách thành công {count_hp} Học phần!"); safe_rerun()
                            except Exception as e: st.error(f"⚠️ Lỗi: {e}")
                    else: st.warning("Vui lòng tạo danh sách Khoa bên Tab 1 trước khi Import.")

        with r2_c2:
            st.markdown("### 5. Chuyên Đề (Bài học con)")
            if not df_ct_raw.empty:
                dict_ct_cd = dict(zip(df_ct_raw['name'], df_ct_raw['id']))
                prog_chon_cd = st.selectbox("📌 1. Chọn Chương trình:", options=list(dict_ct_cd.keys()), key="prog_cd_sel_unique2")
                prog_id_cd = dict_ct_cd[prog_chon_cd]
                df_hp_cd = run_query("SELECT id, code, name, lesson_count FROM modules WHERE program_id = ?", (prog_id_cd,))
                if not df_hp_cd.empty:
                    df_hp_cd['HienThi'] = df_hp_cd['code'].fillna('') + " - " + df_hp_cd['name'] + " (" + df_hp_cd['lesson_count'].astype(str) + " tiết)"
                    dict_hp_cd = dict(zip(df_hp_cd['HienThi'], df_hp_cd['id']))
                    hp_duoc_chon = st.selectbox("📌 2. Chọn Học phần:", options=list(dict_hp_cd.keys()), key="hp_cd_sel_unique2")
                    hp_id_cd = dict_hp_cd[hp_duoc_chon]
                    hp_total_lessons = df_hp_cd[df_hp_cd['id'] == hp_id_cd]['lesson_count'].values[0]
                    try: hp_total_lessons = int(hp_total_lessons)
                    except: hp_total_lessons = 0
                    df_cd_raw = run_query("SELECT t.id, m.code || ' - ' || m.name as hocphan, t.code, t.name, t.lesson_count FROM topics t JOIN modules m ON t.module_id = m.id WHERE m.id = ?", (hp_id_cd,))
                    used_lessons = int(df_cd_raw['lesson_count'].sum()) if not df_cd_raw.empty else 0
                    if hp_total_lessons > 0:
                        if used_lessons < hp_total_lessons: st.info(f"📊 **Tiến độ phân bổ:** {used_lessons}/{hp_total_lessons} tiết (Còn thiếu **{hp_total_lessons - used_lessons}** tiết)")
                        elif used_lessons == hp_total_lessons: st.success(f"📊 **Tiến độ phân bổ:** {used_lessons}/{hp_total_lessons} tiết (✅ Đã phân bổ khớp!)")
                        else: st.error(f"📊 **Tiến độ phân bổ:** {used_lessons}/{hp_total_lessons} tiết (⚠️ Vượt **{used_lessons - hp_total_lessons}** tiết!)")
                    st.dataframe(df_cd_raw.rename(columns={'id':'ID', 'hocphan':'Thuộc Học Phần', 'code':'Mã CĐ', 'name':'Tên Chuyên Đề', 'lesson_count':'Số Tiết'}), use_container_width=True, hide_index=True)
                    build_edit_ui("topics", df_cd_raw, "id", "name", {"code":("Mã CĐ mới","text"), "name":("Tên Chuyên đề mới","text"), "lesson_count":("Số tiết mới","number")}, "Sửa/Xóa Chuyên Đề")
                    with st.expander("➕ Thêm Chuyên Đề (Thủ công)"):
                        ma_cd  = st.text_input("Mã Chuyên đề / Bài học:", key="ma_cd_inp_unique2")
                        ten_cd = st.text_input("Tên Chuyên đề:", key="ten_cd_inp_unique2")
                        suggested_lessons = (hp_total_lessons - used_lessons) if (hp_total_lessons - used_lessons) > 0 else 2
                        so_tiet_cd = st.number_input("Số tiết (Định mức):", min_value=1, value=int(suggested_lessons), key="tiet_cd_inp_unique2")
                        if st.button("Thêm Chuyên Đề", type="primary", use_container_width=True, key="btn_add_cd_unique2"):
                            if ten_cd and ma_cd:
                                if hp_total_lessons > 0 and (used_lessons + so_tiet_cd) > hp_total_lessons: st.toast("⚠️ Số tiết phân bổ đã vượt quá định mức học phần!", icon="⚠️")
                                execute_query("INSERT INTO topics (module_id, code, name, lesson_count) VALUES (?, ?, ?, ?)", (hp_id_cd, ma_cd.strip().upper(), ten_cd.strip(), so_tiet_cd)); safe_rerun()
                            else: st.warning("⚠️ Vui lòng nhập đầy đủ!")
                    with st.expander(f"📥 Import Chuyên đề cho Học phần: {hp_duoc_chon}"):
                        up_cd = st.file_uploader("Tải lên file Danh sách Chuyên đề", type=["docx", "xlsx", "csv"], key="up_cd_unique2")
                        if st.button("🚀 Bóc tách Chuyên Đề", type="primary", key="btn_import_cd_unique2") and up_cd is not None:
                            try:
                                df_import = pd.DataFrame()
                                if up_cd.name.endswith('.docx'): df_import, msg = read_docx_table(up_cd.read())
                                elif up_cd.name.endswith('.csv'): df_import = pd.read_csv(up_cd, header=None)
                                else: df_import = pd.read_excel(up_cd, header=None)
                                if not df_import.empty:
                                    count_cd = 0
                                    for _, row in df_import.iterrows():
                                        vals = [str(x).strip() if pd.notna(x) else "" for x in row]
                                        if len(vals) < 2: continue
                                        col_tt = vals[0]; col_noidung = vals[1]; col_sotiet = vals[2] if len(vals) > 2 else "0"
                                        if col_noidung.lower() in ["", "nội dung", "nan", "tên chuyên đề"]: continue
                                        try: tiet = int(float(col_sotiet))
                                        except: tiet = 2
                                        if col_tt in ["", "nan"]: ma_cd_i = "THI" if "thi" in col_noidung.lower() else ("KT" if "kiểm tra" in col_noidung.lower() else f"CD{count_cd+1}")
                                        else: ma_cd_i = col_tt
                                        if execute_query("INSERT INTO topics (module_id, code, name, lesson_count) VALUES (?, ?, ?, ?)", (hp_id_cd, ma_cd_i.upper(), col_noidung, tiet))[0]: count_cd += 1
                                    st.success(f"🎉 Đã bóc tách thành công {count_cd} Chuyên đề!"); safe_rerun()
                            except Exception as e: st.error(f"⚠️ Lỗi: {e}")
                else: st.info("⚠️ Chương trình này chưa có Học phần.")

    with tab_giangduong:
        ROOM_TYPE_OPTIONS = ["🏛️ Phòng học Lý thuyết","🔬 Phòng học Thực hành","📡 Phòng học Chuyên ngành","🖥️ Phòng học Tin học","🎯 Thao trường / Bãi tập","🏟️ Hội trường","📚 Thư viện / Phòng tự học","🔧 Xưởng thực tập","🏥 Phòng mô phỏng","📋 Phòng khác"]
        st.markdown("<div class='section-title' style='font-size: 20px; font-weight: bold; color: white; background-color: #2a5298; padding: 10px; border-radius: 5px; margin-bottom: 15px;'>🏫 QUẢN LÝ GIẢNG ĐƯỜNG & TÍCH HỢP CAMERA AI</div>", unsafe_allow_html=True)
        df_rooms = run_query("SELECT id, IFNULL(room_type,'') as room_type, name, capacity, IFNULL(camera_ip, '') as camera_ip FROM rooms")
        st.dataframe(df_rooms.rename(columns={'id':'ID', 'room_type':'Loại phòng','name':'Tên Giảng đường / Phòng học','capacity':'Sức chứa (Người)', 'camera_ip':'Địa chỉ IP Camera AI'}), use_container_width=True, hide_index=True)
        build_edit_ui("rooms", df_rooms, "id", "name", {"name":("Tên Giảng đường","text"),"room_type":("Loại phòng","text"),"capacity":("Sức chứa","number"),"camera_ip":("Địa chỉ IP Camera","text")}, "Sửa/Xóa Giảng đường")
        with st.expander("➕ Thêm Giảng đường / Phòng học mới", expanded=True):
            with st.form("form_room", clear_on_submit=True):
                r_name = st.text_input("Tên Giảng đường (VD: P.201, Hội trường A):", placeholder="Bắt buộc nhập")
                r_type = st.selectbox("Loại phòng:", options=ROOM_TYPE_OPTIONS)
                c1, c2 = st.columns(2)
                with c1: r_cap = st.number_input("Sức chứa (Người):", min_value=1, value=50)
                with c2: r_ip = st.text_input("Địa chỉ IP Camera (VD: 192.168.1.100):", placeholder="Tùy chọn")
                if st.form_submit_button("💾 Lưu Giảng đường", type="primary"):
                    if r_name: execute_query("INSERT INTO rooms (name, room_type, capacity, camera_ip) VALUES (?, ?, ?, ?)", (r_name.strip(), r_type, r_cap, r_ip.strip())); st.success(f"✅ Đã thêm **{r_name}** ({r_type}) thành công!"); safe_rerun()
                    else: st.warning("⚠️ Vui lòng nhập Tên Giảng đường!")
