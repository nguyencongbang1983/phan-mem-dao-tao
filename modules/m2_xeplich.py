import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import re
import io

from database import run_query, execute_query, safe_rerun

HT_LY_THUYET = "Lý thuyết"
HT_THAO_LUAN = "Thảo luận/Xemina (Tách 2 phòng)"
HT_THI = "Thi/Kiểm tra (Tách 2 phòng)"
HT_TU_HOC = "Tự học"
MAX_SCHEDULE_DAYS = 180

MORNING_BLOCKS = {
    6: ["Sáng (Tiết 1-6)"],
    5: ["Sáng (Tiết 1-5)", "Sáng (Tiết 2-6)"],
    4: ["Sáng (Tiết 1-4)", "Sáng (Tiết 3-6)"],
    3: ["Sáng (Tiết 1-3)", "Sáng (Tiết 4-6)"],
    2: ["Sáng (Tiết 1-2)", "Sáng (Tiết 3-4)", "Sáng (Tiết 5-6)"],
    1: ["Sáng (Tiết 1)", "Sáng (Tiết 2)", "Sáng (Tiết 3)", "Sáng (Tiết 4)", "Sáng (Tiết 5)", "Sáng (Tiết 6)"]
}
AFTERNOON_BLOCKS = {
    4: ["Chiều (Tiết 7-10)"],
    3: ["Chiều (Tiết 7-9)", "Chiều (Tiết 8-10)"],
    2: ["Chiều (Tiết 7-8)", "Chiều (Tiết 9-10)"],
    1: ["Chiều (Tiết 7)", "Chiều (Tiết 8)", "Chiều (Tiết 9)", "Chiều (Tiết 10)"]
}

# ==============================================================================
# TIỆN ÍCH TÌM KIẾM — TÍCH HỢP TRỰC TIẾP
# ==============================================================================
def _kw_filter_sk(df, kw, cols):
    if not kw.strip() or df.empty:
        return df
    k = kw.strip().lower()
    mask = pd.Series([False] * len(df), index=df.index)
    for c in cols:
        if c in df.columns:
            mask |= df[c].astype(str).str.lower().str.contains(k, na=False)
    return df[mask]


def _render_search_m2():
    """Widget tìm kiếm lịch huấn luyện — hiển thị trong expander."""
    with st.expander("🔍 Tìm kiếm Lịch Huấn luyện theo Điều kiện", expanded=False):
        st.markdown(
            "<div style='background:#0D47A1;color:#fff;padding:8px 14px;"
            "border-radius:8px;margin-bottom:10px;'>"
            "<b>🔍 Tìm kiếm Lịch Huấn luyện</b></div>",
            unsafe_allow_html=True,
        )
        col1, col2 = st.columns(2)
        with col1:
            _df_cls = run_query("SELECT id, name FROM classes ORDER BY name")
            _cls_f = st.selectbox("🏫 Lớp:", ["Tất cả"] + (_df_cls["name"].tolist() if not _df_cls.empty else []), key="sk_m2_cls")
            _df_rm = run_query("SELECT id, name FROM rooms ORDER BY name")
            _rm_f = st.selectbox("🏛️ Phòng học:", ["Tất cả"] + (_df_rm["name"].tolist() if not _df_rm.empty else []), key="sk_m2_room")
        with col2:
            _c1, _c2 = st.columns(2)
            with _c1: _d_from = st.date_input("📅 Từ ngày:", key="sk_m2_dfrom", format="DD/MM/YYYY")
            with _c2: _d_to   = st.date_input("📅 Đến ngày:", key="sk_m2_dto",   format="DD/MM/YYYY")
            _sess_f = st.selectbox("📝 Hình thức:", ["Tất cả", HT_LY_THUYET, HT_THAO_LUAN, HT_THI, HT_TU_HOC], key="sk_m2_session")
        _df_mod = run_query("SELECT id, code, name FROM modules ORDER BY name")
        if not _df_mod.empty:
            _df_mod["HT"] = _df_mod["code"].fillna("") + " - " + _df_mod["name"]
            _mod_opts = ["Tất cả"] + _df_mod["HT"].tolist()
        else:
            _mod_opts = ["Tất cả"]
        _c3, _c4 = st.columns(2)
        with _c3: _mod_f = st.selectbox("📚 Học phần:", _mod_opts, key="sk_m2_mod")
        with _c4: _kw    = st.text_input("🔑 Từ khóa chuyên đề:", key="sk_m2_kw", placeholder="Nhập tên bài giảng...")

        if st.button("🔍 Tìm kiếm Lịch", key="sk_m2_btn", type="primary", use_container_width=True):
            _q = """
                SELECT s.id, c.name AS 'Lớp', s.training_date AS 'Ngày',
                       s.shift AS 'Ca học',
                       IFNULL(m.code||' - '||m.name,'') AS 'Học phần',
                       IFNULL(t.code||' - '||t.name,'Tự học') AS 'Chuyên đề',
                       s.lesson_count AS 'Số tiết',
                       IFNULL(s.location,'') AS 'Phòng học',
                       IFNULL(s.session_type,'Lý thuyết') AS 'Hình thức',
                       IFNULL(s.dept_submission_status,'Draft') AS 'Trạng thái'
                FROM schedules s
                LEFT JOIN classes c ON s.class_id=c.id
                LEFT JOIN topics  t ON s.topic_id=t.id
                LEFT JOIN modules m ON t.module_id=m.id
                WHERE s.training_date BETWEEN ? AND ?
            """
            _p = [_d_from.strftime("%Y-%m-%d"), _d_to.strftime("%Y-%m-%d")]
            if _cls_f  != "Tất cả": _q += " AND c.name=?";          _p.append(_cls_f)
            if _sess_f != "Tất cả": _q += " AND s.session_type=?";   _p.append(_sess_f)
            if _mod_f  != "Tất cả" and not _df_mod.empty:
                _rm2 = _df_mod[_df_mod["HT"] == _mod_f]
                if not _rm2.empty: _q += " AND m.id=?"; _p.append(int(_rm2.iloc[0]["id"]))
            if _rm_f != "Tất cả":
                _q += " AND (s.location LIKE ? OR s.location=?)"
                _p += [f"%{_rm_f}%", _rm_f]
            _q += " ORDER BY s.training_date ASC, s.shift ASC"
            _df_r = run_query(_q, tuple(_p))
            _df_r = _kw_filter_sk(_df_r, _kw, ["Chuyên đề", "Học phần"])
            if "Ngày" in _df_r.columns and not _df_r.empty:
                try: _df_r["Ngày"] = pd.to_datetime(_df_r["Ngày"]).dt.strftime("%d/%m/%Y")
                except: pass
            st.markdown(f"**📋 Kết quả: {len(_df_r)} buổi học**")
            if _df_r.empty:
                st.info("🔍 Không tìm thấy kết quả phù hợp.")
            else:
                _mc1, _mc2, _mc3 = st.columns(3)
                _mc1.metric("📅 Tổng buổi", len(_df_r))
                if "Số tiết" in _df_r.columns: _mc2.metric("⏱️ Tổng tiết", int(_df_r["Số tiết"].sum()))
                if "Lớp"    in _df_r.columns: _mc3.metric("🏫 Số lớp",    _df_r["Lớp"].nunique())
                st.dataframe(_df_r.drop(columns=["id"], errors="ignore"), use_container_width=True, hide_index=True)


# ==============================================================================
# CÁC HÀM BỔ TRỢ (GIỮ NGUYÊN TOÀN BỘ)
# ==============================================================================
def is_holiday(date_str):
    df = run_query("SELECT date FROM holidays WHERE date = ?", (date_str,))
    return not df.empty

