import os
import string
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime
import shutil
import logging
import threading
from pathlib import Path
from collections import defaultdict

FILE_TYPES = {
    'UG/NX':      ['.prt', '.asm'],
    'PowerMill':  ['.dmt', '.trj'],
    'NC':         ['.nc', '.tap', '.cnc'],
    'DWG':        ['.dwg', '.dxf'],
    'PDF':        ['.pdf'],
    'Excel':      ['.xlsx', '.xls', '.xlsm'],
    'PPT':        ['.pptx', '.ppt'],
}


def get_drives():
    return [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]


def format_size(n):
    for u in ['B', 'KB', 'MB', 'GB']:
        if n < 1024:
            return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def get_exts(type_vars):
    exts = set()
    for name, var in type_vars.items():
        if var.get():
            exts.update(FILE_TYPES[name])
    return exts


def walk_files(root_dir, extensions):
    for dp, dns, fns in os.walk(root_dir):
        dns[:] = [d for d in dns if not d.startswith('_archive')]
        for fn in fns:
            if Path(fn).suffix.lower() in extensions:
                yield os.path.join(dp, fn)


def scan_duplicates(root_dir, extensions, cb=None):
    groups = defaultdict(list)
    found = list(walk_files(root_dir, extensions))
    total = len(found)
    for i, fp in enumerate(found):
        if cb and i % 50 == 0:
            cb(i + 1, total, fp)
        try:
            st = os.stat(fp)
            key = Path(fp).name.lower()
            groups[key].append({
                'path': fp,
                'name': Path(fp).name,
                'mtime': st.st_mtime,
                'size': st.st_size,
                'size_str': format_size(st.st_size),
                'mtime_str': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M'),
            })
        except OSError:
            pass
    if cb:
        cb(total, total, '')
    return {k: sorted(v, key=lambda x: x['mtime'], reverse=True)
            for k, v in groups.items() if len(v) > 1}


def get_creation_year(path):
    try:
        return datetime.fromtimestamp(os.stat(path).st_ctime).year
    except OSError:
        return None


