import os
# import numpy as np
# from datetime import datetime

import cv2
import h5py

def view_session(session_path):
    """Визуализация записанной сессии"""
    
    with h5py.File(session_path, 'r') as h5f:
        frames = h5f['frames'][:]
        actions = h5f['actions'][:]
        timestamps = h5f['timestamps'][:]
        
        print(f"Сессия: {h5f.attrs['session_id']}")
        print(f"Кадров: {len(frames)}, Действий: {len(actions)}")
        print(f"Длительность: {h5f.attrs['duration_seconds']:.2f} секунд")
        
        # Воспроизведение с оригинальной скоростью
        fps = 15  # Примерная частота
        delay = int(1000 / fps)
        
        frame_idx = 0
        action_idx = 0
        
        print("\nУправление:")
        print("SPACE - пауза")
        print("ESC - выход")
        print("S - сохранить текущий кадр")
        
        paused = False
        
        while frame_idx < len(frames):
            if not paused:
                # Получаем кадр
                frame = frames[frame_idx]
                current_time = timestamps[frame_idx]
                
                # Отображаем действия, произошедшие в этот момент
                actions_text = []
                while action_idx < len(actions) and actions[action_idx]['timestamp'] <= current_time:
                    action = actions[action_idx]
                    if action['type'] == b'mouse':
                        text = f"Mouse {action['event'].decode()} at ({action['x']}, {action['y']})"
                    else:
                        text = f"Key {action['event'].decode()} {action['key'].decode()}"
                    actions_text.append(text)
                    action_idx += 1
                
                # Накладываем информацию на кадр
                display_frame = frame.copy()
                
                # Добавляем текст с действиями
                y_offset = 30
                for i, text in enumerate(actions_text[-5:]):  # Последние 5 действий
                    cv2.putText(display_frame, text, (10, y_offset + i*25),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                
                # Добавляем информацию о кадре
                info_text = f"Frame: {frame_idx}/{len(frames)} | Time: {current_time:.2f}s"
                cv2.putText(display_frame, info_text, (10, display_frame.shape[0] - 20),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                
                cv2.imshow('Session Playback', display_frame)
                frame_idx += 1
            
            # Обработка клавиш
            key = cv2.waitKey(delay if not paused else 0) & 0xFF
            
            if key == 27:  # ESC
                break
            elif key == 32:  # SPACE
                paused = not paused
                print("Пауза" if paused else "Продолжить")
            elif key == ord('s'):
                # Сохранение текущего кадра
                save_path = f"frame_{frame_idx}.png"
                cv2.imwrite(save_path, frame)
                print(f"Кадр сохранен: {save_path}")
        
        cv2.destroyAllWindows()
        
        # Статистика по действиям
        print("\n=== Статистика действий ===")
        mouse_actions = sum(1 for a in actions if a['type'] == b'mouse')
        keyboard_actions = sum(1 for a in actions if a['type'] == b'keyboard')
        
        print(f"Действий мыши: {mouse_actions}")
        print(f"Действий клавиатуры: {keyboard_actions}")
        
        # Самые частые клавиши
        if keyboard_actions > 0:
            from collections import Counter
            keys = [a['key'].decode() for a in actions if a['type'] == b'keyboard' and a['key'] != b'']
            key_counter = Counter(keys)
            print("\nТоп-10 клавиш:")
            for key, count in key_counter.most_common(10):
                print(f"  {key}: {count}")

if __name__ == "__main__":
    # Поиск последней сессии
    sessions_dir = os.path.join('data', 'raw', 'sessions')
    sessions = [d for d in os.listdir(sessions_dir) if os.path.isdir(os.path.join(sessions_dir, d))]
    
    if not sessions:
        print("Нет записанных сессий")
        exit()
    
    latest_session = sorted(sessions)[-1]
    session_path = os.path.join(sessions_dir, latest_session, 'session_data.h5')
    
    if os.path.exists(session_path):
        view_session(session_path)
    else:
        print(f"Файл сессии не найден: {session_path}")