def get_periods_from_string(shift_str):
    match = re.search(r'Tiết\s+(\d+)(?:-(\d+))?', shift_str)
    if match:
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else start
        return set(range(start, end + 1))
    if "sáng" in shift_str.lower(): return set(range(1, 7))
    if "chiều" in shift_str.lower(): return set(range(7, 11))
    return set()

def is_overlap(shift1, shift2):
    return len(get_periods_from_string(shift1).intersection(get_periods_from_string(shift2))) > 0

def is_same_session(shift1, shift2):
    periods1 = get_periods_from_string(shift1)
    periods2 = get_periods_from_string(shift2)
    if not periods1 or not periods2: return False
    is_sang_1 = any(p <= 6 for p in periods1); is_sang_2 = any(p <= 6 for p in periods2)
    is_chieu_1 = any(p >= 7 for p in periods1); is_chieu_2 = any(p >= 7 for p in periods2)
    return (is_sang_1 and is_sang_2) or (is_chieu_1 and is_chieu_2)

def check_module_same_session(ngay_str, shift_str, class_id, module_id, in_memory_schedules=None):
    if in_memory_schedules is None: in_memory_schedules = []
    if module_id is None or module_id == 0: return True, ""
    for s in in_memory_schedules:
        if (s['class_id'] == class_id and s['date'] == ngay_str and s.get('module_id') == module_id
                and s['topic_id'] is not None and is_same_session(s['shift'], shift_str)):
            return False, f"Cùng buổi đã có bài '{s['topic_name']}' của Học phần này rồi"
    query = """SELECT t.name as topic_name, s.shift FROM schedules s JOIN topics t ON s.topic_id = t.id
               WHERE s.class_id = ? AND s.training_date = ? AND t.module_id = ?"""
    df = run_query(query, (class_id, ngay_str, module_id))
    for _, row in df.iterrows():
        if is_same_session(row['shift'], shift_str):
            return False, f"Cùng buổi đã có bài '{row['topic_name']}' của Học phần này trong DB"
    return True, ""

def check_system_reserved_events(ngay_str, shift_str):
    date_obj = datetime.strptime(ngay_str, "%Y-%m-%d")
    day_of_week = date_obj.weekday(); day = date_obj.day
    if day_of_week == 0 and 1 <= day <= 7:
        if is_overlap(shift_str, "Sáng (Tiết 1-2)"): return True, "Chào cờ Học viện (Tiết 1-2)"
    if day_of_week == 3 and 1 <= day <= 7:
        if "chiều" in shift_str.lower() or is_overlap(shift_str, "Chiều (Tiết 7-10)"): return True, "Sinh hoạt Đảng / CT-VHTT (Cả buổi Chiều)"
    if day_of_week == 2 and 8 <= day <= 14:
        if "chiều" in shift_str.lower() or is_overlap(shift_str, "Chiều (Tiết 7-10)"): return True, "Ngày Pháp luật (Cả buổi Chiều)"
    next_week = date_obj + timedelta(days=7)
    if day_of_week == 1 and next_week.month != date_obj.month:
        if is_overlap(shift_str, "Chiều (Tiết 9-10)") or shift_str == "Chiều (Tiết 7-10)": return True, "Luyện tập Điều lệnh Đội ngũ (Từ 15h30)"
    return False, ""

def kiem_tra_rang_buoc(ngay_str, shift_str, class_id, phong_chot_list, in_memory_schedules=None, module_id=None):
    if in_memory_schedules is None: in_memory_schedules = []
    is_reserved, reason = check_system_reserved_events(ngay_str, shift_str)
    if is_reserved: return False, f"Vướng lịch cố định: {reason}"
    for s in in_memory_schedules:
        if s['date'] == ngay_str and is_overlap(s['shift'], shift_str):
            if s['class_id'] == class_id: return False, f"Trùng tiết: Lớp đã học {s['shift']}"
            for p in phong_chot_list:
                ten_phong = p.split(" (")[0].strip()
                ds_phong_memory = [x.strip() for x in s['rooms'].split("+")]
                if ten_phong in ds_phong_memory: return False, f"Trùng tiết: {ten_phong} đang được dùng cho {s['shift']}"
    df_cls = run_query("SELECT shift FROM schedules WHERE class_id=? AND training_date=?", (class_id, ngay_str))
    for _, row in df_cls.iterrows():
        if is_overlap(row['shift'], shift_str): return False, f"Trùng tiết trong DB: Lớp đã có lịch {row['shift']}"
    for p in phong_chot_list:
        ten_phong = p.split(" (")[0].strip()
        df_room_id = run_query("SELECT id FROM rooms WHERE name = ?", (ten_phong,))
        if not df_room_id.empty:
            room_id = int(df_room_id.iloc[0]['id'])
            df_rm = run_query("SELECT shift FROM schedules WHERE room_id = ? AND training_date = ?", (room_id, ngay_str))
            for _, row in df_rm.iterrows():
                if is_overlap(row['shift'], shift_str): return False, f"Trùng tiết DB (room_id): {ten_phong} đã bị chiếm {row['shift']}"
        df_rm2 = run_query("SELECT shift, location FROM schedules WHERE training_date = ?", (ngay_str,))
        for _, row in df_rm2.iterrows():
            ds_phong_db = [x.strip() for x in str(row['location']).split("+")]
            if ten_phong in ds_phong_db and is_overlap(row['shift'], shift_str): return False, f"Trùng tiết DB (location): {ten_phong} đã bị chiếm {row['shift']}"
    if module_id is not None and module_id != 0:
        hp_ok, hp_msg = check_module_same_session(ngay_str, shift_str, class_id, module_id, in_memory_schedules)
        if not hp_ok: return False, hp_msg
    return True, "Hợp lệ"

def get_phong_phu(ngay_str, shift_str, qs_can_thiet, phong_chinh, in_memory_schedules=None):
    if in_memory_schedules is None: in_memory_schedules = []
    df_rooms = run_query("SELECT name, capacity FROM rooms ORDER BY capacity ASC")
    ten_phong_chinh = phong_chinh.split(" (")[0].strip()
    for _, r in df_rooms.iterrows():
        p_name = r['name']
        if p_name == ten_phong_chinh or r['capacity'] < qs_can_thiet: continue
        hop_le, _ = kiem_tra_rang_buoc(ngay_str, shift_str, -1, [p_name], in_memory_schedules)
        if hop_le: return f"{p_name}"
    return None

def get_floor_from_room(room_name):
    match = re.search(r'[A-Za-z]*(\d)', room_name)
    if match: return int(match.group(1))
    return 0

def get_room_number(room_name):
    match = re.search(r'(\d+)', room_name)
    if match: return int(match.group(1))
    return 0

