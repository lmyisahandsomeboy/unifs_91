#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
UNIX文件系统核心数据结构与函数
- 超级块、磁盘i节点、内存i节点(Hash链表)
- 混合索引结构、成组链接法
- 核心函数: ialloc/ifree/iget/iput/balloc/bfree/namei/iname/access
- GUI高级接口: mkdir/create_file/delete_entry/read_file/write_file/list_directory 等
"""

import os, struct, time


# ============================================================
# 常量定义
# ============================================================
BLOCK_SIZE = 512              # 每块大小 512 字节
TOTAL_BLOCKS = 8192           # 总块数 (~4MB)
INODE_AREA_BLOCKS = 128       # i节点区块数
SUPERBLOCK_NUM = 1            # 超级块编号(块1)
INODE_START = 2               # i节点区起始块号(块2~129)
INODE_PER_BLOCK = BLOCK_SIZE // 40  # 每块存放的 i 节点数 (12)
DATA_START = INODE_START + INODE_AREA_BLOCKS  # 数据区起始块号 (130)
MAX_INODES = INODE_AREA_BLOCKS * INODE_PER_BLOCK  # 最大 i 节点数 (1536)

# 混合索引常量
NADDR = 13            # i_addr 数组长度
NDADDR = 10           # 直接索引块数
NIADDR = 3            # 间接索引级数(1次+2次+3次)
ADDR_PER_BLOCK = BLOCK_SIZE // 2  # 每块可存放的块号数 (256, 每个块号2字节)

# 成组链接常量
GROUP_SIZE = 50       # 每组空闲块数(第一组49块)

# Hash链表常量
NHINO = 128           # Hash桶数量

# 文件系统镜像文件
FS_IMAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unifs_fs.img")


# ============================================================
# 磁盘 i 节点 (32 字节)
# ============================================================
class DiskInode:
    """磁盘上的 i 节点结构，32 字节"""
    __slots__ = ('di_mode', 'di_nlink', 'di_uid', 'di_gid',
                 'di_size', 'di_addr', 'di_atime', 'di_mtime')

    def __init__(self):
        self.di_mode = 0        # 文件类型与权限 (0=空闲, 0x8000=普通文件, 0x4000=目录)
        self.di_nlink = 0       # 文件关联计数
        self.di_uid = 0         # 所有者用户ID
        self.di_gid = 0         # 组ID
        self.di_size = 0        # 文件大小(字节)
        self.di_addr = [0] * NADDR  # 物理块号数组 (10直接+1次+2次+3次间接)
        self.di_atime = ""      # 访问时间
        self.di_mtime = ""      # 修改时间

    @staticmethod
    def pack(dinode):
        """序列化为 40 字节"""
        data = struct.pack('<HHHHI', dinode.di_mode, dinode.di_nlink,
                           dinode.di_uid, dinode.di_gid, dinode.di_size)
        addr_bytes = b''.join(struct.pack('<H', a) for a in dinode.di_addr)
        # 填充到 40 字节 (12+26=38, pad 2)
        return data + addr_bytes + b'\x00' * 2

    @staticmethod
    def unpack(data):
        """从 40 字节反序列化"""
        d = DiskInode()
        d.di_mode, d.di_nlink, d.di_uid, d.di_gid, d.di_size = struct.unpack('<HHHHI', data[:12])
        d.di_addr = list(struct.unpack('<' + 'H' * NADDR, data[12:38]))
        return d


# ============================================================
# 内存 i 节点 (含Hash链)
# ============================================================
class MemInode(DiskInode):
    """内存中的 i 节点，包含磁盘i节点全部信息 + Hash链表 + 引用计数"""
    __slots__ = DiskInode.__slots__ + ('i_number', 'i_count', 'i_flag',
                                        'i_forw', 'i_back', 'i_dev')

    def __init__(self):
        super().__init__()
        self.i_number = 0       # i节点编号
        self.i_count = 0        # 引用计数
        self.i_flag = 0         # 标志位 (0=正常, 1=已修改需写回, 2=已上锁)
        self.i_forw = None      # Hash链表前向
        self.i_back = None      # Hash链表后向
        self.i_dev = 0          # 设备号

    @classmethod
    def from_disk_inode(cls, disk, number):
        """从磁盘i节点创建内存i节点"""
        m = cls()
        m.di_mode = disk.di_mode
        m.di_nlink = disk.di_nlink
        m.di_uid = disk.di_uid
        m.di_gid = disk.di_gid
        m.di_size = disk.di_size
        m.di_addr = list(disk.di_addr)
        m.di_atime = disk.di_atime
        m.di_mtime = disk.di_mtime
        m.i_number = number
        m.i_count = 1
        m.i_flag = 0
        return m

    def is_dir(self):
        return (self.di_mode & 0x4000) != 0

    @property
    def mode_str(self):
        """返回权限字符串"""
        if self.di_mode == 0:
            return "----------"
        t = 'd' if self.is_dir() else '-'
        pmode = self.di_mode & 0o777
        rwx = ''
        for shift in (6, 3, 0):
            b = (pmode >> shift) & 7
            rwx += 'r' if (b & 4) else '-'
            rwx += 'w' if (b & 2) else '-'
            rwx += 'x' if (b & 1) else '-'
        return t + rwx


# ============================================================
# Hash链表管理
# ============================================================
class InodeHash:
    """内存 i 节点 Hash 链表 (128 个桶)"""
    def __init__(self):
        self.buckets = [None] * NHINO  # 每个桶是一个双向链表头

    def hash_func(self, inode_num):
        return (inode_num & 127)  # ihash(x) = &hinode[(int)(x) & 127]

    def find(self, inode_num):
        """在Hash链中查找i节点"""
        idx = self.hash_func(inode_num)
        cur = self.buckets[idx]
        while cur:
            if cur.i_number == inode_num:
                return cur
            cur = cur.i_forw
        return None

    def insert(self, mem_inode):
        """插入Hash链表头部"""
        idx = self.hash_func(mem_inode.i_number)
        mem_inode.i_forw = self.buckets[idx]
        mem_inode.i_back = None
        if self.buckets[idx]:
            self.buckets[idx].i_back = mem_inode
        self.buckets[idx] = mem_inode

    def remove(self, mem_inode):
        """从Hash链表中移除"""
        idx = self.hash_func(mem_inode.i_number)
        prev = mem_inode.i_back
        nxt = mem_inode.i_forw
        if prev:
            prev.i_forw = nxt
        else:
            self.buckets[idx] = nxt
        if nxt:
            nxt.i_back = prev


# ============================================================
# 超级块
# ============================================================
class SuperBlock:
    """文件系统超级块"""
    def __init__(self):
        self.s_isize = INODE_AREA_BLOCKS        # i节点区占用块数
        self.s_fsize = TOTAL_BLOCKS             # 文件系统总块数
        self.s_nfree = 0                        # 空闲块栈中空闲块数
        self.s_free = [0] * GROUP_SIZE          # 空闲块号栈(50个)
        self.s_ninode = 0                       # 空闲i节点栈中i节点数
        self.s_inode = [0] * MAX_INODES         # 空闲i节点栈
        self.s_flock = 0                        # 空闲块栈互斥锁
        self.s_ilock = 0                        # i节点栈互斥锁
        self.s_fmod = False                     # 超级块修改标志
        self.s_ronly = False                    # 只读标志
        self.s_time = 0                         # 最后更新时间

    def pack(self):
        """序列化超级块为 512 字节"""
        data = struct.pack('<IIhh', self.s_isize, self.s_fsize, self.s_nfree, self.s_ninode)
        free_data = b''.join(struct.pack('<H', x) for x in self.s_free[:50])
        inode_data = b''.join(struct.pack('<H', x) for x in self.s_inode[:50])
        pad_size = 512 - len(data) - len(free_data) - len(inode_data)
        return data + free_data + inode_data + b'\x00' * pad_size

    @staticmethod
    def unpack(data):
        """从 512 字节反序列化"""
        sb = SuperBlock()
        sb.s_isize, sb.s_fsize, sb.s_nfree, sb.s_ninode = struct.unpack('<IIhh', data[:12])
        for i in range(50):
            sb.s_free[i] = struct.unpack_from('<H', data, 12 + i * 2)[0]
        for i in range(50):
            sb.s_inode[i] = struct.unpack_from('<H', data, 112 + i * 2)[0]
        return sb


# ============================================================
# 打开文件结构
# ============================================================
class OpenFile:
    """系统打开文件表项"""
    def __init__(self):
        self.f_flag = 0         # 操作标志 (0=读, 1=写, 2=读写)
        self.f_count = 0        # 引用计数
        self.f_inode = None     # 内存i节点指针
        self.f_offset = 0       # 文件读写偏移量


# ============================================================
# 用户结构
# ============================================================
class UserStruct:
    """用户打开文件表"""
    MAX_OPEN_FILES = 20

    def __init__(self, uid, gid=0):
        self.u_uid = uid        # 用户ID(字符串)
        self.u_gid = gid        # 组ID
        self.u_ofile = [None] * self.MAX_OPEN_FILES  # 用户打开文件表
        self.u_cdir = None      # 当前目录 i 节点指针(MemInode)
        self.u_error = 0        # 错误码

    def alloc_fd(self):
        """分配文件描述符，返回可用索引"""
        for i in range(self.MAX_OPEN_FILES):
            if self.u_ofile[i] is None:
                return i
        return -1  # 打开文件过多

    def free_fd(self, fd):
        """释放文件描述符"""
        if 0 <= fd < self.MAX_OPEN_FILES:
            self.u_ofile[fd] = None


# ============================================================
# UNIX 核心文件系统类
# ============================================================

class UnixCore:
    """UNIX 文件系统核心，管理底层磁盘结构"""

    def __init__(self, data_root=None):
        self.superblock = SuperBlock()
        self.inode_hash = InodeHash()
        self.open_files = {}       # fd -> OpenFile (系统打开文件表)
        self.users = {}            # username -> password
        self.current_user = None   # 当前登录用户名
        self.img_path = FS_IMAGE
        self._next_fd = 1          # 系统级fd计数器
        self.img_data = bytearray(TOTAL_BLOCKS * BLOCK_SIZE)  # 内存模拟磁盘
        self.modified = False
        self._user_homedir = {}    # username -> inode_num (用户家目录的i节点号)
        # 回收站 (内存)
        self.recycle_bin = {}      # key -> {name, inode_num, owner, is_dir, size}
        self._recycle_counter = 0
        # 数据根目录（用于本地同步）
        self.data_root = data_root

    # ================================================================
    # 磁盘 I/O (模拟)
    # ================================================================
    def _blk_offset(self, blkno):
        return blkno * BLOCK_SIZE

    def read_block(self, blkno):
        """读取指定块的数据"""
        if blkno < 0 or blkno >= TOTAL_BLOCKS:
            return b'\x00' * BLOCK_SIZE
        off = self._blk_offset(blkno)
        return bytes(self.img_data[off:off + BLOCK_SIZE])

    def write_block(self, blkno, data):
        """写入数据到指定块"""
        if blkno < 0 or blkno >= TOTAL_BLOCKS:
            return
        off = self._blk_offset(blkno)
        self.img_data[off:off + len(data)] = data
        self.modified = True

    def read_inode_disk(self, inode_num):
        """从磁盘读取 i 节点"""
        blk = INODE_START + (inode_num // INODE_PER_BLOCK)
        idx = inode_num % INODE_PER_BLOCK
        data = self.read_block(blk)
        start = idx * 40
        return DiskInode.unpack(data[start:start + 40])

    def write_inode_disk(self, inode_num, dinode):
        """将 i 节点写回磁盘"""
        blk = INODE_START + (inode_num // INODE_PER_BLOCK)
        idx = inode_num % INODE_PER_BLOCK
        data = bytearray(self.read_block(blk))
        start = idx * 40
        data[start:start + 40] = DiskInode.pack(dinode)
        self.write_block(blk, bytes(data))

    def load_superblock(self):
        """加载超级块"""
        data = self.read_block(1)
        self.superblock = SuperBlock.unpack(data)

    def save_superblock(self):
        """保存超级块"""
        self.write_block(1, self.superblock.pack())

    # ================================================================
    # 文件系统初始化 / 格式化
    # ================================================================
    def format(self):
        """格式化文件系统"""
        self.img_data = bytearray(TOTAL_BLOCKS * BLOCK_SIZE)

        # 初始化超级块
        sb = SuperBlock()
        sb.s_isize = INODE_AREA_BLOCKS
        sb.s_fsize = TOTAL_BLOCKS
        sb.s_nfree = 0
        sb.s_ninode = 0
        self.superblock = sb

        # 初始化空闲 i 节点栈 (编号 1 ~ MAX_INODES-1)
        for i in range(MAX_INODES - 1, 0, -1):
            self.superblock.s_inode[self.superblock.s_ninode] = i
            self.superblock.s_ninode += 1

        # 初始化空闲数据块栈 (成组链接法)
        self._init_free_blocks()

        # 清空 i 节点区 (块2~33)
        for blk in range(INODE_START, INODE_START + INODE_AREA_BLOCKS):
            self.write_block(blk, bytes(BLOCK_SIZE))

        # 创建根目录 (i节点 0)
        root_inode = DiskInode()
        root_inode.di_mode = 0x4000 | 0o777  # 目录 + rwxrwxrwx
        root_inode.di_nlink = 2
        root_inode.di_uid = 0
        root_inode.di_gid = 0
        root_inode.di_size = 2 * 16  # "." 和 ".." 两个目录项
        root_blk = self._balloc_raw()
        root_inode.di_addr[0] = root_blk
        self.write_inode_disk(0, root_inode)

        # 写入根目录的 "." 和 ".."
        root_data = bytearray(BLOCK_SIZE)
        self._write_dir_entry(root_data, 0, b".", 0)
        self._write_dir_entry(root_data, 16, b"..", 0)
        self.write_block(root_blk, bytes(root_data))

        self.save_superblock()
        self.inode_hash = InodeHash()
        self.open_files = {}
        self._next_fd = 1
        self.users = {}
        self.current_user = None
        self._user_homedir = {}
        self.recycle_bin = {}
        self._recycle_counter = 0

        # 创建默认用户
        self._init_default_users()

    def _init_default_users(self):
        """初始化默认用户家目录"""
        default_users = {
            'root': 'rootpass', 'admin': 'adminpass',
            'usr1': 'pass1', 'usr2': 'pass2', 'usr3': 'pass3', 'usr4': 'pass4',
            'usr5': 'pass5', 'usr6': 'pass6', 'usr7': 'pass7', 'usr8': 'pass8',
        }
        for uname, pwd in default_users.items():
            self.users[uname] = pwd
            self._create_user_home(uname)

    def _create_user_home(self, username):
        """在根目录下创建用户家目录"""
        try:
            root_mem = self.iget(0)
            # 检查是否已存在
            existing = self._dir_search(root_mem, username)
            if existing:
                self._user_homedir[username] = existing.i_number
                self.iput(existing)
                self.iput(root_mem)
                return existing.i_number
            # 分配新i节点
            new_ino = self.ialloc()
            # 写磁盘i节点
            dinode = DiskInode()
            dinode.di_mode = 0x4000 | 0o755
            dinode.di_nlink = 2
            dinode.di_uid = self._resolve_uid(username)
            dinode.di_gid = 0
            dinode.di_size = 2 * 16
            blk = self.balloc()
            dinode.di_addr[0] = blk
            self.write_inode_disk(new_ino, dinode)
            # 写入目录项
            dir_data = bytearray(BLOCK_SIZE)
            self._write_dir_entry(dir_data, 0, b".", new_ino)
            self._write_dir_entry(dir_data, 16, b"..", 0)
            self.write_block(blk, bytes(dir_data))
            # 在根目录中添加条目
            self._add_dir_entry(root_mem, username.encode('utf-8'), new_ino)
            self._user_homedir[username] = new_ino
            self.iput(root_mem)
            return new_ino
        except Exception as e:
            raise Exception(f"创建用户家目录失败: {e}")

    def _resolve_uid(self, username):
        """将用户名映射为数字UID"""
        uid_map = {'root': 0, 'admin': 1}
        if username in uid_map:
            return uid_map[username]
        if username.startswith('usr'):
            try:
                return int(username[3:]) + 1
            except:
                return 100
        return 100

    def _init_free_blocks(self):
        """初始化空闲块栈 (成组链接法) — 栈存第一组，链表向后贯穿"""
        sb = self.superblock
        total_data_blocks = TOTAL_BLOCKS - DATA_START

        free_numbers = list(range(DATA_START, DATA_START + total_data_blocks))
        groups = []
        for i in range(0, len(free_numbers), GROUP_SIZE):
            groups.append(free_numbers[i:i + GROUP_SIZE])

        if not groups:
            return

        # 超级块空闲栈存放第一组（小端在前，balloc从栈顶取）
        first_group = groups[0]
        sb.s_nfree = len(first_group)
        for i, blk in enumerate(first_group):
            sb.s_free[i] = blk

        # 每组的第一块存放下一组的块号和数量（向前链接）
        for g_idx in range(len(groups) - 1):
            group = groups[g_idx]
            next_group = groups[g_idx + 1]
            link_data = bytearray(BLOCK_SIZE)
            struct.pack_into('<H', link_data, 0, len(next_group))
            for j, blk in enumerate(next_group):
                struct.pack_into('<H', link_data, 2 + j * 2, blk)
            self.write_block(group[0], bytes(link_data))

        # 最后一组的第一块标记结束
        if groups[-1]:
            link_data = bytearray(BLOCK_SIZE)
            struct.pack_into('<H', link_data, 0, 0)
            self.write_block(groups[-1][0], bytes(link_data))

    def _write_dir_entry(self, data, offset, name_bytes, inode_num):
        """写入目录项: 14字节名称 + 2字节i节点号 = 16字节"""
        name_padded = name_bytes[:14].ljust(14, b'\x00')
        data[offset:offset + 14] = name_padded
        struct.pack_into('<H', data, offset + 14, inode_num)

    def _read_dir_entry(self, data, offset):
        """读取目录项，返回 (名称字符串, i节点号)"""
        name_bytes = bytes(data[offset:offset + 14]).rstrip(b'\x00')
        if len(name_bytes) == 0:
            return "", 0
        inode_num = struct.unpack_from('<H', data, offset + 14)[0]
        try:
            name = name_bytes.decode('utf-8', errors='replace')
        except:
            name = name_bytes.decode('latin-1', errors='replace')
        return name, inode_num

    def _add_dir_entry(self, dir_mem, name_bytes, inode_num):
        """在目录中添加一个条目"""
        blk, off = self.iname(dir_mem)
        data = bytearray(self.read_block(blk))
        self._write_dir_entry(data, off, name_bytes, inode_num)
        self.write_block(blk, bytes(data))
        dir_mem.di_size += 16
        dir_mem.i_flag |= 1

    def _remove_dir_entry(self, dir_mem, name):
        """从目录中移除一个条目（清零）"""
        name_bytes = name.encode('utf-8')[:14]
        for blk_idx in range(NDADDR):
            blk = dir_mem.di_addr[blk_idx]
            if blk == 0:
                continue
            data = bytearray(self.read_block(blk))
            for off in range(0, BLOCK_SIZE, 16):
                d_name, d_ino = self._read_dir_entry(data, off)
                if d_ino != 0 and d_name.encode('utf-8')[:14] == name_bytes:
                    self._write_dir_entry(data, off, b'\x00', 0)
                    self.write_block(blk, bytes(data))
                    return True
        return False

    # ================================================================
    # 核心函数: i 节点分配/释放
    # ================================================================
    def ialloc(self):
        """分配磁盘 i 节点"""
        sb = self.superblock
        if sb.s_ninode == 0:
            raise Exception("无空闲i节点可用")
        sb.s_ninode -= 1
        ino = sb.s_inode[sb.s_ninode]
        sb.s_fmod = True
        self.save_superblock()
        return ino

    def ifree(self, inode_num):
        """释放磁盘 i 节点"""
        sb = self.superblock
        if sb.s_ninode >= MAX_INODES:
            raise Exception("空闲i节点栈已满")
        sb.s_inode[sb.s_ninode] = inode_num
        sb.s_ninode += 1
        sb.s_fmod = True
        empty = DiskInode()
        self.write_inode_disk(inode_num, empty)
        self.save_superblock()

    # ================================================================
    # 核心函数: 内存 i 节点 (iget/iput)
    # ================================================================
    def iget(self, inode_num):
        """获取内存 i 节点，若已在Hash链中则增加引用计数"""
        mem = self.inode_hash.find(inode_num)
        if mem:
            mem.i_count += 1
            return mem
        disk = self.read_inode_disk(inode_num)
        if disk.di_mode == 0:
            raise Exception(f"i节点 {inode_num} 未分配")
        mem = MemInode.from_disk_inode(disk, inode_num)
        self.inode_hash.insert(mem)
        return mem

    def iput(self, mem_inode):
        """释放内存 i 节点"""
        if mem_inode is None:
            return
        mem_inode.i_count -= 1
        if mem_inode.i_count <= 0:
            if mem_inode.i_flag & 1:
                self._sync_inode(mem_inode)
            self.inode_hash.remove(mem_inode)

    def _sync_inode(self, mem_inode):
        """将内存 i 节点同步到磁盘"""
        disk = DiskInode()
        disk.di_mode = mem_inode.di_mode
        disk.di_nlink = mem_inode.di_nlink
        disk.di_uid = mem_inode.di_uid
        disk.di_gid = mem_inode.di_gid
        disk.di_size = mem_inode.di_size
        disk.di_addr = list(mem_inode.di_addr)
        disk.di_atime = mem_inode.di_atime
        disk.di_mtime = mem_inode.di_mtime
        self.write_inode_disk(mem_inode.i_number, disk)
        mem_inode.i_flag &= ~1

    # ================================================================
    # 核心函数: 磁盘块分配/释放 (成组链接法)
    # ================================================================
    def balloc(self):
        """分配一个空闲磁盘块 (成组链接法)"""
        sb = self.superblock
        if sb.s_nfree == 0:
            raise Exception("磁盘空间不足")
        sb.s_nfree -= 1
        blk = sb.s_free[sb.s_nfree]

        if sb.s_nfree == 0:
            self._load_free_block_group(blk)

        sb.s_fmod = True
        self.save_superblock()
        return blk

    def _balloc_raw(self):
        """直接分配(初始化时使用，不触发成组链接)"""
        sb = self.superblock
        sb.s_nfree -= 1
        return sb.s_free[sb.s_nfree]

    def bfree(self, blkno):
        """释放一个磁盘块 (成组链接法)"""
        sb = self.superblock
        if sb.s_nfree >= GROUP_SIZE:
            self._save_free_block_group(blkno)
            sb.s_nfree = 1
            sb.s_free[0] = blkno
        else:
            sb.s_free[sb.s_nfree] = blkno
            sb.s_nfree += 1
        sb.s_fmod = True
        self.save_superblock()

    def _load_free_block_group(self, blkno):
        """从指定块加载下一组空闲块号"""
        sb = self.superblock
        data = self.read_block(blkno)
        sb.s_nfree = struct.unpack_from('<H', data, 0)[0]
        for i in range(sb.s_nfree):
            sb.s_free[i] = struct.unpack_from('<H', data, 2 + i * 2)[0]

    def _save_free_block_group(self, blkno):
        """将当前空闲块栈保存到指定块"""
        sb = self.superblock
        data = bytearray(BLOCK_SIZE)
        struct.pack_into('<H', data, 0, GROUP_SIZE)
        for i in range(GROUP_SIZE):
            struct.pack_into('<H', data, 2 + i * 2, sb.s_free[i])
        self.write_block(blkno, bytes(data))

    # ================================================================
    # 混合索引: 逻辑块号 -> 物理块号
    # ================================================================
    def bmap(self, mem_inode, logical_blk, allocate=True):
        """将文件的逻辑块号映射为物理块号 (混合索引)"""
        if logical_blk < NDADDR:
            if mem_inode.di_addr[logical_blk] == 0 and allocate:
                mem_inode.di_addr[logical_blk] = self.balloc()
            return mem_inode.di_addr[logical_blk]

        logical_blk -= NDADDR
        indices_per_block = ADDR_PER_BLOCK

        for level in range(NIADDR):
            range_size = indices_per_block ** (level + 1)
            if logical_blk < range_size:
                idx_idx = NDADDR + level
                blk = mem_inode.di_addr[idx_idx]
                if blk == 0 and allocate:
                    blk = self.balloc()
                    mem_inode.di_addr[idx_idx] = blk
                    self.write_block(blk, b'\x00' * BLOCK_SIZE)
                    mem_inode.i_flag |= 1
                if blk == 0:
                    return 0
                return self._indirect_bmap(blk, logical_blk, level, allocate)
            logical_blk -= range_size

        raise Exception("文件过大，超出混合索引范围")

    def _indirect_bmap(self, blk, offset, level, allocate):
        """递归解析间接索引"""
        if level == 0:
            data = bytearray(self.read_block(blk))
            idx = offset
            phys = struct.unpack_from('<H', data, idx * 2)[0]
            if phys == 0 and allocate:
                phys = self.balloc()
                struct.pack_into('<H', data, idx * 2, phys)
                self.write_block(blk, bytes(data))
            return phys
        else:
            children_per = ADDR_PER_BLOCK ** level
            child_idx = offset // children_per
            child_offset = offset % children_per
            data = bytearray(self.read_block(blk))
            child_blk = struct.unpack_from('<H', data, child_idx * 2)[0]
            if child_blk == 0 and allocate:
                child_blk = self.balloc()
                struct.pack_into('<H', data, child_idx * 2, child_blk)
                self.write_block(blk, bytes(data))
                self.write_block(child_blk, b'\x00' * BLOCK_SIZE)
            if child_blk == 0:
                return 0
            return self._indirect_bmap(child_blk, child_offset, level - 1, allocate)

    def _free_indirect_blocks(self, blk, level):
        """递归释放间接索引块"""
        if level == 0:
            data = self.read_block(blk)
            for i in range(ADDR_PER_BLOCK):
                p = struct.unpack_from('<H', data, i * 2)[0]
                if p != 0:
                    self.bfree(p)
            self.bfree(blk)
        else:
            children_per = ADDR_PER_BLOCK ** level
            data = self.read_block(blk)
            for i in range(ADDR_PER_BLOCK):
                child_blk = struct.unpack_from('<H', data, i * 2)[0]
                if child_blk != 0:
                    self._free_indirect_blocks(child_blk, level - 1)
            self.bfree(blk)

    def free_file_blocks(self, mem_inode):
        """释放文件占用的所有磁盘块"""
        for i in range(NDADDR):
            if mem_inode.di_addr[i] != 0:
                self.bfree(mem_inode.di_addr[i])
                mem_inode.di_addr[i] = 0
        for level in range(NIADDR):
            idx = NDADDR + level
            if mem_inode.di_addr[idx] != 0:
                self._free_indirect_blocks(mem_inode.di_addr[idx], level)
                mem_inode.di_addr[idx] = 0
        mem_inode.di_size = 0
        mem_inode.i_flag |= 1

    # ================================================================
    # 路径名解析 (namei)
    # ================================================================
    def namei(self, path, username=None):
        """路径名解析核心函数，返回目标内存 i 节点"""
        if not path:
            return None

        if path.startswith('/'):
            current = self.iget(0)  # 根目录
            path = path[1:]
        elif path.startswith('~'):
            if username is None:
                raise Exception("未登录")
            current = self.iget(0)
            current = self._dir_search(current, username)
            if not current:
                raise Exception(f"用户 {username} 不存在")
            path = path[1:]
            if path.startswith('/'):
                path = path[1:]
        else:
            if username is None:
                raise Exception("未登录")
            current = self.iget(0)
            current = self._dir_search(current, username)
            if not current:
                raise Exception(f"用户 {username} 不存在")

        if not path:
            return current

        parts = path.split('/')
        for part in parts:
            if part == '' or part == '.':
                continue
            if part == '..':
                parent = self._get_parent(current)
                if parent is None:
                    self.iput(current)
                    return None
                self.iput(current)
                current = parent
                continue
            next_inode = self._dir_search(current, part)
            if next_inode is None:
                self.iput(current)
                raise Exception(f"路径不存在: {part}")
            self.iput(current)
            current = next_inode

        return current

    def _get_parent(self, mem_inode):
        """获取父目录的 i 节点"""
        if mem_inode.i_number == 0:
            return None
        data = self.read_block(mem_inode.di_addr[0])
        _, parent_ino = self._read_dir_entry(data, 16)
        return self.iget(parent_ino)

    def _dir_search(self, dir_inode, name):
        """在目录中按名称搜索，返回匹配的 i 节点或 None"""
        if not dir_inode or dir_inode.di_mode == 0:
            return None
        name_bytes = name.encode('utf-8')[:14]
        for blk_idx in range(NDADDR):
            blk = dir_inode.di_addr[blk_idx]
            if blk == 0:
                continue
            data = self.read_block(blk)
            for off in range(0, BLOCK_SIZE, 16):
                d_name, d_ino = self._read_dir_entry(data, off)
                if d_ino == 0:
                    continue
                if d_name.encode('utf-8')[:14] == name_bytes:
                    return self.iget(d_ino)
        return None

    # ================================================================
    # 查找空目录项 (iname)
    # ================================================================
    def iname(self, dir_inode):
        """在目录中查找空目录项位置，返回 (块号, 偏移量)"""
        for blk_idx in range(NDADDR):
            blk = dir_inode.di_addr[blk_idx]
            if blk == 0:
                blk = self.balloc()
                dir_inode.di_addr[blk_idx] = blk
                self.write_block(blk, b'\x00' * BLOCK_SIZE)
                dir_inode.i_flag |= 1
                return (blk, 0)
            data = self.read_block(blk)
            for off in range(0, BLOCK_SIZE, 16):
                _, d_ino = self._read_dir_entry(data, off)
                if d_ino == 0:
                    return (blk, off)
        raise Exception("目录已满")

    # ================================================================
    # 权限检查 (access)
    # ================================================================
    def access(self, mem_inode, mode, username):
        """检查用户对文件的访问权限 (mode: 'r'/ 'w'/ 'x')"""
        if mem_inode is None:
            return False
        if username and username == 'root':
            return True
        pmode = mem_inode.di_mode & 0o777
        if mode == 'r':
            return (pmode & 0o444) != 0
        elif mode == 'w':
            return (pmode & 0o222) != 0
        elif mode == 'x':
            return (pmode & 0o111) != 0
        return False

    # ================================================================
    # 文件系统持久化 (镜像文件)
    # ================================================================
    def save_to_disk(self):
        """将文件系统镜像保存到磁盘文件"""
        try:
            with open(self.img_path, 'wb') as f:
                f.write(self.img_data)
        except Exception as e:
            print(f"保存文件系统镜像失败: {e}")

    def load_from_disk(self):
        """从磁盘文件加载文件系统镜像"""
        if not os.path.exists(self.img_path):
            self.format()
            self.save_to_disk()
            return
        try:
            with open(self.img_path, 'rb') as f:
                data = f.read()
            if len(data) == TOTAL_BLOCKS * BLOCK_SIZE:
                self.img_data = bytearray(data)
                self.load_superblock()
                self.inode_hash = InodeHash()
                self.open_files = {}
                self._next_fd = 1
                self._rebuild_user_homedirs()
            else:
                self.format()
                self.save_to_disk()
        except Exception as e:
            print(f"加载文件系统镜像失败: {e}")
            self.format()
            self.save_to_disk()

    def _rebuild_user_homedirs(self):
        """从根目录重建用户家目录映射和用户密码表"""
        self._user_homedir = {}
        self.users = {}  # 重置用户密码表
        # 默认密码
        default_pwds = {
            'root': 'rootpass', 'admin': 'adminpass',
            'usr1': 'pass1', 'usr2': 'pass2', 'usr3': 'pass3', 'usr4': 'pass4',
            'usr5': 'pass5', 'usr6': 'pass6', 'usr7': 'pass7', 'usr8': 'pass8',
        }
        try:
            root_mem = self.iget(0)
            for blk_idx in range(NDADDR):
                blk = root_mem.di_addr[blk_idx]
                if blk == 0:
                    continue
                data = self.read_block(blk)
                for off in range(0, BLOCK_SIZE, 16):
                    d_name, d_ino = self._read_dir_entry(data, off)
                    if d_ino != 0 and d_name not in ('.', '..'):
                        dinode = self.read_inode_disk(d_ino)
                        if dinode.di_mode & 0x4000:
                            self._user_homedir[d_name] = d_ino
                            # 重建用户密码
                            if d_name in default_pwds:
                                self.users[d_name] = default_pwds[d_name]
            self.iput(root_mem)
        except:
            pass

    def import_from_local_data(self, data_root):
        """从unifs_data/本地文件夹导入文件到UnixCore"""
        import os, shutil
        if not data_root or not os.path.isdir(data_root):
            return
        default_pwds = {
            'root': 'rootpass', 'admin': 'adminpass',
            'usr1': 'pass1', 'usr2': 'pass2', 'usr3': 'pass3', 'usr4': 'pass4',
            'usr5': 'pass5', 'usr6': 'pass6', 'usr7': 'pass7', 'usr8': 'pass8',
        }
        for uname in os.listdir(data_root):
            user_dir = os.path.join(data_root, uname)
            if not os.path.isdir(user_dir) or uname.startswith('.'):
                continue
            # 确保用户在users字典中
            if uname not in self.users:
                self.users[uname] = default_pwds.get(uname, f"{uname}pass")
            # 确保家目录存在
            if uname not in self._user_homedir:
                try:
                    self._create_user_home(uname)
                except:
                    continue
            # 递归导入
            home_ino = self._user_homedir.get(uname, 0)
            if home_ino:
                self._import_local_dir(user_dir, uname, uname, home_ino)

    def _import_local_dir(self, local_path, username, owner, parent_ino, rel_path=""):
        """递归导入本地目录（parent_ino: 父目录i节点号, rel_path: 相对username家目录的路径）"""
        import os
        try:
            parent_mem = self.iget(parent_ino)
            for fname in os.listdir(local_path):
                full = os.path.join(local_path, fname)
                sub_rel = (rel_path + '/' + fname) if rel_path else fname
                vpath = '/' + username + '/' + sub_rel
                # 检查是否已存在
                existing = self._dir_search(parent_mem, fname)
                if existing:
                    self.iput(existing)
                    if os.path.isdir(full):
                        # 只跳过目录自身的创建，子内容仍需导入
                        pass
                    else:
                        continue
                if os.path.isdir(full):
                    # 创建子目录
                    new_ino = self.ialloc()
                    dinode = DiskInode()
                    dinode.di_mode = 0x4000 | 0o755
                    dinode.di_nlink = 2
                    dinode.di_uid = self._resolve_uid(owner)
                    dinode.di_gid = 0
                    dinode.di_size = 2 * 16
                    blk = self.balloc()
                    dinode.di_addr[0] = blk
                    dinode.di_atime = time.strftime("%Y-%m-%d %H:%M:%S")
                    dinode.di_mtime = dinode.di_atime
                    self.write_inode_disk(new_ino, dinode)
                    dir_data = bytearray(BLOCK_SIZE)
                    self._write_dir_entry(dir_data, 0, b".", new_ino)
                    self._write_dir_entry(dir_data, 16, b"..", parent_mem.i_number)
                    self.write_block(blk, bytes(dir_data))
                    self._add_dir_entry(parent_mem, fname.encode('utf-8'), new_ino)
                    parent_mem.di_nlink += 1
                    parent_mem.i_flag |= 1
                    # 递归导入子目录内容，使用新创建的new_ino作为父节点
                    self._import_local_dir(full, username, owner, new_ino, sub_rel)
                else:
                    # 创建文件
                    new_ino = self.ialloc()
                    dinode = DiskInode()
                    dinode.di_mode = 0x8000 | 0o644
                    dinode.di_nlink = 1
                    dinode.di_uid = self._resolve_uid(owner)
                    dinode.di_gid = 0
                    dinode.di_size = 0
                    dinode.di_atime = time.strftime("%Y-%m-%d %H:%M:%S")
                    dinode.di_mtime = dinode.di_atime
                    self.write_inode_disk(new_ino, dinode)
                    self._add_dir_entry(parent_mem, fname.encode('utf-8'), new_ino)
                    # 读取文件内容并写入
                    try:
                        with open(full, 'rb') as f:
                            content = f.read()
                        if content:
                            self.write_file(vpath, content, username)
                    except:
                        pass
            self.iput(parent_mem)
        except Exception as e:
            pass

    # ================================================================
    # GUI 高级接口：文件/目录操作
    # ================================================================

    def _resolve_username(self, username):
        """解析用户名——支持以~表示当前用户"""
        if username is None or username == '':
            u = self.current_user
        else:
            u = username
        if not u:
            raise Exception("未登录")
        return u

    def _get_user_home_ino(self, username):
        """获取用户家目录的i节点号"""
        username = self._resolve_username(username)
        if username in self._user_homedir:
            return self._user_homedir[username]
        # 尝试从根目录查找
        try:
            root_mem = self.iget(0)
            child = self._dir_search(root_mem, username)
            if child:
                self._user_homedir[username] = child.i_number
                ino = child.i_number
                self.iput(child)
                self.iput(root_mem)
                return ino
            self.iput(root_mem)
        except:
            pass
        raise Exception(f"用户 {username} 的家目录不存在")

    # --- 用户管理 ---
    def login(self, username, password):
        """用户登录验证"""
        if username in self.users and self.users[username] == password:
            self.current_user = username
            return True
        return False

    def logout(self):
        """用户注销"""
        self.current_user = None

    def add_user(self, username, password):
        """添加新用户"""
        if username in self.users:
            raise Exception(f"用户 {username} 已存在")
        self.users[username] = password
        self._create_user_home(username)
        self.save_to_disk()

    def delete_user(self, username):
        """删除用户"""
        if username not in self.users:
            raise Exception(f"用户 {username} 不存在")
        if self.current_user == username:
            raise Exception("不能删除当前登录的用户")
        # 删除家目录
        if username in self._user_homedir:
            try:
                home_mem = self.iget(self._user_homedir[username])
                self._delete_directory_recursive(home_mem)
                # 从根目录删除条目
                root_mem = self.iget(0)
                self._remove_dir_entry(root_mem, username)
                self.iput(root_mem)
                del self._user_homedir[username]
            except Exception as e:
                pass
        del self.users[username]
        self.save_to_disk()

    def change_password(self, username, old_password, new_password):
        """修改密码"""
        if username not in self.users:
            raise Exception(f"用户 {username} 不存在")
        if self.users[username] != old_password:
            raise Exception("原密码错误")
        self.users[username] = new_password
        self.save_to_disk()

    def get_user_list(self):
        """获取用户列表"""
        return sorted(self.users.keys())

    def is_admin(self, username=None):
        """检查是否为管理员"""
        u = username or self.current_user
        return u in ('root', 'admin')

    # --- 目录浏览 ---
    def list_directory(self, path=None, username=None):
        """列出目录内容，返回列表: [{name, type, size, owner, mode, inode, modify_time}]"""
        username = username or self.current_user
        try:
            if path is None:
                if username and username in self._user_homedir:
                    dir_mem = self.iget(self._user_homedir[username])
                else:
                    dir_mem = self.iget(0)
            elif path == '/':
                dir_mem = self.iget(0)
            elif path == '~' or path.startswith('~'):
                home_ino = self._get_user_home_ino(username or self.current_user)
                dir_mem = self.iget(home_ino)
            else:
                dir_mem = self.namei(path, username)
        except Exception:
            # 回退到根目录
            dir_mem = self.iget(0)

        if not dir_mem or not dir_mem.is_dir():
            if dir_mem:
                self.iput(dir_mem)
            return []

        results = []
        for blk_idx in range(NDADDR):
            blk = dir_mem.di_addr[blk_idx]
            if blk == 0:
                continue
            data = self.read_block(blk)
            for off in range(0, BLOCK_SIZE, 16):
                d_name, d_ino = self._read_dir_entry(data, off)
                if d_ino == 0 or d_name in ('.', '..'):
                    continue
                try:
                    child_mem = self.iget(d_ino)
                    uid = child_mem.di_uid
                    owner = self._uid_to_name(uid)
                    results.append({
                        'name': d_name,
                        'type': 'dir' if child_mem.is_dir() else 'file',
                        'size': child_mem.di_size,
                        'owner': owner,
                        'mode': child_mem.mode_str,
                        'inode': d_ino,
                        'modify_time': child_mem.di_mtime or '',
                        'create_time': child_mem.di_atime or '',
                    })
                    self.iput(child_mem)
                except:
                    continue

        self.iput(dir_mem)
        return results

    def _uid_to_name(self, uid):
        """将UID转换为用户名"""
        if uid == 0:
            return 'root'
        if uid == 1:
            return 'admin'
        if uid > 1:
            return f'usr{uid - 1}'
        return f'user{uid}'

    # --- 文件/目录创建 ---
    def mkdir(self, parent_path, dirname, username=None):
        """创建目录"""
        username = username or self.current_user
        parent = self._resolve_parent(parent_path, username)

        if self._dir_search(parent, dirname):
            self.iput(parent)
            raise Exception(f"'{dirname}' 已存在")

        # 分配i节点
        new_ino = self.ialloc()
        dinode = DiskInode()
        dinode.di_mode = 0x4000 | 0o755
        dinode.di_nlink = 2
        dinode.di_uid = self._resolve_uid(username)
        dinode.di_gid = 0
        dinode.di_size = 2 * 16
        blk = self.balloc()
        dinode.di_addr[0] = blk
        dinode.di_atime = time.strftime("%Y-%m-%d %H:%M:%S")
        dinode.di_mtime = dinode.di_atime
        self.write_inode_disk(new_ino, dinode)

        # 初始化 "." 和 ".."
        dir_data = bytearray(BLOCK_SIZE)
        self._write_dir_entry(dir_data, 0, b".", new_ino)
        self._write_dir_entry(dir_data, 16, b"..", parent.i_number)
        self.write_block(blk, bytes(dir_data))

        # 添加到父目录
        self._add_dir_entry(parent, dirname.encode('utf-8'), new_ino)
        parent.di_nlink += 1
        parent.i_flag |= 1

        self.iput(parent)
        self.save_to_disk()
        return new_ino

    def create_file(self, parent_path, filename, username=None):
        """创建文件"""
        username = username or self.current_user
        parent = self._resolve_parent(parent_path, username)

        if self._dir_search(parent, filename):
            self.iput(parent)
            raise Exception(f"'{filename}' 已存在")

        new_ino = self.ialloc()
        dinode = DiskInode()
        dinode.di_mode = 0x8000 | 0o644
        dinode.di_nlink = 1
        dinode.di_uid = self._resolve_uid(username)
        dinode.di_gid = 0
        dinode.di_size = 0
        dinode.di_atime = time.strftime("%Y-%m-%d %H:%M:%S")
        dinode.di_mtime = dinode.di_atime
        self.write_inode_disk(new_ino, dinode)

        self._add_dir_entry(parent, filename.encode('utf-8'), new_ino)

        self.iput(parent)
        self.save_to_disk()
        return new_ino

    def _resolve_parent(self, parent_path, username):
        """解析父目录路径，返回内存i节点"""
        if not parent_path or parent_path == '/':
            return self.iget(0)
        if parent_path == '~' or parent_path.startswith('~'):
            home_ino = self._get_user_home_ino(username)
            return self.iget(home_ino)
        return self.namei(parent_path, username)

    # --- 文件读写 ---
    def read_file(self, filepath, username=None):
        """读取文件内容，返回bytes"""
        username = username or self.current_user
        mem = self.namei(filepath, username)
        if mem.is_dir():
            self.iput(mem)
            raise Exception(f"'{filepath}' 是目录")
        # 通过混合索引读取数据
        result = bytearray()
        bytes_remaining = mem.di_size
        logical_blk = 0
        while bytes_remaining > 0:
            phys_blk = self.bmap(mem, logical_blk, allocate=False)
            if phys_blk == 0:
                break
            blk_data = self.read_block(phys_blk)
            to_read = min(bytes_remaining, BLOCK_SIZE)
            result.extend(blk_data[:to_read])
            bytes_remaining -= to_read
            logical_blk += 1
        self.iput(mem)
        return bytes(result)

    def write_file(self, filepath, content, username=None):
        """写入文件内容，content为bytes"""
        username = username or self.current_user
        if isinstance(content, str):
            content = content.encode('utf-8')
        mem = self.namei(filepath, username)
        if mem.is_dir():
            self.iput(mem)
            raise Exception(f"'{filepath}' 是目录")

        # 释放旧块
        self.free_file_blocks(mem)

        # 分配新块并写入
        mem.di_size = len(content)
        offset = 0
        logical_blk = 0
        while offset < len(content):
            phys_blk = self.bmap(mem, logical_blk, allocate=True)
            chunk = content[offset:offset + BLOCK_SIZE]
            if len(chunk) < BLOCK_SIZE:
                chunk = chunk + b'\x00' * (BLOCK_SIZE - len(chunk))
            self.write_block(phys_blk, bytes(chunk))
            offset += BLOCK_SIZE
            logical_blk += 1

        mem.di_mtime = time.strftime("%Y-%m-%d %H:%M:%S")
        mem.i_flag |= 1
        self.iput(mem)
        self.save_to_disk()

    # --- 删除 ---
    def _delete_directory_recursive(self, dir_mem):
        """递归删除目录及其内容"""
        entries = []
        for blk_idx in range(NDADDR):
            blk = dir_mem.di_addr[blk_idx]
            if blk == 0:
                continue
            data = self.read_block(blk)
            for off in range(0, BLOCK_SIZE, 16):
                d_name, d_ino = self._read_dir_entry(data, off)
                if d_ino != 0 and d_name not in ('.', '..'):
                    entries.append((d_name, d_ino))

        for d_name, d_ino in entries:
            try:
                child_mem = self.iget(d_ino)
                if child_mem.is_dir():
                    self._delete_directory_recursive(child_mem)
                else:
                    self.free_file_blocks(child_mem)
                    child_mem.di_mode = 0
                    child_mem.i_flag |= 1
                    self.ifree(d_ino)
                    self.iput(child_mem)
            except:
                pass

        self.free_file_blocks(dir_mem)
        dir_mem.di_mode = 0
        dir_mem.i_flag |= 1

    def delete_entry(self, parent_path, name, username=None, to_trash=True):
        """删除文件或目录"""
        username = username or self.current_user
        parent = self._resolve_parent(parent_path, username)
        child_mem = self._dir_search(parent, name)

        if not child_mem:
            self.iput(parent)
            raise Exception(f"'{name}' 不存在")

        # 权限检查
        if not self.is_admin(username) and child_mem.di_uid != self._resolve_uid(username):
            self.iput(child_mem)
            self.iput(parent)
            raise Exception("权限不足")

        if to_trash:
            # 移入回收站
            key = f".trash_{self._recycle_counter}_{name}"
            self._recycle_counter += 1
            self.recycle_bin[key] = {
                'name': name, 'inode_num': child_mem.i_number,
                'owner': username, 'is_dir': child_mem.is_dir(),
                'size': child_mem.di_size
            }
            self._remove_dir_entry(parent, name)
        else:
            if child_mem.is_dir():
                self._delete_directory_recursive(child_mem)
            else:
                self.free_file_blocks(child_mem)
                child_mem.di_mode = 0
                child_mem.i_flag |= 1
            self.ifree(child_mem.i_number)
            self._remove_dir_entry(parent, name)

        self.iput(child_mem)
        self.iput(parent)
        self.save_to_disk()

    def restore_from_trash(self, key, target_path, username=None):
        """从回收站恢复"""
        if key not in self.recycle_bin:
            return False
        info = self.recycle_bin.pop(key)
        # 重新添加到目标目录
        parent = self._resolve_parent(target_path, username)
        name = info['name']
        base = name
        counter = 1
        while self._dir_search(parent, base):
            parts = base.rsplit('.', 1)
            if len(parts) == 2:
                base = f"{parts[0]}({counter}).{parts[1]}"
            else:
                base = f"{name}({counter})"
            counter += 1
        self._add_dir_entry(parent, base.encode('utf-8'), info['inode_num'])
        self.iput(parent)
        self.save_to_disk()
        return True

    def empty_trash(self):
        """彻底清空回收站"""
        for key, info in list(self.recycle_bin.items()):
            try:
                mem = self.iget(info['inode_num'])
                if info['is_dir']:
                    self._delete_directory_recursive(mem)
                else:
                    self.free_file_blocks(mem)
                    mem.di_mode = 0
                    mem.i_flag |= 1
                self.ifree(info['inode_num'])
                self.iput(mem)
            except:
                pass
        self.recycle_bin.clear()
        self.save_to_disk()

    # --- 重命名 ---
    def rename_entry(self, parent_path, old_name, new_name, username=None):
        """重命名文件/目录"""
        username = username or self.current_user
        parent = self._resolve_parent(parent_path, username)

        if self._dir_search(parent, new_name):
            self.iput(parent)
            raise Exception(f"'{new_name}' 已存在")

        child_mem = self._dir_search(parent, old_name)
        if not child_mem:
            self.iput(parent)
            raise Exception(f"'{old_name}' 不存在")

        # 重命名：添加新条目，删除旧条目
        self._add_dir_entry(parent, new_name.encode('utf-8'), child_mem.i_number)
        self._remove_dir_entry(parent, old_name)

        child_mem.i_flag |= 1
        self.iput(child_mem)
        self.iput(parent)
        self.save_to_disk()

    # --- 复制 ---
    def copy_entry(self, src_parent_path, name, dst_parent_path, username=None):
        """复制文件/目录到目标目录"""
        username = username or self.current_user
        src_parent = self._resolve_parent(src_parent_path, username)
        dst_parent = self._resolve_parent(dst_parent_path, username)
        src_mem = self._dir_search(src_parent, name)

        if not src_mem:
            self.iput(src_parent)
            self.iput(dst_parent)
            raise Exception(f"'{name}' 不存在")

        base = name
        counter = 1
        while self._dir_search(dst_parent, base):
            parts = base.rsplit('.', 1)
            if len(parts) == 2:
                base = f"{parts[0]}({counter}).{parts[1]}"
            else:
                base = f"{name}({counter})"
            counter += 1

        new_ino = self._copy_inode_recursive(src_mem, dst_parent, base, username)

        self.iput(src_mem)
        self.iput(src_parent)
        self.iput(dst_parent)
        self.save_to_disk()
        return new_ino

    def _copy_inode_recursive(self, src_mem, dst_parent, new_name, username):
        """递归复制i节点"""
        new_ino = self.ialloc()
        new_dinode = DiskInode()
        new_dinode.di_mode = src_mem.di_mode
        new_dinode.di_nlink = (2 if src_mem.is_dir() else 1)
        new_dinode.di_uid = self._resolve_uid(username)
        new_dinode.di_gid = src_mem.di_gid
        new_dinode.di_size = src_mem.di_size
        new_dinode.di_atime = time.strftime("%Y-%m-%d %H:%M:%S")
        new_dinode.di_mtime = new_dinode.di_atime

        # 复制数据块
        if src_mem.is_dir():
            blk = self.balloc()
            new_dinode.di_addr[0] = blk
            self.write_inode_disk(new_ino, new_dinode)
            # 初始化 "." 和 ".."
            dir_data = bytearray(BLOCK_SIZE)
            self._write_dir_entry(dir_data, 0, b".", new_ino)
            self._write_dir_entry(dir_data, 16, b"..", dst_parent.i_number)
            self.write_block(blk, bytes(dir_data))
            # 递归复制子项
            entries = []
            for blk_idx in range(NDADDR):
                blk = src_mem.di_addr[blk_idx]
                if blk == 0:
                    continue
                data = self.read_block(blk)
                for off in range(0, BLOCK_SIZE, 16):
                    d_name, d_ino = self._read_dir_entry(data, off)
                    if d_ino != 0 and d_name not in ('.', '..'):
                        entries.append((d_name, d_ino))
            new_dir_mem = self.iget(new_ino)
            for cname, cino in entries:
                try:
                    cmem = self.iget(cino)
                    self._copy_inode_recursive(cmem, new_dir_mem, cname, username)
                    self.iput(cmem)
                except:
                    pass
            self.iput(new_dir_mem)
        else:
            # 复制文件数据块
            self.write_inode_disk(new_ino, new_dinode)
            logical_blk = 0
            bytes_remaining = src_mem.di_size
            new_mem = self.iget(new_ino)
            while bytes_remaining > 0:
                src_phys = self.bmap(src_mem, logical_blk, allocate=False)
                if src_phys == 0:
                    break
                dst_phys = self.bmap(new_mem, logical_blk, allocate=True)
                blk_data = self.read_block(src_phys)
                self.write_block(dst_phys, blk_data)
                bytes_remaining -= BLOCK_SIZE
                logical_blk += 1
            new_mem.i_flag |= 1
            self.iput(new_mem)

        self._add_dir_entry(dst_parent, new_name.encode('utf-8'), new_ino)
        return new_ino

    # --- 移动 ---
    def move_entry(self, src_parent_path, name, dst_parent_path, username=None):
        """移动文件/目录到目标目录"""
        username = username or self.current_user
        src_parent = self._resolve_parent(src_parent_path, username)
        dst_parent = self._resolve_parent(dst_parent_path, username)
        src_mem = self._dir_search(src_parent, name)

        if not src_mem:
            self.iput(src_parent)
            self.iput(dst_parent)
            raise Exception(f"'{name}' 不存在")

        base = name
        counter = 1
        while self._dir_search(dst_parent, base):
            parts = base.rsplit('.', 1)
            if len(parts) == 2:
                base = f"{parts[0]}({counter}).{parts[1]}"
            else:
                base = f"{name}({counter})"
            counter += 1

        self._remove_dir_entry(src_parent, name)
        self._add_dir_entry(dst_parent, base.encode('utf-8'), src_mem.i_number)
        # 如果是目录，更新 ".." 指向
        if src_mem.is_dir():
            data = bytearray(self.read_block(src_mem.di_addr[0]))
            self._write_dir_entry(data, 16, b"..", dst_parent.i_number)
            self.write_block(src_mem.di_addr[0], bytes(data))
            src_mem.i_flag |= 1

        self.iput(src_mem)
        self.iput(src_parent)
        self.iput(dst_parent)
        self.save_to_disk()

    # --- 搜索 ---
    def search_files(self, pattern, start_ino=0, recursive=True):
        """递归搜索文件/目录名，返回匹配的列表"""
        results = []
        visited = set()

        def _search(ino):
            if ino in visited:
                return
            visited.add(ino)
            try:
                mem = self.iget(ino)
                if not mem.is_dir():
                    self.iput(mem)
                    return
                for blk_idx in range(NDADDR):
                    blk = mem.di_addr[blk_idx]
                    if blk == 0:
                        continue
                    data = self.read_block(blk)
                    for off in range(0, BLOCK_SIZE, 16):
                        d_name, d_ino = self._read_dir_entry(data, off)
                        if d_ino == 0 or d_name in ('.', '..'):
                            continue
                        if pattern.lower() in d_name.lower():
                            uid = 0
                            try:
                                child = self.iget(d_ino)
                                uid = child.di_uid
                                self.iput(child)
                            except:
                                pass
                            results.append({
                                'name': d_name,
                                'inode': d_ino,
                                'type': 'dir' if self.read_inode_disk(d_ino).di_mode & 0x4000 else 'file',
                                'owner': self._uid_to_name(uid),
                            })
                        if recursive:
                            _search(d_ino)
                self.iput(mem)
            except:
                pass

        _search(start_ino)
        return results

    def get_path_parts(self, target_ino, username=None):
        """从根目录追踪到目标i节点的路径，返回 [part1, part2, ...]"""
        if target_ino == 0:
            return ['/']
        # 从目标向上追溯
        path = []

        def _find_parent(ino, current_parts):
            if ino == 0:
                path[:] = current_parts[::-1]
                return True
            try:
                mem = self.iget(ino)
                if not mem.is_dir():
                    self.iput(mem)
                    return False
                # 读取".."获取父节点
                data = self.read_block(mem.di_addr[0])
                _, parent_ino = self._read_dir_entry(data, 16)
                self.iput(mem)
                # 在父节点中查找当前节点名称
                try:
                    pmem = self.iget(parent_ino)
                    for blk_idx in range(NDADDR):
                        blk = pmem.di_addr[blk_idx]
                        if blk == 0:
                            continue
                        pdata = self.read_block(blk)
                        for off in range(0, BLOCK_SIZE, 16):
                            d_name, d_ino = self._read_dir_entry(pdata, off)
                            if d_ino == ino:
                                current_parts.append(d_name)
                                self.iput(pmem)
                                return _find_parent(parent_ino, current_parts)
                    self.iput(pmem)
                except:
                    pass
                return _find_parent(parent_ino, current_parts)
            except:
                return False

        _find_parent(target_ino, [])
        return path if path else [f'#{target_ino}']

    # --- 系统信息 ---
    def get_system_stats(self):
        """返回系统统计信息"""
        sb = self.superblock
        used_inodes = MAX_INODES - sb.s_ninode

        # 计算所有空闲数据块（遍历成组链接链）
        total_free_data_blocks = sb.s_nfree  # 栈内的
        visited = set()
        # 栈中第一块指向下一组
        if sb.s_nfree > 0:
            first_blk_in_stack = sb.s_free[0]  # 栈底(第一块的块号，该块存储下一组链接)
            # 遍历链
            link_blk = first_blk_in_stack
            for _ in range(500):  # safety limit
                if link_blk in visited or link_blk < DATA_START or link_blk >= TOTAL_BLOCKS:
                    break
                visited.add(link_blk)
                try:
                    data = self.read_block(link_blk)
                    next_count = struct.unpack_from('<H', data, 0)[0]
                    if next_count == 0:
                        break
                    total_free_data_blocks += next_count
                    # next link is the first block of next group
                    next_first = struct.unpack_from('<H', data, 2)[0]
                    link_blk = next_first
                except:
                    break

        used_blocks = (TOTAL_BLOCKS - DATA_START) - total_free_data_blocks
        free_stack_preview = [sb.s_free[i] for i in range(min(sb.s_nfree, GROUP_SIZE))]

        # 统计各文件类型的i节点数
        dir_count = 0
        file_count = 0
        for ino in range(MAX_INODES):
            try:
                d = self.read_inode_disk(ino)
                if d.di_mode == 0:
                    continue
                if d.di_mode & 0x4000:
                    dir_count += 1
                elif d.di_mode & 0x8000:
                    file_count += 1
            except:
                break

        # 读取Hash桶使用情况
        hash_bucket_usage = 0
        for idx in range(NHINO):
            cur = self.inode_hash.buckets[idx]
            if cur is not None:
                hash_bucket_usage += 1

        # 构建空闲块分组信息
        free_groups = []
        if sb.s_nfree > 0:
            current_stack = [sb.s_free[i] for i in range(sb.s_nfree)]
            free_groups.append({'blocks': current_stack[:], 'count': sb.s_nfree})

        # 构建块状态映射（用于可视化）: 0=unaccounted/free, 1=system, 2=allocated
        blk_status = [0] * TOTAL_BLOCKS
        blk_status[0] = 1   # boot
        blk_status[1] = 1   # superblock
        for blk in range(INODE_START, INODE_START + INODE_AREA_BLOCKS):
            blk_status[blk] = 1  # inode area
        
        # 标记空闲数据块（栈内+链上）
        for i in range(sb.s_nfree):
            free_blk = sb.s_free[i]
            if DATA_START <= free_blk < TOTAL_BLOCKS:
                blk_status[free_blk] = 3  # free (green)
        
        # 标记已使用的数据块（扫描i节点直接地址）
        for ino in range(min(MAX_INODES, 512)):
            try:
                d = self.read_inode_disk(ino)
                if d.di_mode == 0:
                    continue
                for idx in range(NDADDR):
                    if d.di_addr[idx] != 0 and DATA_START <= d.di_addr[idx] < TOTAL_BLOCKS:
                        blk_status[d.di_addr[idx]] = 2
            except:
                break

        return {
            'block_map': blk_status,
            'total_free_blocks_all': total_free_data_blocks,
            'stack_free_blocks': sb.s_nfree,
            'block_size': BLOCK_SIZE,
            'total_blocks': TOTAL_BLOCKS,
            'superblock_num': SUPERBLOCK_NUM,
            'inode_area_blocks': INODE_AREA_BLOCKS,
            'inode_start': INODE_START,
            'data_start_block': DATA_START,
            'max_inodes': MAX_INODES,
            'used_inodes': used_inodes,
            'free_inodes': sb.s_ninode,
            'dir_count': dir_count,
            'file_count': file_count,
            'total_data_blocks': TOTAL_BLOCKS - DATA_START,
            'used_data_blocks': used_blocks,
            'free_blocks_in_stack': sb.s_nfree,
            'free_block_stack': free_stack_preview,
            'free_groups': free_groups,
            'group_size': GROUP_SIZE,
            'total_space_mb': (TOTAL_BLOCKS - DATA_START) * BLOCK_SIZE / (1024 * 1024),
            'used_space_mb': used_blocks * BLOCK_SIZE / (1024 * 1024),
            'free_space_mb': total_free_data_blocks * BLOCK_SIZE / (1024 * 1024),
            'user_count': len(self.users),
            'trash_count': len(self.recycle_bin),
            'hash_buckets_used': hash_bucket_usage,
            'hash_buckets_total': NHINO,
            'nadir': NDADDR,
            'niaddr': NIADDR,
            'addr_per_block': ADDR_PER_BLOCK,
        }

    # ================================================================
    # 命令行解析器
    # ================================================================
    def parse_command(self, cmd_line, gui_callback=None):
        """解析并执行命令行输入，返回输出字符串"""
        cmd_line = cmd_line.strip()
        if not cmd_line:
            return ""

        parts = cmd_line.split()
        cmd = parts[0].lower()
        args = parts[1:]

        commands = {
            'login': self._cmd_login,
            'logout': self._cmd_logout,
            'create': self._cmd_create,
            'mkdir': self._cmd_mkdir,
            'cd': self._cmd_cd,
            'chdir': self._cmd_cd,
            'dir': self._cmd_dir,
            'ls': self._cmd_dir,
            'read': self._cmd_read,
            'cat': self._cmd_read,
            'write': self._cmd_write,
            'echo': self._cmd_write,
            'delete': self._cmd_delete,
            'rm': self._cmd_delete,
            'open': self._cmd_open,
            'close': self._cmd_close,
            'format': self._cmd_format,
            'pwd': self._cmd_pwd,
            'whoami': self._cmd_whoami,
            'help': self._cmd_help,
            'clear': lambda *a: "__CLEAR__",
        }

        if cmd in commands:
            try:
                result = commands[cmd](args, gui_callback)
                return result or ""
            except Exception as e:
                return f"错误: {str(e)}"
        else:
            return f"未知命令: {cmd}\n输入 'help' 查看可用命令"

    def _cmd_login(self, args, cb):
        if len(args) < 2:
            return "用法: login <用户名> <密码>"
        uname, pwd = args[0], args[1]
        if uname in self.users and cb:
            cb('gui_login', uname, pwd)
            return f"登录请求: {uname}"
        return "用户不存在或未初始化"

    def _cmd_logout(self, args, cb):
        if cb:
            cb('gui_logout')
        return "已注销"

    def _cmd_create(self, args, cb):
        if not args:
            return "用法: create <文件名>"
        if cb:
            cb('gui_create', args[0])
        return f"创建文件: {args[0]}"

    def _cmd_mkdir(self, args, cb):
        if not args:
            return "用法: mkdir <目录名>"
        if cb:
            cb('gui_mkdir', args[0])
        return f"创建目录: {args[0]}"

    def _cmd_cd(self, args, cb):
        path = args[0] if args else '~'
        if cb:
            cb('gui_cd', path)
        return f"切换目录: {path}"

    def _cmd_dir(self, args, cb):
        if cb:
            cb('gui_dir', args[0] if args else '.')
        return ""

    def _cmd_read(self, args, cb):
        if not args:
            return "用法: read <文件名>"
        if cb:
            cb('gui_read', args[0])
        return f"读取: {args[0]}"

    def _cmd_write(self, args, cb):
        if len(args) < 1:
            return "用法: write <文件名> <内容>"
        if cb:
            cb('gui_write', args[0], ' '.join(args[1:]) if len(args) > 1 else '')
        return f"写入: {args[0]}"

    def _cmd_delete(self, args, cb):
        if not args:
            return "用法: delete <文件名>"
        if cb:
            cb('gui_delete', args[0])
        return f"删除: {args[0]}"

    def _cmd_open(self, args, cb):
        if not args:
            return "用法: open <文件名>"
        if cb:
            cb('gui_open', args[0])
        return f"打开: {args[0]}"

    def _cmd_close(self, args, cb):
        if cb:
            cb('gui_close')
        return "文件已关闭"

    def _cmd_format(self, args, cb):
        if cb:
            cb('gui_format')
        return "格式化已执行"

    def _cmd_pwd(self, args, cb):
        if cb:
            cb('gui_pwd')
        return ""

    def _cmd_whoami(self, args, cb):
        if cb:
            cb('gui_whoami')
        return ""

    def _cmd_help(self, args, cb):
        return """═══ UniFS 命令行帮助 ═══
