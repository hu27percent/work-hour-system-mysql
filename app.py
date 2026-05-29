import streamlit as st
import pandas as pd
Client = object  # 兼容原有的类型声明
from st_aggrid import AgGrid, GridOptionsBuilder, DataReturnMode, GridUpdateMode, JsCode
from datetime import datetime, date, timedelta

# --- MySQL 数据库连接配置与 Supabase API 兼容适配器 ---
import pymysql
from decimal import Decimal

def get_db_connection():
    """获取 MySQL 数据库连接"""
    try:
        # 优先使用 secrets.toml 中的 mysql 配置
        db_config = st.secrets.get("mysql", {})
        return pymysql.connect(
            host=db_config.get("host", "my3909246.xincache1.cn"),
            port=int(db_config.get("port", 3306)),
            user=db_config.get("user", "my3909246"),
            password=db_config.get("password", "e5M5q2u3"),
            database=db_config.get("database", "my3909246"),
            charset="utf8",
            connect_timeout=10,
            cursorclass=pymysql.cursors.DictCursor
        )
    except Exception as e:
        st.error(f"数据库连接失败: {e}")
        return None

_table_columns_cache = {}

class MySQLQueryBuilder:
    def __init__(self, table_name, db_conn_func):
        self.table_name = table_name
        self.db_conn_func = db_conn_func
        self.query_type = 'select'  # select, insert, update, delete
        self.select_cols = '*'
        self.insert_data = None
        self.update_data = None
        self.wheres = []
        self.params = {}
        self.order_by = None
        self.limit_num = None
        self.param_counter = 0

    def select(self, cols='*'):
        self.query_type = 'select'
        self.select_cols = cols
        return self

    def insert(self, data):
        self.query_type = 'insert'
        self.insert_data = data
        return self

    def update(self, data):
        self.query_type = 'update'
        self.update_data = data
        return self

    def delete(self):
        self.query_type = 'delete'
        return self

    def _next_param(self, val):
        self.param_counter += 1
        name = f"p_{self.param_counter}"
        self.params[name] = val
        return f"%({name})s"

    def eq(self, col, val):
        param_placeholder = self._next_param(val)
        self.wheres.append(f"`{col}` = {param_placeholder}")
        return self

    def in_(self, col, vals):
        if not vals:
            self.wheres.append("1=0")
            return self
        placeholders = []
        for val in vals:
            placeholders.append(self._next_param(val))
        self.wheres.append(f"`{col}` IN ({', '.join(placeholders)})")
        return self

    def gte(self, col, val):
        param_placeholder = self._next_param(val)
        self.wheres.append(f"`{col}` >= {param_placeholder}")
        return self

    def lte(self, col, val):
        param_placeholder = self._next_param(val)
        self.wheres.append(f"`{col}` <= {param_placeholder}")
        return self

    def order(self, col, desc=True):
        direction = "DESC" if desc else "ASC"
        self.order_by = f"ORDER BY `{col}` {direction}"
        return self

    def limit(self, num):
        self.limit_num = int(num)
        return self

    def execute(self):
        conn = self.db_conn_func()
        if not conn:
            class FakeResponse:
                data = []
            return FakeResponse()

        def _get_table_columns(cursor, tbl):
            if tbl not in _table_columns_cache:
                try:
                    cursor.execute(f"DESCRIBE `{tbl}`")
                    _table_columns_cache[tbl] = set([col['Field'] for col in cursor.fetchall()])
                except Exception:
                    _table_columns_cache[tbl] = set()
            return _table_columns_cache[tbl]

        sql = ""
        data = []
        try:
            with conn.cursor() as cursor:
                if self.query_type == 'select':
                    cols = self.select_cols
                    if cols != '*':
                        cols = ", ".join([f"`{c.strip()}`" for c in cols.split(',')])
                    
                    sql = f"SELECT {cols} FROM `{self.table_name}`"
                    if self.wheres:
                        sql += " WHERE " + " AND ".join(self.wheres)
                    if self.order_by:
                        sql += " " + self.order_by
                    if self.limit_num is not None:
                        sql += f" LIMIT {self.limit_num}"
                    
                    cursor.execute(sql, self.params)
                    raw_data = cursor.fetchall()
                    
                    # 格式化日期/时间/Decimal以兼容前端
                    for row in raw_data:
                        new_row = {}
                        for k, v in row.items():
                            if isinstance(v, datetime):
                                new_row[k] = v.strftime('%Y-%m-%dT%H:%M:%SZ')
                            elif isinstance(v, date):
                                new_row[k] = v.strftime('%Y-%m-%d')
                            elif isinstance(v, Decimal):
                                new_row[k] = float(v)
                            else:
                                new_row[k] = v
                        data.append(new_row)

                elif self.query_type == 'insert':
                    table_cols = _get_table_columns(cursor, self.table_name)
                    now_val = datetime.now()
                    
                    if isinstance(self.insert_data, list):
                        if not self.insert_data:
                            class FakeResponse:
                                data = []
                            return FakeResponse()
                        
                        # 自动补全时间戳
                        for item in self.insert_data:
                            if 'created_at' in table_cols and 'created_at' not in item:
                                item['created_at'] = now_val
                            if 'updated_at' in table_cols and 'updated_at' not in item:
                                item['updated_at'] = now_val
                        
                        keys = list(self.insert_data[0].keys())
                        cols_str = ", ".join([f"`{k}`" for k in keys])
                        vals_str = ", ".join([f"%({k})s" for k in keys])
                        sql = f"INSERT INTO `{self.table_name}` ({cols_str}) VALUES ({vals_str})"
                        cursor.executemany(sql, self.insert_data)
                    else:
                        # 自动补全时间戳
                        if 'created_at' in table_cols and 'created_at' not in self.insert_data:
                            self.insert_data['created_at'] = now_val
                        if 'updated_at' in table_cols and 'updated_at' not in self.insert_data:
                            self.insert_data['updated_at'] = now_val
                            
                        keys = list(self.insert_data.keys())
                        cols_str = ", ".join([f"`{k}`" for k in keys])
                        vals_str = ", ".join([f"%({k})s" for k in keys])
                        sql = f"INSERT INTO `{self.table_name}` ({cols_str}) VALUES ({vals_str})"
                        cursor.execute(sql, self.insert_data)
                    conn.commit()

                elif self.query_type == 'update':
                    table_cols = _get_table_columns(cursor, self.table_name)
                    if 'updated_at' in table_cols and 'updated_at' not in self.update_data:
                        self.update_data['updated_at'] = datetime.now()
                        
                    set_parts = []
                    for k in self.update_data.keys():
                        param_placeholder = self._next_param(self.update_data[k])
                        set_parts.append(f"`{k}` = {param_placeholder}")
                    sql = f"UPDATE `{self.table_name}` SET {', '.join(set_parts)}"
                    if self.wheres:
                        sql += " WHERE " + " AND ".join(self.wheres)
                    cursor.execute(sql, self.params)
                    conn.commit()

                elif self.query_type == 'delete':
                    sql = f"DELETE FROM `{self.table_name}`"
                    if self.wheres:
                        sql += " WHERE " + " AND ".join(self.wheres)
                    cursor.execute(sql, self.params)
                    conn.commit()

            conn.close()
        except Exception as e:
            st.error(f"数据库操作失败: {e}\nSQL: {sql}\n参数: {self.params}")
            if conn:
                conn.close()

        class Response:
            def __init__(self, d):
                self.data = d
        return Response(data)