def find_exam_room_pair(ngay_str, shift_str, qs_moi_phong, phong_chinh, in_memory_schedules=None):
    if in_memory_schedules is None: in_memory_schedules = []
    ten_phong_chinh = phong_chinh.split(" (")[0].strip()
    df_rooms = run_query("SELECT name, capacity FROM rooms ORDER BY name ASC")
    if df_rooms.empty: return None, None
    ds_phong_hop_le = []
    for _, r in df_rooms.iterrows():
        p_name = r['name']
        if p_name == ten_phong_chinh: continue
        if r['capacity'] < qs_moi_phong: continue
        hop_le, _ = kiem_tra_rang_buoc(ngay_str, shift_str, -1, [p_name], in_memory_schedules)
        if hop_le: ds_phong_hop_le.append({'name': p_name, 'floor': get_floor_from_room(p_name), 'number': get_room_number(p_name), 'capacity': r['capacity']})
    if len(ds_phong_hop_le) < 2: return None, None
    from collections import defaultdict
    tang_dict = defaultdict(list)
    for p in ds_phong_hop_le:
        if p['floor'] > 0: tang_dict[p['floor']].append(p)
    best_pair = None; best_distance = 9999
    tang_phong_chinh = get_floor_from_room(ten_phong_chinh)
    tang_order = sorted(tang_dict.keys(), key=lambda t: (0 if t == tang_phong_chinh else 1, t))
    for tang in tang_order:
        ds_phong_tang = sorted(tang_dict[tang], key=lambda p: p['number'])
        if len(ds_phong_tang) < 2: continue
        for i in range(len(ds_phong_tang) - 1):
            p1 = ds_phong_tang[i]; p2 = ds_phong_tang[i + 1]
            distance = abs(p1['number'] - p2['number'])
            if distance < best_distance: best_distance = distance; best_pair = (p1['name'], p2['name'])
        if best_pair is not None: break
    if best_pair: return best_pair
    ds_sorted = sorted(ds_phong_hop_le, key=lambda p: p['number'])
    if len(ds_sorted) >= 2: return ds_sorted[0]['name'], ds_sorted[1]['name']
    return None, None

def count_module_topics_in_week(ngay_str, class_id, module_id, in_memory_schedules=None):
    if in_memory_schedules is None: in_memory_schedules = []
    date_obj = datetime.strptime(ngay_str, "%Y-%m-%d")
    start_week = date_obj - timedelta(days=date_obj.weekday())
    end_week = start_week + timedelta(days=6)
    start_str = start_week.strftime("%Y-%m-%d"); end_str = end_week.strftime("%Y-%m-%d")
    query = """SELECT COUNT(DISTINCT s.topic_id) as c FROM schedules s JOIN topics t ON s.topic_id = t.id
               WHERE s.class_id = ? AND t.module_id = ? AND s.training_date BETWEEN ? AND ?"""
    df = run_query(query, (class_id, module_id, start_str, end_str))
    count = df.iloc[0]['c'] if not df.empty else 0
    memory_topics = set()
    for s in in_memory_schedules:
        if s['class_id'] == class_id and start_str <= s['date'] <= end_str:
            if s.get('module_id') == module_id and s['topic_id'] is not None: memory_topics.add(s['topic_id'])
    return count + len(memory_topics)

def count_tu_hoc_in_week(ngay_str, class_id, in_memory_schedules=None):
    if in_memory_schedules is None: in_memory_schedules = []
    date_obj = datetime.strptime(ngay_str, "%Y-%m-%d")
    start_week = date_obj - timedelta(days=date_obj.weekday())
    end_week = start_week + timedelta(days=6)
    start_str = start_week.strftime("%Y-%m-%d"); end_str = end_week.strftime("%Y-%m-%d")
    df = run_query("SELECT COUNT(*) as c FROM schedules WHERE class_id=? AND session_type=? AND training_date BETWEEN ? AND ?", (class_id, HT_TU_HOC, start_str, end_str))
    count = df.iloc[0]['c'] if not df.empty else 0
    for s in in_memory_schedules:
        if s['class_id'] == class_id and s['type'] == HT_TU_HOC:
            if start_str <= s['date'] <= end_str: count += 1
    return count

def count_working_days_between(date_start_str, date_end_str):
    d1 = datetime.strptime(date_start_str, "%Y-%m-%d"); d2 = datetime.strptime(date_end_str, "%Y-%m-%d")
    if d2 <= d1: return 0
    count = 0; current = d1 + timedelta(days=1)
    while current < d2:
        if current.weekday() < 5 and not is_holiday(current.strftime("%Y-%m-%d")): count += 1
        current += timedelta(days=1)
    return count

def get_last_exam_date_for_class(class_id, in_memory_schedules=None):
    if in_memory_schedules is None: in_memory_schedules = []
    last_exam = None
    df = run_query("SELECT MAX(s.training_date) as last_date FROM schedules s WHERE s.class_id = ? AND s.session_type IN (?, ?)", (class_id, HT_THI, "Thi/Kiểm tra"))
    if not df.empty and df.iloc[0]['last_date'] is not None: last_exam = df.iloc[0]['last_date']
    for s in in_memory_schedules:
        if s['class_id'] == class_id and s.get('is_exam', False):
            if last_exam is None or s['date'] > last_exam: last_exam = s['date']
    return last_exam

def skip_to_working_day(curr_date, min_working_days):
    target = curr_date; working_counted = 0
    while working_counted < min_working_days:
        target += timedelta(days=1)
        if target.weekday() < 5 and not is_holiday(target.strftime("%Y-%m-%d")): working_counted += 1
    return target

MIN_WORKING_DAYS_BETWEEN_EXAMS = 5

def get_room_id_by_name(ten_phong):
    ten_phong_clean = ten_phong.split(" (")[0].strip()
    df = run_query("SELECT id FROM rooms WHERE name = ?", (ten_phong_clean,))
    if not df.empty: return int(df.iloc[0]['id'])
    return None


# ==============================================================================
# GIAO DIỆN CHÍNH
# ==============================================================================
def render_m2_xeplich():
    render_m2()


def render_m2():
    try: execute_query("ALTER TABLE schedules ADD COLUMN session_type TEXT")
    except: pass
    try: execute_query("ALTER TABLE schedules ADD COLUMN is_changed INTEGER DEFAULT 0")
    except: pass
    execute_query('''CREATE TABLE IF NOT EXISTS holidays (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT UNIQUE NOT NULL, description TEXT)''')
    try:
        df_check = run_query("PRAGMA table_info(holidays)")
        col_names = df_check['name'].tolist() if not df_check.empty else []
        if 'description' not in col_names: execute_query("ALTER TABLE holidays ADD COLUMN description TEXT")
    except: pass

    st.markdown('<div class="header-box"><h1>📅 MÔ-ĐUN 2: XẾP LỊCH HUẤN LUYỆN</h1><p>Điều hành thông minh không gian và thời gian đào tạo</p></div>', unsafe_allow_html=True)

    che_do = st.radio("⚙️ CHỌN TÍNH NĂNG:", ["🛠️ Xếp lịch Thủ công", "🚀 Xếp lịch Tự động", "📋 Xem & Xuất Lịch", "🗑️ Quản lý & Hủy Lịch", "🏖️ Cấu hình Ngày nghỉ"], horizontal=True)
    st.markdown("---")

    df_classes = run_query("SELECT id, name, student_count FROM classes")
    df_rooms = run_query("SELECT id, name, capacity FROM rooms")
    df_programs = run_query("SELECT id, name FROM programs")
    ds_lop = [f"{r['name']} (QS: {r['student_count']})" for _, r in df_classes.iterrows()] if not df_classes.empty else []
    ds_phong = [f"{r['name']} (Sức chứa: {r['capacity']})" for _, r in df_rooms.iterrows()] if not df_rooms.empty else []
    dict_programs = dict(zip(df_programs['name'], df_programs['id'])) if not df_programs.empty else {}

    if che_do == "🛠️ Xếp lịch Thủ công":
        render_thu_cong(df_classes, ds_lop, df_rooms, ds_phong, dict_programs)
    elif che_do == "🚀 Xếp lịch Tự động":
        render_tu_dong(df_classes, ds_lop, df_rooms, ds_phong, dict_programs)
    elif che_do == "📋 Xem & Xuất Lịch":
        render_xem_xuat_lich()
    elif che_do == "🗑️ Quản lý & Hủy Lịch":
        render_huy_lich(df_classes, ds_lop)
    else:
        render_ngay_nghi()


