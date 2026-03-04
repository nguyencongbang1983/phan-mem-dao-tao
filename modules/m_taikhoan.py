import streamlit as st
from database import run_query, execute_query, safe_rerun


# ==============================================================================
# TIỆN ÍCH TÌM KIẾM — TÍCH HỢP TRỰC TIẾP
# ==============================================================================
def _search_taikhoan():
    with st.expander("🔍 Tìm kiếm Tài khoản", expanded=False):
        st.markdown(
            "<div style='background:#0D47A1;color:#fff;padding:8px 14px;"
            "border-radius:8px;margin-bottom:10px;'>"
            "<b>🔍 Tìm kiếm Tài khoản Hệ thống</b></div>",
            unsafe_allow_html=True,
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            kw_user = st.text_input("Tên đăng nhập:", key="sk_tk_username",
                                     placeholder="VD: admin, user01...")
        with c2:
            kw_name = st.text_input("Họ tên:", key="sk_tk_fullname",
                                     placeholder="VD: Nguyễn Văn A")
        with c3:
            role_f = st.selectbox("Quyền hạn:", ["Tất cả", "Admin", "Khoa/Phòng"],
                                   key="sk_tk_role")

        if st.button("🔍 Tìm kiếm", key="sk_tk_btn", type="primary", use_container_width=True):
            df = run_query("""
                SELECT u.username AS 'Tên Đăng Nhập',
                       u.full_name AS 'Họ Tên',
                       u.role AS 'Quyền hạn',
                       IFNULL(d.name,'—') AS 'Trực thuộc'
                FROM users u
                LEFT JOIN departments d ON u.department_id = d.id
            """)
            if kw_user.strip():
                df = df[df["Tên Đăng Nhập"].str.lower().str.contains(kw_user.strip().lower(), na=False)]
            if kw_name.strip():
                df = df[df["Họ Tên"].str.lower().str.contains(kw_name.strip().lower(), na=False)]
            if role_f != "Tất cả":
                df = df[df["Quyền hạn"] == role_f]

            st.markdown(f"**📋 Kết quả: {len(df)} tài khoản**")
            if df.empty:
                st.info("🔍 Không tìm thấy kết quả phù hợp.")
            else:
                st.dataframe(df, use_container_width=True, hide_index=True)


# ==============================================================================
# HÀM CHÍNH
# ==============================================================================
def render_taikhoan_module():
    render_taikhoan()


def render_taikhoan():
    st.markdown('<div class="header-box"><h1>🔐 QUẢN LÝ TÀI KHOẢN HỆ THỐNG</h1><p>Nơi Admin cấp quyền truy cập cho các Khoa/Phòng</p></div>', unsafe_allow_html=True)

    # ── TÌM KIẾM ──────────────────────────────────────────────────────────────
    _search_taikhoan()
    st.markdown("---")

    col_form, col_table = st.columns([1, 2], gap="large")
    with col_form:
        st.markdown("### ➕ Cấp Tài khoản Mới")
        df_khoa = run_query("SELECT id, name FROM departments")
        with st.form("form_account", clear_on_submit=True):
            ho_ten   = st.text_input("Tên người dùng / Tên đại diện Khoa:")
            username = st.text_input("Tên đăng nhập (ID):")
            password = st.text_input("Mật khẩu:", type="password")
            role     = st.selectbox("Phân Quyền:", ["Khoa/Phòng", "Admin"])
            khoa_id  = None
            if role == "Khoa/Phòng" and not df_khoa.empty:
                dict_khoa = dict(zip(df_khoa['name'], df_khoa['id']))
                khoa_chon = st.selectbox("Tài khoản này thuộc Khoa nào?", list(dict_khoa.keys()))
                khoa_id   = dict_khoa[khoa_chon]
            if st.form_submit_button("Tạo Tài Khoản"):
                if username and password:
                    execute_query(
                        "INSERT INTO users (username, password, full_name, role, department_id) VALUES (?, ?, ?, ?, ?)",
                        (username.strip(), password.strip(), ho_ten.strip(), role, khoa_id)
                    )
                    st.success("Đã cấp tài khoản thành công!")
                    safe_rerun()
                else:
                    st.warning("Vui lòng nhập Username và Password!")

    with col_table:
        st.markdown("### 📋 Danh sách Tài khoản đang hoạt động")
        df_users = run_query("""
            SELECT u.id, u.username as 'Tên Đăng Nhập', u.full_name as 'Họ Tên',
                   u.role as 'Quyền hạn', d.name as 'Trực thuộc'
            FROM users u LEFT JOIN departments d ON u.department_id = d.id
        """)
        st.dataframe(df_users.drop(columns=['id']), use_container_width=True, hide_index=True)
