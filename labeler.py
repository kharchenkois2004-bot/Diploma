import h5py
import numpy as np
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk
import cv2
import os
import shutil
import re

class RA2LabelingTool:
    def __init__(self, root, h5_path=None):
        self.root = root
        self.root.title("RA2 Data Labeling Tool")
        self.h5_path = None
        self.labeled_output_path = None
        self.original_processed_path = None
        self.h5_file = None
        self.frames_ds = None
        self.action_vector_ds = None
        self.action_names = []
        self.num_frames = 0
        self.current_idx = 0
        self.labels = {}
        self.label_names = []
        self.label_to_index = {}
        self.read_only = True

        self.photo = None
        self.scale_factor = 1.0
        self.display_width = 800
        self.display_height = 600

        self.setup_ui()

        if h5_path:
            self.load_file(h5_path)
        else:
            self.prompt_open_file()

    def setup_ui(self):
        main_frame = ttk.Frame(self.root, padding="5")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        left_frame = ttk.Frame(main_frame)
        left_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        main_frame.columnconfigure(0, weight=3)
        main_frame.rowconfigure(0, weight=1)

        self.canvas = tk.Canvas(left_frame, bg='gray', width=self.display_width, height=self.display_height)
        self.canvas.pack(expand=True, fill=tk.BOTH)

        right_frame = ttk.Frame(main_frame, padding="5")
        right_frame.grid(row=0, column=1, sticky=(tk.N, tk.S, tk.E, tk.W))

        info_frame = ttk.LabelFrame(right_frame, text="Информация", padding="5")
        info_frame.pack(fill=tk.X, pady=5)

        self.file_label = ttk.Label(info_frame, text="Файл: не загружен", wraplength=300)
        self.file_label.pack(anchor=tk.W)
        self.save_path_label = ttk.Label(info_frame, text="Сохраняется в: не определено", wraplength=300, foreground="blue")
        self.save_path_label.pack(anchor=tk.W, pady=(0,5))
        self.frame_info = ttk.Label(info_frame, text="Кадр: 0 / 0")
        self.frame_info.pack(anchor=tk.W)
        self.action_text = tk.Text(info_frame, height=8, width=40, wrap=tk.WORD)
        self.action_text.pack(fill=tk.X, pady=5)
        scroll_action = ttk.Scrollbar(info_frame, orient=tk.VERTICAL, command=self.action_text.yview)
        self.action_text.configure(yscrollcommand=scroll_action.set)
        scroll_action.pack(side=tk.RIGHT, fill=tk.Y)

        nav_frame = ttk.LabelFrame(right_frame, text="Навигация", padding="5")
        nav_frame.pack(fill=tk.X, pady=5)

        nav_buttons = ttk.Frame(nav_frame)
        nav_buttons.pack(fill=tk.X)
        ttk.Button(nav_buttons, text="<<", command=self.first_frame).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav_buttons, text="<", command=self.prev_frame).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav_buttons, text=">", command=self.next_frame).pack(side=tk.LEFT, padx=2)
        ttk.Button(nav_buttons, text=">>", command=self.last_frame).pack(side=tk.LEFT, padx=2)

        frame_jump = ttk.Frame(nav_frame)
        frame_jump.pack(fill=tk.X, pady=5)
        ttk.Label(frame_jump, text="Перейти к кадру:").pack(side=tk.LEFT)
        self.jump_entry = ttk.Entry(frame_jump, width=8)
        self.jump_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(frame_jump, text="Go", command=self.jump_to_frame).pack(side=tk.LEFT)

        labels_frame = ttk.LabelFrame(right_frame, text="Метки событий для текущего кадра", padding="5")
        labels_frame.pack(fill=tk.BOTH, expand=True, pady=5)

        self.labels_listbox = tk.Listbox(labels_frame, height=6, selectmode=tk.SINGLE)
        self.labels_listbox.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        scroll_labels = ttk.Scrollbar(labels_frame, orient=tk.VERTICAL, command=self.labels_listbox.yview)
        self.labels_listbox.configure(yscrollcommand=scroll_labels.set)
        scroll_labels.pack(side=tk.RIGHT, fill=tk.Y)

        label_buttons = ttk.Frame(labels_frame)
        label_buttons.pack(fill=tk.X, pady=5)
        ttk.Button(label_buttons, text="Добавить метку", command=self.add_label_dialog).pack(side=tk.LEFT, padx=2)
        ttk.Button(label_buttons, text="Удалить выбранную", command=self.remove_selected_label).pack(side=tk.LEFT, padx=2)
        ttk.Button(label_buttons, text="Очистить все", command=self.clear_current_labels).pack(side=tk.LEFT, padx=2)

        global_labels_frame = ttk.LabelFrame(right_frame, text="Все доступные метки", padding="5")
        global_labels_frame.pack(fill=tk.X, pady=5)
        self.global_labels_listbox = tk.Listbox(global_labels_frame, height=5)
        self.global_labels_listbox.pack(fill=tk.BOTH, expand=True)

        save_frame = ttk.Frame(right_frame)
        save_frame.pack(fill=tk.X, pady=10)
        ttk.Button(save_frame, text="Сохранить разметку", command=self.save_labels).pack(side=tk.LEFT, padx=2)
        ttk.Button(save_frame, text="Сохранить и закрыть", command=self.save_and_close).pack(side=tk.LEFT, padx=2)

        self.root.bind('<Left>', lambda e: self.prev_frame())
        self.root.bind('<Right>', lambda e: self.next_frame())
        self.root.bind('<Control-s>', lambda e: self.save_labels())
        self.root.bind('<Control-o>', lambda e: self.prompt_open_file())
        self.root.bind('<Escape>', lambda e: self.save_and_close())
        for i in range(1, 10):
            self.root.bind(str(i), lambda e, idx=i: self.toggle_label_by_index(idx-1))

    def prompt_open_file(self):
        path = filedialog.askopenfilename(
            title="Выберите HDF5 файл (processed или labeled)",
            filetypes=[("HDF5 files", "*.h5"), ("All files", "*.*")]
        )
        if path:
            self.load_file(path)

    def load_file(self, h5_path):
        if self.h5_file:
            self.h5_file.close()

        self.h5_path = h5_path
        self.original_processed_path = None
        self.labeled_output_path = None

        processed_pattern = re.compile(r'data[/\\]processed[/\\]sessions[/\\]([^/\\]+)[/\\]session_data_processed\.h5$', re.IGNORECASE)
        labeled_pattern = re.compile(r'data[/\\]labeled[/\\]sessions[/\\]([^/\\]+)[/\\]session_data_labeled\.h5$', re.IGNORECASE)

        match_processed = processed_pattern.search(h5_path)
        match_labeled = labeled_pattern.search(h5_path)

        if match_processed:
            session_id = match_processed.group(1)
            self.original_processed_path = h5_path
            self.labeled_output_path = os.path.join('data', 'labeled', 'sessions', session_id, 'session_data_labeled.h5')
            self.h5_file = h5py.File(h5_path, 'r')
            self.read_only = True
        elif match_labeled:
            self.labeled_output_path = h5_path
            self.h5_file = h5py.File(h5_path, 'r+')
            self.read_only = False
        else:
            answer = messagebox.askyesno("Нестандартный путь",
                                         f"Файл {h5_path}\nне находится в ожидаемых папках (processed или labeled).\nСохранять разметку прямо в этот файл?")
            if answer:
                self.h5_file = h5py.File(h5_path, 'r+')
                self.labeled_output_path = h5_path
                self.read_only = False
            else:
                return

        if 'frames' not in self.h5_file or 'action_vector' not in self.h5_file:
            messagebox.showerror("Ошибка", "Файл не содержит нужных датасетов (frames, action_vector)")
            self.h5_file.close()
            return

        self.frames_ds = self.h5_file['frames']
        self.action_vector_ds = self.h5_file['action_vector']
        self.num_frames = self.frames_ds.shape[0]

        if 'meta/action_names' in self.h5_file:
            self.action_names = [name.decode('utf-8') for name in self.h5_file['meta/action_names'][:]]
        else:
            self.action_names = []

        self.load_labels_from_h5()

        self.file_label.config(text=f"Файл: {os.path.basename(h5_path)}\nКадров: {self.num_frames}")
        if self.labeled_output_path:
            self.save_path_label.config(text=f"Сохраняется в: {self.labeled_output_path}")
        else:
            self.save_path_label.config(text="Сохраняется в: исходный файл (будет изменён)")

        self.current_idx = 0
        self.update_display()

    def load_labels_from_h5(self):
        self.labels = {}
        self.label_names = []
        self.label_to_index = {}

        if 'labels' in self.h5_file:
            labels_group = self.h5_file['labels']
            if 'label_names' in labels_group:
                self.label_names = [name.decode('utf-8') for name in labels_group['label_names'][:]]
                self.label_to_index = {name: i for i, name in enumerate(self.label_names)}
            if 'frame_labels' in labels_group:
                frame_labels = labels_group['frame_labels'][:]
                if frame_labels.dtype.names is not None:
                    for frame_idx, label_idx in frame_labels:
                        frame_idx = int(frame_idx)
                        label_idx = int(label_idx)
                        if frame_idx not in self.labels:
                            self.labels[frame_idx] = set()
                        self.labels[frame_idx].add(label_idx)
        self.update_global_labels_display()

    def save_labels(self):
        if not self.h5_file:
            messagebox.showwarning("Предупреждение", "Файл не загружен")
            return

        target_path = self.labeled_output_path if self.labeled_output_path else self.h5_path

        if self.read_only and not os.path.exists(target_path):
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            shutil.copy2(self.h5_path, target_path)
            self.h5_file.close()
            self.h5_file = h5py.File(target_path, 'r+')
            self.read_only = False
            self.h5_path = target_path
            self.labeled_output_path = target_path
            self.file_label.config(text=f"Файл: {os.path.basename(target_path)}\nКадров: {self.num_frames}")
            self.save_path_label.config(text=f"Сохраняется в: {target_path}")

        if 'labels' in self.h5_file:
            del self.h5_file['labels']

        labels_group = self.h5_file.create_group('labels')
        label_names_array = np.array(self.label_names, dtype='S')
        labels_group.create_dataset('label_names', data=label_names_array)

        frame_label_pairs = []
        for frame_idx, label_set in self.labels.items():
            for label_idx in label_set:
                frame_label_pairs.append((frame_idx, label_idx))

        if frame_label_pairs:
            dtype = np.dtype([('frame', np.uint32), ('label', np.uint16)])
            pairs_array = np.array(frame_label_pairs, dtype=dtype)
            labels_group.create_dataset('frame_labels', data=pairs_array, compression='gzip')
        else:
            labels_group.create_dataset('frame_labels', data=np.array([], dtype=np.dtype([('frame', np.uint32), ('label', np.uint16)])))

        self.h5_file.flush()
        messagebox.showinfo("Сохранение", f"Разметка сохранена в {self.h5_path}")

    def update_display(self):
        if not self.h5_file:
            return
        frame = self.frames_ds[self.current_idx]
        h, w = frame.shape[:2]
        scale_w = self.display_width / w
        scale_h = self.display_height / h
        self.scale_factor = min(scale_w, scale_h)
        new_w = int(w * self.scale_factor)
        new_h = int(h * self.scale_factor)
        resized = cv2.resize(frame, (new_w, new_h))
        resized_rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(resized_rgb)
        self.photo = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(self.display_width//2, self.display_height//2, anchor=tk.CENTER, image=self.photo)

        self.frame_info.config(text=f"Кадр: {self.current_idx + 1} / {self.num_frames}")

        action_vec = self.action_vector_ds[self.current_idx]
        if len(self.action_names) == len(action_vec):
            active = [self.action_names[i] for i, val in enumerate(action_vec) if val > 0.5]
            action_str = "Активные действия:\n" + "\n".join(active) if active else "Нет активных действий"
        else:
            action_str = f"Вектор действия: {action_vec[:10]}..."
        self.action_text.delete(1.0, tk.END)
        self.action_text.insert(tk.END, action_str)

        self.labels_listbox.delete(0, tk.END)
        current_labels = self.labels.get(self.current_idx, set())
        for label_idx in sorted(current_labels):
            if label_idx < len(self.label_names):
                self.labels_listbox.insert(tk.END, self.label_names[label_idx])

    def update_global_labels_display(self):
        self.global_labels_listbox.delete(0, tk.END)
        for label in sorted(self.label_names):
            self.global_labels_listbox.insert(tk.END, label)

    def add_label_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Добавить метку")
        dialog.geometry("300x150")
        ttk.Label(dialog, text="Выберите существующую или введите новую:").pack(pady=5)
        combo = ttk.Combobox(dialog, values=self.label_names, width=40)
        combo.pack(pady=5)
        combo.set("")
        def add():
            label_text = combo.get().strip()
            if not label_text:
                return
            if label_text not in self.label_to_index:
                self.label_to_index[label_text] = len(self.label_names)
                self.label_names.append(label_text)
                self.update_global_labels_display()
            label_idx = self.label_to_index[label_text]
            if self.current_idx not in self.labels:
                self.labels[self.current_idx] = set()
            self.labels[self.current_idx].add(label_idx)
            self.update_display()
            dialog.destroy()
        ttk.Button(dialog, text="Добавить", command=add).pack(pady=10)

    def remove_selected_label(self):
        selection = self.labels_listbox.curselection()
        if not selection:
            return
        label_name = self.labels_listbox.get(selection[0])
        label_idx = self.label_to_index.get(label_name, None)
        if label_idx is not None and self.current_idx in self.labels:
            self.labels[self.current_idx].discard(label_idx)
            if not self.labels[self.current_idx]:
                del self.labels[self.current_idx]
            self.update_display()

    def clear_current_labels(self):
        if self.current_idx in self.labels:
            del self.labels[self.current_idx]
            self.update_display()

    def toggle_label_by_index(self, idx):
        if 0 <= idx < len(self.label_names):
            label_idx = idx
            if self.current_idx in self.labels and label_idx in self.labels[self.current_idx]:
                self.labels[self.current_idx].discard(label_idx)
                if not self.labels[self.current_idx]:
                    del self.labels[self.current_idx]
            else:
                if self.current_idx not in self.labels:
                    self.labels[self.current_idx] = set()
                self.labels[self.current_idx].add(label_idx)
            self.update_display()

    def next_frame(self):
        if self.current_idx < self.num_frames - 1:
            self.current_idx += 1
            self.update_display()

    def prev_frame(self):
        if self.current_idx > 0:
            self.current_idx -= 1
            self.update_display()

    def first_frame(self):
        self.current_idx = 0
        self.update_display()

    def last_frame(self):
        self.current_idx = self.num_frames - 1
        self.update_display()

    def jump_to_frame(self):
        try:
            idx = int(self.jump_entry.get()) - 1
            if 0 <= idx < self.num_frames:
                self.current_idx = idx
                self.update_display()
        except:
            pass

    def save_and_close(self):
        self.save_labels()
        if self.h5_file:
            self.h5_file.close()
        self.root.destroy()

def main():
    import sys
    root = tk.Tk()
    h5_path = sys.argv[1] if len(sys.argv) > 1 else None
    app = RA2LabelingTool(root, h5_path)
    root.mainloop()

if __name__ == "__main__":
    main()