# ==============================================================================
# TÍNH NĂNG 5: CẤU HÌNH NGÀY NGHỈ LỄ (GIỮ NGUYÊN)
# ==============================================================================
def _insert_holiday(date_str, description):
    import sqlite3
    from database import get_db_path
    try:
        conn = sqlite3.connect(get_db_path())
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS holidays (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT UNIQUE NOT NULL, description TEXT)''')
        try: c.execute("ALTER TABLE holidays ADD COLUMN description TEXT")
        except: pass
        c.execute("INSERT INTO holidays (date, description) VALUES (?, ?)", (date_str, description))
        conn.commit(); conn.close(); return True, "OK"
    except sqlite3.IntegrityError: return False, "Ngày này đã tồn tại trong danh sách nghỉ!"
    except Exception as e: return False, str(e)

def _delete_holiday(date_str):
    import sqlite3
    from database import get_db_path
    try:
        conn = sqlite3.connect(get_db_path())
        c = conn.cursor()
        c.execute("DELETE FROM holidays WHERE date = ?", (date_str,))
        conn.commit(); conn.close(); return True, "OK"
    except Exception as e: return False, str(e)

def render_ngay_nghi():
    st.subheader("🏖️ Cấu hình Ngày nghỉ lễ")
    st.info("💡 Hệ thống mặc định KHÔNG xếp lịch vào Thứ 7, Chủ Nhật và các ngày sinh hoạt chung. Tại đây, khai báo thêm các ngày Lễ trong năm (Tết, 30/4...).")
    if 'hol_success' not in st.session_state: st.session_state.hol_success = None
    if st.session_state.hol_success is not None:
        msg_type, msg_text = st.session_state.hol_success
        if msg_type == "success": st.success(msg_text)
        elif msg_type == "error": st.error(msg_text)
        elif msg_type == "warning": st.warning(msg_text)
        st.session_state.hol_success = None
    col1, col2 = st.columns([1, 2], gap="large")
    with col1:
        st.markdown("**➕ Thêm Ngày nghỉ mới**")
        ngay_nghi = st.date_input("Chọn ngày:", format="DD/MM/YYYY", key="hol_input_date")
        ly_do = st.text_input("Lý do / Tên ngày lễ:", placeholder="VD: Giải phóng miền Nam, Quốc khánh...", key="hol_input_reason")
        if st.button("💾 Lưu ngày nghỉ", type="primary", use_container_width=True):
            if not ly_do or ly_do.strip() == "": st.session_state.hol_success = ("warning", "⚠️ Vui lòng nhập lý do nghỉ!")
            else:
                date_str = ngay_nghi.strftime("%Y-%m-%d")
                ok, msg = _insert_holiday(date_str, ly_do.strip())
                if ok: st.session_state.hol_success = ("success", f"✅ Đã lưu ngày nghỉ {ngay_nghi.strftime('%d/%m/%Y')} - {ly_do.strip()}")
                else: st.session_state.hol_success = ("error", f"🚨 {msg}")
            try: st.rerun()
            except AttributeError: st.experimental_rerun()
    with col2:
        st.markdown("**📋 Danh sách Ngày nghỉ hệ thống đang chặn:**")
        df_holidays = run_query("SELECT date, description FROM holidays ORDER BY date ASC")
        if not df_holidays.empty:
            df_holidays['Thứ'] = pd.to_datetime(df_holidays['date']).dt.dayofweek.map({0:"Thứ Hai",1:"Thứ Ba",2:"Thứ Tư",3:"Thứ Năm",4:"Thứ Sáu",5:"Thứ Bảy",6:"CN"})
            df_holidays['Ngày'] = pd.to_datetime(df_holidays['date']).dt.strftime('%d/%m/%Y')
            df_show = df_holidays[['Ngày','Thứ','description']].rename(columns={'description':'Lý do'})
            df_show.index = range(1, len(df_show) + 1); df_show.index.name = 'STT'
            st.dataframe(df_show, use_container_width=True)
            st.markdown("---"); st.markdown("**🗑️ Xóa ngày nghỉ (nếu cần xếp lịch lại):**")
            ds_xoa = ["(Chọn ngày cần xóa)"] + [f"{row['Ngày']} - {row['Thứ']} - {row['Lý do']}" for _, row in df_show.iterrows()]
            chon_xoa = st.selectbox("Chọn ngày:", ds_xoa, key="hol_del_sel", label_visibility="collapsed")
            if st.button("🗑️ Xóa ngày nghỉ đã chọn", use_container_width=True):
                if chon_xoa == "(Chọn ngày cần xóa)": st.session_state.hol_success = ("warning", "⚠️ Vui lòng chọn một ngày để xóa.")
                else:
                    ngay_str_xoa = chon_xoa.split(" - ")[0].strip()
                    date_del = pd.to_datetime(ngay_str_xoa, format='%d/%m/%Y').strftime('%Y-%m-%d')
                    ok, msg = _delete_holiday(date_del)
                    if ok: st.session_state.hol_success = ("success", f"✅ Đã xóa ngày nghỉ {ngay_str_xoa}!")
                    else: st.session_state.hol_success = ("error", f"❌ Lỗi: {msg}")
                try: st.rerun()
                except AttributeError: st.experimental_rerun()
        else:
            st.info("📭 Chưa có cấu hình nghỉ lễ nào. Hệ thống chỉ đang chặn Thứ 7, Chủ Nhật.")


# ==============================================================================
# TÍNH NĂNG 4: QUẢN LÝ & HỦY LỊCH (GIỮ NGUYÊN)
# ==============================================================================
def render_huy_lich(df_classes, ds_lop):
    st.subheader("🗑️ Quản lý & Hủy Lịch Đã Xếp")
    if not ds_lop: st.warning("⚠️ Hệ thống chưa có dữ liệu Lớp học!"); return
    lop_chon = st.selectbox("📌 1. Chọn Lớp học cần thao tác:", ds_lop, key="del_lop")
    class_id = int(df_classes[df_classes['name'] == lop_chon.split(" (")[0]]['id'].values[0])
    df_all_sched = run_query("SELECT id FROM schedules WHERE class_id = ?", (class_id,))
    if df_all_sched.empty: st.info(f"💡 Lớp {lop_chon} hiện tại là lớp trống, chưa có lịch huấn luyện nào."); return
    st.markdown("---")
    tab_mon, tab_buoi, tab_all = st.tabs(["🧹 Xóa theo Học phần", "✂️ Xóa từng buổi lẻ", "💣 Xóa TRẮNG toàn bộ"])
    with tab_mon:
        query_modules = """SELECT DISTINCT m.id, m.code || ' - ' || m.name as hienthi FROM schedules s JOIN topics t ON s.topic_id = t.id JOIN modules m ON t.module_id = m.id WHERE s.class_id = ?"""
        df_mod = run_query(query_modules, (class_id,))
        if not df_mod.empty:
            dict_mod = dict(zip(df_mod['hienthi'], df_mod['id']))
            mod_chon = st.selectbox("Chọn Môn học cần hủy lịch:", list(dict_mod.keys()), key="del_mod")
            if st.button("🗑️ Xóa sạch lịch của Môn này", type="primary"):
                execute_query("DELETE FROM schedules WHERE class_id = ? AND topic_id IN (SELECT id FROM topics WHERE module_id = ?)", (class_id, dict_mod[mod_chon]))
                st.success(f"✅ Đã hủy toàn bộ lịch của môn {mod_chon}!"); safe_rerun()
        else: st.info("💡 Lớp này chưa có lịch môn học nào.")
    with tab_buoi:
        query_details = """SELECT s.id, s.training_date, s.shift, IFNULL(t.name, 'Tự học') as topic_name, IFNULL(s.session_type, 'Lý thuyết') as session_type FROM schedules s LEFT JOIN topics t ON s.topic_id = t.id WHERE s.class_id = ? ORDER BY s.training_date ASC, s.shift ASC"""
        df_det = run_query(query_details, (class_id,))
        if not df_det.empty:
            df_det['HienThi'] = pd.to_datetime(df_det['training_date']).dt.strftime('%d/%m/%Y') + " | " + df_det['shift'] + " | " + df_det['topic_name'] + " (" + df_det['session_type'] + ")"
            dict_det = dict(zip(df_det['HienThi'], df_det['id']))
            buoi_chon = st.multiselect("Nhấp vào đây để chọn các buổi cần xóa:", list(dict_det.keys()), key="del_buoi")
            if st.button("✂️ Xóa các buổi đã chọn", type="primary"):
                if buoi_chon:
                    for b in buoi_chon: execute_query("DELETE FROM schedules WHERE id = ?", (dict_det[b],))
                    st.success(f"✅ Đã xóa thành công {len(buoi_chon)} buổi học!"); safe_rerun()
                else: st.warning("⚠️ Vui lòng chọn ít nhất 1 buổi để xóa.")
    with tab_all:
        st.error("⚠️ Hành động này sẽ dọn sạch toàn bộ Thời khóa biểu của Lớp (kể cả tự học).")
        xac_nhan = st.checkbox("Tôi hiểu và chắc chắn muốn xóa trắng lịch của lớp này.", key="del_check")
        if st.button("💣 XÓA TOÀN BỘ LỊCH CỦA LỚP", type="primary", disabled=not xac_nhan):
            execute_query("DELETE FROM schedules WHERE class_id = ?", (class_id,)); st.success("✅ Đã dọn sạch toàn bộ lịch!"); safe_rerun()


# ==============================================================================
# TÍNH NĂNG 3: XEM & XUẤT LỊCH (ĐÃ TÍCH HỢP TÌM KIẾM)
# ==============================================================================
def render_xem_xuat_lich():
    st.subheader("📋 Bảng Thời Khóa Biểu (Dạng Ma Trận)")

    # ── TÌM KIẾM ──────────────────────────────────────────────────────────────
    _render_search_m2()
    st.markdown("---")

    df_he = run_query("SELECT id, name FROM student_systems")
    df_lop = run_query("SELECT id, name, system_id FROM classes")
    df_hp = run_query("SELECT id, name FROM modules")

    st.markdown("**🔍 BỘ LỌC XUẤT FILE:**")
    col1, col2, col3 = st.columns(3)
    with col1:
        he_options = ["Tất cả các Hệ"] + (df_he['name'].tolist() if not df_he.empty else [])
        he_chon = st.selectbox("1. Chọn Hệ:", he_options, key="exp_he")
    with col2:
        if he_chon != "Tất cả các Hệ" and not df_he.empty:
            he_id = df_he[df_he['name'] == he_chon]['id'].values[0]
            lop_filtered = df_lop[df_lop['system_id'] == he_id]['name'].tolist()
        else: lop_filtered = df_lop['name'].tolist() if not df_lop.empty else []
        lop_chon = st.selectbox("2. Chọn Lớp:", ["Tất cả các Lớp"] + lop_filtered, key="exp_lop")
    with col3:
        hp_options = ["Tất cả các Môn học"] + (df_hp['name'].tolist() if not df_hp.empty else [])
        hp_chon = st.selectbox("3. Chọn Môn học:", hp_options, key="exp_mod")

    st.markdown("---")
    base_query = """SELECT c.name as 'Lop', s.training_date as 'Ngay', s.shift as 'Tiet',
        IFNULL(t.code, 'Tự học') as 'NoiDung', IFNULL(s.location, '') as 'Phong',
        IFNULL(s.session_type, 'Lý thuyết') as 'HinhThuc', IFNULL(s.is_changed, 0) as 'IsChanged'
        FROM schedules s LEFT JOIN classes c ON s.class_id = c.id
        LEFT JOIN student_systems ss ON c.system_id = ss.id
        LEFT JOIN topics t ON s.topic_id = t.id LEFT JOIN modules m ON t.module_id = m.id WHERE 1=1"""
    params = []
    if he_chon != "Tất cả các Hệ": base_query += " AND ss.name = ?"; params.append(he_chon)
    if lop_chon != "Tất cả các Lớp": base_query += " AND c.name = ?"; params.append(lop_chon)
    if hp_chon != "Tất cả các Môn học": base_query += " AND m.name = ?"; params.append(hp_chon)
    base_query += " ORDER BY s.training_date ASC, s.shift ASC"
    df_lich = run_query(base_query, tuple(params))
    if df_lich.empty: st.info("💡 Không tìm thấy dữ liệu lịch huấn luyện nào phù hợp với bộ lọc trên."); return

    df_lich['DateObj'] = pd.to_datetime(df_lich['Ngay'])
    min_date = df_lich['DateObj'].min(); max_date = df_lich['DateObj'].max()
    unique_classes = df_lich['Lop'].unique()
    df_hol = run_query("SELECT date, description FROM holidays")
    hol_dict = dict(zip(df_hol['date'], df_hol['description'])) if not df_hol.empty else {}
    dummy_records = []; curr_d = min_date
    while curr_d <= max_date:
        date_str = curr_d.strftime("%Y-%m-%d"); day_of_week = curr_d.weekday(); day = curr_d.day; next_week = curr_d + timedelta(days=7)
        if day_of_week < 5:
            if date_str in hol_dict:
                reason = f"Nghỉ lễ: {hol_dict[date_str]}"
                for c in unique_classes:
                    dummy_records.append({'Lop':c,'Ngay':date_str,'Tiet':"Sáng (Tiết 1-6)",'NoiDung':reason,'Phong':'','HinhThuc':'Nghỉ','IsChanged':0})
                    dummy_records.append({'Lop':c,'Ngay':date_str,'Tiet':"Chiều (Tiết 7-10)",'NoiDung':reason,'Phong':'','HinhThuc':'Nghỉ','IsChanged':0})
            else:
                if day_of_week == 0 and 1 <= day <= 7:
                    for c in unique_classes: dummy_records.append({'Lop':c,'Ngay':date_str,'Tiet':"Sáng (Tiết 1-2)",'NoiDung':"Chào cờ Học viện",'Phong':'','HinhThuc':'Sinh hoạt','IsChanged':0})
                if day_of_week == 3 and 1 <= day <= 7:
                    for c in unique_classes: dummy_records.append({'Lop':c,'Ngay':date_str,'Tiet':"Chiều (Tiết 7-10)",'NoiDung':"Sinh hoạt Đảng / CT-VHTT",'Phong':'','HinhThuc':'Sinh hoạt','IsChanged':0})
                if day_of_week == 2 and 8 <= day <= 14:
                    for c in unique_classes: dummy_records.append({'Lop':c,'Ngay':date_str,'Tiet':"Chiều (Tiết 7-10)",'NoiDung':"Ngày Pháp luật",'Phong':'','HinhThuc':'Sinh hoạt','IsChanged':0})
                if day_of_week == 1 and next_week.month != curr_d.month:
                    for c in unique_classes: dummy_records.append({'Lop':c,'Ngay':date_str,'Tiet':"Chiều (Tiết 9-10)",'NoiDung':"Luyện tập ĐLĐN",'Phong':'Sân tập','HinhThuc':'Sinh hoạt','IsChanged':0})
        curr_d += timedelta(days=1)
    if dummy_records:
        df_dummy = pd.DataFrame(dummy_records); df_dummy['DateObj'] = pd.to_datetime(df_dummy['Ngay'])
        df_lich = pd.concat([df_lich, df_dummy], ignore_index=True)
    days_vn = {0:"Thứ Hai",1:"Thứ Ba",2:"Thứ Tư",3:"Thứ Năm",4:"Thứ Sáu",5:"Thứ Bảy",6:"CN"}
    df_lich['Thứ-Ngày'] = df_lich['DateObj'].dt.dayofweek.map(days_vn) + " " + df_lich['DateObj'].dt.strftime('%d/%m')
    df_lich['_sort_date'] = df_lich['Ngay']
    df_lich['Tiết'] = df_lich['Tiet'].apply(lambda x: re.search(r'Tiết\s+([0-9-]+)', str(x)).group(1) if re.search(r'Tiết\s+([0-9-]+)', str(x)) else x)
    df_lich['_sort_tiet'] = df_lich['Tiết'].apply(lambda x: int(str(x).split('-')[0]) if str(x).replace('-','').isdigit() else 99)
    def format_cell(row):
        noidung, phong, hinhthuc, is_changed = row['NoiDung'], row['Phong'], row['HinhThuc'], row['IsChanged']
        if hinhthuc == 'Nghỉ': return f"🛑 {noidung}"
        if hinhthuc == 'Sinh hoạt': return f"🚩 {noidung}\n{phong}" if phong else f"🚩 {noidung}"
        prefix = ""
        if is_changed == 1: prefix = "🔄 "
        if "thi" in str(hinhthuc).lower() or "kiểm tra" in str(hinhthuc).lower(): prefix += "*(KT)* "
        if noidung == 'Tự học': return f"{prefix}Tự học"
        return f"{prefix}{noidung}\n{phong}" if phong else f"{prefix}{noidung}"
    df_lich['CellData'] = df_lich.apply(format_cell, axis=1)
    df_lich = df_lich.sort_values(['_sort_date','_sort_tiet'], ascending=[True,True])
    thu_ngay_ordered = list(dict.fromkeys(df_lich['Thứ-Ngày'].tolist()))
    tiet_ordered = list(dict.fromkeys(df_lich['Tiết'].tolist()))
    df_lich['Thứ-Ngày'] = pd.Categorical(df_lich['Thứ-Ngày'], categories=thu_ngay_ordered, ordered=True)
    df_lich['Tiết'] = pd.Categorical(df_lich['Tiết'], categories=tiet_ordered, ordered=True)
    df_pivot = df_lich.pivot_table(index=['Thứ-Ngày','Tiết'], columns='Lop', values='CellData', aggfunc=lambda x: '\n---\n'.join(x), observed=False).fillna("")
    df_pivot = df_pivot.sort_index(level=[0,1])
    st.dataframe(df_pivot, use_container_width=True, height=min(len(df_pivot)*40+50, 800))
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df_pivot.to_excel(writer, sheet_name='Lich_Huan_Luyen')
        workbook = writer.book; worksheet = writer.sheets['Lich_Huan_Luyen']
        wrap_format = workbook.add_format({'text_wrap':True,'valign':'vcenter','align':'center','border':1})
        header_format = workbook.add_format({'bold':True,'text_wrap':True,'valign':'vcenter','align':'center','bg_color':'#D9D9D9','border':1})
        worksheet.set_column(0,0,15,wrap_format); worksheet.set_column(1,1,10,wrap_format); worksheet.set_column(2,len(df_pivot.columns)+1,20,wrap_format)
        for col_num, value in enumerate(df_pivot.columns.values): worksheet.write(0,col_num+2,value,header_format)
    st.download_button(label="📥 TẢI XUỐNG LỊCH (EXCEL)", data=output.getvalue(), file_name=f"Lich_Huan_Luyen_{datetime.now().strftime('%Y%m%d')}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")


# ==============================================================================
# CHẾ ĐỘ 1: THỦ CÔNG (GIỮ NGUYÊN)
# ==============================================================================
def render_thu_cong(df_classes, ds_lop, df_rooms, ds_phong, dict_programs):
    st.subheader("🛠️ Chế độ Xếp lịch Thủ công")
    st.markdown("**1. Lựa chọn Thông tin gốc (Theo trình tự)**")
    if not ds_lop or not dict_programs: st.warning("⚠️ Hệ thống chưa có dữ liệu Lớp hoặc Chương trình!"); return
    c_loc1, c_loc2 = st.columns(2)
    with c_loc1: lop_chon = st.selectbox("1. Chọn Lớp học:", ds_lop, key="man_lop")
    with c_loc2: prog_chon = st.selectbox("2. Chọn Chương trình:", list(dict_programs.keys()), key="man_prog")
    class_id = int(df_classes[df_classes['name'] == lop_chon.split(" (")[0]]['id'].values[0])
    prog_id = dict_programs.get(prog_chon, 0)
    c_loc3, c_loc4 = st.columns(2)
    df_modules = run_query("SELECT id, code || ' - ' || name as hienthi FROM modules WHERE program_id = ?", (prog_id,))
    dict_modules = dict(zip(df_modules['hienthi'], df_modules['id'])) if not df_modules.empty else {}
    with c_loc3: hp_chon = st.selectbox("3. Chọn Học phần (Môn học):", list(dict_modules.keys()) if dict_modules else ["(Không có Môn học nào)"], key="man_mod")
    module_id = dict_modules.get(hp_chon, 0)
    df_topics = run_query("""SELECT t.id, t.code || ' - ' || t.name || CASE WHEN (SELECT count(*) FROM schedules s WHERE s.class_id = ? AND s.topic_id = t.id) > 0 THEN ' ✅(Đã xếp)' ELSE '' END as hienthi FROM topics t WHERE t.module_id = ? ORDER BY t.id ASC""", (class_id, module_id))
    dict_topics = dict(zip(df_topics['hienthi'], df_topics['id'])) if not df_topics.empty else {}
    with c_loc4: cd_chon = st.selectbox("4. Chọn Chuyên đề:", list(dict_topics.keys()) if dict_topics else ["(Không có dữ liệu)"], key="man_top")
    st.markdown("---"); st.markdown("**2. Thông số thời gian & địa điểm**")
    c1, c2, c3 = st.columns(3)
    with c1: hinh_thuc = st.radio("Hình thức:", [HT_LY_THUYET, HT_THAO_LUAN, HT_THI, HT_TU_HOC], horizontal=False, key="man_type")
    with c2:
        ngay_hoc = st.date_input("Ngày học:", format="DD/MM/YYYY", key="man_date")
        ca_hoc = st.selectbox("Chọn Ca học (Cụ thể từng Tiết):", ["Sáng (Tiết 1-2)","Sáng (Tiết 3-4)","Sáng (Tiết 5-6)","Sáng (Tiết 1-4)","Sáng (Tiết 3-6)","Sáng (Tiết 2-6)","Sáng (Tiết 1-6)","Sáng (Tiết 4-6)","Chiều (Tiết 7-8)","Chiều (Tiết 9-10)","Chiều (Tiết 7-9)","Chiều (Tiết 8-10)","Chiều (Tiết 7-10)"], key="man_shift")
    with c3:
        phong_chinh = st.selectbox("Giảng đường chính:", ds_phong if ds_phong else ["(Trống)"], key="man_room")
        so_tiet = len(get_periods_from_string(ca_hoc)); st.info(f"💡 Nhận diện: **{so_tiet} tiết**")
    is_changed = st.checkbox("⚠️ Đánh dấu đây là Lịch điều chỉnh / Học bù", key="man_change")
    if st.button("🚀 Ghi Lịch (Thủ công)", type="primary"):
        if "Không có dữ liệu" in cd_chon or "Không có" in hp_chon: st.warning("⚠️ Không có chuyên đề hợp lệ để xếp!"); return
        if ngay_hoc.weekday() >= 5: st.error("🚨 Không thể xếp lịch vào Thứ 7 hoặc Chủ Nhật!"); return
        ngay_str = ngay_hoc.strftime("%Y-%m-%d")
        if is_holiday(ngay_str):
            df_hol = run_query("SELECT description FROM holidays WHERE date = ?", (ngay_str,))
            ly_do_le = df_hol.iloc[0]['description'] if not df_hol.empty else "Không rõ"
            st.error(f"🚨 Ngày {ngay_hoc.strftime('%d/%m/%Y')} là ngày nghỉ: {ly_do_le}. Không được phép xếp lịch!"); return
        topic_id = dict_topics[cd_chon]; qs = int(lop_chon.split("QS: ")[1].replace(")", "")); phong_chot = [phong_chinh.split(" (")[0]]
        if "Tách" in hinh_thuc:
            p2 = get_phong_phu(ngay_str, ca_hoc, qs // 2, phong_chinh)
            if not p2: st.error("Không tìm thấy phòng phụ đủ sức chứa!"); return
            phong_chot.append(p2)
        hop_le, msg = kiem_tra_rang_buoc(ngay_str, ca_hoc, class_id, phong_chot, module_id=module_id)
        if not hop_le: st.error(f"🚨 Ràng buộc: {msg}"); return
        room_id_chinh = get_room_id_by_name(phong_chinh)
        execute_query("INSERT INTO schedules (class_id, topic_id, training_date, shift, periods, lesson_count, location, room_id, session_type, is_changed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (class_id, topic_id, ngay_str, ca_hoc, so_tiet, so_tiet, " + ".join(phong_chot), room_id_chinh, hinh_thuc, 1 if is_changed else 0))
        st.success("✅ Đã xếp lịch thành công!"); safe_rerun()


# ==============================================================================
# CHẾ ĐỘ 2: AUTO-SCHEDULE (GIỮ NGUYÊN)
# ==============================================================================
def render_tu_dong(df_classes, ds_lop, df_rooms, ds_phong, dict_programs):
    st.subheader("🚀 Máy Trạm Xếp Lịch Tự Động")
    if not ds_lop or not dict_programs: st.warning("⚠️ Hệ thống chưa có dữ liệu Lớp hoặc Chương trình!"); return
    st.markdown("**1. Lựa chọn Thông tin gốc**")
    c_loc1, c_loc2, c_loc3 = st.columns(3)
    with c_loc1: lop_chon = st.selectbox("1. Chọn Lớp học:", ds_lop, key="auto_lop")
    with c_loc2: prog_chon = st.selectbox("2. Chọn Chương trình:", list(dict_programs.keys()), key="auto_prog")
    class_id = int(df_classes[df_classes['name'] == lop_chon.split(" (")[0]]['id'].values[0])
    prog_id = dict_programs.get(prog_chon, 0)
    df_modules = run_query("""SELECT m.id, m.code || ' - ' || m.name as hienthi FROM modules m WHERE m.program_id = ? AND EXISTS (SELECT 1 FROM topics t WHERE t.module_id = m.id AND NOT EXISTS (SELECT 1 FROM schedules s WHERE s.class_id = ? AND s.topic_id = t.id))""", (prog_id, class_id))
    dict_modules = dict(zip(df_modules['hienthi'], df_modules['id'])) if not df_modules.empty else {}
    with c_loc3: hp_chon = st.selectbox("3. Chọn Môn học (Chưa xếp lịch):", list(dict_modules.keys()) if dict_modules else ["(Đã xếp hết các môn)"], key="auto_mod")
    module_id = dict_modules.get(hp_chon, 0)
    df_topics = run_query("""SELECT id, code, name, lesson_count FROM topics WHERE module_id = ? AND id NOT IN (SELECT topic_id FROM schedules WHERE class_id = ? AND topic_id IS NOT NULL) ORDER BY CASE WHEN lower(name) LIKE '%thi%' OR lower(name) LIKE '%kiểm tra%' THEN 1 ELSE 0 END ASC, id ASC""", (module_id, class_id))
    if not df_topics.empty:
        with st.expander(f"👀 Xem trước {len(df_topics)} Bài học sẽ tự động xếp:"): st.dataframe(df_topics.rename(columns={'code':'Mã','name':'Nội dung','lesson_count':'Số tiết'}), hide_index=True, use_container_width=True)
    st.markdown("---")
    c1, c2, c3 = st.columns(3)
    with c1: phong_chinh = st.selectbox("Giảng đường ưu tiên:", ds_phong if ds_phong else ["(Trống)"], key="auto_room")
    with c2: ngay_bd = st.date_input("Dự kiến Bắt đầu từ:", format="DD/MM/YYYY", key="auto_date")
    with c3: ca_uu_tien = st.selectbox("Tùy biến Ca học:", ["Học cả Sáng & Chiều","Chỉ học Sáng","Chỉ học Chiều"], key="auto_shift")
    if st.button("⚙️ CHẠY THUẬT TOÁN (Chuẩn tuần tự & Lấp chỗ trống)", type="primary", use_container_width=True):
        if "Đã xếp hết" in hp_chon: st.error("⚠️ Không có môn học hợp lệ!"); return
        qs = int(lop_chon.split("QS: ")[1].replace(")", ""))
        ca_list = ["Sáng"] if ca_uu_tien == "Chỉ học Sáng" else (["Chiều"] if ca_uu_tien == "Chỉ học Chiều" else ["Sáng","Chiều"])
        curr_date = ngay_bd; preview_schedules = []; last_used_date = None; last_used_end_period = -1
        ngay_gioi_han = ngay_bd + timedelta(days=MAX_SCHEDULE_DAYS); da_vuot_gioi_han = False
        total_topics = len(df_topics); progress_bar = st.progress(0, text="Đang khởi tạo thuật toán...")
        for topic_idx, (_, topic) in enumerate(df_topics.iterrows()):
            if da_vuot_gioi_han: break
            t_id = topic['id']; t_name = topic['name']; t_lessons = topic['lesson_count']
            hinh_thuc = HT_LY_THUYET; delay = 0; is_exam = False
            if any(k in t_name.lower() for k in ["thảo luận","xemina","tập bài","thực hành"]): hinh_thuc = HT_THAO_LUAN; delay = 4
            elif any(k in t_name.lower() for k in ["thi","kiểm tra"]): hinh_thuc = HT_THI; delay = 8; is_exam = True
            if delay > 0: curr_date = (last_used_date if last_used_date else curr_date) + timedelta(days=delay); last_used_end_period = -1
            if is_exam:
                last_exam_date = get_last_exam_date_for_class(class_id, preview_schedules)
                if last_exam_date is not None:
                    curr_date_str = curr_date.strftime("%Y-%m-%d")
                    working_gap = count_working_days_between(last_exam_date, curr_date_str)
                    if working_gap < MIN_WORKING_DAYS_BETWEEN_EXAMS:
                        last_exam_dt = datetime.strptime(last_exam_date, "%Y-%m-%d").date()
                        curr_date = skip_to_working_day(last_exam_dt, MIN_WORKING_DAYS_BETWEEN_EXAMS); last_used_end_period = -1
            remaining_lessons = t_lessons
            progress_bar.progress((topic_idx)/total_topics, text=f"Đang xếp: {t_name} ({topic_idx+1}/{total_topics})...")
            while remaining_lessons > 0:
                if curr_date > ngay_gioi_han: da_vuot_gioi_han = True; break
                found_slot = False
                while not found_slot:
                    if curr_date > ngay_gioi_han: da_vuot_gioi_han = True; break
                    ngay_str = curr_date.strftime("%Y-%m-%d")
                    if curr_date.weekday() >= 5 or is_holiday(ngay_str): curr_date += timedelta(days=1); last_used_end_period = -1; continue
                    if count_module_topics_in_week(ngay_str, class_id, module_id, preview_schedules) >= 3:
                        days_ahead = 7 - curr_date.weekday(); curr_date += timedelta(days=days_ahead); last_used_end_period = -1; continue
                    if is_exam:
                        phong_chinh_name = phong_chinh.split(" (")[0].strip()
                        hl_on, msg_on = kiem_tra_rang_buoc(ngay_str, "Sáng (Tiết 1-2)", class_id, [phong_chinh_name], preview_schedules, module_id=module_id)
                        phong_thi_1, phong_thi_2 = None, None
                        if hl_on: phong_thi_1, phong_thi_2 = find_exam_room_pair(ngay_str, "Sáng (Tiết 3-6)", qs // 2, phong_chinh, preview_schedules)
                        if phong_thi_1 is None or phong_thi_2 is None: hl_on = False
                        hl_thi = False
                        if hl_on: hl_thi, _ = kiem_tra_rang_buoc(ngay_str, "Sáng (Tiết 3-6)", class_id, [phong_thi_1, phong_thi_2], preview_schedules, module_id=module_id)
                        if hl_on and hl_thi:
                            preview_schedules.append({'class_id':class_id,'topic_id':t_id,'module_id':module_id,'topic_name':f"Ôn thi: {t_name}",'date':ngay_str,'shift':"Sáng (Tiết 1-2)",'rooms':phong_chinh_name,'type':HT_LY_THUYET,'lessons':2,'is_exam':False})
                            preview_schedules.append({'class_id':class_id,'topic_id':t_id,'module_id':module_id,'topic_name':t_name,'date':ngay_str,'shift':"Sáng (Tiết 3-6)",'rooms':f"{phong_thi_1} + {phong_thi_2}",'type':hinh_thuc,'lessons':4,'is_exam':True})
                            remaining_lessons = 0; found_slot = True; last_used_date = curr_date; last_used_end_period = 6
                        else: curr_date += timedelta(days=1); last_used_end_period = -1
                        continue
                    for ca in ca_list:
                        if remaining_lessons <= 0: break
                        tiet_xep = min(remaining_lessons, 6 if ca == "Sáng" else 4)
                        blocks = MORNING_BLOCKS.get(tiet_xep, [f"Sáng (Tiết 1-{tiet_xep})"]).copy() if ca == "Sáng" else AFTERNOON_BLOCKS.get(tiet_xep, [f"Chiều (Tiết 7-{6+tiet_xep})"]).copy()
                        for block in blocks:
                            block_periods = get_periods_from_string(block)
                            if last_used_date and curr_date == last_used_date and min(block_periods) <= last_used_end_period: continue
                            phong_chot = [phong_chinh.split(" (")[0].strip()]
                            if "Tách" in hinh_thuc:
                                p2 = get_phong_phu(ngay_str, block, qs // 2, phong_chinh, preview_schedules)
                                if not p2: continue
                                phong_chot.append(p2)
                            hop_le, _ = kiem_tra_rang_buoc(ngay_str, block, class_id, phong_chot, preview_schedules, module_id=module_id)
                            if hop_le:
                                preview_schedules.append({'class_id':class_id,'topic_id':t_id,'module_id':module_id,'topic_name':t_name,'date':ngay_str,'shift':block,'rooms':" + ".join(phong_chot),'type':hinh_thuc,'lessons':tiet_xep,'is_exam':is_exam})
                                remaining_lessons -= tiet_xep; found_slot = True; last_used_date = curr_date; last_used_end_period = max(block_periods)
                                if (ca == "Sáng" and "Tiết 1-4" in block and count_tu_hoc_in_week(ngay_str, class_id, preview_schedules) < 2):
                                    hl_th, _ = kiem_tra_rang_buoc(ngay_str, "Sáng (Tiết 5-6)", class_id, phong_chot, preview_schedules)
                                    if hl_th:
                                        preview_schedules.append({'class_id':class_id,'topic_id':None,'module_id':None,'topic_name':"Tự học",'date':ngay_str,'shift':"Sáng (Tiết 5-6)",'rooms':" + ".join(phong_chot),'type':HT_TU_HOC,'lessons':2,'is_exam':False})
                                        last_used_end_period = 6
                                break
                        if found_slot: break
                    if not found_slot and not da_vuot_gioi_han: curr_date += timedelta(days=1); last_used_end_period = -1
        progress_bar.progress(1.0, text="✅ Hoàn thành!")
        if da_vuot_gioi_han: st.warning(f"⚠️ Thuật toán đã đạt giới hạn an toàn ({MAX_SCHEDULE_DAYS} ngày). Một số chuyên đề có thể chưa được xếp.")
        st.session_state['auto_preview'] = preview_schedules
        if preview_schedules: st.success(f"🎉 Thuật toán hoàn thành! Đã xếp {len(preview_schedules)} buổi học.")
        else: st.warning("⚠️ Không xếp được buổi nào. Kiểm tra lại phòng học, ngày bắt đầu và ràng buộc.")
    if 'auto_preview' in st.session_state and len(st.session_state['auto_preview']) > 0:
        st.markdown("### 🔍 BẢN NHÁP LỊCH TỰ ĐỘNG")
        df_preview = pd.DataFrame(st.session_state['auto_preview'])
        df_preview_display = df_preview[['date','shift','topic_name','type','lessons','rooms']].rename(columns={'date':'Ngày','shift':'Ca','topic_name':'Chuyên đề','type':'Hình thức','lessons':'Số tiết','rooms':'Giảng đường'})
        st.dataframe(df_preview_display, use_container_width=True, hide_index=True)
        col_save, col_cancel = st.columns(2)
        with col_save:
            if st.button("💾 LƯU LỊCH CHÍNH THỨC", type="primary", use_container_width=True):
                for s in st.session_state['auto_preview']:
                    ten_phong_dau = s['rooms'].split("+")[0].strip()
                    room_id = get_room_id_by_name(ten_phong_dau)
                    execute_query("INSERT INTO schedules (class_id, topic_id, training_date, shift, periods, lesson_count, location, room_id, session_type, is_changed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)", (s['class_id'],s['topic_id'],s['date'],s['shift'],s['lessons'],s['lessons'],s['rooms'],room_id,s['type']))
                del st.session_state['auto_preview']; st.success("✅ Đã ghi lịch vào Hệ thống!"); safe_rerun()
        with col_cancel:
            if st.button("❌ HỦY BẢN NHÁP", use_container_width=True):
                del st.session_state['auto_preview']; st.info("Đã hủy bản nháp."); safe_rerun()
