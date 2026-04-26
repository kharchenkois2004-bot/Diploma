import h5py
import torch
from torch.utils.data import Dataset
import numpy as np

class RA2Dataset(Dataset):
    """PyTorch Dataset для размеченных данных Red Alert 2.
    
    Загружает из HDF5-файла:
    - frames: изображения (H, W, 3) uint8
    - action_vector: вектор действий (n_actions,) float32
    - labels (опционально): бинарный вектор (n_labels,) float32
    """
    
    def __init__(self, h5_path: str, transform=None, load_labels=True):
        """
        Args:
            h5_path: путь к HDF5-файлу (обработанному и, возможно, размеченному)
            transform: torchvision transform для кадров
            load_labels: загружать ли метки (если False, возвращается пустой тензор)
        """
        self.h5_path = h5_path
        self.transform = transform
        self.load_labels = load_labels
        self.file = None
        self.frames_ds = None
        self.action_ds = None
        self.num_frames = 0
        self.label_names = []          # список названий меток
        self.labels_per_frame = None   # список множеств индексов меток для каждого кадра
        self.num_labels = 0
        
        self._open_file()
    
    def _open_file(self):
        """Открывает HDF5-файл и инициализирует датасеты."""
        if self.file is None:
            self.file = h5py.File(self.h5_path, 'r')
            self.frames_ds = self.file['frames']
            self.action_ds = self.file['action_vector']
            self.num_frames = self.frames_ds.shape[0]
            
            if self.load_labels and 'labels' in self.file:
                labels_grp = self.file['labels']
                if 'label_names' in labels_grp:
                    self.label_names = [name.decode('utf-8') for name in labels_grp['label_names'][:]]
                    self.num_labels = len(self.label_names)
                if 'frame_labels' in labels_grp:
                    frame_labels = labels_grp['frame_labels'][:]
                    # Создаём список множеств индексов меток для каждого кадра
                    self.labels_per_frame = [set() for _ in range(self.num_frames)]
                    if frame_labels.dtype.names is not None:
                        for frame_idx, label_idx in frame_labels:
                            self.labels_per_frame[int(frame_idx)].add(int(label_idx))
                    # Можно также построить бинарную матрицу, но set экономит память при разреженных метках
            else:
                self.labels_per_frame = None
                self.num_labels = 0
    
    def __len__(self):
        return self.num_frames
    
    def __getitem__(self, idx):
        if self.file is None:
            self._open_file()
        
        # Загружаем кадр
        frame = self.frames_ds[idx]          # numpy array (H, W, 3) uint8
        action = self.action_ds[idx]         # numpy array (n_actions,) float32
        
        # Применяем трансформации
        if self.transform:
            frame = self.transform(frame)
        else:
            # Преобразование по умолчанию: [H,W,C] -> [C,H,W] и нормализация в [0,1]
            frame = torch.from_numpy(frame).permute(2, 0, 1).float() / 255.0
        action = torch.from_numpy(action).float()
        
        # Загружаем метки
        if self.load_labels and self.labels_per_frame is not None:
            label_set = self.labels_per_frame[idx]
            labels_vec = torch.zeros(self.num_labels, dtype=torch.float32)
            for lbl_idx in label_set:
                labels_vec[lbl_idx] = 1.0
        else:
            # Пустой тензор, если метки не используются или отсутствуют
            labels_vec = torch.zeros(0, dtype=torch.float32)
        
        return frame, action, labels_vec
    
    def get_label_names(self):
        """Возвращает список названий меток в порядке индексов."""
        return self.label_names.copy()
    
    def close(self):
        """Закрывает HDF5-файл (рекомендуется вызывать после использования)."""
        if self.file is not None:
            self.file.close()
            self.file = None
    
    def __del__(self):
        self.close()