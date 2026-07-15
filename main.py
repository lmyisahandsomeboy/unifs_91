#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
UNIX文件系统模拟 - 现代化Windows风格界面
- 多用户、多级目录、完整文件操作
- 底层由unix_core.py提供UNIX核心数据结构(超级块/i节点/混合索引/成组链接)
- 特色功能: 面包屑导航、右键菜单、回收站、搜索、本地磁盘同步、用户管理
"""

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, simpledialog, Menu
from tkinter import font as tkfont
from datetime import datetime
import os, shutil, time

# UNIX核心模块
from unix_core import UnixCore, CommandBridge

# 尝试导入ttkbootstrap，若不可用则回退到普通ttk
try:
    import ttkbootstrap as tkb
    from ttkbootstrap.constants import *
    BOOTSTRAP_AVAILABLE = True
except ImportError:
    tkb = None
    BOOTSTRAP_AVAILABLE = False

# 全局状态管理
FONT_UI_NAME = "Microsoft YaHei UI"
FONT_MONO_NAME = "SimSun"
EDITOR_FONT_FAMILY = "Consolas"
EDITOR_FONT_SIZE = 12
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unifs_state.json")

def load_state():
    global FONT_UI_NAME, FONT_MONO_NAME, EDITOR_FONT_FAMILY, EDITOR_FONT_SIZE
    try:
        import json
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            s = json.load(f)
            FONT_UI_NAME = s.get("ui_font", FONT_UI_NAME)
            FONT_MONO_NAME = s.get("mono_font", FONT_MONO_NAME)
            EDITOR_FONT_FAMILY = s.get("editor_font_family", EDITOR_FONT_FAMILY)
            EDITOR_FONT_SIZE = s.get("editor_font_size", EDITOR_FONT_SIZE)
    except:
        pass

def save_state():
    try:
        import json
        s = {
            "ui_font": FONT_UI_NAME,
            "mono_font": FONT_MONO_NAME,
            "editor_font_family": EDITOR_FONT_FAMILY,
            "editor_font_size": EDITOR_FONT_SIZE,
        }
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2)
    except:
        pass

def rebuild_fonts():
    global FONT_UI, FONT_UI_SM, FONT_UI_MD, FONT_UI_LG, FONT_UI_XL
    global FONT_UI_XXL, FONT_UI_TITLE, FONT_UI_BOLD, FONT_UI_BOLD_SM
    global FONT_MONO, FONT_MONO_LG
    FONT_UI = (FONT_UI_NAME, 9)
    FONT_UI_SM = (FONT_UI_NAME, 8)
    FONT_UI_MD = (FONT_UI_NAME, 10)
    FONT_UI_LG = (FONT_UI_NAME, 11)
    FONT_UI_XL = (FONT_UI_NAME, 12)
    FONT_UI_XXL = (FONT_UI_NAME, 14)
    FONT_UI_TITLE = (FONT_UI_NAME, 16)
    FONT_UI_BOLD = (FONT_UI_NAME, 11, "bold")
    FONT_UI_BOLD_SM = (FONT_UI_NAME, 9, "bold")
    FONT_MONO = (FONT_MONO_NAME, 9)
    FONT_MONO_LG = (FONT_MONO_NAME, 11)

load_state()
rebuild_fonts()

# 本地数据根目录
DATA_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unifs_data")


# ============================================================
# 本地同步管理器 (操作UnixCore后同步到unifs_data/文件夹)
# ============================================================

class SyncManager:
    """管理UnixCore文件系统与本地 unifs_data/ 文件夹的双向同步"""

    @staticmethod
    def ensure_data_root():
        if not os.path.exists(DATA_ROOT):
            os.makedirs(DATA_ROOT)
        trash_dir = os.path.join(DATA_ROOT, ".trash")
        if not os.path.exists(trash_dir):
            os.makedirs(trash_dir)

    @staticmethod
    def disk_path(virtual_path_parts):
        return os.path.join(DATA_ROOT, *virtual_path_parts)

    @staticmethod
    def sync_from_core(core: UnixCore):
        """将UnixCore中的内容同步到本地文件夹"""
        SyncManager.ensure_data_root()
        # 遍历根目录
        try:
            items = core.list_directory('/')
            for item in items:
                SyncManager._sync_item(core, '', item['name'], item['inode'])
        except Exception as e:
            print(f"同步失败: {e}")

    @staticmethod
    def _sync_item(core, parent_path, name, inode_num):
        """递归同步单个项目"""
        try:
            disk_inode = core.read_inode_disk(inode_num)
            disk_path = os.path.join(DATA_ROOT, parent_path, name) if parent_path else os.path.join(DATA_ROOT, name)

            if disk_inode.di_mode & 0x4000:
                # 目录
                os.makedirs(disk_path, exist_ok=True)
                sub_items = core.list_directory((parent_path + '/' + name) if parent_path else '/' + name)
                if sub_items:
                    for sub in sub_items:
                        sub_parent = (parent_path + '/' + name) if parent_path else '/' + name
                        SyncManager._sync_item(core, sub_parent, sub['name'], sub['inode'])
            else:
                # 文件
                os.makedirs(os.path.dirname(disk_path), exist_ok=True)
                content = core.read_file((parent_path + '/' + name) if parent_path else '/' + name)
                with open(disk_path, 'wb') as f:
                    f.write(content)
        except:
            pass

    @staticmethod
    def sync_file(core: UnixCore, inode_num, parent_path='', name=''):
        """同步单个文件到本地"""
        try:
            path = os.path.join(DATA_ROOT, parent_path, name) if parent_path else os.path.join(DATA_ROOT, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            content = core.read_file((parent_path + '/' + name) if parent_path else '/' + name)
            with open(path, 'wb') as f:
                f.write(content)
        except:
            pass

    @staticmethod
    def sync_file_by_path(core: UnixCore, filepath, local_parent, name):
        """通过完整路径同步文件"""
        try:
            path = os.path.join(DATA_ROOT, local_parent, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            content = core.read_file(filepath)
            with open(path, 'wb') as f:
                f.write(content)
        except:
            pass

    @staticmethod
    def sync_dir(core: UnixCore, parent_path, name):
        """同步单个目录到本地"""
        try:
            path = os.path.join(DATA_ROOT, parent_path, name) if parent_path else os.path.join(DATA_ROOT, name)
            os.makedirs(path, exist_ok=True)
            sub_items = core.list_directory((parent_path + '/' + name) if parent_path else '/' + name)
            if sub_items:
                for sub in sub_items:
                    sub_parent = (parent_path + '/' + name) if parent_path else '/' + name
                    if sub['type'] == 'dir':
                        SyncManager.sync_dir(core, sub_parent, sub['name'])
                    else:
                        SyncManager.sync_file(core, sub['inode'], sub_parent, sub['name'])
        except:
            pass

    @staticmethod
    def delete_local(path_parts):
        """删除本地文件/目录（移入回收站）"""
        src = os.path.join(DATA_ROOT, *path_parts) if path_parts else DATA_ROOT
        if not os.path.exists(src):
            return
        trash_dir = os.path.join(DATA_ROOT, ".trash")
        base = path_parts[-1] if path_parts else "root"
        dst = os.path.join(trash_dir, base)
        counter = 1
        while os.path.exists(dst):
            dst = os.path.join(trash_dir, f"{base}_{counter}")
            counter += 1
        shutil.move(src, dst)

    @staticmethod
    def rename_local(old_parts, new_name):
        """本地重命名"""
        old_path = os.path.join(DATA_ROOT, *old_parts) if old_parts else os.path.join(DATA_ROOT, old_parts[-1])
        new_parts = old_parts[:-1] + [new_name]
        new_path = os.path.join(DATA_ROOT, *new_parts)
        if os.path.exists(old_path):
            os.rename(old_path, new_path)

    @staticmethod
    def write_local_file(core: UnixCore, inode_num, parent_path='', name=''):
        """写入本地文件内容"""
        try:
            path = os.path.join(DATA_ROOT, parent_path, name) if parent_path else os.path.join(DATA_ROOT, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            content = core.read_file((parent_path + '/' + name) if parent_path else '/' + name)
            with open(path, 'wb') as f:
                f.write(content)
        except:
            pass

    @staticmethod
    def write_local_file_by_path(local_parent, name, content_bytes):
        """直接写入本地文件"""
        try:
            path = os.path.join(DATA_ROOT, local_parent, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as f:
                f.write(content_bytes)
        except:
            pass

    @staticmethod
    def restore_local_from_trash(name, parent_path=''):
        """从回收站恢复本地文件"""
        trash_dir = os.path.join(DATA_ROOT, ".trash")
        candidates = []
        for f in os.listdir(trash_dir):
            if f.startswith(name):
                candidates.append(f)
        if not candidates:
            return
        src = os.path.join(trash_dir, candidates[-1])
        dst = os.path.join(DATA_ROOT, parent_path, name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(src):
            shutil.move(src, dst)

    @staticmethod
    def format_local():
        """清空本地数据目录并重建"""
        if os.path.exists(DATA_ROOT):
            shutil.rmtree(DATA_ROOT)
        SyncManager.ensure_data_root()

    @staticmethod
    def create_user_home_local(username):
        """在本地创建用户家目录"""
        user_dir = os.path.join(DATA_ROOT, username)
        os.makedirs(user_dir, exist_ok=True)

    @staticmethod
    def delete_user_local(username):
        """删除用户本地目录到回收站"""
        user_dir = os.path.join(DATA_ROOT, username)
        if os.path.exists(user_dir):
            trash_dir = os.path.join(DATA_ROOT, ".trash")
            base = f"user_{username}"
            dst = os.path.join(trash_dir, base)
            counter = 1
            while os.path.exists(dst):
                dst = os.path.join(trash_dir, f"{base}_{counter}")
                counter += 1
            shutil.move(user_dir, dst)

    @staticmethod
    def get_full_path(inode_num, core):
        """获取i节点在本地对应的完整路径"""
        parts = core.get_path_parts(inode_num)
        return os.path.join(DATA_ROOT, *parts) if parts != ['/'] else DATA_ROOT


# ============================================================
# 视图节点 (GUI用，从UnixCore同步的轻量显示结构)
# ============================================================

class ViewNode:
    """用于GUI显示的轻量节点，从UnixCore获取数据"""
    __slots__ = ('name', 'inode', 'ftype', 'owner', 'size', 'mode',
                 'modify_time', 'create_time', 'children', 'parent')

    def __init__(self, name, inode_num, ftype, owner, size=0, mode='',
                 modify_time='', create_time=''):
        self.name = name
        self.inode = inode_num
        self.ftype = ftype
        self.owner = owner
        self.size = size
        self.mode = mode
        self.modify_time = modify_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.create_time = create_time or self.modify_time
        self.children = {}   # name -> ViewNode (仅目录)
        self.parent = None

    @property
    def is_dir(self):
        return self.ftype == 'dir'

    class _FakePermissions:
        @property
        def permissions(self):
            return "rwxr-xr-x"
    _fake_perm = _FakePermissions()

    @property
    def permissions(self):
        if self.mode and len(self.mode) >= 10:
            return self.mode[1:]
        return "rwxr-xr-x"

    def __repr__(self):
        return f"ViewNode(#{self.inode}, {self.ftype}, {self.name})"


# ============================================================
# 文件系统适配器 (对接GUI和UnixCore)
# ============================================================

class FileSystemAdapter:
    """将UnixCore包装为GUI友好的接口"""

    def __init__(self):
        self.core = UnixCore(data_root=DATA_ROOT)
        self.core.format()  # 初始化空文件系统
        # 从unifs_data/本地文件夹导入全部数据到核心
        self.core.import_from_local_data(DATA_ROOT)
        # 视图树
        self.root_node = None
        self._current_path = '/'     # 当前导航路径 (绝对路径字符串)
        self._current_node = None    # 当前ViewNode
        self.sync_enabled = True
        self._user_home_ino = {}     # username -> inode_num
        self._build_view_tree()

    # -- 视图树构建 --
    def _build_view_tree(self):
        """从UnixCore重建视图树"""
        self.root_node = ViewNode('/', 0, 'dir', 'root', mode='drwxrwxrwx')
        self.root_node.parent = None
        self._rebuild_user_homes()
        self._current_node = self.root_node

    def _rebuild_user_homes(self):
        """重建用户家目录的视图节点"""
        self.root_node.children = {}
        items = self.core.list_directory('/')
        for item in items:
            node = ViewNode(
                item['name'], item['inode'], item['type'], item['owner'],
                item['size'], item['mode'], item['modify_time'], item['create_time']
            )
            node.parent = self.root_node
            self.root_node.children[item['name']] = node
            if item['type'] == 'dir':
                self._user_home_ino[item['name']] = item['inode']

    def _load_children(self, parent_node, parent_path):
        """懒加载目录子节点"""
        if not parent_node.is_dir:
            return
        parent_node.children = {}
        try:
            items = self.core.list_directory(parent_path)
            for item in items:
                node = ViewNode(
                    item['name'], item['inode'], item['type'], item['owner'],
                    item['size'], item['mode'], item['modify_time'], item['create_time']
                )
                node.parent = parent_node
                parent_node.children[item['name']] = node
        except Exception as e:
            import traceback
            print(f"[_load_children] path={parent_path} error: {e}")
            traceback.print_exc()

    # -- 用户操作代理 --
    @property
    def current_user(self):
        return self.core.current_user

    @property
    def current_dir(self):
        return self._current_node

    @current_dir.setter
    def current_dir(self, node):
        self._current_node = node

    @property
    def users(self):
        return self.core.users

    def get_user_list(self):
        return self.core.get_user_list()

    def is_admin(self, username=None):
        return self.core.is_admin(username)

    def login(self, username, password):
        if self.core.login(username, password):
            self._current_path = '/' + username
            # 获取家目录节点
            if username in self.root_node.children:
                self._current_node = self.root_node.children[username]
                self._load_children(self._current_node, self._current_path)
            else:
                self._current_node = self.root_node
            return True
        return False

    def logout(self):
        self.core.logout()
        self._current_path = '/'
        self._current_node = self.root_node

    def add_user(self, username, password):
        self.core.add_user(username, password)
        SyncManager.create_user_home_local(username)
        self._rebuild_user_homes()

    def delete_user(self, username):
        self.core.delete_user(username)
        SyncManager.delete_user_local(username)
        self._rebuild_user_homes()

    def change_password(self, username, old_password, new_password):
        self.core.change_password(username, old_password, new_password)

    def format(self):
        self.core.format()
        self.core.save_to_disk()
        SyncManager.format_local()
        for uname in self.core.users:
            SyncManager.create_user_home_local(uname)
        self._build_view_tree()

    # -- 文件/目录操作 --
    def create_file(self, name):
        filepath = (self._current_path + '/' + name) if self._current_path != '/' else ('/' + name)
        self.core.create_file(self._current_path, name, self.current_user)
        # 直接写入本地文件（空文件）
        SyncManager.write_local_file_by_path(self._current_path.lstrip('/'), name, b'')
        self._load_children(self._current_node, self._current_path)

    def mkdir(self, name):
        self.core.mkdir(self._current_path, name, self.current_user)
        # 直接创建本地目录
        try:
            local_path = os.path.join(DATA_ROOT, self._current_path.lstrip('/'), name)
            os.makedirs(local_path, exist_ok=True)
        except:
            pass
        self._load_children(self._current_node, self._current_path)

    def delete_entry(self, name, to_trash=True):
        self.core.delete_entry(self._current_path, name, self.current_user, to_trash)
        # 本地同步
        parts = self._current_path.strip('/').split('/') if self._current_path.strip('/') else []
        parts.append(name)
        SyncManager.delete_local(parts)
        self._load_children(self._current_node, self._current_path)

    def rename_entry(self, old_name, new_name):
        self.core.rename_entry(self._current_path, old_name, new_name, self.current_user)
        parts = self._current_path.strip('/').split('/') if self._current_path.strip('/') else []
        parts.append(old_name)
        SyncManager.rename_local(parts, new_name)
        self._load_children(self._current_node, self._current_path)

    def read_file(self, name):
        filepath = (self._current_path + '/' + name) if self._current_path != '/' else ('/' + name)
        return self.core.read_file(filepath, self.current_user)

    def write_file(self, name, content_bytes):
        filepath = (self._current_path + '/' + name) if self._current_path != '/' else ('/' + name)
        self.core.write_file(filepath, content_bytes, self.current_user)
        # 直接写入本地文件
        SyncManager.write_local_file_by_path(self._current_path.lstrip('/'), name, content_bytes)
        self._load_children(self._current_node, self._current_path)

    def copy_entry(self, src_name, src_parent_path, dst_path):
        """复制: src_parent_path=源目录路径, dst_path=目标目录路径"""
        self.core.copy_entry(src_parent_path, src_name, dst_path, self.current_user)
        # 通过本地os直同步（不递归list_directory避免卡死）
        self._sync_single_dir(dst_path, src_name)
        self.core.save_to_disk()

    def move_entry(self, src_name, src_parent_path, dst_path):
        """移动: src_parent_path=源目录路径, dst_path=目标目录路径"""
        self.core.move_entry(src_parent_path, src_name, dst_path, self.current_user)
        self._sync_single_dir(dst_path, src_name)
        self._sync_single_dir(src_parent_path, '')
        self.core.save_to_disk()

    def _sync_single_dir(self, path, name):
        """同步内存到本地简单版——save_to_disk即可"""
        try:
            self.core.save_to_disk()
        except:
            pass

    def search_files(self, pattern):
        return self.core.search_files(pattern)

    # -- 导航 --
    def navigate_to(self, path):
        """按路径导航，返回ViewNode或None"""
        try:
            items = self.core.list_directory(path)
            parts = [p for p in path.strip('/').split('/') if p]
            # 构建节点
            node = self.root_node
            self._current_path = '/'
            for part in parts:
                if part not in node.children:
                    self._load_children(node, self._current_path)
                if part in node.children:
                    node = node.children[part]
                    self._current_path = self._current_path.rstrip('/') + '/' + part
                else:
                    break
            self._load_children(node, self._current_path)
            self._current_node = node
            return node
        except:
            return None

    def navigate_to_node(self, inode_num, path):
        """按i节点号导航"""
        self._current_path = path
        # 重建节点链
        parts = [p for p in path.strip('/').split('/') if p]
        node = self.root_node
        for part in parts:
            if part not in node.children:
                self._load_children(node, '/'.join([''] + parts[:parts.index(part)]))
            if part in node.children:
                node = node.children[part]
            else:
                break
        self._current_node = node
        self._load_children(node, path)
        return node

    def go_up(self):
        if self._current_node and self._current_node.parent:
            parent = self._current_node.parent
            new_path = '/'.join(self._current_path.rstrip('/').split('/')[:-1]) or '/'
            self._current_path = new_path
            self._current_node = parent
            self._load_children(parent, new_path)
            return parent
        return None

    def get_full_path(self, node):
        """获取节点的绝对路径"""
        if node is None or node == self.root_node:
            return '/'
        parts = []
        n = node
        while n and n != self.root_node:
            parts.append(n.name)
            n = n.parent
        parts.reverse()
        return '/' + '/'.join(parts) if parts else '/'

    def get_display_path(self, node):
        """获取用户友好的显示路径"""
        full = self.get_full_path(node)
        user = self.current_user
        if user and full.startswith('/' + user):
            home = full[len('/' + user):]
            return '~' + home if home else '~'
        return full

    # -- 系统信息 --
    def get_system_stats(self):
        return self.core.get_system_stats()

    # -- 回收站代理 --
    @property
    def recycle_bin(self):
        return self.core.recycle_bin

    def restore_from_trash(self, key):
        return self.core.restore_from_trash(key, self._current_path, self.current_user)

    def empty_trash(self):
        self.core.empty_trash()


# ============================================================
# 现代化GUI界面
# ============================================================

class ModernFileSystemGUI:
    """Windows 11 风格文件系统模拟界面 - 底层使用UnixCore"""

    def __init__(self):
        self.fs = FileSystemAdapter()

        if BOOTSTRAP_AVAILABLE:
            self.win = tkb.Window(themename="flatly")
        else:
            self.win = tk.Tk()

        try:
            self.win.iconbitmap("unifs.ico")
        except:
            pass

        self.win.title("UniFS - UNIX 文件系统模拟器")
        self.win.geometry("1300x1080")
        self.win.minsize(950, 550)

        self.COLORS = {
            "bg": "#fafafa", "sidebar": "#f3f3f3", "card": "#ffffff",
            "text": "#1a1a1a", "text_secondary": "#666666",
            "accent": "#0067c0", "accent_hover": "#0056a6",
            "border": "#e0e0e0", "active_bg": "#e8f4fd",
            "danger": "#d32f2f", "success": "#107c10",
            "warning": "#f09b00", "hover": "#f0f0f0",
        }

        self.selected_file = None
        self.clipboard = None
        self.tutorial_shown = False

        # 命令行桥接
        self.cmd_bridge = CommandBridge(self.fs.core, self)

        self._build_ui()
        self._refresh_all()
        self._log("UniFS 文件系统已就绪 - 底层使用UNIX核心数据结构(超级块/i节点/混合索引/成组链接)")
        self._log(f"镜像文件: {self.fs.core.img_path}")
        self._log(f"本地目录: {DATA_ROOT}")
        self._log("提示: 点击 [登录] 开始使用")

    # ============================================================
    # UI构建 (与原来一致)
    # ============================================================

    def _build_ui(self):
        bg = self.COLORS["bg"]
        sidebar_bg = self.COLORS["sidebar"]

        self._build_menubar()

        # --- 工具栏 ---
        toolbar = tk.Frame(self.win, bg=sidebar_bg, height=46)
        toolbar.pack(fill=tk.X, padx=0, pady=0)
        toolbar.pack_propagate(False)

        toolbar_inner = tk.Frame(toolbar, bg=sidebar_bg)
        toolbar_inner.pack(fill=tk.X, padx=10, pady=4)

        tool_buttons = [
            ("上级", self._go_up), ("刷新", self._refresh_all),
            ("复制", self._copy_file), ("粘贴", self._paste_file),
            ("剪切", self._cut_file), ("删除", self._delete_selected),
            ("重命名", self._rename_selected), ("搜索", self._search_dialog),
            ("回收站", self._show_trash), ("属性", self._show_info),
        ]

        for text, cmd in tool_buttons:
            tk.Button(toolbar_inner, text=text, command=cmd,
                     bg=self.COLORS["card"], fg=self.COLORS["text"],
                     font=FONT_UI, relief=tk.FLAT,
                     padx=8, pady=3, cursor="hand2",
                     activebackground=self.COLORS["hover"],
                     activeforeground=self.COLORS["text"], bd=1).pack(side=tk.LEFT, padx=2)

        # --- 地址栏 ---
        addr_frame = tk.Frame(self.win, bg=bg, height=36)
        addr_frame.pack(fill=tk.X, padx=0, pady=(0, 0))
        addr_frame.pack_propagate(False)
        addr_inner = tk.Frame(addr_frame, bg=bg)
        addr_inner.pack(fill=tk.X, padx=8, pady=3)
        self.nav_btns_frame = tk.Frame(addr_inner, bg=bg)
        self.nav_btns_frame.pack(side=tk.LEFT)
        for sym, cmd in [("◀", self._go_back), (">", self._go_forward)]:
            tk.Button(self.nav_btns_frame, text=sym, command=cmd,
                     bg=bg, fg=self.COLORS["text"], font=FONT_UI_MD,
                     relief=tk.FLAT, padx=5, cursor="hand2", bd=0).pack(side=tk.LEFT)
        self.breadcrumb_frame = tk.Frame(addr_inner, bg=bg)
        self.breadcrumb_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 0))
        self.path_label = tk.Label(addr_inner, text="", bg=bg,
                                   fg=self.COLORS["text_secondary"], font=FONT_MONO)
        self.path_label.pack(side=tk.RIGHT, padx=5)
        tk.Frame(self.win, bg=self.COLORS["border"], height=1).pack(fill=tk.X)

        # --- 主内容区 ---
        self.main_pane = tk.PanedWindow(self.win, orient=tk.HORIZONTAL,
                                        bg=self.COLORS["border"],
                                        sashwidth=3, sashrelief=tk.FLAT)
        self.main_pane.pack(fill=tk.BOTH, expand=True, padx=0, pady=0)

        # --- 左侧边栏 ---
        self.sidebar = tk.Frame(self.main_pane, bg=sidebar_bg, width=260)
        self.main_pane.add(self.sidebar, minsize=200)

        sidebar_header = tk.Frame(self.sidebar, bg=sidebar_bg, height=36)
        sidebar_header.pack(fill=tk.X, padx=12, pady=(8, 4))
        sidebar_header.pack_propagate(False)
        tk.Label(sidebar_header, text="导航窗格", font=("Microsoft YaHei UI", 10, "bold"),
                bg=sidebar_bg, fg=self.COLORS["text"]).pack(side=tk.LEFT)

        quick_frame = tk.Frame(self.sidebar, bg=sidebar_bg)
        quick_frame.pack(fill=tk.X, padx=8, pady=2)
        tk.Label(quick_frame, text="快速访问", font=FONT_UI_SM,
                bg=sidebar_bg, fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X, padx=4)
        for text, path in [("桌面(根)", "/"), ("个人目录", "~"), ("回收站", "@trash")]:
            item = tk.Label(quick_frame, text=text, font=FONT_UI_MD,
                           bg=sidebar_bg, fg=self.COLORS["text"],
                           anchor="w", padx=12, pady=4, cursor="hand2")
            item.pack(fill=tk.X)
            item.bind("<Button-1>", lambda e, p=path: self._quick_nav(p))
            self._bind_hover(item, sidebar_bg, self.COLORS["active_bg"])

        tk.Frame(self.sidebar, bg=self.COLORS["border"], height=1).pack(fill=tk.X, padx=12, pady=4)
        tk.Label(self.sidebar, text="目录树", font=FONT_UI_SM,
                bg=sidebar_bg, fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X, padx=12)
        tree_container = tk.Frame(self.sidebar, bg=bg)
        tree_container.pack(fill=tk.BOTH, expand=True, padx=4, pady=2)
        self.dir_tree = ttk.Treeview(tree_container, show="tree",
                                      selectmode="browse", height=15)
        self.dir_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree_scroll = tk.Scrollbar(tree_container, orient=tk.VERTICAL,
                                   command=self.dir_tree.yview, width=8)
        tree_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.dir_tree.configure(yscrollcommand=tree_scroll.set)
        self.dir_tree.bind("<Double-1>", self._on_tree_double_click)
        self.dir_tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.dir_tree.bind("<Button-3>", self._on_tree_right_click)

        # --- 右侧主内容区 ---
        right_frame = tk.Frame(self.main_pane, bg=bg)
        self.main_pane.add(right_frame, minsize=500)

        file_list_frame = tk.Frame(right_frame, bg=bg)
        file_list_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        list_header = tk.Frame(file_list_frame, bg=bg, height=28)
        list_header.pack(fill=tk.X)
        list_header.pack_propagate(False)
        for text, w in [("名称", 350), ("类型", 80), ("大小", 80), ("修改时间", 160)]:
            tk.Label(list_header, text=text, font=FONT_UI_BOLD_SM,
                    bg=bg, fg=self.COLORS["text_secondary"],
                    anchor="w", width=w // 10).pack(side=tk.LEFT, padx=2)
        tk.Frame(file_list_frame, bg=self.COLORS["border"], height=1).pack(fill=tk.X)

        self.file_canvas = tk.Canvas(file_list_frame, bg=bg, highlightthickness=0, bd=0)
        self.file_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        v_scroll = tk.Scrollbar(file_list_frame, orient=tk.VERTICAL,
                                command=self.file_canvas.yview, width=8)
        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.file_canvas.configure(yscrollcommand=v_scroll.set)

        self.file_inner = tk.Frame(self.file_canvas, bg=bg)
        self.file_canvas_window = self.file_canvas.create_window(
            (0, 0), window=self.file_inner, anchor="nw")
        self.file_inner.bind("<Button-3>", self._on_file_area_right_click)
        self.file_canvas.bind("<Button-3>", self._on_file_area_right_click)
        self.file_canvas.bind("<Configure>", self._on_canvas_configure)
        self.file_inner.bind("<Configure>",
                             lambda e: self.file_canvas.configure(
                                 scrollregion=self.file_canvas.bbox("all")))
        self.file_canvas.bind("<Enter>", lambda e: self.file_canvas.bind_all(
            "<MouseWheel>", lambda ev: self.file_canvas.yview_scroll(
                int(-1 * (ev.delta / 120)), "units")))
        self.file_canvas.bind("<Leave>", lambda e: self.file_canvas.unbind_all("<MouseWheel>"))

        # --- 底部状态栏 ---
        status_frame = tk.Frame(self.win, bg=self.COLORS["sidebar"], height=32)
        status_frame.pack(fill=tk.X, padx=0, pady=0)
        status_frame.pack_propagate(False)
        self.status_left = tk.Label(status_frame, text="  就绪  ", font=FONT_UI,
                                     bg=self.COLORS["sidebar"],
                                     fg=self.COLORS["text"], anchor="w")
        self.status_left.pack(side=tk.LEFT, padx=10)
        self.sync_indicator = tk.Label(status_frame, text="🟢 已同步",
                                        font=FONT_UI, bg=self.COLORS["sidebar"],
                                        fg=self.COLORS["success"])
        self.sync_indicator.pack(side=tk.LEFT, padx=6)
        self.author_label = tk.Label(status_frame, text="by liebe-91", font=("Microsoft YaHei UI", 7),
                                     bg=self.COLORS["sidebar"], fg="#aaaaaa")
        self.author_label.pack(side=tk.RIGHT, padx=4)
        self.status_right = tk.Label(status_frame, text="", font=FONT_UI,
                                      bg=self.COLORS["sidebar"],
                                      fg=self.COLORS["text_secondary"], anchor="e")
        self.status_right.pack(side=tk.RIGHT, padx=10)

        # --- 日志面板 ---
        self.log_visible = False
        self.log_frame = tk.Frame(self.win, bg=bg, height=180)
        log_header_frame = tk.Frame(self.log_frame, bg=self.COLORS["sidebar"], height=28)
        log_header_frame.pack(fill=tk.X)
        log_header_frame.pack_propagate(False)
        tk.Label(log_header_frame, text="命令输出", font=("Microsoft YaHei UI", 9, "bold"),
                bg=self.COLORS["sidebar"], fg=self.COLORS["text"]).pack(side=tk.LEFT, padx=10)
        self.log_text = tk.Text(self.log_frame, bg="#1e1e1e", fg="#d4d4d4",
                                font=FONT_MONO, relief=tk.FLAT,
                                borderwidth=0, wrap=tk.WORD, height=8)
        self.log_text.pack(fill=tk.BOTH, expand=True)
        self.toggle_btn = tk.Label(self.win, text="控制台", font=FONT_UI_SM,
                                    bg=self.COLORS["sidebar"],
                                    fg=self.COLORS["text_secondary"],
                                    cursor="hand2", anchor="center", height=1)
        self.toggle_btn.pack(fill=tk.X)
        self.toggle_btn.bind("<Button-1>", self._toggle_log)

        # --- 命令行终端 ---
        cli_frame = tk.Frame(self.win, bg=bg, height=28)
        cli_frame.pack(fill=tk.X, padx=0, pady=0)
        cli_frame.pack_propagate(False)
        tk.Label(cli_frame, text=" $", font=("Consolas", 10, "bold"),
                bg=bg, fg=self.COLORS["accent"]).pack(side=tk.LEFT, padx=(8, 2))
        self.cli_entry = tk.Entry(cli_frame, font=("Consolas", 10),
                                  bg="#1e1e1e", fg="#d4d4d4",
                                  insertbackground="#ffffff",
                                  relief=tk.FLAT, bd=0)
        self.cli_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2, pady=2)
        self.cli_entry.bind("<Return>", self._on_cli_enter)

        self.nav_history = []
        self.nav_history_index = -1

    def _build_menubar(self):
        bg = self.COLORS["card"]
        fg = self.COLORS["text"]
        menubar = tk.Frame(self.win, bg=bg, height=32)
        menubar.pack(fill=tk.X, padx=0, pady=0)
        menubar.pack_propagate(False)

        tk.Label(menubar, text="  UniFS", font=FONT_UI_BOLD,
                bg=bg, fg=self.COLORS["accent"]).pack(side=tk.LEFT, padx=8)

        menus = [
            ("文件", [
                ("登录...", self._login_dialog),
                ("登出", self._logout),
                ("", None),
                ("格式化", self._format_dialog),
                ("", None),
                ("退出", self.win.quit),
            ]),
            ("编辑", [
                ("复制  Ctrl+C", self._copy_file),
                ("剪切  Ctrl+X", self._cut_file),
                ("粘贴  Ctrl+V", self._paste_file),
                ("", None),
                ("删除  Del", self._delete_selected),
                ("重命名  F2", self._rename_selected),
            ]),
            ("视图", [
                ("刷新  F5", self._refresh_all),
                ("上级目录  Up", self._go_up),
                ("", None),
                ("切换控制台", self._toggle_log),
                ("", None),
                ("字体设置...", self._font_settings_dialog),
            ]),
            ("用户", [
                ("新建用户...", self._add_user_dialog),
                ("删除用户...", self._delete_user_dialog),
                ("修改密码...", self._change_password_dialog),
                ("", None),
                ("用户列表", self._list_users),
            ]),
            ("工具", [
                ("搜索  Ctrl+F", self._search_dialog),
                ("", None),
                ("回收站", self._show_trash),
                ("清空回收站", self._empty_trash),
                ("", None),
                ("系统信息", self._show_system_info),
            ]),
            ("帮助", [
                ("入门教程", self._show_tutorial),
                ("", None),
                ("命令参考", self._cmd_help),
                ("关于 UniFS", self._show_about),
            ]),
        ]

        for menu_name, items in menus:
            mb = tk.Menubutton(menubar, text=menu_name, font=FONT_UI,
                              bg=bg, fg=fg, relief=tk.FLAT,
                              padx=12, cursor="hand2",
                              activebackground=self.COLORS["hover"])
            mb.pack(side=tk.LEFT)
            menu = Menu(mb, tearoff=0, bg=self.COLORS["card"],
                       fg=fg, font=FONT_UI,
                       activebackground=self.COLORS["active_bg"],
                       bd=1, relief=tk.FLAT)
            for label_text, cmd in items:
                if not label_text:
                    menu.add_separator()
                else:
                    menu.add_command(label=label_text, command=cmd)
            mb.configure(menu=menu)
            mb.bind("<Enter>", lambda e, m=mb, mn=menu: self._show_menu(e, m, mn))

        self.user_status_label = tk.Label(menubar, text="未登录", font=FONT_UI,
                                          bg=bg, fg=self.COLORS["text_secondary"])
        self.user_status_label.pack(side=tk.RIGHT, padx=12)
        self.is_dark = False

    def _show_menu(self, event, menubutton, menu):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ============================================================
    # 界面刷新
    # ============================================================

    def _refresh_all(self, *args):
        self._refresh_dir_tree()
        self._refresh_file_list()
        self._refresh_breadcrumb()
        self._update_status()
        self._update_disk_info()
        self._update_user_status()
        self._update_sync_indicator()

    def _refresh_dir_tree(self):
        self.dir_tree.delete(*self.dir_tree.get_children())
        if self.fs.root_node:
            self._add_tree_node("", self.fs.root_node, set())
            root_id = self.dir_tree.get_children()[0] if self.dir_tree.get_children() else None
            if root_id:
                self.dir_tree.item(root_id, open=True)
                if self.fs.current_user:
                    for child_id in self.dir_tree.get_children(root_id):
                        text = self.dir_tree.item(child_id, "text")
                        if self.fs.current_user in text:
                            self.dir_tree.item(child_id, open=True)
                            self._select_tree_node(self.fs.current_dir)

    def _add_tree_node(self, parent_id, node, visited):
        if not node:
            return
        if node.inode in visited:
            return
        visited.add(node.inode)
        if not self.fs.is_admin() and self.fs.current_user:
            if node != self.fs.root_node and node.parent == self.fs.root_node and node.name != self.fs.current_user:
                return
        icon = "📁" if node.is_dir else "📄"
        display = f" {icon}  {node.name}"
        node_id = self.dir_tree.insert(parent_id, "end", text=display,
                                        values=(node.inode,))
        # 懒加载子节点
        if node.is_dir and not node.children and node.inode != 0:
            try:
                full = self.fs.get_full_path(node)
                self.fs._load_children(node, full)
            except:
                pass
        if node.is_dir and node.children:
            for name in sorted(node.children.keys()):
                self._add_tree_node(node_id, node.children[name], visited)

    def _select_tree_node(self, target):
        if not target:
            return
        def search(item_id):
            vals = self.dir_tree.item(item_id, "values")
            if vals and int(vals[0]) == target.inode:
                self.dir_tree.selection_set(item_id)
                self.dir_tree.see(item_id)
                return True
            for cid in self.dir_tree.get_children(item_id):
                if search(cid):
                    return True
            return False
        for rid in self.dir_tree.get_children():
            if search(rid):
                break

    def _refresh_file_list(self):
        for widget in self.file_inner.winfo_children():
            widget.destroy()
        cd = self.fs.current_dir
        if not cd:
            return
        # 确保子节点已加载
        if not cd.children and cd.is_dir:
            full = self.fs.get_full_path(cd)
            self.fs._load_children(cd, full)
        if not cd.children:
            empty_lbl = tk.Label(self.file_inner, text="此文件夹为空\n右键可新建文件或文件夹",
                                  font=FONT_UI_MD, fg=self.COLORS["text_secondary"],
                                  bg=self.COLORS["bg"], justify=tk.CENTER)
            empty_lbl.pack(pady=60)
            empty_lbl.bind("<Button-3>", self._on_file_area_right_click)
            return
        items = sorted(cd.children.items(), key=lambda x: (not x[1].is_dir, x[0].lower()))
        for name, node in items:
            self._add_file_row(name, node)

    def _add_file_row(self, name, node):
        bg = self.COLORS["bg"]
        row = tk.Frame(self.file_inner, bg=bg, height=36, cursor="hand2")
        row.pack(fill=tk.X, padx=2, pady=1)
        row.pack_propagate(False)

        icon = "📁" if node.is_dir else "📄"
        tk.Label(row, text=icon, font=("Microsoft YaHei UI", 12),
                bg=bg, width=2, anchor="center").pack(side=tk.LEFT, padx=(8, 4))
        type_text = "文件夹" if node.is_dir else ("文本文档" if name.endswith(".txt") else "文件")
        color = "#0078d4" if node.is_dir else self.COLORS["text"]
        tk.Label(row, text=name, font=FONT_UI_LG, bg=bg, fg=color,
                anchor="w", width=35).pack(side=tk.LEFT, padx=4)
        tk.Label(row, text=type_text, font=FONT_UI_MD, bg=bg,
                fg=self.COLORS["text_secondary"], anchor="w", width=10).pack(side=tk.LEFT, padx=4)
        size_text = self._format_size(node.size) if not node.is_dir else ""
        tk.Label(row, text=size_text, font=FONT_UI_MD, bg=bg,
                fg=self.COLORS["text_secondary"], anchor="w", width=10).pack(side=tk.LEFT, padx=4)
        tk.Label(row, text=node.modify_time, font=FONT_UI_MD, bg=bg,
                fg=self.COLORS["text_secondary"], anchor="w", width=18).pack(side=tk.LEFT, padx=4)

        row.node = node
        for w in row.winfo_children():
            w.bind("<Button-1>", lambda e, r=row: self._on_file_click(r))
            w.bind("<Double-1>", lambda e, r=row: self._on_file_double_click(r))
            w.bind("<Button-3>", lambda e, r=row: self._on_file_right_click(e, r))
            w.bind("<Enter>", lambda e, r=row: self._on_row_hover(r, True))
            w.bind("<Leave>", lambda e, r=row: self._on_row_hover(r, False))

    def _refresh_breadcrumb(self):
        for w in self.breadcrumb_frame.winfo_children():
            w.destroy()
        path_parts = []
        d = self.fs.current_dir
        while d is not None:
            path_parts.append(d)
            d = d.parent
        path_parts.reverse()
        for i, node in enumerate(path_parts):
            if i > 0:
                tk.Label(self.breadcrumb_frame, text=">", font=FONT_UI_XL,
                        bg=self.COLORS["bg"],
                        fg=self.COLORS["text_secondary"]).pack(side=tk.LEFT, padx=2)
            text = "根目录" if i == 0 else node.name
            btn = tk.Label(self.breadcrumb_frame, text=text, font=FONT_UI_MD,
                          bg=self.COLORS["bg"], fg=self.COLORS["accent"], cursor="hand2")
            btn.pack(side=tk.LEFT, padx=2)
            btn.bind("<Button-1>", lambda e, n=node: self._navigate_to_node(n))
            self._bind_hover(btn, self.COLORS["bg"], self.COLORS["hover"])
        self.path_label.configure(text=self.fs.get_full_path(self.fs.current_dir))

    def _update_status(self):
        cd = self.fs.current_dir
        if cd:
            item_count = len(cd.children) if cd.children else 0
            self.status_left.configure(
                text=f"  {item_count} 个项目  |  {self.fs.get_full_path(cd)}")

    def _update_disk_info(self):
        stats = self.fs.get_system_stats()
        self.status_right.configure(
            text=f"磁盘: {stats['used_space_mb']:.1f}MB / {stats['total_space_mb']:.1f}MB  |  UniFS v4.0")

    def _update_user_status(self):
        if self.fs.current_user:
            self.user_status_label.configure(
                text=f"当前: {self.fs.current_user}", fg=self.COLORS["accent"])
        else:
            self.user_status_label.configure(
                text="未登录", fg=self.COLORS["text_secondary"])

    def _update_sync_indicator(self):
        if self.fs.sync_enabled:
            self.sync_indicator.configure(text="🟢 已同步", fg=self.COLORS["success"])
        else:
            self.sync_indicator.configure(text="🔴 离线", fg=self.COLORS["danger"])

    def _log(self, message):
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{ts}] {message}\n")
        self.log_text.see(tk.END)

    # ============================================================
    # 工具方法
    # ============================================================

    def _format_size(self, size):
        if size < 1024:
            return f"{size} B"
        elif size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        else:
            return f"{size / (1024 * 1024):.1f} MB"

    def _bind_hover(self, widget, normal_bg, hover_bg):
        widget.bind("<Enter>", lambda e: widget.configure(bg=hover_bg))
        widget.bind("<Leave>", lambda e: widget.configure(bg=normal_bg))

    def _add_to_history(self, node):
        if self.nav_history_index < len(self.nav_history) - 1:
            self.nav_history = self.nav_history[:self.nav_history_index + 1]
        self.nav_history.append(node)
        self.nav_history_index = len(self.nav_history) - 1

    def _can_access(self, node):
        u = self.fs.current_user
        if not u or self.fs.is_admin():
            return True
        cur = node
        while cur.parent and cur.parent != self.fs.root_node:
            cur = cur.parent
        return (cur.parent == self.fs.root_node and cur.name == u) or node == self.fs.root_node

    def _navigate_to_node(self, node, add_history=True):
        if node and node.is_dir:
            if not self._can_access(node):
                self._log("权限不足：不能访问其他用户的目录")
                return
            full_path = self.fs.get_full_path(node)
            self.fs.navigate_to(full_path)
            if add_history and self.fs.current_dir != node:
                self._add_to_history(node)
            self.fs.current_dir = node
            self._refresh_all()

    def _navigate_to_path(self, path, add_history=True):
        try:
            node = self.fs.navigate_to(path)
            if node:
                if add_history:
                    self._add_to_history(node)
                self._refresh_all()
        except Exception as e:
            self._log(f"错误: {e}")

    def _go_up(self, *args):
        if self.fs.current_dir and self.fs.current_dir.parent:
            self._navigate_to_node(self.fs.current_dir.parent)

    def _go_back(self, *args):
        if self.nav_history_index > 0:
            self.nav_history_index -= 1
            node = self.nav_history[self.nav_history_index]
            full = self.fs.get_full_path(node)
            self.fs.navigate_to(full)
            self.fs.current_dir = node
            self._refresh_all()

    def _go_forward(self, *args):
        if self.nav_history_index < len(self.nav_history) - 1:
            self.nav_history_index += 1
            node = self.nav_history[self.nav_history_index]
            full = self.fs.get_full_path(node)
            self.fs.navigate_to(full)
            self.fs.current_dir = node
            self._refresh_all()

    def _quick_nav(self, path):
        try:
            if path == "~":
                if not self.fs.current_user:
                    messagebox.showwarning("未登录", "请先登录！")
                    return
                self._navigate_to_path(path)
            elif path == "@trash":
                self._show_trash()
                return
            else:
                self._navigate_to_path(path)
        except Exception as e:
            self._log(f"错误: {e}")

    def _toggle_log(self, *args):
        if self.log_visible:
            self.log_frame.pack_forget()
            self.toggle_btn.configure(text="控制台")
        else:
            self.log_frame.pack(fill=tk.X, before=self.toggle_btn)
            self.toggle_btn.configure(text="控制台 - 点击收起")
        self.log_visible = not self.log_visible

    def _on_canvas_configure(self, event):
        self.file_canvas.itemconfig(self.file_canvas_window, width=event.width)

    # ============================================================
    # 文件列表事件
    # ============================================================

    def _on_file_click(self, row):
        for child in self.file_inner.winfo_children():
            child.configure(bg=self.COLORS["bg"])
        row.configure(bg=self.COLORS["active_bg"])
        self.selected_file = row.node

    def _on_file_double_click(self, row):
        node = row.node
        if node.is_dir:
            self._navigate_to_node(node)
        else:
            self._open_file_content(node)

    def _on_file_right_click(self, event, row):
        self.selected_file = row.node
        self._show_context_menu(event)
        return "break"

    def _on_file_area_right_click(self, event):
        if event.widget != self.file_inner and event.widget != self.file_canvas:
            return
        self.selected_file = None
        self._show_context_menu(event)

    def _on_row_hover(self, row, hover):
        if not hasattr(self, 'selected_file') or self.selected_file is None:
            row.configure(bg=self.COLORS["hover"] if hover else self.COLORS["bg"])
        elif self.selected_file != row.node:
            row.configure(bg=self.COLORS["hover"] if hover else self.COLORS["bg"])

    def _open_file_content(self, node):
        if node.is_dir:
            self._navigate_to_node(node)
            return
        dialog = tk.Toplevel(self.win)
        dialog.title(f"{node.name} - 记事本")
        dialog.geometry("760x560")
        dialog.configure(bg="#f0f0f0")

        editor_font_size = EDITOR_FONT_SIZE
        editor_font_family = EDITOR_FONT_FAMILY

        # 记事本风格菜单栏
        nb_menubar = tk.Frame(dialog, bg="#f0f0f0", height=24)
        nb_menubar.pack(fill=tk.X)
        nb_menubar.pack_propagate(False)
        for menu_name, items in [
            ("文件(F)", [("保存(S)  Ctrl+S", None), ("", None), ("退出(X)", dialog.destroy)]),
            ("编辑(E)", [("撤销(U)  Ctrl+Z", lambda: editor.event_generate("<<Undo>>")),
                         ("", None),
                         ("全选(A)  Ctrl+A", lambda: editor.tag_add("sel", "1.0", "end") and editor.mark_set("insert", "1.0"))]),
            ("查看(V)", [("放大  Ctrl++", None), ("缩小  Ctrl+-", None), ("", None), ("字体...", None)]),
        ]:
            mb = tk.Menubutton(nb_menubar, text=menu_name, font=("Microsoft YaHei UI", 9),
                              bg="#f0f0f0", fg="#000000", relief=tk.FLAT,
                              padx=8, activebackground="#cce8ff")
            mb.pack(side=tk.LEFT)
            m = Menu(mb, tearoff=0, font=("Microsoft YaHei UI", 9))
            for lbl, cmd in items:
                if not lbl:
                    m.add_separator()
                elif lbl.startswith("保存"):
                    m.add_command(label=lbl, command=lambda: save())
                elif lbl.startswith("放大"):
                    m.add_command(label=lbl, command=lambda: change_font_size(1))
                elif lbl.startswith("缩小"):
                    m.add_command(label=lbl, command=lambda: change_font_size(-1))
                elif lbl.startswith("字体"):
                    m.add_command(label=lbl, command=lambda: choose_editor_font())
                else:
                    m.add_command(label=lbl)
            mb.configure(menu=m)

        def change_font_size(delta):
            nonlocal editor_font_size
            new_size = editor_font_size + delta
            if 8 <= new_size <= 48:
                editor_font_size = new_size
                editor.configure(font=(editor_font_family, editor_font_size))
                line_nums.configure(font=(editor_font_family, editor_font_size))

        def choose_editor_font():
            nonlocal editor_font_family, editor_font_size
            fd = tk.Toplevel(dialog)
            fd.title("选择编辑器字体")
            fd.geometry("420x300")
            fd.configure(bg=self.COLORS["card"])
            fd.transient(dialog)
            fd.grab_set()

            tk.Label(fd, text="选择字体", font=("Microsoft YaHei UI", 12, "bold"),
                    bg=self.COLORS["card"], fg=self.COLORS["text"]).pack(pady=(12, 4))

            av_fonts = sorted(tkfont.families())
            font_var = tk.StringVar(value=editor_font_family)
            cb = ttk.Combobox(fd, textvariable=font_var, values=av_fonts,
                             font=("Microsoft YaHei UI", 11), width=30)
            cb.pack(fill=tk.X, padx=30, pady=4)

            preview = tk.Label(fd, text="  Hello 你好 123 代码Code  ",
                              font=(editor_font_family, 14),
                              bg=self.COLORS["bg"], fg=self.COLORS["text"],
                              relief=tk.SUNKEN, bd=1, padx=8, pady=10)
            preview.pack(fill=tk.X, padx=30, pady=10)

            def update_preview(*args):
                f = font_var.get()
                try:
                    preview.configure(font=(f, 14))
                except:
                    pass

            font_var.trace("w", update_preview)

            btn_frame = tk.Frame(fd, bg=self.COLORS["card"])
            btn_frame.pack(pady=12)

            def apply_font():
                nonlocal editor_font_family
                global EDITOR_FONT_FAMILY
                new_f = font_var.get()
                if new_f:
                    editor_font_family = new_f
                    EDITOR_FONT_FAMILY = new_f
                    save_state()
                    editor.configure(font=(editor_font_family, editor_font_size))
                    line_nums.configure(font=(editor_font_family, editor_font_size))
                fd.destroy()

            tk.Button(btn_frame, text="应用", command=apply_font,
                     bg=self.COLORS["accent"], fg="white",
                     font=("Microsoft YaHei UI", 12), relief=tk.FLAT,
                     padx=20, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=6)
            tk.Button(btn_frame, text="取消", command=fd.destroy,
                     bg=self.COLORS["card"], fg=self.COLORS["text"],
                     font=("Microsoft YaHei UI", 11), relief=tk.FLAT,
                     padx=20, pady=6, cursor="hand2", bd=1).pack(side=tk.LEFT, padx=6)

        # 编辑区
        main_editor = tk.Frame(dialog, bg="white", bd=1, relief=tk.SUNKEN)
        main_editor.pack(fill=tk.BOTH, expand=True, padx=4, pady=(0, 4))

        line_nums = tk.Text(main_editor, width=5, font=(editor_font_family, editor_font_size),
                           bg="#f0f0f0", fg="#666666", relief=tk.FLAT,
                           state=tk.DISABLED, wrap=tk.NONE, takefocus=0)
        line_nums.pack(side=tk.LEFT, fill=tk.Y)

        editor = tk.Text(main_editor, font=(editor_font_family, editor_font_size),
                        bg="white", fg="#000000",
                        insertbackground="black",
                        relief=tk.FLAT, borderwidth=0, wrap=tk.NONE, undo=True)

        v_scroll = tk.Scrollbar(main_editor, orient=tk.VERTICAL, command=editor.yview)
        h_scroll = tk.Scrollbar(main_editor, orient=tk.HORIZONTAL, command=editor.xview)
        editor.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)
        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        editor.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        status = tk.Label(dialog, text="第 1 行, 第 1 列", font=("Microsoft YaHei UI", 9),
                         bg="#f0f0f0", fg="#444444", anchor="w",
                         relief=tk.SUNKEN, bd=1, padx=8)
        status.pack(fill=tk.X, padx=2, pady=(0, 2))

        # 从UnixCore读取文件内容
        try:
            content = self.fs.read_file(node.name)
            content = content.decode("utf-8", errors="replace")
        except:
            content = ""
        editor.insert("1.0", content)

        def update_line_numbers(*args):
            lines = editor.get("1.0", "end-1c").count("\n") + 1
            line_nums.configure(state=tk.NORMAL)
            line_nums.delete("1.0", tk.END)
            for i in range(1, lines + 1):
                line_nums.insert(tk.END, f"{i}\n")
            line_nums.configure(state=tk.DISABLED)
            line_nums.yview_moveto(editor.yview()[0])
            pos = editor.index(tk.INSERT)
            lin, col = pos.split(".")
            status.configure(text=f"第 {lin} 行, 第 {int(col)+1} 列")

        editor.bind("<KeyRelease>", update_line_numbers)
        editor.bind("<ButtonRelease-1>", update_line_numbers)
        editor.bind("<MouseWheel>", lambda e: editor.after_idle(update_line_numbers))

        def save():
            if node.owner != self.fs.current_user and not self.fs.is_admin():
                messagebox.showerror("权限不足", "你不是该文件的所有者！", parent=dialog)
                return
            new_content = editor.get("1.0", "end-1c")
            self.fs.write_file(node.name, new_content.encode("utf-8"))
            # 更新视图节点
            node.size = len(new_content.encode("utf-8"))
            node.modify_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._log(f"保存文件: {node.name} ({node.size} 字节)")
            dialog.destroy()
            self._refresh_all()

        dialog.bind("<Control-s>", lambda e: save())
        dialog.bind("<Control-S>", lambda e: save())
        dialog.bind("<Control-plus>", lambda e: change_font_size(1))
        dialog.bind("<Control-equal>", lambda e: change_font_size(1))
        dialog.bind("<Control-minus>", lambda e: change_font_size(-1))

        def ctrl_scroll(event):
            if event.delta > 0:
                change_font_size(1)
            else:
                change_font_size(-1)
        dialog.bind("<Control-MouseWheel>", ctrl_scroll)

        update_line_numbers()
        dialog.focus_force()
        editor.focus_set()
        editor.mark_set(tk.INSERT, "1.0")

    def _show_context_menu(self, event):
        menu = Menu(self.win, tearoff=0, bg=self.COLORS["card"],
                   fg=self.COLORS["text"], font=FONT_UI_MD,
                   activebackground=self.COLORS["active_bg"], bd=1, relief=tk.FLAT)
        logged_in = self.fs.current_user is not None
        has_selection = self.selected_file is not None

        if has_selection:
            menu.add_command(label="打开", command=lambda: self._open_file_content(self.selected_file))
            menu.add_separator()
            menu.add_command(label="复制", command=self._copy_file)
            menu.add_command(label="剪切", command=self._cut_file)
            menu.add_separator()
            menu.add_command(label="重命名", command=self._rename_selected)
            menu.add_command(label="删除", command=self._delete_selected)
            menu.add_separator()
            menu.add_command(label="属性", command=self._show_info)
        else:
            menu.add_command(label="新建文件", command=self._create_file_dialog,
                           state="normal" if logged_in else "disabled")
            menu.add_command(label="新建文件夹", command=self._mkdir_dialog,
                           state="normal" if logged_in else "disabled")
            if self.clipboard:
                menu.add_separator()
                menu.add_command(label="粘贴", command=self._paste_file)
        menu.add_separator()
        menu.add_command(label="刷新", command=self._refresh_all)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ============================================================
    # 目录树事件
    # ============================================================

    def _on_tree_select(self, event):
        sel = self.dir_tree.selection()
        if not sel:
            return
        vals = self.dir_tree.item(sel[0], "values")
        if not vals:
            return
        inode_num = int(vals[0])
        node = self._find_node_by_inode(self.fs.root_node, inode_num, set())
        if node:
            self.selected_file = node

    def _find_node_by_inode(self, root, inode_num, visited):
        if root.inode in visited:
            return None
        visited.add(root.inode)
        if root.inode == inode_num:
            return root
        if root.is_dir and root.children:
            for child in root.children.values():
                r = self._find_node_by_inode(child, inode_num, visited)
                if r:
                    return r
        return None

    def _on_tree_double_click(self, event):
        sel = self.dir_tree.selection()
        if not sel:
            return
        vals = self.dir_tree.item(sel[0], "values")
        if not vals:
            return
        node = self._find_node_by_inode(self.fs.root_node, int(vals[0]), set())
        if node and node.is_dir:
            self._navigate_to_node(node)

    def _on_tree_right_click(self, event):
        self._on_tree_select(event)
        self._show_context_menu(event)

    # ============================================================
    # 文件操作 (全部委托给UnixCore)
    # ============================================================

    def _check_login(self):
        if not self.fs.current_user:
            messagebox.showwarning("未登录", "请先登录！")
            return False
        return True

    def _copy_file(self, *args):
        if not self._check_login():
            return
        if not self.selected_file:
            self._log("未选中任何文件")
            return
        if self.selected_file == self.fs.root_node:
            return
        self.clipboard = {"node": self.selected_file, "action": "copy"}
        self._log(f"已复制: {self.selected_file.name}")

    def _cut_file(self, *args):
        if not self._check_login():
            return
        if not self.selected_file:
            self._log("未选中任何文件")
            return
        if self.selected_file == self.fs.root_node:
            return
        self.clipboard = {"node": self.selected_file, "action": "cut"}
        self._log(f"已剪切: {self.selected_file.name}")

    def _paste_file(self, *args):
        if not self._check_login():
            return
        if not self.clipboard:
            self._log("剪贴板为空")
            return
        source = self.clipboard["node"]
        action = self.clipboard["action"]
        src_path = self.fs.get_full_path(source.parent)
        dst_path = self.fs._current_path

        try:
            if action == "copy":
                self.fs.copy_entry(source.name, src_path, dst_path)
                self._log(f"已粘贴(复制): {source.name}")
            elif action == "cut":
                self.fs.move_entry(source.name, src_path, dst_path)
                self.clipboard = None
                self._log(f"已粘贴(移动): {source.name}")
            self._refresh_all()
        except Exception as e:
            self._log(f"粘贴失败: {e}")
            messagebox.showerror("错误", str(e))

    def _delete_selected(self, *args):
        if not self._check_login():
            return
        if not self.selected_file:
            self._log("未选中任何文件")
            return
        if self.selected_file == self.fs.root_node:
            return
        if self.selected_file.parent == self.fs.root_node and self.selected_file.name in self.fs.users:
            self._log("不能删除系统目录")
            return
        node = self.selected_file
        if node.owner != self.fs.current_user and not self.fs.is_admin():
            messagebox.showerror("权限不足", "你不是该文件的所有者！")
            return
        confirm = messagebox.askyesno("确认删除",
                                       f"确定要将 '{node.name}' 移到回收站吗？\n\n"
                                       "你可以从回收站恢复或彻底删除。")
        if confirm:
            try:
                self.fs.delete_entry(node.name, to_trash=True)
                self.selected_file = None
                self._log(f"已移至回收站: {node.name}")
                self._refresh_all()
            except Exception as e:
                self._log(f"删除失败: {e}")
                messagebox.showerror("错误", str(e))

    def _rename_selected(self, *args):
        if not self._check_login():
            return
        if not self.selected_file:
            self._log("未选中任何文件")
            return
        node = self.selected_file
        if node == self.fs.root_node:
            return
        if node.parent == self.fs.root_node and node.name in self.fs.users:
            self._log("不能重命名系统目录")
            return
        new_name = simpledialog.askstring("重命名", f"为 '{node.name}' 输入新名称:",
                                           initialvalue=node.name, parent=self.win)
        if new_name and new_name != node.name:
            if new_name in node.parent.children:
                messagebox.showerror("错误", f"'{new_name}' 已存在！")
                return
            try:
                self.fs.rename_entry(node.name, new_name)
                self._log(f"重命名: {node.name} → {new_name}")
                self._refresh_all()
            except Exception as e:
                self._log(f"重命名失败: {e}")
                messagebox.showerror("错误", str(e))

    def _show_info(self, *args):
        if not self.selected_file:
            return
        node = self.selected_file
        # 从UnixCore获取详细信息
        try:
            disk_inode = self.fs.core.read_inode_disk(node.inode)
            blocks_used = sum(1 for a in disk_inode.di_addr if a != 0)
        except:
            blocks_used = 0
        info = (f"名称:     {node.name}\n"
                f"类型:     {'目录' if node.is_dir else '文件'}\n"
                f"Inode:    #{node.inode}\n"
                f"所有者:   {node.owner}\n"
                f"大小:     {self._format_size(node.size)}\n"
                f"权限:     {node.mode}\n"
                f"占用块:   {blocks_used}\n"
                f"创建时间: {node.create_time}\n"
                f"修改时间: {node.modify_time}")
        messagebox.showinfo("属性", info)

    # ============================================================
    # 回收站
    # ============================================================

    def _show_trash(self, *args):
        if not self.fs.recycle_bin:
            messagebox.showinfo("回收站", "回收站为空")
            return
        dialog = tk.Toplevel(self.win)
        dialog.title("回收站")
        dialog.geometry("620x520")
        dialog.configure(bg=self.COLORS["card"])
        tk.Label(dialog, text="回收站", font=("Microsoft YaHei UI", 14, "bold"),
                bg=self.COLORS["card"], fg=self.COLORS["text"]).pack(pady=10)
        listbox = tk.Listbox(dialog, font=FONT_UI_MD, bg=self.COLORS["bg"],
                            fg=self.COLORS["text"], selectbackground=self.COLORS["active_bg"],
                            relief=tk.FLAT, bd=0, height=12)
        listbox.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)
        keys = list(self.fs.recycle_bin.keys())
        for key in keys:
            info = self.fs.recycle_bin[key]
            icon = "📁" if info['is_dir'] else "📄"
            display = f"  {icon}  {info['name']}  ({self._format_size(info['size'])})  -  {info['owner']}"
            listbox.insert(tk.END, display)
        btn_frame = tk.Frame(dialog, bg=self.COLORS["card"], padx=16, pady=8)
        btn_frame.pack(fill=tk.X)

        def restore():
            sel = listbox.curselection()
            if not sel:
                messagebox.showinfo("提示", "请先选择一个项目", parent=dialog)
                return
            key = keys[sel[0]]
            info = self.fs.recycle_bin[key]
            if self.fs.restore_from_trash(key):
                SyncManager.restore_local_from_trash(info['name'],
                    self.fs._current_path.lstrip('/'))
                self._log(f"恢复: {info['name']}")
                keys.remove(key)
                listbox.delete(sel[0])
                self.fs.core.save_to_disk()
                self._refresh_all()
                if not self.fs.recycle_bin:
                    dialog.destroy()

        def permanent_delete():
            sel = listbox.curselection()
            if not sel:
                messagebox.showinfo("提示", "请先选择一个项目", parent=dialog)
                return
            key = keys[sel[0]]
            info = self.fs.recycle_bin[key]
            if messagebox.askyesno("永久删除",
                                   f"确定永久删除 '{info['name']}' 吗？\n此操作不可恢复！",
                                   parent=dialog):
                try:
                    mem = self.fs.core.iget(info['inode_num'])
                    if info['is_dir']:
                        self.fs.core._delete_directory_recursive(mem)
                    else:
                        self.fs.core.free_file_blocks(mem)
                        mem.di_mode = 0
                        mem.i_flag |= 1
                    self.fs.core.ifree(info['inode_num'])
                    self.fs.core.iput(mem)
                    del self.fs.recycle_bin[key]
                    self.fs.core.save_to_disk()
                    self._log(f"永久删除: {info['name']}")
                    keys.remove(key)
                    listbox.delete(sel[0])
                    self._refresh_all()
                    if not self.fs.recycle_bin:
                        dialog.destroy()
                except Exception as e:
                    self._log(f"错误: {e}")

        def clear_all():
            if messagebox.askyesno("确认", "彻底清空回收站？\n所有项目将被永久删除，不可恢复！", parent=dialog):
                self.fs.empty_trash()
                self._log("回收站已清空")
                dialog.destroy()
                self._refresh_all()

        tk.Button(btn_frame, text="恢复所选", command=restore,
                 bg=self.COLORS["accent"], fg="white", font=FONT_UI_MD,
                 relief=tk.FLAT, padx=12, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="永久删除", command=permanent_delete,
                 bg=self.COLORS["danger"], fg="white", font=FONT_UI_MD,
                 relief=tk.FLAT, padx=12, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="清空全部", command=clear_all,
                 bg="#666666", fg="white", font=FONT_UI_MD,
                 relief=tk.FLAT, padx=12, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="关闭", command=dialog.destroy,
                 bg=self.COLORS["card"], fg=self.COLORS["text"], font=FONT_UI_MD,
                 relief=tk.FLAT, padx=12, pady=3, cursor="hand2",
                 bd=1).pack(side=tk.RIGHT, padx=4)

    def _empty_trash(self, *args):
        if not self.fs.recycle_bin:
            return
        if messagebox.askyesno("确认", "彻底清空回收站？此操作不可恢复！"):
            self.fs.empty_trash()
            self._log("回收站已清空")
            self._refresh_all()

    # ============================================================
    # 搜索
    # ============================================================

    def _search_dialog(self, *args):
        dialog = tk.Toplevel(self.win)
        dialog.title("搜索文件")
        dialog.geometry("500x350")
        dialog.configure(bg=self.COLORS["card"])
        tk.Label(dialog, text="搜索文件和目录", font=("Microsoft YaHei UI", 14, "bold"),
                bg=self.COLORS["card"], fg=self.COLORS["text"]).pack(pady=10)
        search_frame = tk.Frame(dialog, bg=self.COLORS["card"])
        search_frame.pack(fill=tk.X, padx=16)
        entry = tk.Entry(search_frame, font=FONT_UI_LG,
                        bg=self.COLORS["bg"], fg=self.COLORS["text"],
                        relief=tk.FLAT, bd=1)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        entry.focus_set()
        results_list = tk.Listbox(dialog, font=FONT_UI_MD, bg=self.COLORS["bg"],
                                  fg=self.COLORS["text"],
                                  selectbackground=self.COLORS["active_bg"],
                                  relief=tk.FLAT, bd=0)
        results_list.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)
        result_data = []

        def do_search(*args):
            query = entry.get().strip()
            if not query:
                return
            results_list.delete(0, tk.END)
            result_data.clear()
            results = self.fs.search_files(query)
            for item in results:
                icon = "📁" if item['type'] == 'dir' else "📄"
                path_parts = self.fs.core.get_path_parts(item['inode'])
                path = '/'.join(path_parts[:-1]) if len(path_parts) > 1 else '/'
                display = f"  {icon}  {item['name']}  -  {path}"
                results_list.insert(tk.END, display)
                result_data.append(item)
            if not results:
                results_list.insert(tk.END, "  (未找到匹配项)")

        tk.Button(search_frame, text="搜索", command=do_search,
                 bg=self.COLORS["accent"], fg="white", font=FONT_UI_MD,
                 relief=tk.FLAT, padx=12, pady=3, cursor="hand2").pack(side=tk.RIGHT)
        entry.bind("<Return>", do_search)

        def go_to():
            sel = results_list.curselection()
            if not sel or sel[0] >= len(result_data):
                return
            item = result_data[sel[0]]
            path_parts = self.fs.core.get_path_parts(item['inode'])
            if item['type'] == 'dir':
                path = '/' + '/'.join(path_parts)
                self._navigate_to_path(path)
                dialog.destroy()
            else:
                parent_path = '/' + '/'.join(path_parts[:-1])
                self._navigate_to_path(parent_path)
                # 选中文件
                node = self._find_node_by_inode(self.fs.current_dir, item['inode'], set())
                if node:
                    self.selected_file = node
                    self._refresh_all()
                dialog.destroy()

        results_list.bind("<Double-1>", lambda e: go_to())
        btn_frame = tk.Frame(dialog, bg=self.COLORS["card"])
        btn_frame.pack(fill=tk.X, padx=16, pady=8)
        tk.Button(btn_frame, text="转到", command=go_to,
                 bg=self.COLORS["accent"], fg="white", font=FONT_UI_MD,
                 relief=tk.FLAT, padx=15, pady=3, cursor="hand2").pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="关闭", command=dialog.destroy,
                 bg=self.COLORS["card"], fg=self.COLORS["text"], font=FONT_UI_MD,
                 relief=tk.FLAT, padx=15, pady=3, cursor="hand2",
                 bd=1).pack(side=tk.RIGHT, padx=4)

    # ============================================================
    # 对话框
    # ============================================================

    def _login_dialog(self):
        dialog = tk.Toplevel(self.win)
        dialog.title("用户登录")
        dialog.geometry("420x380")
        dialog.configure(bg=self.COLORS["card"])
        dialog.transient(self.win)
        dialog.grab_set()

        header = tk.Frame(dialog, bg=self.COLORS["accent"], height=70)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="登录 UniFS", font=("Microsoft YaHei UI", 17, "bold"),
                bg=self.COLORS["accent"], fg="white").pack(pady=(14, 0))
        tk.Label(header, text="请选择帐户并输入密码", font=("Microsoft YaHei UI", 9),
                bg=self.COLORS["accent"], fg="#cce4ff").pack()

        content = tk.Frame(dialog, bg=self.COLORS["card"], padx=50, pady=16)
        content.pack(fill=tk.X)

        tk.Label(content, text="用户名", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        username_var = tk.StringVar()
        user_entry = tk.Entry(content, textvariable=username_var,
                             font=("Microsoft YaHei UI", 13),
                             bg=self.COLORS["bg"], fg=self.COLORS["text"],
                             relief=tk.FLAT, bd=1)
        user_entry.pack(fill=tk.X, ipady=6, pady=(2, 10))
        user_entry.insert(0, "usr1")
        user_entry.focus_set()

        tk.Label(content, text="密码", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        pass_entry = tk.Entry(content, show="*", font=("Microsoft YaHei UI", 13),
                             bg=self.COLORS["bg"], fg=self.COLORS["text"],
                             relief=tk.FLAT, bd=1)
        pass_entry.pack(fill=tk.X, ipady=6, pady=(2, 10))
        pass_entry.insert(0, "pass1")

        msg_label = tk.Label(content, text="", font=("Microsoft YaHei UI", 9),
                            bg=self.COLORS["card"], fg=self.COLORS["danger"])
        msg_label.pack(pady=(0, 8))

        def do_login():
            username = username_var.get().strip()
            password = pass_entry.get().strip()
            if self.fs.login(username, password):
                self._log(f"用户 {username} 登录成功！底层使用UNIX核心I/O")
                # 同步到本地
                SyncManager.sync_from_core(self.fs.core)
                self._add_to_history(self.fs.current_dir)
                self._refresh_all()
                dialog.destroy()
            else:
                msg_label.configure(text="用户名或密码错误！")
                pass_entry.delete(0, tk.END)
                pass_entry.focus_set()

        tk.Button(content, text="登  录", command=do_login, bg=self.COLORS["accent"],
                 fg="white", font=("Microsoft YaHei UI", 13, "bold"), relief=tk.FLAT,
                 padx=60, pady=8, cursor="hand2").pack(pady=4)

        tk.Label(content, text=f"可用帐户：{', '.join(self.fs.get_user_list()[:8])}",
                font=("Microsoft YaHei UI", 8),
                bg=self.COLORS["card"], fg="#999999").pack(pady=(4, 0))
        tk.Label(content, text="默认密码: pass1 ~ pass8, root密码: rootpass",
                font=("Microsoft YaHei UI", 8),
                bg=self.COLORS["card"], fg="#999999").pack()

        pass_entry.bind("<Return>", lambda e: do_login())
        user_entry.bind("<Return>", lambda e: pass_entry.focus_set())

    def _logout(self):
        if self.fs.current_user:
            username = self.fs.current_user
            self.fs.logout()
            self.selected_file = None
            self.nav_history = [self.fs.current_dir]
            self.nav_history_index = 0
            self._log(f"用户 {username} 已登出")
            self._refresh_all()
        else:
            self._log("当前未登录")

    def _create_file_dialog(self):
        if not self._check_login():
            return
        name = simpledialog.askstring("创建文件", "输入文件名:", parent=self.win)
        if name:
            try:
                if name in self.fs.current_dir.children:
                    raise Exception(f"'{name}' 已存在")
                self.fs.create_file(name)
                self._log(f"创建文件: {name} (已通过UnixCore分配i节点和磁盘块)")
                self._refresh_all()
            except Exception as e:
                messagebox.showerror("错误", str(e))

    def _mkdir_dialog(self):
        if not self._check_login():
            return
        name = simpledialog.askstring("创建目录", "输入目录名:", parent=self.win)
        if name:
            try:
                if name in self.fs.current_dir.children:
                    raise Exception(f"'{name}' 已存在")
                self.fs.mkdir(name)
                self._log(f"创建目录: {name} (已通过UnixCore分配i节点)")
                self._refresh_all()
            except Exception as e:
                messagebox.showerror("错误", str(e))

    # ============================================================
    # 用户管理对话框
    # ============================================================

    def _add_user_dialog(self):
        dialog = tk.Toplevel(self.win)
        dialog.title("新建用户")
        dialog.geometry("380x500")
        dialog.configure(bg=self.COLORS["card"])
        dialog.transient(self.win)
        dialog.grab_set()

        header = tk.Frame(dialog, bg=self.COLORS["accent"], height=60)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="新建用户", font=("Microsoft YaHei UI", 15, "bold"),
                bg=self.COLORS["accent"], fg="white").pack(pady=(12, 0))

        c = tk.Frame(dialog, bg=self.COLORS["card"], padx=40, pady=12)
        c.pack(fill=tk.X)

        tk.Label(c, text="用户名", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        name_entry = tk.Entry(c, font=("Microsoft YaHei UI", 12),
                             bg=self.COLORS["bg"], fg=self.COLORS["text"],
                             relief=tk.FLAT, bd=1)
        name_entry.pack(fill=tk.X, ipady=5, pady=(2, 8))
        name_entry.focus_set()

        tk.Label(c, text="密码", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        pw_entry = tk.Entry(c, show="*", font=("Microsoft YaHei UI", 12),
                           bg=self.COLORS["bg"], fg=self.COLORS["text"],
                           relief=tk.FLAT, bd=1)
        pw_entry.pack(fill=tk.X, ipady=5, pady=(2, 8))

        tk.Label(c, text="确认密码", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        pw2_entry = tk.Entry(c, show="*", font=("Microsoft YaHei UI", 12),
                            bg=self.COLORS["bg"], fg=self.COLORS["text"],
                            relief=tk.FLAT, bd=1)
        pw2_entry.pack(fill=tk.X, ipady=5, pady=(2, 10))

        msg = tk.Label(c, text="", font=("Microsoft YaHei UI", 9),
                      bg=self.COLORS["card"], fg=self.COLORS["danger"])
        msg.pack()

        def do_add():
            username = name_entry.get().strip()
            pw1 = pw_entry.get()
            pw2 = pw2_entry.get()
            if not username:
                msg.configure(text="请输入用户名！")
                return
            if pw1 != pw2:
                msg.configure(text="两次密码不一致！")
                return
            try:
                self.fs.add_user(username, pw1)
                self._log(f"新增用户: {username}")
                self._refresh_all()
                dialog.destroy()
            except Exception as e:
                msg.configure(text=str(e))

        tk.Button(c, text="创  建", command=do_add, bg=self.COLORS["accent"],
                 fg="white", font=("Microsoft YaHei UI", 12, "bold"), relief=tk.FLAT,
                 padx=40, pady=5, cursor="hand2").pack(pady=8)
        name_entry.bind("<Return>", lambda e: pw_entry.focus_set())

    def _delete_user_dialog(self):
        users = self.fs.get_user_list()
        if not users:
            messagebox.showinfo("提示", "没有可删除的用户")
            return

        dialog = tk.Toplevel(self.win)
        dialog.title("删除用户")
        dialog.geometry("380x250")
        dialog.configure(bg=self.COLORS["card"])
        dialog.transient(self.win)
        dialog.grab_set()

        header = tk.Frame(dialog, bg=self.COLORS["danger"], height=60)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="删除用户", font=("Microsoft YaHei UI", 15, "bold"),
                bg=self.COLORS["danger"], fg="white").pack(pady=(12, 0))
        tk.Label(header, text="该用户的数据将移入回收站", font=("Microsoft YaHei UI", 9),
                bg=self.COLORS["danger"], fg="#ffcccc").pack()

        c = tk.Frame(dialog, bg=self.COLORS["card"], padx=40, pady=16)
        c.pack(fill=tk.X)
        tk.Label(c, text="选择要删除的用户", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)

        user_var = tk.StringVar(value=users[0])
        combo = tk.OptionMenu(c, user_var, *users)
        combo.configure(font=("Microsoft YaHei UI", 12), bg=self.COLORS["bg"],
                       fg=self.COLORS["text"], relief=tk.FLAT)
        combo.pack(fill=tk.X, pady=8)

        msg = tk.Label(c, text="", font=("Microsoft YaHei UI", 9),
                      bg=self.COLORS["card"], fg=self.COLORS["danger"])
        msg.pack()

        def do_delete():
            username = user_var.get()
            if self.fs.current_user == username:
                msg.configure(text="不能删除当前登录的用户！")
                return
            if messagebox.askyesno("确认删除", f"确定删除用户 {username} 吗？", parent=dialog):
                try:
                    self.fs.delete_user(username)
                    self._log(f"已删除用户: {username}")
                    self._refresh_all()
                    dialog.destroy()
                except Exception as e:
                    msg.configure(text=str(e))

        tk.Button(c, text="确认删除", command=do_delete, bg=self.COLORS["danger"],
                 fg="white", font=("Microsoft YaHei UI", 12, "bold"), relief=tk.FLAT,
                 padx=40, pady=5, cursor="hand2").pack(pady=10)

    def _change_password_dialog(self):
        users = self.fs.get_user_list()
        if not users:
            messagebox.showinfo("提示", "没有可用的用户")
            return

        dialog = tk.Toplevel(self.win)
        dialog.title("修改密码")
        dialog.geometry("380x330")
        dialog.configure(bg=self.COLORS["card"])
        dialog.transient(self.win)
        dialog.grab_set()

        header = tk.Frame(dialog, bg=self.COLORS["warning"], height=60)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="修改密码", font=("Microsoft YaHei UI", 15, "bold"),
                bg=self.COLORS["warning"], fg="white").pack(pady=(12, 0))

        c = tk.Frame(dialog, bg=self.COLORS["card"], padx=40, pady=12)
        c.pack(fill=tk.X)

        tk.Label(c, text="用户名", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        user_var = tk.StringVar(value=users[0])
        combo = tk.OptionMenu(c, user_var, *users)
        combo.configure(font=("Microsoft YaHei UI", 12), bg=self.COLORS["bg"],
                       fg=self.COLORS["text"], relief=tk.FLAT)
        combo.pack(fill=tk.X, pady=(2, 8))

        tk.Label(c, text="原密码", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        old_pw = tk.Entry(c, show="*", font=("Microsoft YaHei UI", 12),
                         bg=self.COLORS["bg"], fg=self.COLORS["text"],
                         relief=tk.FLAT, bd=1)
        old_pw.pack(fill=tk.X, ipady=5, pady=(2, 8))

        tk.Label(c, text="新密码", font=("Microsoft YaHei UI", 10),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"],
                anchor="w").pack(fill=tk.X)
        new_pw = tk.Entry(c, show="*", font=("Microsoft YaHei UI", 12),
                         bg=self.COLORS["bg"], fg=self.COLORS["text"],
                         relief=tk.FLAT, bd=1)
        new_pw.pack(fill=tk.X, ipady=5, pady=(2, 10))

        msg = tk.Label(c, text="", font=("Microsoft YaHei UI", 9),
                      bg=self.COLORS["card"], fg=self.COLORS["danger"])
        msg.pack()

        def do_change():
            username = user_var.get()
            old_p = old_pw.get()
            new_p = new_pw.get()
            if not new_p:
                msg.configure(text="请输入新密码！")
                return
            try:
                self.fs.change_password(username, old_p, new_p)
                self._log(f"用户 {username} 密码已修改")
                dialog.destroy()
            except Exception as e:
                msg.configure(text=str(e))

        tk.Button(c, text="修  改", command=do_change, bg=self.COLORS["warning"],
                 fg="white", font=("Microsoft YaHei UI", 12, "bold"), relief=tk.FLAT,
                 padx=40, pady=5, cursor="hand2").pack(pady=8)

    def _list_users(self, *args):
        users = self.fs.get_user_list()
        if not users:
            messagebox.showinfo("用户列表", "(空)")
            return

        dialog = tk.Toplevel(self.win)
        dialog.title("用户列表")
        dialog.geometry("400x380")
        dialog.configure(bg=self.COLORS["card"])
        dialog.transient(self.win)
        dialog.grab_set()

        header = tk.Frame(dialog, bg=self.COLORS["accent"], height=56)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="用户列表", font=("Microsoft YaHei UI", 15, "bold"),
                bg=self.COLORS["accent"], fg="white").pack(pady=(10, 0))
        tk.Label(header, text=f"共 {len(users)} 个用户",
                font=("Microsoft YaHei UI", 9),
                bg=self.COLORS["accent"], fg="#cce4ff").pack()

        listbox = tk.Listbox(dialog, font=("Microsoft YaHei UI", 12),
                            bg=self.COLORS["bg"], fg=self.COLORS["text"],
                            selectbackground=self.COLORS["active_bg"],
                            relief=tk.FLAT, bd=0, height=10)
        listbox.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)

        for i, u in enumerate(users):
            current = " [当前]" if u == self.fs.current_user else ""
            listbox.insert(tk.END, f"  👤  {u}{current}")

        btn_frame = tk.Frame(dialog, bg=self.COLORS["card"], padx=16, pady=10)
        btn_frame.pack(fill=tk.X)
        tk.Button(btn_frame, text="关闭", command=dialog.destroy,
                 bg=self.COLORS["accent"], fg="white",
                 font=("Microsoft YaHei UI", 11), relief=tk.FLAT,
                 padx=20, pady=5, cursor="hand2").pack()

    # ============================================================
    # 系统对话框
    # ============================================================

    def _format_dialog(self):
        if self.fs.current_user and not self.fs.is_admin():
            self._log("只有 root/admin 用户才能执行格式化")
            messagebox.showerror("权限不足", "只有管理员(root/admin)才能格式化文件系统！")
            return
        if messagebox.askyesno("确认格式化",
                               "格式化将清除所有数据！\n\n此操作不可恢复！确定要继续吗？"):
            self.fs.format()
            self.selected_file = None
            self.clipboard = None
            self.nav_history = [self.fs.current_dir]
            self.nav_history_index = 0
            self._log("文件系统已格式化 (超级块/i节点区/数据区均已重置)")
            self._refresh_all()

    def _show_system_info(self, *args):
        stats = self.fs.get_system_stats()

        dialog = tk.Toplevel(self.win)
        dialog.title("UniFS 系统信息面板")
        dialog.geometry("800x800")
        dialog.configure(bg="#f4f6f9")
        dialog.transient(self.win)
        dialog.grab_set()

        # Header
        header = tk.Frame(dialog, bg="#1a2332", height=72)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="UniFS 系统信息面板", font=("Microsoft YaHei UI", 18, "bold"),
                bg="#1a2332", fg="#ffffff").pack(pady=(12, 0))
        tk.Label(header, text="UNIX核心数据结构实时监控", font=("Microsoft YaHei UI", 9),
                bg="#1a2332", fg="#8b9dc3").pack()

        canvas = tk.Canvas(dialog, bg="#f4f6f9", highlightthickness=0)
        scrollbar = tk.Scrollbar(dialog, orient=tk.VERTICAL, command=canvas.yview)
        main_frame = tk.Frame(canvas, bg="#f4f6f9")
        main_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=main_frame, anchor="nw", width=700)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0), pady=8)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=8)

        def _card(parent, title, icon=""):
            card = tk.Frame(parent, bg="#ffffff", bd=0, relief=tk.FLAT, pady=10, padx=12)
            card.pack(fill=tk.X, padx=6, pady=4)
            header_bar = tk.Frame(card, bg="#ffffff", height=28)
            header_bar.pack(fill=tk.X)
            header_bar.pack_propagate(False)
            tk.Label(header_bar, text=f"{icon} {title}", font=("Microsoft YaHei UI", 12, "bold"),
                    bg="#ffffff", fg="#1a2332", anchor="w").pack(side=tk.LEFT)
            sep = tk.Frame(card, bg="#e0e4e8", height=1)
            sep.pack(fill=tk.X, pady=(4, 8))
            body = tk.Frame(card, bg="#ffffff")
            body.pack(fill=tk.X)
            return body

        def _progress_bar(parent, label, used, total, color_used="#2196f3", color_bg="#e0e0e0", height=20):
            bar_frame = tk.Frame(parent, bg="#ffffff")
            bar_frame.pack(fill=tk.X, pady=3)
            tk.Label(bar_frame, text=label, font=(FONT_MONO_NAME, 9),
                    bg="#ffffff", fg="#555555", anchor="w", width=14).pack(side=tk.LEFT, padx=(0, 6))
            pct = min(100, (used / total * 100)) if total > 0 else 0
            canvas_w = 400
            bar_canvas = tk.Canvas(bar_frame, width=canvas_w, height=height, bg=color_bg, highlightthickness=0, bd=0)
            bar_canvas.pack(side=tk.LEFT)
            bar_canvas.create_rectangle(0, 0, int(canvas_w * pct / 100), height, fill=color_used, outline="")
            bar_canvas.create_text(canvas_w / 2, height / 2, text=f"{used}/{total} ({pct:.1f}%)",
                                  font=(FONT_MONO_NAME, 8, "bold"), fill="#ffffff" if pct > 30 else "#333333")
            return bar_canvas

        def _stat_row(parent, key, value, color="#1a2332"):
            row = tk.Frame(parent, bg="#ffffff")
            row.pack(fill=tk.X, pady=1)
            tk.Label(row, text=key, font=(FONT_MONO_NAME, 9),
                    bg="#ffffff", fg="#888888", anchor="w", width=18).pack(side=tk.LEFT)
            tk.Label(row, text=str(value), font=(FONT_MONO_NAME, 9, "bold"),
                    bg="#ffffff", fg=color, anchor="w").pack(side=tk.LEFT)

        # ===== Card 1: Superblock =====
        c1 = _card(main_frame, "超级块 (SuperBlock)", "📦")
        _stat_row(c1, "块大小", f"{stats['block_size']} 字节")
        _stat_row(c1, "总块数", f"{stats['total_blocks']} (≈{stats['total_blocks']*stats['block_size']/1024:.0f}KB)")
        _stat_row(c1, "超级块编号", f"#{stats['superblock_num']}")
        _stat_row(c1, "i节点区", f"块 #{stats['inode_start']} ~ #{stats['inode_start']+stats['inode_area_blocks']-1} ({stats['inode_area_blocks']}块)")
        _stat_row(c1, "数据区起始", f"#{stats['data_start_block']}")

        # ===== Card 2: i-nodes =====
        c2 = _card(main_frame, "i节点统计 (Inode)", "🏷️")
        _progress_bar(c2, "使用率", stats['used_inodes'], stats['max_inodes'], "#4caf50")
        _stat_row(c2, "总 i节点", f"{stats['max_inodes']}", "#333")
        _stat_row(c2, "已用", f"{stats['used_inodes']} (目录{stats['dir_count']}, 文件{stats['file_count']})", "#4caf50")
        _stat_row(c2, "空闲 i节点栈", f"{stats['free_inodes']} 个", "#2196f3")
        _stat_row(c2, "i节点大小", "40 字节/槽")

        # ===== Card 3: Disk Blocks =====
        c3 = _card(main_frame, "磁盘块 & 成组链接法 (Group Linking)", "💾")
        _progress_bar(c3, "数据块使用", stats['used_data_blocks'], stats['total_data_blocks'], "#ff9800")
        _stat_row(c3, "总数据块", f"{stats['total_data_blocks']} ({stats['total_space_mb']:.2f} MB)", "#333")
        _stat_row(c3, "已用", f"{stats['used_data_blocks']} ({stats['used_space_mb']:.2f} MB)", "#ff9800")
        _stat_row(c3, "空闲总计", f"{stats.get('total_free_blocks_all', stats['free_blocks_in_stack'])} 块 ({stats['free_space_mb']:.2f} MB)", "#4caf50")
        _stat_row(c3, "栈内空闲", f"{stats['free_blocks_in_stack']} / 每组 {stats['group_size']}", "#2196f3")
        _stat_row(c3, "混合索引", f"{stats['nadir']}直接 + {stats['niaddr']}间接级(每块{stats['addr_per_block']}号)")

        # ===== Card 3.5: Disk Heatmap =====
        c3b = _card(main_frame, "磁盘块热力图 (Block Map)", "🟦")
        heatmap_frame = tk.Frame(c3b, bg="#ffffff")
        heatmap_frame.pack(fill=tk.X, pady=4)

        # Legend
        legend_frame = tk.Frame(c3b, bg="#ffffff")
        legend_frame.pack(fill=tk.X, pady=(0, 4))
        for color, label in [("#81c784", "空闲"), ("#90a4ae", "系统"), ("#e53935", "数据")]:
            f2 = tk.Frame(legend_frame, bg="#ffffff")
            f2.pack(side=tk.LEFT, padx=(0, 10))
            tk.Canvas(f2, width=10, height=10, bg=color, highlightthickness=0, bd=0).pack(side=tk.LEFT, padx=(0, 3))
            tk.Label(f2, text=label, font=("Consolas", 8), bg="#ffffff", fg="#555555").pack(side=tk.LEFT)

        # Build heatmap: 64x32 grid (2048 blocks)
        block_map = stats.get('block_map', [0]*2048)
        COLS = 64
        ROWS = (len(block_map) + COLS - 1) // COLS
        hm_canvas = tk.Canvas(c3b, width=COLS*10+4, height=ROWS*10+4, bg="#ffffff", highlightthickness=0, bd=0)
        hm_canvas.pack(padx=4, pady=4)

        COLORS_MAP = {0: "#81c784", 1: "#90a4ae", 2: "#e53935"}
        for i, status in enumerate(block_map):
            row = i // COLS
            col = i % COLS
            x1 = col * 10 + 2
            y1 = row * 10 + 2
            hm_canvas.create_rectangle(x1, y1, x1+8, y1+8, fill=COLORS_MAP.get(status, "#cccccc"), outline="")

        # Section labels
        tk.Label(c3b, text="引导块#0  |  超块#1  |  i节点区#2-65  |  数据区#66-2047",
                font=("Consolas", 7), bg="#ffffff", fg="#999999").pack(anchor="w", padx=4)

        # ===== Card 3.6: Pie Chart =====
        c3c = _card(main_frame, "磁盘空间分配 (Pie Chart)", "🍩")
        pie_body = tk.Frame(c3c, bg="#ffffff")
        pie_body.pack(fill=tk.X, pady=4)

        # Data for pie chart
        total_all_free = stats.get('total_free_blocks_all', stats['free_blocks_in_stack'])
        used_data = stats['used_data_blocks']
        system_blocks = stats['total_blocks'] - stats['total_data_blocks']
        total = stats['total_blocks']
        unalloc_chain = stats['total_data_blocks'] - stats['used_data_blocks'] - total_all_free
        if unalloc_chain < 0:
            unalloc_chain = 0

        slices = [
            ("空闲(栈+链)", total_all_free, "#81c784"),
            ("已用数据", used_data, "#e53935"),
            ("系统区", system_blocks, "#90a4ae"),
            ("未分配链", unalloc_chain, "#eeeeee"),
        ]
        slices = [(n, v, c) for n, v, c in slices if v > 0]

        pie_canvas = tk.Canvas(pie_body, width=280, height=280, bg="#ffffff", highlightthickness=0, bd=0)
        pie_canvas.pack(side=tk.LEFT, padx=10, pady=10)

        # Draw pie
        import math
        cx, cy, r = 140, 140, 110
        start_angle = -90
        for name, val, color in slices:
            extent = val / total * 360.0 if total > 0 else 0
            if extent <= 0:
                continue
            pie_canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=start_angle, extent=extent,
                                 fill=color, outline="#ffffff", width=2)
            # Label
            mid_angle = math.radians(start_angle + extent / 2)
            lx = cx + (r * 0.65) * math.cos(mid_angle)
            ly = cy - (r * 0.65) * math.sin(mid_angle)
            pct = val / total * 100 if total > 0 else 0
            pie_canvas.create_text(lx, ly, text=f"{pct:.1f}%", font=("Consolas", 8, "bold"), fill="#ffffff" if pct > 10 else "#333333")
            start_angle += extent
        # Center hole (donut style)
        pie_canvas.create_oval(cx-45, cy-45, cx+45, cy+45, fill="#ffffff", outline="")
        pie_canvas.create_text(cx, cy-5, text=f"{total}", font=("Consolas", 14, "bold"), fill="#1a2332")
        pie_canvas.create_text(cx, cy+12, text="总块数", font=("Consolas", 8), fill="#888888")

        # Legend for pie
        pie_legend = tk.Frame(pie_body, bg="#ffffff")
        pie_legend.pack(side=tk.LEFT, padx=10, pady=10, fill=tk.Y)
        for name, val, color in slices:
            lr = tk.Frame(pie_legend, bg="#ffffff")
            lr.pack(anchor="w", pady=2)
            tk.Canvas(lr, width=12, height=12, bg=color, highlightthickness=0, bd=0).pack(side=tk.LEFT, padx=(0, 5))
            pct = val / total * 100 if total > 0 else 0
            tk.Label(lr, text=f"{name}: {val}块 ({pct:.1f}%)", font=("Consolas", 9),
                    bg="#ffffff", fg="#333333").pack(side=tk.LEFT)

        # Free block stack preview
        stack_frame = tk.Frame(c3, bg="#ffffff")
        stack_frame.pack(fill=tk.X, pady=(6, 2))
        tk.Label(stack_frame, text="空闲块栈(前30)", font=("Consolas", 9),
                bg="#ffffff", fg="#888888", anchor="w").pack(anchor="w")
        stack_canvas = tk.Frame(c3, bg="#f5f5f5", padx=8, pady=6)
        stack_canvas.pack(fill=tk.X)
        blocks_preview = stats['free_block_stack'][:30]
        for i, blk in enumerate(blocks_preview):
            lbl = tk.Label(stack_canvas, text=f"#{blk}", font=("Consolas", 7),
                          bg="#e3f2fd" if i < stats['free_blocks_in_stack'] else "#eeeeee",
                          fg="#1565c0", padx=3, pady=1, relief=tk.FLAT, bd=1)
            lbl.pack(side=tk.LEFT, padx=1, pady=1)

        # Free groups info
        for gi, grp in enumerate(stats.get('free_groups', [])):
            _stat_row(c3, f"  栈内组 {gi+1}", f"{grp['count']} 块: #{grp['blocks'][0]}~#{grp['blocks'][-1] if grp['blocks'] else '?'}", "#ff9800")

        # ===== Card 4: Directory Structure =====
        c4 = _card(main_frame, "目录结构 (BFD+SFD)", "📁")
        _stat_row(c4, "目录项格式", "14字节名 + 2字节i节点号 = 16字节", "#333")
        _stat_row(c4, "每块最多目录项", f"{stats['block_size'] // 16} 个", "#555")
        _stat_row(c4, "混合索引范围", f"小文件<5KB, 中<90KB, 大<14MB, 巨<1GB", "#1976d2")

        # ===== Card 5: i-node Hash =====
        c5 = _card(main_frame, "内存i节点Hash链表", "🔗")
        _progress_bar(c5, "Hash桶使用", stats['hash_buckets_used'], stats['hash_buckets_total'], "#9c27b0")
        _stat_row(c5, "Hash函数", "ihash(x) = x & 127 (128桶)", "#555")
        _stat_row(c5, "链表结构", "双向链表，GC通过引用计数(i_count)", "#888")

        # ===== Card 6: Users & Status =====
        c6 = _card(main_frame, "运行状态", "👥")
        _stat_row(c6, "注册用户", f"{stats['user_count']} 个", "#333")
        _stat_row(c6, "回收站项目", f"{stats['trash_count']} 个", "#d32f2f" if stats['trash_count'] > 0 else "#4caf50")
        _stat_row(c6, "当前用户", self.fs.current_user or "(未登录)", "#2196f3")
        _stat_row(c6, "镜像文件", self.fs.core.img_path, "#888")

        # Refresh button
        btn_frame = tk.Frame(dialog, bg="#f4f6f9", padx=16, pady=10)
        btn_frame.pack(fill=tk.X)
        def refresh():
            dialog.destroy()
            self._show_system_info()
        tk.Button(btn_frame, text="刷新数据", command=refresh,
                 bg="#2196f3", fg="white", font=("Microsoft YaHei UI", 11, "bold"),
                 relief=tk.FLAT, padx=24, pady=6, cursor="hand2").pack(side=tk.LEFT)
        tk.Button(btn_frame, text="关闭", command=dialog.destroy,
                 bg="#ffffff", fg="#555555", font=("Microsoft YaHei UI", 11),
                 relief=tk.FLAT, padx=24, pady=6, cursor="hand2", bd=1).pack(side=tk.RIGHT, padx=4)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

    def _show_about(self, *args):
        about = ("UniFS - UNIX 文件系统模拟器 v4.0\n\n"
                 "底层架构:\n"
                 "  超级块 + 磁盘i节点(32B) + 内存i节点(Hash链表)\n"
                 "  混合索引(10直接+1次+2次+3次间接)\n"
                 "  成组链接法(50块/组)管理空闲磁盘块\n"
                 "  空闲i节点栈管理i节点分配释放\n"
                 "  路径名解析(namei) + 权限检查(access)\n\n"
                 "界面特色:\n"
                 "  - 面包屑导航、右键上下文菜单\n"
                 "  - 文件编辑器(行号、字体调整)\n"
                 "  - 回收站机制、全局搜索\n"
                 "  - 本地同步(unifs_data/)\n\n"
                 "操作系统课程设计项目")
        messagebox.showinfo("关于 UniFS", about)

    def _font_settings_dialog(self):
        """字体设置对话框"""
        global FONT_UI_NAME, FONT_MONO_NAME

        dialog = tk.Toplevel(self.win)
        dialog.title("字体设置")
        dialog.geometry("520x620")
        dialog.configure(bg=self.COLORS["card"])
        dialog.transient(self.win)
        dialog.grab_set()

        header = tk.Frame(dialog, bg=self.COLORS["accent"], height=56)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="字体设置", font=("Microsoft YaHei UI", 15, "bold"),
                bg=self.COLORS["accent"], fg="white").pack(pady=(10, 0))
        tk.Label(header, text="选择界面字体和编辑器字体", font=("Microsoft YaHei UI", 9),
                bg=self.COLORS["accent"], fg="#cce4ff").pack()

        available_fonts = sorted(tkfont.families())

        c = tk.Frame(dialog, bg=self.COLORS["card"], padx=24, pady=12)
        c.pack(fill=tk.X)

        tk.Label(c, text="界面字体", font=("Microsoft YaHei UI", 10, "bold"),
                bg=self.COLORS["card"], fg=self.COLORS["text"]).pack(anchor="w")
        tk.Label(c, text="用于菜单、按钮、标签等界面元素",
                font=("Microsoft YaHei UI", 8), bg=self.COLORS["card"],
                fg=self.COLORS["text_secondary"]).pack(anchor="w")

        ui_frame = tk.Frame(c, bg=self.COLORS["card"])
        ui_frame.pack(fill=tk.X, pady=(4, 10))
        ui_var = tk.StringVar(value=FONT_UI_NAME)
        ui_combo = ttk.Combobox(ui_frame, textvariable=ui_var, values=available_fonts,
                               font=("Microsoft YaHei UI", 10), width=30)
        ui_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ui_preview = tk.Label(ui_frame, text="  Abc中文预览  ",
                             font=(FONT_UI_NAME, 11), bg=self.COLORS["bg"],
                             fg=self.COLORS["text"], padx=10, pady=4,
                             relief=tk.SUNKEN, bd=1)
        ui_preview.pack(side=tk.RIGHT, padx=(8, 0))

        def update_ui_preview(*args):
            f = ui_var.get()
            try:
                ui_preview.configure(font=(f, 11))
            except:
                pass

        ui_var.trace("w", update_ui_preview)

        tk.Label(c, text="编辑器等宽字体", font=("Microsoft YaHei UI", 10, "bold"),
                bg=self.COLORS["card"], fg=self.COLORS["text"]).pack(anchor="w", pady=(8, 0))
        tk.Label(c, text="用于文件编辑器和日志输出",
                font=("Microsoft YaHei UI", 8), bg=self.COLORS["card"],
                fg=self.COLORS["text_secondary"]).pack(anchor="w")

        mono_frame = tk.Frame(c, bg=self.COLORS["card"])
        mono_frame.pack(fill=tk.X, pady=(4, 10))
        mono_var = tk.StringVar(value=FONT_MONO_NAME)
        mono_combo = ttk.Combobox(mono_frame, textvariable=mono_var, values=available_fonts,
                                 font=("Microsoft YaHei UI", 10), width=30)
        mono_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        mono_preview = tk.Label(mono_frame, text="  Code 代码预览  ",
                               font=(FONT_MONO_NAME, 11), bg=self.COLORS["bg"],
                               fg=self.COLORS["text"], padx=10, pady=4,
                               relief=tk.SUNKEN, bd=1)
        mono_preview.pack(side=tk.RIGHT, padx=(8, 0))

        def update_mono_preview(*args):
            f = mono_var.get()
            try:
                mono_preview.configure(font=(f, 11))
            except:
                pass

        mono_var.trace("w", update_mono_preview)

        preset_frame = tk.Frame(c, bg=self.COLORS["card"])
        preset_frame.pack(fill=tk.X, pady=(4, 8))
        tk.Label(preset_frame, text="快速预设:", font=("Microsoft YaHei UI", 9),
                bg=self.COLORS["card"], fg=self.COLORS["text_secondary"]).pack(side=tk.LEFT, padx=(0, 8))

        def set_preset(ui, mono):
            ui_var.set(ui)
            mono_var.set(mono)

        presets = [
            ("默认", "Microsoft YaHei UI", "SimSun"),
            ("微软雅黑", "Microsoft YaHei UI", "Microsoft YaHei UI"),
            ("宋体", "SimSun", "SimSun"),
            ("Consolas", "Consolas", "Consolas"),
        ]
        for label, fu, fm in presets:
            tk.Button(preset_frame, text=label, font=("Microsoft YaHei UI", 8),
                     command=lambda u=fu, m=fm: set_preset(u, m),
                     bg=self.COLORS["bg"], fg=self.COLORS["text"],
                     relief=tk.FLAT, padx=8, pady=2, cursor="hand2", bd=1).pack(side=tk.LEFT, padx=3)

        msg = tk.Label(c, text="", font=("Microsoft YaHei UI", 9),
                      bg=self.COLORS["card"], fg=self.COLORS["danger"])
        msg.pack()

        btn_frame = tk.Frame(dialog, bg=self.COLORS["card"], padx=24, pady=12)
        btn_frame.pack(fill=tk.X)

        def save_font():
            global FONT_UI_NAME, FONT_MONO_NAME
            new_ui = ui_var.get()
            new_mono = mono_var.get()
            if not new_ui or not new_mono:
                msg.configure(text="请选择两种字体！")
                return
            FONT_UI_NAME = new_ui
            FONT_MONO_NAME = new_mono
            save_state()
            rebuild_fonts()
            self._log(f"字体已更新: 界面={FONT_UI_NAME}, 等宽={FONT_MONO_NAME}")
            self._refresh_all()
            dialog.destroy()

        tk.Button(btn_frame, text="保存并应用", command=save_font,
                 bg=self.COLORS["accent"], fg="white",
                 font=("Microsoft YaHei UI", 12, "bold"), relief=tk.FLAT,
                 padx=20, pady=6, cursor="hand2").pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="取消", command=dialog.destroy,
                 bg=self.COLORS["card"], fg=self.COLORS["text"],
                 font=("Microsoft YaHei UI", 11), relief=tk.FLAT,
                 padx=20, pady=6, cursor="hand2", bd=1).pack(side=tk.LEFT, padx=4)

    # ============================================================
    # 命令行终端
    # ============================================================

    def _on_cli_enter(self, event):
        cmd = self.cli_entry.get().strip()
        self.cli_entry.delete(0, tk.END)
        if not cmd:
            return
        self._log(f"$ {cmd}")
        result = self.cmd_bridge.on_command(cmd)
        if result == "__CLEAR__":
            self._clear_log()
        elif result:
            for line in result.split('\n'):
                self._log(f"  {line}")

    def _clear_log(self):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)

    # --- CLI桥接方法 (委托给UnixCore) ---
    def cli_login(self, uname, pwd):
        if self.fs.login(uname, pwd):
            self.fs.core.current_user = uname
            self._add_to_history(self.fs.current_dir)
            self._refresh_all()
            self._log(f"用户 {uname} 登录成功")
        else:
            self._log(f"登录失败: {uname}")

    def cli_logout(self):
        if self.fs.current_user:
            self.fs.logout()
            self.selected_file = None
            self._refresh_all()
            self._log("已注销")

    def cli_create(self, name):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        try:
            if name in self.fs.current_dir.children:
                self._log(f"错误: '{name}' 已存在")
                return
            self.fs.create_file(name)
            self._log(f"创建文件: {name}")
            self._refresh_all()
        except Exception as e:
            self._log(f"错误: {e}")

    def cli_mkdir(self, name):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        try:
            if name in self.fs.current_dir.children:
                self._log(f"错误: '{name}' 已存在")
                return
            self.fs.mkdir(name)
            self._log(f"创建目录: {name}")
            self._refresh_all()
        except Exception as e:
            self._log(f"错误: {e}")

    def cli_cd(self, path):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        try:
            self._navigate_to_path(path)
            self._log(f"切换目录: {self.fs.get_full_path(self.fs.current_dir)}")
        except Exception as e:
            self._log(f"错误: {e}")

    def cli_dir(self, path):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        try:
            target = path if path != '.' else self.fs._current_path
            items = self.fs.core.list_directory(target)
            if items:
                for item in items:
                    icon = "d" if item['type'] == 'dir' else "-"
                    self._log(f"  {icon} {item['mode']} {item['owner']:8s} {str(item['size']):>6s} {item['name']}")
            else:
                self._log("  (空目录)")
        except Exception as e:
            self._log(f"错误: {e}")

    def cli_read(self, name):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        try:
            content = self.fs.read_file(name)
            content = content.decode("utf-8", errors="replace")
            self._log(f"--- {name} ({len(content)} 字节) ---")
            for line in content.split('\n')[:50]:
                self._log(f"  {line}")
        except Exception as e:
            self._log(f"错误: {e}")

    def cli_write(self, name, content):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        try:
            # 检查文件是否存在，不存在则创建
            if name not in self.fs.current_dir.children:
                self.fs.create_file(name)
            self.fs.write_file(name, content.encode('utf-8'))
            self._log(f"写入文件: {name} ({len(content)} 字节)")
            self._refresh_all()
        except Exception as e:
            self._log(f"错误: {e}")

    def cli_delete(self, name):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        try:
            if name not in self.fs.current_dir.children:
                self._log(f"不存在: {name}")
                return
            node = self.fs.current_dir.children[name]
            if node.owner != self.fs.current_user and not self.fs.is_admin():
                self._log("权限不足")
                return
            self.fs.delete_entry(name, to_trash=True)
            self._log(f"已删除: {name}")
            self._refresh_all()
        except Exception as e:
            self._log(f"错误: {e}")

    def cli_open(self, name):
        if not self.fs.current_user:
            self._log("请先登录")
            return
        node = self.fs.current_dir.children.get(name)
        if node and not node.is_dir:
            self.selected_file = node
            self._open_file_content(node)
        else:
            self._log(f"无法打开: {name}")

    def cli_close(self):
        self._log("关闭文件")

    def cli_format(self):
        if self.fs.is_admin():
            self.fs.format()
            self._log("文件系统已格式化")
            self._refresh_all()
        else:
            self._log("权限不足")

    def cli_pwd(self):
        self._log(self.fs.get_full_path(self.fs.current_dir))

    def cli_whoami(self):
        self._log(self.fs.current_user or "(未登录)")

    def _cmd_help(self, *args):
        help_text = """
  UniFS 命令参考
  ─────────────────────────────
  用户: usr1 ~ usr8, root, admin
  密码: pass1 ~ pass8, rootpass, adminpass

  底层: UNIX核心(超级块/i节点/混合索引/成组链接)

  鼠标操作:
    双击目录 - 进入
    双击文件 - 打开编辑
    右键     - 上下文菜单
    面包屑   - 快速跳转路径

  快捷键:
    Del       - 删除所选
    F2        - 重命名
    F5        - 刷新
    Up        - 上级目录
    Ctrl+F    - 搜索文件