文件操作:
  create <文件名>          创建文件
  delete <文件名>          删除文件
  open <文件名>            打开文件
  read <文件名>            读取文件内容
  write <文件名> <内容>    写入文件内容
  close                    关闭文件
目录操作:
  mkdir <目录名>           创建目录
  cd <路径>                切换目录
  dir [路径]               列出目录内容
  ls [路径]                同 dir
  pwd                      显示当前路径
系统操作:
  login <用户名> <密码>    用户登录
  logout                   用户注销
  format                   格式化文件系统
  whoami                   显示当前用户
  help                     显示此帮助
  clear                    清屏
════════════════════════════"""


# ============================================================
# 桥接: 连接 GUI 和 UnixCore
# ============================================================
class CommandBridge:
    """命令行与 GUI 之间的桥接"""
    def __init__(self, unix_core, gui_controller):
        self.core = unix_core
        self.gui = gui_controller

    def on_command(self, cmd_line):
        """处理用户输入的命令行"""
        return self.core.parse_command(cmd_line, self._callback)

    def _callback(self, action, *args):
        """将命令路由到 GUI 对应的方法"""
        if action == 'gui_login':
            self.gui.cli_login(args[0], args[1])
        elif action == 'gui_logout':
            self.gui.cli_logout()
        elif action == 'gui_create':
            self.gui.cli_create(args[0])
        elif action == 'gui_mkdir':
            self.gui.cli_mkdir(args[0])
        elif action == 'gui_cd':
            self.gui.cli_cd(args[0])
        elif action == 'gui_dir':
            self.gui.cli_dir(args[0])
        elif action == 'gui_read':
            self.gui.cli_read(args[0])
        elif action == 'gui_write':
            self.gui.cli_write(args[0], args[1])
        elif action == 'gui_delete':
            self.gui.cli_delete(args[0])
        elif action == 'gui_open':
            self.gui.cli_open(args[0])
        elif action == 'gui_close':
            self.gui.cli_close()
        elif action == 'gui_format':
            self.gui.cli_format()
        elif action == 'gui_pwd':
            self.gui.cli_pwd()
        elif action == 'gui_whoami':
            self.gui.cli_whoami()