def make_scrolled_tree(parent, columns, headings, widths):
    tree = ttk.Treeview(parent, columns=columns, show='tree headings', selectmode='none')
    for col, heading, width in zip(columns, headings, widths):
        tree.heading(col, text=heading)
        tree.column(col, width=width, minwidth=max(60, width // 2))
    vsb = ttk.Scrollbar(parent, orient='vertical',   command=tree.yview)
    hsb = ttk.Scrollbar(parent, orient='horizontal', command=tree.xview)
    tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
    tree.grid(row=0, column=0, sticky='nsew')
    vsb.grid(row=0, column=1, sticky='ns')
    hsb.grid(row=1, column=0, sticky='ew')
    parent.rowconfigure(0, weight=1)
    parent.columnconfigure(0, weight=1)
    return tree


class App:
    def __init__(self, parent):
        self.root = parent
        self.scan_dir = tk.StringVar()
        self.archive_dir = tk.StringVar()
        self.type_vars = {n: tk.BooleanVar(value=True) for n in FILE_TYPES}
        self.progress_var = tk.DoubleVar()
        self.status_var = tk.StringVar(value="就绪")
        self.summary_var = tk.StringVar()
        self.file_data = {}
        self.group_iids = set()
        self._build_ui()
        self._setup_log()

    def _setup_log(self):
        log_file = Path(__file__).parent / 'file_cleaner.log'
        logging.basicConfig(
            filename=str(log_file), level=logging.INFO,
            format='%(asctime)s %(message)s', encoding='utf-8',
        )

    def _build_ui(self):
        p = self.root
        sf = ttk.LabelFrame(p, text="扫描设置", padding=8)
        sf.pack(fill='x', padx=10, pady=(10, 4))

        r1 = ttk.Frame(sf)
        r1.pack(fill='x', pady=2)
        ttk.Label(r1, text="扫描目录:", width=10).pack(side='left')
        ttk.Entry(r1, textvariable=self.scan_dir, width=55).pack(side='left', padx=4, fill='x', expand=True)
        ttk.Button(r1, text="浏览目录", command=self._browse_scan).pack(side='left', padx=(0, 4))
        ttk.Separator(r1, orient='vertical').pack(side='left', fill='y', padx=4)
        ttk.Label(r1, text="整盘:").pack(side='left')
        self.drive_cb = ttk.Combobox(r1, values=get_drives(), width=6, state='readonly')
        self.drive_cb.pack(side='left', padx=2)
        ttk.Button(r1, text="选此盘", command=self._pick_drive).pack(side='left')

        r2 = ttk.Frame(sf)
        r2.pack(fill='x', pady=2)
        ttk.Label(r2, text="归档目录:", width=10).pack(side='left')
        ttk.Entry(r2, textvariable=self.archive_dir, width=70).pack(side='left', padx=4, fill='x', expand=True)
        ttk.Button(r2, text="浏览", command=self._browse_archive).pack(side='left')
        ttk.Label(r2, text="（移至归档时使用）", foreground='gray').pack(side='left', padx=4)

        r3 = ttk.Frame(sf)
        r3.pack(fill='x', pady=2)
        ttk.Label(r3, text="文件类型:", width=10).pack(side='left')
        for name, var in self.type_vars.items():
            ttk.Checkbutton(r3, text=name, variable=var).pack(side='left', padx=3)

        r4 = ttk.Frame(sf)
        r4.pack(fill='x', pady=(4, 0))
        self.scan_btn = ttk.Button(r4, text="开始扫描", command=self._start_scan, width=12)
        self.scan_btn.pack(side='left')
        self.prog_bar = ttk.Progressbar(r4, variable=self.progress_var, maximum=100, length=320)
        self.prog_bar.pack(side='left', padx=8)
        self.prog_lbl = ttk.Label(r4, text="", width=20)
        self.prog_lbl.pack(side='left')

        ttk.Label(p, textvariable=self.summary_var, foreground='#0055aa').pack(anchor='w', padx=12, pady=(4, 0))

        tf = ttk.Frame(p)
        tf.pack(fill='both', expand=True, padx=10, pady=4)
        self.tree = make_scrolled_tree(
            tf,
            columns=('path', 'mtime', 'size', 'action'),
            headings=('完整路径', '修改时间', '大小', '操作'),
            widths=(420, 130, 80, 60),
        )
        self.tree.heading('#0', text='文件名 / 勾选')
        self.tree.column('#0', width=200, minwidth=140)
        self.tree.tag_configure('keep',   foreground='#007700')
        self.tree.tag_configure('delete', foreground='#cc0000')
        self.tree.tag_configure('group',  font=('', 9, 'bold'))
        self.tree.bind('<Button-1>', self._on_click)

        bf = ttk.Frame(p)
        bf.pack(fill='x', padx=10, pady=(0, 8))
        ttk.Button(bf, text="全选待删", command=lambda: self._set_all(True)).pack(side='left', padx=2)
        ttk.Button(bf, text="全不选",   command=lambda: self._set_all(False)).pack(side='left', padx=2)
        ttk.Button(bf, text="展开全部", command=self._expand_all).pack(side='left', padx=2)
        ttk.Button(bf, text="折叠全部", command=self._collapse_all).pack(side='left', padx=2)
        ttk.Separator(bf, orient='vertical').pack(side='left', fill='y', padx=10)
        self.arch_btn = ttk.Button(bf, text="移至归档文件夹", command=self._do_archive, state='disabled')
        self.arch_btn.pack(side='left', padx=2)
        self.del_btn = ttk.Button(bf, text="永久删除", command=self._do_delete, state='disabled')
        self.del_btn.pack(side='left', padx=2)
        ttk.Label(bf, textvariable=self.status_var, foreground='gray').pack(side='right')

    def _browse_scan(self):
        d = filedialog.askdirectory(title="选择扫描目录")
        if d:
            self.scan_dir.set(d)

    def _pick_drive(self):
        d = self.drive_cb.get()
        if d:
            self.scan_dir.set(d)

    def _browse_archive(self):
        d = filedialog.askdirectory(title="选择归档目录")
        if d:
            self.archive_dir.set(d)

    def _start_scan(self):
        d = self.scan_dir.get().strip()
        if not d or not os.path.isdir(d):
            messagebox.showwarning("提示", "请先选择有效的扫描目录")
            return
        exts = get_exts(self.type_vars)
        if not exts:
            messagebox.showwarning("提示", "请至少选择一种文件类型")
            return

        self.scan_btn.config(state='disabled')
        self.arch_btn.config(state='disabled')
        self.del_btn.config(state='disabled')
        self.tree.delete(*self.tree.get_children())
        self.file_data.clear()
        self.group_iids.clear()
        self.summary_var.set("")
        self.progress_var.set(0)
        self.status_var.set("扫描中...")

        def run():
            def cb(cur, total, fp):
                pct = cur / total * 100 if total else 0
                name = Path(fp).name if fp else ''
                self.root.after(0, lambda p=pct, c=cur, t=total, n=name: (
                    self.progress_var.set(p),
                    self.prog_lbl.config(text=f"{c}/{t}  {n[:28]}"),
                ))
            groups = scan_duplicates(d, exts, cb)
            self.root.after(0, lambda g=groups: self._show_results(g))

        threading.Thread(target=run, daemon=True).start()

    def _show_results(self, groups):
        self.scan_btn.config(state='normal')
        self.progress_var.set(100)

        if not groups:
            self.summary_var.set("未发现重复文件")
            self.status_var.set("扫描完成")
            return

        total_del, total_sz = 0, 0
        for _, files in sorted(groups.items()):
            g_iid = self.tree.insert('', 'end',
                text=f"  {files[0]['name']}  （{len(files)} 个副本）",
                values=('', '', '', ''), tags=('group',), open=True)
            self.group_iids.add(g_iid)
            for i, f in enumerate(files):
                keep = (i == 0)
                iid = self.tree.insert(g_iid, 'end',
                    text=f"  {'☐' if keep else '☑'}",
                    values=(f['path'], f['mtime_str'], f['size_str'], '保留' if keep else '删除'),
                    tags=('keep' if keep else 'delete',))
                self.file_data[iid] = f
                if not keep:
                    total_del += 1
                    total_sz += f['size']

        self.summary_var.set(
            f"发现 {len(groups)} 组重复文件，建议删除 {total_del} 个，"
            f"可释放约 {format_size(total_sz)}")
        self.status_var.set("扫描完成")
        self.arch_btn.config(state='normal')
        self.del_btn.config(state='normal')

    def _on_click(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid or iid not in self.file_data:
            return
        tags = self.tree.item(iid, 'tags')
        checked = 'keep' in tags
        f = self.file_data[iid]
        self.tree.item(iid,
            text=f"  {'☑' if checked else '☐'}",
            values=(f['path'], f['mtime_str'], f['size_str'], '删除' if checked else '保留'),
            tags=('delete' if checked else 'keep',))

    def _set_all(self, checked):
        for iid, f in self.file_data.items():
            self.tree.item(iid,
                text=f"  {'☑' if checked else '☐'}",
                values=(f['path'], f['mtime_str'], f['size_str'], '删除' if checked else '保留'),
                tags=('delete' if checked else 'keep',))

    def _expand_all(self):
        for g in self.group_iids:
            self.tree.item(g, open=True)

    def _collapse_all(self):
        for g in self.group_iids:
            self.tree.item(g, open=False)

    def _selected_iids(self):
        return [iid for iid in self.file_data
                if 'delete' in self.tree.item(iid, 'tags')]

    def _do_archive(self):
        arch = self.archive_dir.get().strip()
        if not arch:
            messagebox.showwarning("提示", "请先设置归档目录")
            return
        to_move = self._selected_iids()
        if not to_move:
            messagebox.showinfo("提示", "没有勾选任何文件")
            return
        if not messagebox.askyesno("确认", f"将把 {len(to_move)} 个文件移至归档目录，确认继续？\n{arch}"):
            return

        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        dest_root = os.path.join(arch, f"archive_{ts}")
        scan_root = self.scan_dir.get()
        ok, fail = 0, 0
        for iid in to_move:
            src = self.file_data[iid]['path']
            try:
                rel = os.path.relpath(src, scan_root)
                dst = os.path.join(dest_root, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
                logging.info(f"ARCHIVE {src} -> {dst}")
                self._remove_item(iid)
                ok += 1
            except Exception as e:
                logging.error(f"ARCHIVE FAIL {src}: {e}")
                fail += 1

        self._cleanup_empty_groups()
        msg = f"已归档 {ok} 个文件"
        if fail:
            msg += f"，{fail} 个失败（见日志）"
        messagebox.showinfo("完成", msg + f"\n归档位置：{dest_root}")
        self.status_var.set(msg)

    def _do_delete(self):
        to_del = self._selected_iids()
        if not to_del:
            messagebox.showinfo("提示", "没有勾选任何文件")
            return
        if not messagebox.askyesno("警告",
                f"将永久删除 {len(to_del)} 个文件，此操作不可恢复！\n确认继续？", icon='warning'):
            return

        ok, fail = 0, 0
        for iid in to_del:
            src = self.file_data[iid]['path']
            try:
                os.remove(src)
                logging.info(f"DELETE {src}")
                self._remove_item(iid)
                ok += 1
            except Exception as e:
                logging.error(f"DELETE FAIL {src}: {e}")
                fail += 1

        self._cleanup_empty_groups()
        msg = f"已删除 {ok} 个文件"
        if fail:
            msg += f"，{fail} 个失败（见日志）"
        messagebox.showinfo("完成", msg)
        self.status_var.set(msg)

    def _remove_item(self, iid):
        self.tree.delete(iid)
        self.file_data.pop(iid, None)

    def _cleanup_empty_groups(self):
        for g in list(self.group_iids):
            if not self.tree.get_children(g):
                self.tree.delete(g)
                self.group_iids.discard(g)


class OrganizerTab:
    def __init__(self, parent):
        self.frame = ttk.Frame(parent)
        self.src_dir = tk.StringVar()
        self.dst_dir = tk.StringVar()
        self.type_vars = {n: tk.BooleanVar(value=True) for n in FILE_TYPES}
        self.progress_var = tk.DoubleVar()
        self.status_var = tk.StringVar(value="就绪")
        self.summary_var = tk.StringVar()
        self.preview_data = []
        self._build_ui()

    def _build_ui(self):
        sf = ttk.LabelFrame(self.frame, text="整理设置", padding=8)
        sf.pack(fill='x', padx=10, pady=(10, 4))

        r1 = ttk.Frame(sf)
        r1.pack(fill='x', pady=2)
        ttk.Label(r1, text="源目录:", width=10).pack(side='left')
        ttk.Entry(r1, textvariable=self.src_dir, width=55).pack(side='left', padx=4, fill='x', expand=True)
        ttk.Button(r1, text="浏览目录", command=lambda: self._browse(self.src_dir)).pack(side='left', padx=(0, 4))
        ttk.Separator(r1, orient='vertical').pack(side='left', fill='y', padx=4)
        ttk.Label(r1, text="整盘:").pack(side='left')
        self.drive_cb = ttk.Combobox(r1, values=get_drives(), width=6, state='readonly')
        self.drive_cb.pack(side='left', padx=2)
        ttk.Button(r1, text="选此盘", command=self._pick_drive).pack(side='left')

        r2 = ttk.Frame(sf)
        r2.pack(fill='x', pady=2)
        ttk.Label(r2, text="目标目录:", width=10).pack(side='left')
        ttk.Entry(r2, textvariable=self.dst_dir, width=70).pack(side='left', padx=4, fill='x', expand=True)
        ttk.Button(r2, text="浏览", command=lambda: self._browse(self.dst_dir)).pack(side='left')
        ttk.Label(r2, text="（留空则在源目录下按年份建子目录）", foreground='gray').pack(side='left', padx=4)

        r3 = ttk.Frame(sf)
        r3.pack(fill='x', pady=2)
        ttk.Label(r3, text="文件类型:", width=10).pack(side='left')
        for name, var in self.type_vars.items():
            ttk.Checkbutton(r3, text=name, variable=var).pack(side='left', padx=3)

        r4 = ttk.Frame(sf)
        r4.pack(fill='x', pady=(4, 0))
        self.preview_btn = ttk.Button(r4, text="预览整理结果", command=self._start_preview, width=14)
        self.preview_btn.pack(side='left')
        self.prog_bar = ttk.Progressbar(r4, variable=self.progress_var, maximum=100, length=300)
        self.prog_bar.pack(side='left', padx=8)
        self.prog_lbl = ttk.Label(r4, text="", width=20)
        self.prog_lbl.pack(side='left')

        ttk.Label(self.frame, textvariable=self.summary_var,
                  foreground='#0055aa').pack(anchor='w', padx=12, pady=(4, 0))

        tf = ttk.Frame(self.frame)
        tf.pack(fill='both', expand=True, padx=10, pady=4)
        self.tree = make_scrolled_tree(
            tf,
            columns=('src', 'year', 'dst'),
            headings=('原始路径', '建立年份', '目标路径'),
            widths=(420, 80, 420),
        )

        bf = ttk.Frame(self.frame)
        bf.pack(fill='x', padx=10, pady=(0, 8))
        self.exec_btn = ttk.Button(bf, text="执行整理（移动文件）",
                                   command=self._execute, state='disabled')
        self.exec_btn.pack(side='left', padx=2)
        ttk.Label(bf, textvariable=self.status_var, foreground='gray').pack(side='right')

    def _browse(self, var):
        d = filedialog.askdirectory()
        if d:
            var.set(d)

    def _pick_drive(self):
        d = self.drive_cb.get()
        if d:
            self.src_dir.set(d)

    def _start_preview(self):
        src = self.src_dir.get().strip()
        if not src or not os.path.isdir(src):
            messagebox.showwarning("提示", "请先选择有效的源目录")
            return
        exts = get_exts(self.type_vars)
        if not exts:
            messagebox.showwarning("提示", "请至少选择一种文件类型")
            return

        self.preview_btn.config(state='disabled')
        self.exec_btn.config(state='disabled')
        self.tree.delete(*self.tree.get_children())
        self.preview_data.clear()
        self.progress_var.set(0)
        self.summary_var.set("")
        self.status_var.set("扫描中...")
        dst_root = self.dst_dir.get().strip() or src

        def run():
            found = list(walk_files(src, exts))
            total = len(found)
            pairs = []
            for i, fp in enumerate(found):
                if i % 50 == 0:
                    pct = (i + 1) / total * 100 if total else 0
                    self.frame.after(0, lambda p=pct, c=i+1, t=total: (
                        self.progress_var.set(p),
                        self.prog_lbl.config(text=f"{c}/{t}"),
                    ))
                year = get_creation_year(fp)
                if year:
                    dst = os.path.join(dst_root, str(year), Path(fp).name)
                    pairs.append((fp, str(year), dst))
            self.frame.after(0, lambda p=pairs: self._show_preview(p))

        threading.Thread(target=run, daemon=True).start()

    def _show_preview(self, pairs):
        self.preview_btn.config(state='normal')
        self.progress_var.set(100)
        self.preview_data = pairs

        if not pairs:
            self.summary_var.set("未找到符合条件的文件")
            self.status_var.set("完成")
            return

        year_counts = defaultdict(int)
        for src, year, dst in pairs:
            self.tree.insert('', 'end', values=(src, year, dst))
            year_counts[year] += 1

        year_summary = "  ".join(f"{y}年:{c}个" for y, c in sorted(year_counts.items()))
        self.summary_var.set(f"共 {len(pairs)} 个文件将被整理  |  {year_summary}")
        self.status_var.set("预览完成，确认后点击执行整理")
        self.exec_btn.config(state='normal')

    def _execute(self):
        if not self.preview_data:
            return
        if not messagebox.askyesno("确认",
                f"将移动 {len(self.preview_data)} 个文件至对应年份目录，确认继续？"):
            return

        ok, fail, skip = 0, 0, 0
        for src, year, dst in self.preview_data:
            if src == dst:
                skip += 1
                continue
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.exists(dst):
                    base = Path(dst)
                    dst = str(base.parent / f"{base.stem}_dup{base.suffix}")
                shutil.move(src, dst)
                logging.info(f"ORGANIZE {src} -> {dst}")
                ok += 1
            except Exception as e:
                logging.error(f"ORGANIZE FAIL {src}: {e}")
                fail += 1

        msg = f"整理完成：移动 {ok} 个"
        if skip:
            msg += f"，跳过 {skip} 个（已在目标位置）"
        if fail:
            msg += f"，失败 {fail} 个（见日志）"
        messagebox.showinfo("完成", msg)
        self.status_var.set(msg)
        self.exec_btn.config(state='disabled')
        self.tree.delete(*self.tree.get_children())
        self.preview_data.clear()


def main():
    root = tk.Tk()
    root.title("服务器文件整理工具 v1.0")
    root.geometry("1150x760")
    root.minsize(900, 620)

    nb = ttk.Notebook(root)
    nb.pack(fill='both', expand=True)

    tab1 = ttk.Frame(nb)
    nb.add(tab1, text="  查重删除  ")
    App(tab1)

    org = OrganizerTab(nb)
    nb.add(org.frame, text="  按年份整理  ")

    root.mainloop()


if __name__ == '__main__':
    main()