"""
        self._log(help_text)

    # ============================================================
    # 入门教程
    # ============================================================

    def _show_tutorial(self, *args):
        dialog = tk.Toplevel(self.win)
        dialog.title("入门指南 - UniFS")
        dialog.geometry("640x620")
        dialog.configure(bg=self.COLORS["card"])
        dialog.transient(self.win)
        dialog.grab_set()

        cards = self.COLORS["card"]
        text_c = self.COLORS["text"]
        sub_c = self.COLORS["text_secondary"]
        accent = self.COLORS["accent"]

        header = tk.Frame(dialog, bg=accent, height=80)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="欢迎使用 UniFS", font=("Microsoft YaHei UI", 18, "bold"),
                bg=accent, fg="white").pack(pady=(14, 0))
        tk.Label(header, text="UNIX 文件系统模拟器 · 入门指南",
                font=("Microsoft YaHei UI", 10), bg=accent, fg="#cce4ff").pack()

        canvas = tk.Canvas(dialog, bg=cards, highlightthickness=0)
        scrollbar = tk.Scrollbar(dialog, orient=tk.VERTICAL, command=canvas.yview)
        scroll_frame = tk.Frame(canvas, bg=cards)
        scroll_frame.bind("<Configure>",
                          lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=16, pady=(8, 0))
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, pady=(8, 0))

        def add_step(num, title, desc, detail=""):
            step_frame = tk.Frame(scroll_frame, bg=cards, padx=8, pady=6)
            step_frame.pack(fill=tk.X, pady=3)
            circle = tk.Canvas(step_frame, width=32, height=32, bg=cards, highlightthickness=0)
            circle.create_oval(2, 2, 30, 30, fill=accent, outline="")
            circle.create_text(16, 16, text=str(num), fill="white",
                              font=("Microsoft YaHei UI", 11, "bold"))
            circle.pack(side=tk.LEFT, padx=(0, 10))
            tk.Label(step_frame, text=title, font=("Microsoft YaHei UI", 12, "bold"),
                    bg=cards, fg=text_c, anchor="w").pack(anchor="w")
            tk.Label(step_frame, text=desc, font=("Microsoft YaHei UI", 10),
                    bg=cards, fg=sub_c, anchor="w", justify=tk.LEFT,
                    wraplength=520).pack(anchor="w")
            if detail:
                tk.Label(step_frame, text=detail, font=("Microsoft YaHei UI", 9),
                        bg=cards, fg="#888888", anchor="w", justify=tk.LEFT,
                        wraplength=520).pack(anchor="w", pady=(2, 0))

        add_step(1, "登录系统",
                 "点击菜单栏的 [文件] > [登录]，选择用户 usr1 ~ usr8",
                 "默认密码与用户名对应：usr1 的密码是 pass1，以此类推")
        add_step(2, "浏览目录",
                 "左侧目录树可展开/折叠，右侧文件列表显示当前目录内容",
                 "双击文件夹进入子目录，双击文件即可打开编辑")
        add_step(3, "文件操作",
                 "使用工具栏按钮或右键菜单对文件进行增删改查",
                 "所有操作通过UNIX核心(超级块/i节点/混合索引/成组链接)完成")
        add_step(4, "用户管理",
                 "菜单 [用户] 支持新建用户、删除用户、修改密码",
                 "删除的用户数据会移入回收站，可恢复")
        add_step(5, "回收站保护",
                 "删除的文件会先进入回收站，可以从回收站恢复或彻底清空",
                 "点击工具栏的 [回收站] 或左侧快速访问中的入口即可打开")
        add_step(6, "高级功能",
                 "搜索(Ctrl+F)、面包屑导航、明暗主题切换(☆)",
                 "系统信息页面可查看超级块/空闲块栈/i节点使用情况")
        add_step(7, "命令行功能",
                 "支持: login/logout/create/mkdir/cd/dir/ls/read/cat/write/delete/rm/open/close/format/pwd/whoami/help/clear",
                 "命令执行结果实时打印到日志面板")

        tip_frame = tk.Frame(scroll_frame, bg="#e8f4fd", padx=12, pady=10)
        tip_frame.pack(fill=tk.X, pady=(12, 8))
        tk.Label(tip_frame, text="小提示：按 F5 刷新视图，Up 返回上级目录，F2 重命名文件",
                font=("Microsoft YaHei UI", 9),
                bg="#e8f4fd", fg="#004080", justify=tk.LEFT,
                wraplength=540).pack(anchor="w")

        btn_frame = tk.Frame(dialog, bg=cards, padx=16, pady=12)
        btn_frame.pack(fill=tk.X)
        tk.Button(btn_frame, text="不再显示",
                 command=lambda: [setattr(self, 'tutorial_shown', True), dialog.destroy()],
                 bg=cards, fg=sub_c, font=("Microsoft YaHei UI", 10), relief=tk.FLAT,
                 padx=16, pady=5, cursor="hand2", bd=1).pack(side=tk.LEFT)
        tk.Button(btn_frame, text="开始使用", command=dialog.destroy,
                 bg=accent, fg="white", font=("Microsoft YaHei UI", 11, "bold"),
                 relief=tk.FLAT, padx=28, pady=6, cursor="hand2").pack(side=tk.RIGHT)

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

    # ============================================================
    # 键盘快捷键
    # ============================================================

    def bind_shortcuts(self):
        self.win.bind("<F5>", self._refresh_all)
        self.win.bind("<Up>", self._go_up)
        self.win.bind("<Delete>", self._delete_selected)
        self.win.bind("<F2>", self._rename_selected)

    def run(self):
        self.bind_shortcuts()
        self._add_to_history(self.fs.current_dir)
        self.win.mainloop()


# ============================================================
# 主程序入口
# ============================================================

if __name__ == "__main__":
    app = ModernFileSystemGUI()
    app.run()