class MySQLClient:
    def __init__(self, db_conn_func):
        self.db_conn_func = db_conn_func

    def table(self, name):
        return MySQLQueryBuilder(name, self.db_conn_func)

supabase: Client = MySQLClient(get_db_connection)

# 默认选项
DEFAULT_OPTIONS = {
    "work_content": ["全部", "报价", "采购", "硬件设计", "软件设计", "工厂检查", "现场调试"],
    "system_name": ["全部", "涂装室", "干燥炉", "前处理", "冷冻机", "RTO", "VOC"],
    "device_name": ["全部", "控制柜", "动力柜", "燃烧器柜", "操作箱", "端子箱"]
}


def init_supabase_options():
    """初始化Supabase配置选项"""
    # 使用session_state缓存,避免重复初始化
    if 'options_initialized' in st.session_state:
        return
    
    try:
        # 检查是否已有配置数据
        response = supabase.table('config_options').select('id').limit(1).execute()
        if not response.data:
            # 插入默认配置选项
            options_data = []
            for cat, values in DEFAULT_OPTIONS.items():
                for val in values:
                    options_data.append({"category": cat, "value": val})
            if options_data:
                supabase.table('config_options').insert(options_data).execute()
        st.session_state['options_initialized'] = True
    except Exception as e:
        st.error(f"初始化配置选项失败: {e}")


# --- 数据库操作 ---
@st.cache_data(ttl=300)  # 缓存5分钟
def get_options(category):
    """从Supabase获取配置选项"""
    try:
        response = supabase.table('config_options').select('value').eq('category', category).execute()
        return [item['value'] for item in response.data] if response.data else []
    except Exception as e:
        st.error(f"获取配置选项失败: {e}")
        return []


@st.cache_data(ttl=300)  # 缓存所有配置选项
def get_all_options():
    """一次性获取所有配置选项"""
    try:
        response = supabase.table('config_options').select('*').execute()
        if response.data:
            options_dict = {}
            for item in response.data:
                category = item['category']
                if category not in options_dict:
                    options_dict[category] = []
                options_dict[category].append(item['value'])
            return options_dict
        return {}
    except Exception as e:
        st.error(f"获取配置选项失败: {e}")
        return {}


def add_option(category, value):
    """添加配置选项到Supabase"""
    try:
        supabase.table('config_options').insert({"category": category, "value": value}).execute()
        # 清除所有缓存
        get_options.clear()
        get_all_options.clear()
        get_project_list.clear()
        get_projects_dict.clear()
        # 设置强制刷新标志，确保工时录入页面能立即看到更新
        st.session_state['force_reload_data'] = True
    except Exception as e:
        st.error(f"添加配置选项失败: {e}")


def delete_option(category, value):
    """从Supabase删除配置选项"""
    try:
        supabase.table('config_options').delete().eq('category', category).eq('value', value).execute()
        # 清除所有缓存
        get_options.clear()
        get_all_options.clear()
        # 设置强制刷新标志，确保工时录入页面能立即看到更新
        st.session_state['force_reload_data'] = True
    except Exception as e:
        st.error(f"删除配置选项失败: {e}")


@st.cache_data(ttl=180)  # 缓存3分钟
def get_project_list():
    """从Supabase获取项目列表"""
    try:
        response = supabase.table('projects').select('name').execute()
        return [item['name'] for item in response.data] if response.data else []
    except Exception as e:
        st.error(f"获取项目列表失败: {e}")
        return []


@st.cache_data(ttl=180)  # 缓存3分钟 - 新增：获取项目字典(包含code和customer)
def get_projects_dict():
    """从Supabase获取项目字典(一次性查询)"""
    try:
        response = supabase.table('projects').select('name, code, customer').execute()
        if response.data:
            return {p['name']: {'code': p.get('code', ''), 'customer': p.get('customer', '')} 
                   for p in response.data}
        return {}
    except Exception as e:
        st.error(f"获取项目字典失败: {e}")
        return {}


# --- 用户认证功能 ---
def authenticate_user(username, password):
    """验证用户登录 - 明文密码版本"""
    try:
        response = supabase.table('users').select('*').eq('username', username).execute()
        if response.data and len(response.data) > 0:
            user = response.data[0]
            # 检查账号是否激活(如果字段存在)
            if 'is_active' in user and not user['is_active']:
                return None
            # 明文密码比对
            if user.get('password') == password:
                return user
        return None
    except Exception as e:
        st.error(f"登录验证失败: {e}")
        return None


def login_page():
    """登录页面"""
    st.title("🔐 工时系统登录")
    st.markdown("---")
    
    col1, col2, col3 = st.columns([1, 2, 1])
    
    with col2:
        with st.form("login_form"):
            st.subheader("请输入您的账号信息")
            username = st.text_input("用户名", placeholder="请输入用户名")
            password = st.text_input("密码", type="password", placeholder="请输入密码")
            
            col_btn1, col_btn2 = st.columns(2)
            with col_btn1:
                submit = st.form_submit_button("🚀 登录", use_container_width=True, type="primary")
            
            if submit:
                if username and password:
                    user = authenticate_user(username, password)
                    if user:
                        st.session_state['logged_in'] = True
                        st.session_state['user_id'] = user['id']
                        st.session_state['username'] = user['username']
                        st.session_state['full_name'] = user['full_name']
                        st.session_state['role'] = user['role']
                        st.success(f"欢迎, {user['full_name']}!")
                        st.rerun()
                    else:
                        st.error("❌ 用户名或密码错误，或账号已被禁用")
                else:
                    st.warning("⚠️ 请输入用户名和密码")
    
    st.markdown("---")
    st.info("💡 提示：如需注册新账号，请联系系统管理员")


def calculate_duration(start_str, end_str):
    """计算工时：(下班 - 上班) - 1小时午休"""
    try:
        if not start_str or not end_str: return 0, ""
        fmt = "%H:%M"
        t1 = datetime.strptime(str(start_str), fmt)
        t2 = datetime.strptime(str(end_str), fmt)

        # 计算差值
        delta = t2 - t1
        total_seconds = delta.total_seconds()

        # 扣除午休 1小时 (3600秒)
        # 只有当工作时间大于1小时才扣除，防止出现负数
        if total_seconds > 3600:
            total_seconds -= 3600
        elif total_seconds < 0:
            # 处理跨天情况(如加班到凌晨)，这里暂时简单处理为0或报错
            return 0, "时间错误"

        hours = int(total_seconds // 3600)
        minutes = int((total_seconds % 3600) // 60)

        decimal_hours = round(total_seconds / 3600, 2)
        time_str = f"{hours}小时{minutes}分钟"

        return decimal_hours, time_str
    except:
        return 0, "格式错误"


# --- 初始化 ---
st.set_page_config(layout="wide", page_title="工时系统 V3.0 (云端版)")

# 初始化session_state
if 'logged_in' not in st.session_state:
    st.session_state['logged_in'] = False

# 登录验证
if not st.session_state['logged_in']:
    login_page()
    st.stop()

# 初始化配置选项(仅首次)
init_supabase_options()

# --- 侧边栏 ---
st.sidebar.title("👤 用户信息")
st.sidebar.success(f"**当前用户:** {st.session_state.get('full_name', st.session_state.get('username'))}")
st.sidebar.caption(f"角色: {st.session_state.get('role', '普通用户')}")

if st.sidebar.button("🚪 退出登录", type="secondary"):
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.rerun()

st.sidebar.markdown("---")

# 优化：简化菜单切换逻辑
menu = st.sidebar.radio("系统导航", ["📝 工时录入", "⚙️ 项目管理", "🔧 选项配置", "📊 数据报表"])

# ==========================================================
# 页面 1: 工时录入
# ==========================================================
if menu == "📝 工时录入":
    st.title("📝 每日工时录入")

    # 优化：仅在首次进入或强制刷新时加载数据
    cache_key = 'work_input_page_data'
    need_reload = cache_key not in st.session_state or st.session_state.get('force_reload_data', False)
    
    if need_reload:
        with st.spinner('初始化数据...'):
            all_options = get_all_options()
            st.session_state['projects'] = get_project_list()
            st.session_state['opt_content'] = all_options.get('work_content', [])
            st.session_state['opt_system'] = all_options.get('system_name', [])
            st.session_state['opt_device'] = all_options.get('device_name', [])
            st.session_state['projects_dict'] = get_projects_dict()
            st.session_state[cache_key] = True
            # 立即重置刷新标志，避免每次点选都重新加载
            if 'force_reload_data' in st.session_state:
                st.session_state['force_reload_data'] = False
    
    projects = st.session_state['projects']
    opt_content = st.session_state['opt_content']
    opt_system = st.session_state['opt_system']
    opt_device = st.session_state['opt_device']

    if not projects:
        st.warning("⚠️ 请先去【项目管理】页面添加项目！")
    else:
        # ========== 初始化或获取当前表格数据 ==========
        if 'current_grid_data' not in st.session_state:
            st.session_state['current_grid_data'] = {
                'date': date.today(),
                'start_time': '08:30',
                'end_time': '17:30',
                'project_name': '',
                'work_content': '',
                'system_name': '',
                'device_name': '',
                'details': ''
            }
        
        # ========== 快速选择区域（使用form避免频繁刷新） ==========
        with st.expander("📌 快速填写", expanded=True):
            with st.form("quick_select_form"):
                qc1, qc2, qc3, qc4 = st.columns(4)
                with qc1:
                    quick_project = st.selectbox("选择项目", [""] + projects, 
                                                index=0,
                                                help="可以直接输入关键字搜索项目")
                with qc2:
                    quick_content = st.selectbox("工作内容", [""] + opt_content,
                                                index=0,
                                                help="可以直接输入关键字搜索")
                with qc3:
                    quick_system = st.selectbox("系统名称", [""] + opt_system,
                                               index=0,
                                               help="可以直接输入关键字搜索")
                with qc4:
                    quick_device = st.selectbox("设备名称", [""] + opt_device,
                                               index=0,
                                               help="可以直接输入关键字搜索")
                
                # 应用到表格按钮
                if st.form_submit_button("✨ 应用到表格", type="primary", use_container_width=True):
                    st.session_state['current_grid_data']['project_name'] = quick_project
                    st.session_state['current_grid_data']['work_content'] = quick_content
                    st.session_state['current_grid_data']['system_name'] = quick_system
                    st.session_state['current_grid_data']['device_name'] = quick_device
                
                st.caption("💡 提示: 选择框支持键盘搜索! 选择完成后点【应用到表格】")
        
        # ========== 表格区域（不用form包裹） ==========
        st.info("💡 时间格式: **HH:MM** (如 08:30, 17:30) | 表格内可直接编辑")
        
        # 1. 建立模板 - 使用session_state中的数据
        grid_data = st.session_state['current_grid_data']
        data_template = {
            'date': [grid_data['date']] * 1,
            'start_time': [grid_data['start_time']] * 1,
            'end_time': [grid_data['end_time']] * 1,
            'work_time_str': [''] * 1,
            'project_name': [grid_data['project_name']] * 1,
            'work_content': [grid_data['work_content']] * 1,
            'system_name': [grid_data['system_name']] * 1,
            'device_name': [grid_data['device_name']] * 1,
            'details': [grid_data['details']] * 1
        }
        df_input = pd.DataFrame(data_template)
        df_input['date'] = df_input['date'].astype(str)

        # 2. 配置表格
        gb = GridOptionsBuilder.from_dataframe(df_input)
        gb.configure_default_column(editable=True, groupable=True)
        gb.configure_grid_options(enableRangeSelection=True)

        gb.configure_column("date", header_name="日期", width=110, cellEditor='agDateStringCellEditor')
        gb.configure_column("start_time", header_name="上班时间", width=100, cellEditorParams={'placeholder': '08:30'})
        gb.configure_column("end_time", header_name="下班时间", width=100, cellEditorParams={'placeholder': '17:30'})
        gb.configure_column("work_time_str", header_name="工作时间(自动)", editable=False, width=150,
                            cellStyle={'background-color': '#f0f0f0', 'color': '#666'})
        gb.configure_column("project_name", header_name="项目", width=150,
                            cellEditor='agSelectCellEditor', 
                            cellEditorParams={'values': projects})
        gb.configure_column("work_content", header_name="工作内容", width=120,
                            cellEditor='agSelectCellEditor',
                            cellEditorParams={'values': opt_content})
        gb.configure_column("system_name", header_name="系统名称", width=120,
                            cellEditor='agSelectCellEditor',
                            cellEditorParams={'values': opt_system})
        gb.configure_column("device_name", header_name="设备名称", width=120,
                            cellEditor='agSelectCellEditor',
                            cellEditorParams={'values': opt_device})
        gb.configure_column("details", header_name="详细说明", width=250)
        gb.configure_selection('multiple', use_checkbox=True)
        gridOptions = gb.build()

        # 3. 渲染表格
        grid_response = AgGrid(
            df_input,
            gridOptions=gridOptions,
            height=300,
            data_return_mode=DataReturnMode.FILTERED_AND_SORTED,
            update_mode=GridUpdateMode.MODEL_CHANGED,
            fit_columns_on_grid_load=False,
            theme='streamlit',
            enable_enterprise_modules=False,
            allow_unsafe_jscode=False
        )

        # 4. 保存按钮（form外）
        if st.button("💾 计算时长并保存", type="primary"):
            raw_df = pd.DataFrame(grid_response['data'])

            # 核心修复 1: 数据清洗，避免脏数据导致保存报错
            # 如果 raw_df 是空的或者缺少关键列，直接跳过
            if raw_df.empty or 'project_name' not in raw_df.columns:
                st.error("❌ 表格为空或数据异常，无法获取项目列。")
            else:
                # 过滤无效行
                valid_rows = raw_df[
                    (raw_df['project_name'] != '') &
                    (raw_df['project_name'].notnull())
                    ].copy()

                if valid_rows.empty:
                    st.error("❌ 未填写项目，无法保存。请至少填写一行数据的【项目】列。")
                else:
                    saved_count = 0
                    error_count = 0
                    batch_data = []

                    # 逐行处理：计算时间并保存到Supabase
                    for index, row in valid_rows.iterrows():
                        hours_float, time_str = calculate_duration(row['start_time'], row['end_time'])

                        if hours_float <= 0:
                            st.warning(
                                f"第 {index + 1} 行时间计算异常 ({row['start_time']} - {row['end_time']})，已跳过。")
                            error_count += 1
                            continue

                        # 批量数据准备
                        try:
                            log_data = {
                                "user_id": st.session_state['user_id'],
                                "username": st.session_state['username'],
                                "date": str(row['date']),
                                "start_time": row['start_time'],
                                "end_time": row['end_time'],
                                "project_name": row['project_name'],
                                "work_content": row['work_content'],
                                "system_name": row['system_name'],
                                "device_name": row['device_name'],
                                "hours": hours_float,
                                "work_time_str": time_str,
                                "details": row['details']
                            }
                            # 批量插入优化
                            log_data = {
                                "user_id": st.session_state['user_id'],
                                "username": st.session_state['username'],
                                "date": str(row['date']),
                                "start_time": row['start_time'],
                                "end_time": row['end_time'],
                                "project_name": row['project_name'],
                                "work_content": row['work_content'],
                                "system_name": row['system_name'],
                                "device_name": row['device_name'],
                                "hours": hours_float,
                                "work_time_str": time_str,
                                "details": row['details']
                            }
                            batch_data.append(log_data)
                            saved_count += 1
                        except Exception as e:
                            st.warning(f"数据准备错误 (第{index + 1}行): {e}")
                            error_count += 1
                    
                    # 批量插入数据库
                    if batch_data:
                        try:
                            supabase.table('work_logs').insert(batch_data).execute()
                            st.success(f"✅ 成功保存 {saved_count} 条记录！(包含自动计算结果)")
                            st.balloons()
                            # 保存成功后刷新页面，更新下方日志显示
                            st.rerun()
                        except Exception as e:
                            st.error(f"批量保存失败: {e}")
                    
                    if saved_count == 0 and error_count > 0:
                        st.error(f"❌ 所有记录保存失败")

        # 5. 回显记录与删除功能
        st.divider()
        st.subheader("📋 最新日志管理")
        
        # 筛选区域 - 使用form避免每次筛选都重跑
        with st.form("filter_form"):
            st.write("**🔍 筛选条件**")
            filter_col1, filter_col2, filter_col3, filter_col4, filter_col5 = st.columns(5)
            
            with filter_col1:
                # 项目筛选
                all_projects = ["全部项目"] + get_project_list()
                selected_project = st.selectbox("项目", all_projects)
            
            with filter_col2:
                # 用户名筛选
                try:
                    user_response = supabase.table('users').select('username, full_name').execute()
                    all_users = ["全部用户"] + [f"{u['full_name']}({u['username']})" for u in user_response.data] if user_response.data else ["全部用户"]
                except:
                    all_users = ["全部用户"]
                selected_user = st.selectbox("用户", all_users)
            
            with filter_col3:
                # 客户筛选
                try:
                    customer_response = supabase.table('projects').select('customer').execute()
                    customers_set = set([p['customer'] for p in customer_response.data if p.get('customer')])
                    all_customers = ["全部客户"] + sorted(list(customers_set))
                except:
                    all_customers = ["全部客户"]
                selected_customer = st.selectbox("客户", all_customers)
            
            with filter_col4:
                # 日期筛选 - 灵活输入
                date_filter = st.text_input("日期筛选", 
                                           placeholder="例: 2025 或 2025-01",
                                           help="输入年份查看全年，输入年月查看该月，留空查询全部数据")
            
            with filter_col5:
                # 记录数量
                limit_options = [20, 50, 100, 200, 500, 1000, "全部"]
                selected_limit = st.selectbox("显示条数", limit_options, index=0)
            
            # 提交筛选按钮
            filter_submit = st.form_submit_button("🔍 查询", type="primary", use_container_width=True)
        
        # 保存筛选条件到 session_state
        if filter_submit:
            st.session_state['saved_filters'] = {
                'date': date_filter,
                'project': selected_project,
                'user': selected_user,
                'customer': selected_customer,
                'limit': selected_limit
            }
        
        # 恢复保存的筛选条件
        use_filters = st.session_state.get('saved_filters', {})
        if use_filters:
            date_filter = use_filters.get('date', date_filter)
            selected_project = use_filters.get('project', selected_project)
            selected_user = use_filters.get('user', selected_user)
            selected_customer = use_filters.get('customer', selected_customer)
            selected_limit = use_filters.get('limit', selected_limit)
            filter_submit = True  # 强制应用保存的筛选条件
        
        # 显示当前查询状态提示
        if not use_filters:
            st.info("💡 默认显示：数据库最新的 20 条日志 | 点击【查询】按钮使用筛选条件")
        
        # 构建Supabase查询 - 默认显示最新20条
        try:
            query = supabase.table('work_logs').select('*')
            
            # 根据筛选构建查询条件
            if filter_submit:
                # 用户点击了查询按钮，使用筛选条件
                # 日期筛选逻辑
                if date_filter and date_filter.strip():
                    filter_value = date_filter.strip()
                    # 如果是年份（4位）
                    if len(filter_value) == 4 and filter_value.isdigit():
                        query = query.gte('date', f"{filter_value}-01-01").lte('date', f"{filter_value}-12-31")
                    # 如果是年月（7位，如2024-01）
                    elif len(filter_value) == 7 and filter_value[4] == '-':
                        try:
                            year, month = filter_value.split('-')
                            # 计算该月的最后一天
                            from calendar import monthrange
                            last_day = monthrange(int(year), int(month))[1]
                            query = query.gte('date', f"{filter_value}-01").lte('date', f"{filter_value}-{last_day}")
                        except:
                            st.warning("⚠️ 日期格式错误，请输入如 2025 或 2025-01")
                    # 如果是完整日期（10位，如2024-01-15）
                    elif len(filter_value) == 10:
                        query = query.eq('date', filter_value)
                    else:
                        st.warning("⚠️ 日期格式错误，请输入：2025（年）、2025-01（月）或 2025-01-15（日）")
                # 如果没有输入日期，不添加日期筛选条件（显示全部）
                
                # 项目筛选
                if selected_project != "全部项目":
                    query = query.eq('project_name', selected_project)
                
                # 用户筛选
                if selected_user != "全部用户":
                    # 提取用户名（格式：姓名(username)）
                    username = selected_user.split('(')[1].rstrip(')')
                    query = query.eq('username', username)
                
                # 客户筛选（需要先查询项目获取客户对应的项目列表）
                if selected_customer != "全部客户":
                    try:
                        # 查询该客户的所有项目
                        proj_response = supabase.table('projects').select('name').eq('customer', selected_customer).execute()
                        if proj_response.data:
                            project_names = [p['name'] for p in proj_response.data]
                            # 筛选这些项目的工时记录
                            query = query.in_('project_name', project_names)
                    except:
                        pass
            # else: 首次加载或保存后刷新，不添加任何筛选条件，只显示最新20条
            
            query = query.order('id', desc=True)  # 确保最新添加的数据排在最上面
            
            # 应用数量限制
            if filter_submit and selected_limit != "全部":
                query = query.limit(selected_limit)
            else:
                # 默认显示最新20条
                query = query.limit(20)
            
            response = query.execute()
            
            # 转换为DataFrame
            if response.data:
                df_logs = pd.DataFrame(response.data)
                
                # 修复：确保ID不重复（去重，保留第一条）
                if 'id' in df_logs.columns:
                    df_logs = df_logs.drop_duplicates(subset=['id'], keep='first')
                
                # 优化：使用缓存的项目字典关联
                projects_dict = st.session_state.get('projects_dict', {})
                if not projects_dict:
                    projects_dict = get_projects_dict()
                    st.session_state['projects_dict'] = projects_dict
                
                df_logs['project_code'] = df_logs['project_name'].map(lambda x: projects_dict.get(x, {}).get('code', ''))
                df_logs['project_customer'] = df_logs['project_name'].map(lambda x: projects_dict.get(x, {}).get('customer', ''))
            else:
                df_logs = pd.DataFrame()
        except Exception as e:
            st.error(f"查询日志失败: {e}")
            df_logs = pd.DataFrame()
        
        if not df_logs.empty:
            # 删除hours列（如果存在）
            if 'hours' in df_logs.columns:
                df_logs = df_logs.drop(columns=['hours'])
            
            # 转换created_at时区为UTC+8
            if 'created_at' in df_logs.columns:
                df_logs['created_at'] = pd.to_datetime(df_logs['created_at'], utc=True)
                df_logs['created_at'] = df_logs['created_at'].dt.tz_convert('Asia/Shanghai')
                df_logs['created_at'] = df_logs['created_at'].dt.strftime('%Y-%m-%d %H:%M:%S')
            
            # 调整列顺序：把created_at移到最后
            cols = df_logs.columns.tolist()
            if 'created_at' in cols:
                cols.remove('created_at')
                cols.append('created_at')
                df_logs = df_logs[cols]
            
            # 导出按钮区域
            col_export1, col_export2, col_info = st.columns([1.2, 1.2, 3.6])
            
            with col_export1:
                # 导出全部筛选结果
                csv_data_logs_all = df_logs.to_csv(index=False).encode('utf-8-sig')
                download_filename = f"工时日志"
                if selected_project != "全部项目":
                    download_filename += f"_{selected_project}"
                if date_filter and date_filter.strip():
                    download_filename += f"_{date_filter.strip()}"
                download_filename += f"_{date.today()}.csv"
                
                st.download_button(
                    label="📥 导出全部筛选结果",
                    data=csv_data_logs_all,
                    file_name=download_filename,
                    mime="text/csv",
                    type="primary",
                    use_container_width=True
                )
            
            with col_info:
                st.info(f"📊 共 {len(df_logs)} 条记录")
            
            # 使用 AgGrid 展示,支持多选删除
            gb_log = GridOptionsBuilder.from_dataframe(df_logs)
            gb_log.configure_selection('multiple', use_checkbox=True, pre_selected_rows=[])
            gb_log.configure_column("id", header_name="ID", width=60)
            gb_log.configure_column("date", header_name="日期", width=130)  # 加宽日期列
            gb_log.configure_column("start_time", header_name="上班", width=80)
            gb_log.configure_column("end_time", header_name="下班", width=80)
            gb_log.configure_column("work_time_str", header_name="工时", width=120)
            gb_log.configure_column("project_name", header_name="项目", width=130)
            gb_log.configure_column("work_content", header_name="工作内容", width=110)
            gb_log.configure_column("system_name", header_name="系统名称", width=110)
            gb_log.configure_column("device_name", header_name="设备名称", width=110)
            gb_log.configure_column("details", header_name="详细说明", width=150)
            gb_log.configure_column("project_code", header_name="工番", width=100)
            gb_log.configure_column("project_customer", header_name="客户", width=120)
            gb_log.configure_column("username", header_name="用户名", width=100)
            # 如果显示user_id列，设置较窄的宽度
            if 'user_id' in df_logs.columns:
                gb_log.configure_column("user_id", header_name="用户ID", width=70)
            if 'created_at' in df_logs.columns:
                gb_log.configure_column("created_at", header_name="创建时间", width=160)
            grid_options_log = gb_log.build()
            
            log_response = AgGrid(
                df_logs,
                gridOptions=grid_options_log,
                height=400,
                update_mode=GridUpdateMode.SELECTION_CHANGED,
                theme='streamlit',
                fit_columns_on_grid_load=False,
                enable_enterprise_modules=False,
                allow_unsafe_jscode=False
            )
            
            # 操作按钮区域(删除和导出选中)
            selected_logs = log_response['selected_rows']
            if selected_logs is not None and len(selected_logs) > 0:
                # 转换为DataFrame以统一处理
                if isinstance(selected_logs, list):
                    selected_df = pd.DataFrame(selected_logs)
                else:
                    selected_df = selected_logs
                
                st.warning(f"⚠️ 您已选中 {len(selected_df)} 条日志")
                col_del, col_export_sel, col_space = st.columns([1, 1.2, 3.8])
                
                with col_del:
                    if st.button("🗑️ 删除选中", type="secondary", use_container_width=True):
                        ids_to_delete = selected_df['id'].tolist()
                        try:
                            # 批量删除优化：使用in_()一次性删除
                            supabase.table('work_logs').delete().in_('id', ids_to_delete).execute()
                            st.success(f"✅ 已删除 {len(ids_to_delete)} 条日志")
                            # 删除后保持筛选条件
                            st.session_state['force_reload_data'] = True
                            st.rerun()
                        except Exception as e:
                            st.error(f"删除失败: {e}")

                
                with col_export_sel:
                    # 导出选中的行
                    csv_data_selected = selected_df.to_csv(index=False).encode('utf-8-sig')
                    selected_filename = f"选中日志_{len(selected_df)}条_{date.today()}.csv"
                    st.download_button(
                        label=f"📥 导出选中({len(selected_df)}条)",
                        data=csv_data_selected,
                        file_name=selected_filename,
                        mime="text/csv",
                        use_container_width=True
                    )
        else:
            st.info("暂无符合条件的日志记录")

# ==========================================================
# 页面 2: 项目管理 (需要管理员权限)
# ==========================================================
elif menu == "⚙️ 项目管理":
    # 权限检查
    if st.session_state.get('role') != '管理员':
        st.title("⚙️ 项目管理")
        st.error("🚫 权限不足")
        st.warning("此功能仅限管理员使用，请联系管理员开通权限。")
        st.info(f"当前用户: {st.session_state.get('full_name')} ({st.session_state.get('role')})")
        st.stop()
    
    st.title("⚙️ 项目立项")

    with st.form("new_project_form"):
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("项目名称 (必填)")
        code = c2.text_input("工番 (必填)")
        cust = c3.text_input("客户")

        st.write("--- 预算工时设定 ---")
        b1, b2, b3, b4 = st.columns(4)
        b_hw = b1.number_input("硬件设计", min_value=0.0, step=10.0)
        b_sw = b2.number_input("软件设计", min_value=0.0, step=10.0)
        b_fc = b3.number_input("工厂检查", min_value=0.0, step=10.0)
        b_st = b4.number_input("现场调试", min_value=0.0, step=10.0)

        # 实时计算总预算并显示
        total_budget = b_hw + b_sw + b_fc + b_st
        st.metric("项目总预算工时", f"{total_budget} 小时")

        if st.form_submit_button("创建项目"):
            if name and code:
                try:
                    project_data = {
                        "name": name,
                        "code": code,
                        "customer": cust,
                        "budget_hardware": b_hw,
                        "budget_software": b_sw,
                        "budget_factory": b_fc,
                        "budget_site": b_st
                    }
                    supabase.table('projects').insert(project_data).execute()
                    st.success(f"项目 {name} 创建成功！")
                    # 清除缓存，确保新项目立即显示
                    get_project_list.clear()
                    get_projects_dict.clear()
                    st.session_state.pop('project_mgmt_page_data', None)
                    st.session_state['force_reload_projects'] = True
                    st.session_state['force_reload_data'] = True
                    st.rerun()
                except Exception as e:
                    st.error(f"创建项目失败: {e} (项目名称可能重复)")
            else:
                st.warning("名称和工番必须填写。")

    st.subheader("📋 现有项目管理")
    
    # 优化：仅在首次进入或强制刷新时加载数据
    cache_key = 'project_mgmt_page_data'
    if cache_key not in st.session_state or st.session_state.get('force_reload_projects', False):
        with st.spinner('加载项目数据...'):
            try:
                response = supabase.table('projects').select('*').execute()
                st.session_state['project_mgmt_data'] = response.data if response.data else []
                st.session_state[cache_key] = True
                st.session_state['force_reload_projects'] = False
            except Exception as e:
                st.error(f"获取项目列表失败: {e}")
                st.session_state['project_mgmt_data'] = []
    
    # 安全获取数据，避免KeyError
    df_p = pd.DataFrame(st.session_state.get('project_mgmt_data', [])) if st.session_state.get('project_mgmt_data') else pd.DataFrame()
    
    if not df_p.empty:
        # 在展示层添加"总工时"列
        df_p['总工时'] = df_p['budget_hardware'] + df_p['budget_software'] + df_p['budget_factory'] + df_p['budget_site']
        
        # 调整列顺序方便查看
        cols = ['id', 'name', 'code', 'customer', '总工时', 'budget_hardware', 'budget_software', 'budget_factory', 'budget_site']
        df_display = df_p[cols]
        
        # 导出按钮
        col_export_proj, col_info_proj = st.columns([1, 5])
        with col_export_proj:
            csv_data_proj = df_display.to_csv(index=False).encode('utf-8-sig')
            st.download_button(
                label="📥 导出项目列表",
                data=csv_data_proj,
                file_name=f"项目列表_{date.today()}.csv",
                mime="text/csv",
                type="primary"
            )
        with col_info_proj:
            st.info(f"📊 共 {len(df_display)} 个项目")
        
        # 使用 AgGrid 展示,支持编辑和多选删除
        gb_proj = GridOptionsBuilder.from_dataframe(df_display)
        gb_proj.configure_selection('multiple', use_checkbox=True, pre_selected_rows=[])
        
        # 配置列属性 - 设置可编辑列
        gb_proj.configure_column("id", header_name="ID", width=60, editable=False)
        gb_proj.configure_column("name", header_name="项目名称", width=150, editable=True)
        gb_proj.configure_column("code", header_name="工番", width=100, editable=True)
        gb_proj.configure_column("customer", header_name="客户", width=120, editable=True)
        gb_proj.configure_column("总工时", header_name="总预算", width=100, editable=False, 
                                cellStyle={'background-color': '#f0f0f0', 'color': '#666'})
        gb_proj.configure_column("budget_hardware", header_name="硬件", width=90, editable=True, type=["numericColumn"])
        gb_proj.configure_column("budget_software", header_name="软件", width=90, editable=True, type=["numericColumn"])
        gb_proj.configure_column("budget_factory", header_name="工厂", width=90, editable=True, type=["numericColumn"])
        gb_proj.configure_column("budget_site", header_name="现场", width=90, editable=True, type=["numericColumn"])
        
        grid_options_proj = gb_proj.build()
        
        proj_response = AgGrid(
            df_display,
            gridOptions=grid_options_proj,
            height=400,
            update_mode=GridUpdateMode.VALUE_CHANGED,
            data_return_mode=DataReturnMode.FILTERED_AND_SORTED,
            theme='streamlit',
            fit_columns_on_grid_load=False,
            enable_enterprise_modules=False,
            allow_unsafe_jscode=False
        )
        
        # 保存编辑和删除按钮
        col_save, col_del, col_space = st.columns([1, 1, 4])
        with col_save:
            if st.button("💾 保存修改", type="primary"):
                edited_df = pd.DataFrame(proj_response['data'])
                success_count = 0
                for idx, row in edited_df.iterrows():
                    try:
                        update_data = {
                            "name": row['name'],
                            "code": row['code'],
                            "customer": row['customer'],
                            "budget_hardware": float(row['budget_hardware']),
                            "budget_software": float(row['budget_software']),
                            "budget_factory": float(row['budget_factory']),
                            "budget_site": float(row['budget_site'])
                        }
                        supabase.table('projects').update(update_data).eq('id', int(row['id'])).execute()
                        success_count += 1
                    except Exception as e:
                        st.error(f"更新项目 {row['name']} 失败: {e}")
                
                if success_count > 0:
                    st.success(f"✅ 成功更新 {success_count} 个项目!")
                    # 清除所有项目相关缓存
                    get_project_list.clear()
                    get_projects_dict.clear()
                    st.session_state['force_reload_projects'] = True
                    st.session_state['force_reload_data'] = True
                    st.rerun()
        
        # 删除按钮
        selected_projects = proj_response['selected_rows']
        if selected_projects is not None and len(selected_projects) > 0:
            # 转换为DataFrame以统一处理
            if isinstance(selected_projects, list):
                selected_df = pd.DataFrame(selected_projects)
            else:
                selected_df = selected_projects
            
            st.error(f"⚠️ 警告:您选中了 {len(selected_df)} 个项目!")
            st.warning("删除项目会同时删除该项目的所有关联工时日志,此操作不可恢复!")
            
            with col_del:
                if st.button("🗑️ 确认删除", type="secondary"):
                    deleted_count = 0
                    try:
                        # 批量删除优化
                        proj_ids = selected_df['id'].tolist()
                        proj_names = selected_df['name'].tolist()
                        
                        # 批量删除关联的工时日志
                        supabase.table('work_logs').delete().in_('project_name', proj_names).execute()
                        # 批量删除项目
                        supabase.table('projects').delete().in_('id', proj_ids).execute()
                        deleted_count = len(proj_ids)
                        
                        st.success(f"✅ 已删除 {deleted_count} 个项目及其关联日志")
                        # 清除所有项目相关缓存
                        get_project_list.clear()
                        get_projects_dict.clear()
                        st.session_state['force_reload_projects'] = True
                        st.session_state['force_reload_data'] = True
                        st.rerun()
                    except Exception as e:
                        st.error(f"删除失败: {e}")
    else:
        st.info("暂无项目,请先创建项目")

# ==========================================================
# 页面 3: 选项配置 (保持不变)
# ==========================================================
elif menu == "🔧 选项配置":
    st.title("🔧 选项配置")
    tab1, tab2, tab3 = st.tabs(["工作内容", "系统名称", "设备名称"])


    def manage_options(tab_key, db_category):
        c1, c2 = st.columns([3, 1])
        current_opts = get_options(db_category)
        with c1:
            st.code(", ".join(current_opts))
        with c2:
            new_val = st.text_input("新增", key=f"n_{tab_key}")
            if st.button("添加", key=f"b_{tab_key}") and new_val:
                add_option(db_category, new_val)
                st.rerun()
            del_val = st.selectbox("删除", ["请选择..."] + current_opts, key=f"d_{tab_key}")
            if st.button("删除", key=f"bd_{tab_key}") and del_val != "请选择...":
                delete_option(db_category, del_val)
                st.rerun()


    with tab1:
        manage_options("content", "work_content")
    with tab2:
        manage_options("system", "system_name")
    with tab3:
        manage_options("device", "device_name")

# ==========================================================
# 页面 4: 报表 (功能重写)
# ==========================================================
elif menu == "📊 数据报表":
    st.title("📊 项目进度看板")

    # 优化：仅在首次进入或强制刷新时加载数据
    cache_key = 'report_page_data'
    if cache_key not in st.session_state or st.session_state.get('force_reload_report', False):
        with st.spinner('加载项目列表...'):
            try:
                response = supabase.table('projects').select('*').execute()
                st.session_state['report_projects_data'] = response.data if response.data else []
                st.session_state[cache_key] = True
                st.session_state['force_reload_report'] = False
            except Exception as e:
                st.error(f"获取项目列表失败: {e}")
                st.session_state['report_projects_data'] = []
    
    # 安全获取数据，避免KeyError
    df_projects = pd.DataFrame(st.session_state.get('report_projects_data', [])) if st.session_state.get('report_projects_data') else pd.DataFrame()
    
    if df_projects.empty:
        st.warning("暂无项目数据")
    else:
        # 2. 选择项目
        project_names = df_projects['name'].tolist()
        selected_proj_name = st.selectbox("🔎 请选择要查看的项目:", project_names)

        if selected_proj_name:
            # 获取该项目的详细信息
            proj_info = df_projects[df_projects['name'] == selected_proj_name].iloc[0]
            
            # 优化：使用session_state缓存当前项目的工时数据
            cache_key = f'report_logs_{selected_proj_name}'
            if cache_key not in st.session_state or st.session_state.get('force_reload_report_logs', False):
                with st.spinner('加载工时数据...'):
                    try:
                        response = supabase.table('work_logs').select('work_content, hours').eq('project_name', selected_proj_name).execute()
                        st.session_state[cache_key] = response.data if response.data else []
                        st.session_state['force_reload_report_logs'] = False
                    except Exception as e:
                        st.error(f"获取工时日志失败: {e}")
                        st.session_state[cache_key] = []
            
            df_logs = pd.DataFrame(st.session_state[cache_key]) if st.session_state[cache_key] else pd.DataFrame()

            # --- 第一排：基础信息 ---
            st.subheader("📌 项目概览")
            col1, col2, col3 = st.columns(3)
            col1.info(f"**项目名称**: {proj_info['name']}")
            col2.info(f"**工番**: {proj_info['code']}")
            col3.info(f"**客户**: {proj_info['customer']}")

            st.divider()

            # --- 数据准备：计算预算与实际 ---
            # 预算
            budget_hw = proj_info['budget_hardware']
            budget_sw = proj_info['budget_software']
            budget_fc = proj_info['budget_factory']
            budget_site = proj_info['budget_site']
            total_budget = budget_hw + budget_sw + budget_fc + budget_site

            # 实际消耗 (按工作内容分组)
            used_hw = 0
            used_sw = 0
            used_fc = 0
            used_site = 0
            total_used = 0

            if not df_logs.empty:
                total_used = df_logs['hours'].sum()
                grouped = df_logs.groupby('work_content')['hours'].sum()
                
                # 映射工作内容到预算分类
                used_hw = grouped.get('硬件设计', 0)
                used_sw = grouped.get('软件设计', 0)
                used_fc = grouped.get('工厂检查', 0)
                used_site = grouped.get('现场调试', 0)
                # 注意：其他工作内容(如报价、采购)也会计入total_used，但不一定有对应的单项预算

            # --- 辅助函数：绘制进度条 ---
            def draw_progress(label, used, budget, color_theme="blue"):
                """
                绘制带标签和百分比的进度条
                """
                if budget == 0:
                    percentage = 0.0
                    if used > 0:
                        display_text = f"⚠️ 无预算 (已用: {used}H)"
                        bar_val = 1.0 # 满条警示
                    else:
                        display_text = "无预算"
                        bar_val = 0.0
                else:
                    percentage = used / budget
                    bar_val = min(percentage, 1.0) # 进度条最大1.0
                    display_text = f"{used} / {budget} H ({percentage:.1%})"
                
                col_lab, col_bar = st.columns([1, 4])
                with col_lab:
                    st.markdown(f"**{label}**")
                with col_bar:
                    st.progress(bar_val, text=display_text)
            
            # --- 第二排：总进度 ---
            st.subheader("📈 总体进度")
            draw_progress("总工时投入", total_used, total_budget)

            # --- 第三排及之后：分项进度 ---
            st.subheader("🔍 分项详情")
            
            draw_progress("硬件设计", used_hw, budget_hw)
            draw_progress("软件设计", used_sw, budget_sw)
            draw_progress("工厂检查", used_fc, budget_fc)
            draw_progress("现场调试", used_site, budget_site)

            # 如果有额外数据（非上述四类的工时），可以显示一个提示
            other_hours = total_used - (used_hw + used_sw + used_fc + used_site)
            if other_hours > 0.1: # 浮点数容差
                st.caption(f"*注：另有 {round(other_hours, 2)} 小时用于其他类别（如报价、采购等），已计入总工时。*")