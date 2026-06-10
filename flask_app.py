from __future__ import annotations

import base64
import io
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from datetime import timedelta

from flask import (
    Flask, render_template, request, redirect,
    url_for, jsonify, make_response, session, Response,
)
from functools import wraps
from werkzeug.security import check_password_hash
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.embeddings import load_embeddings, validate_name

# ── Config helpers ────────────────────────────────────────────────────────────

_CFG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.yaml')


def _load_cfg() -> dict:
    if not os.path.isfile(_CFG_PATH):
        return {}
    try:
        import yaml
        with open(_CFG_PATH, encoding='utf-8') as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}


def _save_cfg(cfg: dict) -> bool:
    try:
        import yaml
        with open(_CFG_PATH, 'w', encoding='utf-8') as f:
            yaml.dump(cfg, f, allow_unicode=True, default_flow_style=False,
                      sort_keys=False)
        return True
    except Exception:
        return False


_CFG = _load_cfg()
_flask_cfg = _CFG.get('flask', {})
_auth_cfg  = _CFG.get('auth', {})

app = Flask(__name__)
app.secret_key = _flask_cfg.get('secret_key') or secrets.token_hex(32)
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(minutes=30)
app.config['MAX_CONTENT_LENGTH'] = 64 * 1024 * 1024  # 64 MB upload limit
app.config['TEMPLATES_AUTO_RELOAD'] = True
def _pid_file(cam_id: int = 0) -> str:
    return f'yolo_camera_{cam_id}.pid'

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri='memory://',
)

AUTH_USERNAME      = _auth_cfg.get('username', 'admin')
AUTH_PASSWORD_HASH = _auth_cfg.get('password_hash', '')
TOTP_ENABLED       = bool(_auth_cfg.get('totp_enabled', False))
TOTP_SECRET        = _auth_cfg.get('totp_secret', '') or ''

# ── Auth helpers ──────────────────────────────────────────────────────────────

@app.before_request
def _check_session_timeout():
    if session.get('logged_in'):
        last = session.get('_last_active')
        if last is not None and time.time() - last > 1800:
            session.clear()
            return redirect(url_for('login'))
        session['_last_active'] = time.time()


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login', next=request.url))
        return f(*args, **kwargs)
    return decorated


def _reload_auth_globals() -> None:
    """Re-read auth section from disk (called after saving settings / 2FA)."""
    global AUTH_USERNAME, AUTH_PASSWORD_HASH, TOTP_ENABLED, TOTP_SECRET
    cfg = _load_cfg()
    a = cfg.get('auth', {})
    AUTH_USERNAME      = a.get('username', 'admin')
    AUTH_PASSWORD_HASH = a.get('password_hash', '')
    TOTP_ENABLED       = bool(a.get('totp_enabled', False))
    TOTP_SECRET        = a.get('totp_secret', '') or ''


def _settings_ctx(cfg: dict) -> dict:
    sec = cfg.get('security', {})
    return dict(
        cam=cfg.get('camera', {}),
        rec=cfg.get('recognition', {}),
        webhook_url=cfg.get('notifications', {}).get('webhook_url', ''),
        blacklist_str=', '.join(sec.get('blacklist', [])),
        totp_enabled=TOTP_ENABLED,
        username=AUTH_USERNAME,
    )


# ── Translations ──────────────────────────────────────────────────────────────
TRANSLATIONS = {
    'en': {
        'app_name': 'Face App',
        'nav_enroll': 'Enroll',
        'nav_add_user': 'Add user',
        'nav_logs': 'Logs',
        'nav_settings': 'Settings',
        'nav_analytics': 'Analytics',
        'camera': 'Camera',
        'status': 'Status',
        'running': 'Running',
        'stopped': 'Stopped',
        'start_camera': 'Start Camera',
        'stop_camera': 'Stop Camera',
        'embeddings': 'Embeddings',
        'no_embeddings': 'No embeddings.npz found.',
        'registered_persons': 'Registered persons',
        'rebuild_embeddings': 'Rebuild embeddings',
        'quick_actions': 'Quick actions',
        'start_enrollment': 'Start enrollment',
        'add_user_capture': 'Add user (capture)',
        'view_logs': 'View logs',
        'view_analytics': 'Analytics',
        'back': 'Back',
        'label_name': 'Full name',
        'name_placeholder': 'John Smith',
        'label_count': 'Number of photos',
        'label_rebuild': 'Rebuild embeddings after capture',
        'add_photo_unit': 'photos',
        'add_count_hint': 'Recommended 5–15 photos for reliable recognition.',
        'add_rebuild_hint': 'Automatically rebuilds the database after capture.',
        'add_tips_title': 'Tips:',
        'add_tip_space': 'Press SPACE to take a photo',
        'add_tip_angles': 'Photograph from different angles',
        'add_tip_quit': 'Press Q to finish',
        'enroll_tip_light': 'Good face lighting',
        'enroll_tip_look': 'Look directly into the camera',
        'enroll_tip_count': 'Take 8+ photos for better accuracy',
        'start_capture': 'Start capture',
        'enroll_hint': 'Stand in front of the camera and press SPACE to capture. Press Q to quit.',
        'add_user_hint': 'The camera window will open. Press SPACE to take each photo.',
        'login': 'Login',
        'login_subtitle': 'Face recognition access control',
        'logout': 'Logout',
        'username': 'Username',
        'upload_too_large': 'File too large. Maximum allowed size is 64 MB.',
        'error_404_title': 'Page not found',
        'error_404_msg': 'The page you requested does not exist.',
        'error_500_title': 'Server error',
        'error_500_msg': 'Something went wrong. Please try again later.',
        'go_back': 'Go back',
        'password': 'Password',
        'invalid_credentials': 'Invalid username or password.',
        'logged_out': 'You have been logged out.',
        'duplicate_warning': 'This name is already registered. A new embedding will be added alongside the existing one.',
        'enroll_started_title': 'Enrollment started!',
        'enroll_started_msg': 'The camera window is opening for <strong>{name}</strong>. Follow the on-screen instructions.',
        'capture_started_title': 'Capture started!',
        'capture_started_msg': 'The camera window is opening for <strong>{name}</strong>. Press SPACE to take each photo.',
        'enroll_again': 'Enroll another person',
        'add_another': 'Add another user',
        'go_home': 'Go to dashboard',
        'next_steps': 'Next steps',
        'step_camera': 'Camera window opens automatically',
        'step_space': 'Press SPACE to capture a photo',
        'step_q': 'Press Q when done',
        'step_rebuild': 'Embeddings will be rebuilt automatically',
        # Settings
        'settings_title': 'Settings',
        'settings_saved': 'Settings saved successfully.',
        'settings_camera': 'Camera settings',
        'label_camera_index': 'Camera index',
        'label_width': 'Resolution (width)',
        'label_height': 'Resolution (height)',
        'label_fps': 'FPS',
        'label_codec': 'Capture codec',
        'save_settings': 'Save',
        'settings_2fa': 'Two-Factor Authentication',
        'settings_go': 'Go to settings',
        'settings_recognition': 'Recognition settings',
        'label_similarity': 'Similarity threshold',
        'label_similarity_hint': 'Lower value = stricter matching (0.10 – 0.99)',
        'label_stabilize': 'Stabilization frames',
        'label_stabilize_hint': 'Frames required to confirm recognition',
        # Notifications & Security
        'settings_notifications': 'Notifications & Security',
        'label_webhook': 'Webhook URL',
        'label_webhook_hint': 'POST request sent on unknown or blacklisted person detection. Leave blank to disable.',
        'label_blacklist': 'Blacklist (comma-separated names)',
        'label_blacklist_hint': 'These persons trigger an alert when detected.',
        # Cloudinary
        'settings_cloudinary': 'Cloud Photo Storage (Cloudinary)',
        'cloud_status_ok': 'Connected',
        'cloud_status_off': 'Not configured',
        'cloud_hint': 'Photos will be automatically uploaded to Cloudinary after capture or upload. Get free credentials at cloudinary.com.',
        'cloud_name': 'Cloud name',
        'cloud_api_key': 'API Key',
        'cloud_api_secret': 'API Secret',
        'cloud_secret_hint': 'Stored locally in config.yaml. Never shared.',
        'sync_all_btn': 'Sync all persons to Cloudinary',
        'sync_all_running': 'Syncing…',
        'sync_all_done': 'Sync complete',
        'search_persons': 'Search persons…',
        'no_search_results': 'No persons found',
        'delete_person': 'Delete person',
        'confirm_delete': 'Delete',
        'confirm_delete_photo': 'Delete this photo?',
        'cloud_test_btn': 'Test connection',
        'cloud_testing': 'Testing…',
        'cloud_test_ok': 'Cloudinary connected!',
        'cloud_test_fail': 'Error',
        'cloud_stat_images': 'images',
        'cloud_stat_storage': 'used',
        'cloud_stat_plan': 'plan',
        # Change password
        'change_password': 'Change password',
        'current_password': 'Current password',
        'new_password': 'New password',
        'confirm_password': 'Confirm new password',
        'password_changed': 'Password changed successfully.',
        'password_wrong_current': 'Current password is incorrect.',
        'password_mismatch': 'New passwords do not match.',
        'password_too_short': 'Password must be at least 8 characters.',
        # Change username
        'change_username': 'Change username',
        'current_username': 'Current username',
        'new_username': 'New username',
        'username_changed': 'Username changed successfully.',
        'username_too_short': 'Username must be at least 3 characters.',
        'username_invalid': 'Username can only contain letters, digits, dots, underscores and hyphens.',
        # Upload photos
        'nav_upload': 'Upload photos',
        'upload_title': 'Upload photos',
        'upload_hint': 'Upload JPEG/PNG photos or a ZIP archive to add face images for a person.',
        'upload_label_name': 'Person name',
        'upload_label_files': 'Photos or ZIP archive',
        'upload_rebuild': 'Rebuild embeddings after upload',
        'upload_btn': 'Upload',
        'upload_success': 'Upload complete: {count} photo(s) saved for "{name}".',
        'upload_no_files': 'No valid images found in the upload.',
        'upload_invalid_name': 'Invalid name.',
        # Person management
        'rename_person': 'Rename',
        'view_photos': 'View photos',
        'rename_title': 'Rename person',
        'rename_new_name': 'New name',
        'photos_title': 'Photos',
        'photos_empty': 'No photos found for this person.',
        'delete_photo': 'Delete photo',
        'cloud_local': 'Local',
        'sync_to_cloud': 'Sync to Cloudinary',
        'sync_uploading': 'Uploading…',
        'sync_done': 'Done',
        'sync_files_uploaded': 'photos uploaded',
        'sync_reload': 'Reload the page to see them from Cloudinary.',
        'sync_reload_btn': 'Reload',
        # Analytics
        'stat_total': 'Total identifications',
        'stat_persons': 'Unique persons',
        'stat_busiest': 'Busiest day',
        'stat_frequent': 'Most frequent',
        'chart_per_day': 'Identifications per day (last 30 days)',
        'chart_event_types': 'Event types',
        'chart_per_person': 'Identifications per person',
        'chart_label_identifications': 'Identifications',
        'event_entered': 'Entered',
        'event_left': 'Left',
        'no_log_data': 'No log data yet. Start the camera to begin recording.',
        'chart_peak_hours': 'Activity by hour of day',
        'chart_avg_duration': 'Average visit duration',
        'avg_dur_empty': 'No duration data yet.',
        'avg_dur_col_name': 'Name',
        'avg_dur_col_visit': 'Avg. visit',
        # Logs
        'log_records': 'records',
        'log_all_persons': '— All persons —',
        'log_page_of': 'Page',
        'log_of': 'of',
        'log_col_time': 'Time',
        'log_col_name': 'Name',
        'log_col_event': 'Event',
        'log_empty': 'No log entries yet.',
        'log_date_from': 'From date',
        'log_date_to': 'To date',
        'log_search': 'Search…',
        # Quick action subtitles
        'action_enroll_sub': 'Enroll via live camera',
        'action_add_sub': 'Capture & save photos',
        'action_upload_sub': 'JPEG / PNG / ZIP',
        'action_logs_sub': 'Activity log',
        'action_analytics_sub': 'Charts & stats',
        'photos_count_unit': 'photo(s)',
        'upload_drop_hint': 'Drag photos or ZIP here, or',
        'upload_drop_choose': 'choose files',
        'upload_files_selected': 'file(s) selected',
        'upload_existing_hint': 'Or pick an existing person',
        'enroll_title': 'Add photos',
        'enroll_hint': 'Select an existing person or type a new name, then choose a method below.',
        'search_person': 'Search or add a person…',
        'tab_upload': 'Upload files',
        'tab_camera': 'Capture from camera',
        'new_person_badge': 'New',
        # 2FA
        '2fa_status_on': '2FA is enabled',
        '2fa_status_off': '2FA is disabled',
        '2fa_setup_btn': 'Set up 2FA',
        '2fa_disable_btn': 'Disable 2FA',
        '2fa_setup_title': 'Set up Two-Factor Authentication',
        '2fa_scan_hint': 'Scan this QR code with Google Authenticator or Authy:',
        '2fa_manual_hint': 'Or enter the secret manually:',
        '2fa_confirm_hint': 'Enter the 6-digit code from the app to confirm:',
        '2fa_confirm_btn': 'Confirm and activate',
        '2fa_activated': 'Two-factor authentication has been activated.',
        '2fa_deactivated': 'Two-factor authentication has been disabled.',
        '2fa_verify_title': 'Two-Factor Verification',
        '2fa_verify_hint': 'Enter the 6-digit code from your authenticator app.',
        '2fa_invalid': 'Invalid or expired code. Please try again.',
        '2fa_verify_btn': 'Verify',
        '2fa_disable_hint': 'Enter your current 2FA code to disable:',
    },
    'uk': {
        'app_name': 'Face App',
        'nav_enroll': 'Реєстрація',
        'nav_add_user': 'Додати користувача',
        'nav_logs': 'Логи',
        'nav_settings': 'Налаштування',
        'nav_analytics': 'Аналітика',
        'camera': 'Камера',
        'status': 'Статус',
        'running': 'Запущено',
        'stopped': 'Зупинено',
        'start_camera': 'Запустити камеру',
        'stop_camera': 'Зупинити камеру',
        'embeddings': 'Ембеддінги',
        'no_embeddings': 'Файл embeddings.npz не знайдено.',
        'registered_persons': 'Зареєстровані особи',
        'rebuild_embeddings': 'Перебудувати ембеддінги',
        'quick_actions': 'Швидкі дії',
        'start_enrollment': 'Почати реєстрацію',
        'add_user_capture': 'Додати користувача (фото)',
        'view_logs': 'Переглянути логи',
        'view_analytics': 'Аналітика',
        'back': 'Назад',
        'label_name': 'Повне ім\'я',
        'name_placeholder': 'Іванов Іван',
        'label_count': 'Кількість фото',
        'label_rebuild': 'Перебудувати ембединги після зйомки',
        'add_photo_unit': 'фото',
        'add_count_hint': 'Рекомендовано 5–15 фото для надійного розпізнавання.',
        'add_rebuild_hint': 'Автоматично оновить базу після зйомки.',
        'add_tips_title': 'Поради:',
        'add_tip_space': 'Натискайте ПРОБІЛ щоб зробити фото',
        'add_tip_angles': 'Фотографуйтесь з різних ракурсів',
        'add_tip_quit': 'Натисніть Q щоб завершити',
        'enroll_tip_light': 'Добре освітлення обличчя',
        'enroll_tip_look': 'Дивіться прямо в камеру',
        'enroll_tip_count': 'Зробіть 8+ фотографій для кращої точності',
        'start_capture': 'Почати зйомку',
        'enroll_hint': 'Станьте перед камерою і натисніть ПРОБІЛ для фото. Q — вийти.',
        'add_user_hint': 'Відкриється вікно камери. Натискайте ПРОБІЛ для кожного фото.',
        'login': 'Увійти',
        'login_subtitle': 'Система контролю доступу з розпізнаванням облич',
        'logout': 'Вийти',
        'upload_too_large': 'Файл занадто великий. Максимальний розмір — 64 МБ.',
        'error_404_title': 'Сторінку не знайдено',
        'error_404_msg': 'Сторінка, яку ви шукаєте, не існує.',
        'error_500_title': 'Помилка сервера',
        'error_500_msg': 'Щось пішло не так. Спробуйте пізніше.',
        'go_back': 'Назад',
        'username': 'Логін',
        'password': 'Пароль',
        'invalid_credentials': 'Невірний логін або пароль.',
        'logged_out': 'Ви вийшли з системи.',
        'duplicate_warning': 'Це ім\'я вже зареєстроване. Новий ембединг буде додано поруч з існуючим.',
        'enroll_started_title': 'Реєстрацію розпочато!',
        'enroll_started_msg': 'Вікно камери відкривається для <strong>{name}</strong>. Слідуйте інструкціям на екрані.',
        'capture_started_title': 'Зйомку розпочато!',
        'capture_started_msg': 'Вікно камери відкривається для <strong>{name}</strong>. Натискайте ПРОБІЛ для фото.',
        'enroll_again': 'Зареєструвати іншу особу',
        'add_another': 'Додати іншого користувача',
        'go_home': 'На головну',
        'next_steps': 'Наступні кроки',
        'step_camera': 'Вікно камери відкриється автоматично',
        'step_space': 'Натисніть ПРОБІЛ щоб зробити фото',
        'step_q': 'Натисніть Q коли закінчите',
        'step_rebuild': 'Ембединги будуть перебудовані автоматично',
        # Settings
        'settings_title': 'Налаштування',
        'settings_saved': 'Налаштування успішно збережено.',
        'settings_camera': 'Налаштування камери',
        'label_camera_index': 'Індекс камери',
        'label_width': 'Роздільна здатність (ширина)',
        'label_height': 'Роздільна здатність (висота)',
        'label_fps': 'FPS',
        'label_codec': 'Кодек захоплення',
        'save_settings': 'Зберегти',
        'settings_2fa': 'Двофакторна автентифікація',
        'settings_go': 'Перейти до налаштувань',
        'settings_recognition': 'Налаштування розпізнавання',
        'label_similarity': 'Поріг схожості',
        'label_similarity_hint': 'Менше значення = суворіше розпізнавання (0.10 – 0.99)',
        'label_stabilize': 'Кадрів для підтвердження',
        'label_stabilize_hint': 'Кількість кадрів для підтвердження розпізнавання',
        # Notifications & Security
        'settings_notifications': 'Сповіщення та безпека',
        'label_webhook': 'Webhook URL',
        'label_webhook_hint': 'POST-запит надсилається при виявленні невідомої чи особи зі списку. Залиште порожнім, щоб вимкнути.',
        'label_blacklist': 'Чорний список (через кому)',
        'label_blacklist_hint': 'Ці особи спричиняють сповіщення при виявленні.',
        # Cloudinary
        'settings_cloudinary': 'Хмарне сховище фото (Cloudinary)',
        'cloud_status_ok': 'Підключено',
        'cloud_status_off': 'Не налаштовано',
        'cloud_hint': 'Фото автоматично завантажуються в Cloudinary після зйомки або завантаження. Безкоштовний акаунт на cloudinary.com.',
        'cloud_name': 'Назва хмари',
        'cloud_api_key': 'API Key',
        'cloud_api_secret': 'API Secret',
        'cloud_secret_hint': 'Зберігається локально в config.yaml. Нікуди не передається.',
        'sync_all_btn': 'Синхронізувати всіх у Cloudinary',
        'sync_all_running': 'Синхронізація…',
        'sync_all_done': 'Синхронізацію завершено',
        'search_persons': 'Пошук осіб…',
        'no_search_results': 'Нікого не знайдено',
        'delete_person': 'Видалити особу',
        'confirm_delete': 'Видалити',
        'confirm_delete_photo': 'Видалити це фото?',
        'cloud_test_btn': 'Тест з\'єднання',
        'cloud_testing': 'Перевірка…',
        'cloud_test_ok': 'Cloudinary підключено!',
        'cloud_test_fail': 'Помилка',
        'cloud_stat_images': 'зображень',
        'cloud_stat_storage': 'використано',
        'cloud_stat_plan': 'тариф',
        # Change password
        'change_password': 'Змінити пароль',
        'current_password': 'Поточний пароль',
        'new_password': 'Новий пароль',
        'confirm_password': 'Підтвердити новий пароль',
        'password_changed': 'Пароль успішно змінено.',
        'password_wrong_current': 'Поточний пароль невірний.',
        'password_mismatch': 'Новий пароль та підтвердження не збігаються.',
        'password_too_short': 'Пароль має бути не менше 8 символів.',
        # Change username
        'change_username': 'Змінити логін',
        'current_username': 'Поточний логін',
        'new_username': 'Новий логін',
        'username_changed': 'Логін успішно змінено.',
        'username_too_short': 'Логін має бути не менше 3 символів.',
        'username_invalid': 'Логін може містити лише латинські літери, цифри, крапки, дефіси та підкреслення.',
        # Upload photos
        'nav_upload': 'Завантажити фото',
        'upload_title': 'Завантаження фото',
        'upload_hint': 'Завантажте JPEG/PNG фото або ZIP-архів для додавання зображень особи.',
        'upload_label_name': 'Ім\'я особи',
        'upload_label_files': 'Фото або ZIP-архів',
        'upload_rebuild': 'Перебудувати ембединги після завантаження',
        'upload_btn': 'Завантажити',
        'upload_success': 'Завантаження завершено: {count} фото збережено для "{name}".',
        'upload_no_files': 'Не знайдено жодного зображення у завантаженні.',
        'upload_invalid_name': 'Невірне ім\'я.',
        # Person management
        'rename_person': 'Перейменувати',
        'view_photos': 'Фото',
        'rename_title': 'Перейменувати особу',
        'rename_new_name': 'Нове ім\'я',
        'photos_title': 'Фото',
        'photos_empty': 'Фото для цієї особи не знайдено.',
        'delete_photo': 'Видалити фото',
        'cloud_local': 'Локально',
        'sync_to_cloud': 'Синхронізувати в хмару',
        'sync_uploading': 'Завантаження…',
        'sync_done': 'Готово',
        'sync_files_uploaded': 'фото завантажено',
        'sync_reload': 'Перезавантажте сторінку щоб побачити їх з Cloudinary.',
        'sync_reload_btn': 'Оновити',
        # Analytics
        'stat_total': 'Всього ідентифікацій',
        'stat_persons': 'Унікальних осіб',
        'stat_busiest': 'Найактивніший день',
        'stat_frequent': 'Найчастіший',
        'chart_per_day': 'Ідентифікації за день (останні 30 днів)',
        'chart_event_types': 'Типи подій',
        'chart_per_person': 'Ідентифікацій на особу',
        'chart_label_identifications': 'Ідентифікації',
        'event_entered': 'Увійшов',
        'event_left': 'Вийшов',
        'no_log_data': 'Записів ще немає. Запустіть камеру для початку запису.',
        'chart_peak_hours': 'Активність по годинах доби',
        'chart_avg_duration': 'Середня тривалість відвідування',
        'avg_dur_empty': 'Даних про тривалість поки немає.',
        'avg_dur_col_name': 'Ім\'я',
        'avg_dur_col_visit': 'Сер. відвідування',
        # Logs
        'log_records': 'записів',
        'log_all_persons': '— Всі особи —',
        'log_page_of': 'Сторінка',
        'log_of': 'з',
        'log_col_time': 'Час',
        'log_col_name': 'Ім\'я',
        'log_col_event': 'Подія',
        'log_empty': 'Записів ще немає.',
        'log_date_from': 'Від дати',
        'log_date_to': 'До дати',
        'log_search': 'Пошук…',
        # Quick action subtitles
        'action_enroll_sub': 'Реєстрація через камеру',
        'action_add_sub': 'Зйомка та збереження фото',
        'action_upload_sub': 'JPEG / PNG / ZIP',
        'action_logs_sub': 'Журнал активності',
        'action_analytics_sub': 'Графіки та статистика',
        'photos_count_unit': 'фото',
        'upload_drop_hint': 'Перетягніть фото або ZIP сюди, або',
        'upload_drop_choose': 'оберіть файли',
        'upload_files_selected': 'файл(ів) обрано',
        'upload_existing_hint': 'Або оберіть існуючу особу',
        'enroll_title': 'Додавання фото',
        'enroll_hint': 'Оберіть існуючу особу або введіть нове ім\'я, потім оберіть метод нижче.',
        'search_person': 'Пошук або нова особа…',
        'tab_upload': 'Завантажити файли',
        'tab_camera': 'Зйомка з камери',
        'new_person_badge': 'Нова',
        # 2FA
        '2fa_status_on': '2FA увімкнено',
        '2fa_status_off': '2FA вимкнено',
        '2fa_setup_btn': 'Налаштувати 2FA',
        '2fa_disable_btn': 'Вимкнути 2FA',
        '2fa_setup_title': 'Налаштування двофакторної автентифікації',
        '2fa_scan_hint': 'Відскануйте QR-код у Google Authenticator або Authy:',
        '2fa_manual_hint': 'Або введіть секрет вручну:',
        '2fa_confirm_hint': 'Введіть 6-значний код з додатку для підтвердження:',
        '2fa_confirm_btn': 'Підтвердити та активувати',
        '2fa_activated': 'Двофакторну автентифікацію активовано.',
        '2fa_deactivated': 'Двофакторну автентифікацію вимкнено.',
        '2fa_verify_title': 'Двофакторна перевірка',
        '2fa_verify_hint': 'Введіть 6-значний код із застосунку автентифікатора.',
        '2fa_invalid': 'Невірний або прострочений код. Спробуйте ще раз.',
        '2fa_verify_btn': 'Підтвердити',
        '2fa_disable_hint': 'Введіть поточний код 2FA для вимкнення:',
    }
}


def _get_lang() -> str:
    lang = request.args.get('lang') or request.cookies.get('lang') or 'en'
    if lang not in TRANSLATIONS:
        lang = 'en'
    return lang


# ── Camera process helpers ────────────────────────────────────────────────────

def is_camera_running(cam_id: int = 0) -> bool:
    pid_file = _pid_file(cam_id)
    if not os.path.isfile(pid_file):
        return False
    try:
        with open(pid_file, 'r') as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def start_camera_process(cam_id: int = 0, extra_args: dict | None = None) -> bool:
    if is_camera_running(cam_id):
        return False
    try:
        log_file = open(f'yolo_camera_{cam_id}.log', 'a', encoding='utf-8')
        exe = sys.executable
        creation_flags = 0
        if os.name == 'nt':
            pythonw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
            if os.path.isfile(pythonw):
                exe = pythonw
            elif hasattr(subprocess, 'CREATE_NO_WINDOW'):
                creation_flags = subprocess.CREATE_NO_WINDOW

        cmd = [exe, 'yolo_camera.py', '--stream-id', str(cam_id), '--headless']
        if extra_args:
            for k, v in extra_args.items():
                cmd.append(f'--{k}')
                cmd.append(str(v))

        p = subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT,
                             creationflags=creation_flags)
        with open(_pid_file(cam_id), 'w') as f:
            f.write(str(p.pid))
        return True
    except Exception as e:
        try:
            with open(f'yolo_camera_{cam_id}.log', 'a', encoding='utf-8') as lf:
                lf.write(f'Failed to start camera process: {e}\n')
        except Exception:
            pass
        return False


def stop_camera_process(cam_id: int = 0) -> bool:
    pid_file = _pid_file(cam_id)
    if not os.path.isfile(pid_file):
        return False
    try:
        with open(pid_file, 'r') as f:
            pid = int(f.read().strip())
        try:
            if pid == os.getpid():
                return False
            try:
                import psutil
                p = psutil.Process(pid)
                p.terminate()
            except ImportError:
                os.kill(pid, signal.SIGTERM)
        except Exception:
            pass
    except Exception:
        pass
    try:
        os.remove(pid_file)
    except Exception:
        pass
    return True


def get_cameras_config() -> list:
    """Повертає список конфігурацій камер."""
    cfg = _load_cfg()
    cameras = cfg.get('cameras')
    if cameras and isinstance(cameras, list):
        return cameras
    # backward compat: одна камера з секції 'camera'
    cam = cfg.get('camera', {})
    return [{'id': 0, 'name': 'Camera 1', **cam}]


def _duplicate_warning(name: str, t: dict) -> str | None:
    _, existing = load_embeddings('embeddings.npz')
    if existing is not None and name in list(existing):
        return t.get('duplicate_warning', f'"{name}" is already registered.')
    return None


def _make_qr_b64(uri: str) -> str:
    """Return a base-64-encoded PNG of a QR code for the given URI."""
    import qrcode
    img = qrcode.make(uri)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()


# ── Auth routes ───────────────────────────────────────────────────────────────

@app.route('/login', methods=['GET', 'POST'])
@limiter.limit('10 per minute; 50 per hour',
               exempt_when=lambda: request.method != 'POST')
def login():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    if session.get('logged_in'):
        return redirect(url_for('index', lang=lang))
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if (username == AUTH_USERNAME
                and AUTH_PASSWORD_HASH
                and check_password_hash(AUTH_PASSWORD_HASH, password)):
            if TOTP_ENABLED and TOTP_SECRET:
                # Password OK — now require the TOTP code
                session['awaiting_2fa'] = True
                session['2fa_next'] = request.args.get('next') or url_for('index', lang=lang)
                return redirect(url_for('login_verify', lang=lang))
            session['logged_in'] = True
            session['_last_active'] = time.time()
            session.permanent = True
            next_url = request.args.get('next') or url_for('index', lang=lang)
            return redirect(next_url)
        error = t['invalid_credentials']
    return render_template('login.html', t=t, lang=lang, error=error)


@app.route('/login/verify', methods=['GET', 'POST'])
def login_verify():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    if session.get('logged_in'):
        return redirect(url_for('index', lang=lang))
    if not session.get('awaiting_2fa'):
        return redirect(url_for('login', lang=lang))
    error = None
    if request.method == 'POST':
        code = request.form.get('code', '').strip()
        import pyotp
        totp = pyotp.TOTP(TOTP_SECRET)
        if totp.verify(code, valid_window=1):
            session.pop('awaiting_2fa', None)
            session['logged_in'] = True
            session['_last_active'] = time.time()
            session.permanent = True
            next_url = session.pop('2fa_next', url_for('index', lang=lang))
            return redirect(next_url)
        error = t['2fa_invalid']
    return render_template('login_verify.html', t=t, lang=lang, error=error)


@app.route('/logout')
def logout():
    session.clear()
    lang = _get_lang()
    return redirect(url_for('login', lang=lang))


# ── 2FA management ────────────────────────────────────────────────────────────

@app.route('/setup_2fa', methods=['GET', 'POST'])
@login_required
def setup_2fa():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    import pyotp
    error = None
    success = None

    if request.method == 'POST':
        code = request.form.get('code', '').strip()
        tmp_secret = session.get('totp_tmp_secret', '')
        if not tmp_secret:
            return redirect(url_for('setup_2fa', lang=lang))
        totp = pyotp.TOTP(tmp_secret)
        if totp.verify(code, valid_window=1):
            cfg = _load_cfg()
            cfg.setdefault('auth', {})['totp_secret'] = tmp_secret
            cfg['auth']['totp_enabled'] = True
            _save_cfg(cfg)
            session.pop('totp_tmp_secret', None)
            _reload_auth_globals()
            success = t['2fa_activated']
            return render_template('setup_2fa.html', t=t, lang=lang,
                                   success=success, totp_enabled=True)
        error = t['2fa_invalid']

    # GET — generate a new temp secret
    tmp_secret = session.get('totp_tmp_secret') or pyotp.random_base32()
    session['totp_tmp_secret'] = tmp_secret
    totp = pyotp.TOTP(tmp_secret)
    uri = totp.provisioning_uri(name=AUTH_USERNAME, issuer_name='Face App')
    qr_b64 = _make_qr_b64(uri)

    return render_template('setup_2fa.html', t=t, lang=lang,
                           qr_b64=qr_b64, tmp_secret=tmp_secret,
                           error=error, totp_enabled=TOTP_ENABLED)


@app.route('/disable_2fa', methods=['POST'])
@login_required
def disable_2fa():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    import pyotp
    code = request.form.get('code', '').strip()
    totp = pyotp.TOTP(TOTP_SECRET)
    if TOTP_SECRET and totp.verify(code, valid_window=1):
        cfg = _load_cfg()
        cfg.setdefault('auth', {})['totp_enabled'] = False
        cfg['auth']['totp_secret'] = ''
        _save_cfg(cfg)
        _reload_auth_globals()
        session.pop('totp_tmp_secret', None)
    return redirect(url_for('settings', lang=lang))


# ── Settings route ────────────────────────────────────────────────────────────

@app.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    saved = False

    if request.method == 'POST':
        cfg = _load_cfg()
        cam = cfg.setdefault('camera', {})

        try:
            cam['index'] = max(0, min(int(request.form.get('index', '0')), 9))
        except (ValueError, TypeError):
            cam['index'] = 0

        width = request.form.get('width', '640')
        cam['width'] = int(width) if width.isdigit() else 640

        height = request.form.get('height', '360')
        cam['height'] = int(height) if height.isdigit() else 360

        fps = request.form.get('fps', '30')
        cam['fps'] = int(fps) if fps.isdigit() else 30

        codec = request.form.get('codec', 'AUTO').upper()
        if codec not in ('AUTO', 'MJPG', 'YUYV', 'H264', 'MP4V'):
            codec = 'AUTO'
        cam['codec'] = codec

        rec = cfg.setdefault('recognition', {})
        try:
            thresh = float(request.form.get('similarity_threshold', '0.45'))
            rec['similarity_threshold'] = round(max(0.10, min(0.99, thresh)), 2)
        except (ValueError, TypeError):
            rec.setdefault('similarity_threshold', 0.45)
        try:
            stab = int(request.form.get('stabilize_frames', '6'))
            rec['stabilize_frames'] = max(1, min(30, stab))
        except (ValueError, TypeError):
            rec.setdefault('stabilize_frames', 6)

        notif = cfg.setdefault('notifications', {})
        notif['webhook_url'] = request.form.get('webhook_url', '').strip()

        sec = cfg.setdefault('security', {})
        raw_bl = request.form.get('blacklist', '')
        sec['blacklist'] = [n.strip() for n in raw_bl.split(',') if n.strip()]

        cloud = cfg.setdefault('cloudinary', {})
        cloud['cloud_name'] = request.form.get('cloud_name', '').strip()
        cloud['api_key']    = request.form.get('api_key', '').strip()
        cloud['api_secret'] = request.form.get('api_secret', '').strip()

        _save_cfg(cfg)
        saved = True

    cfg = _load_cfg()
    cam_cfg = cfg.get('camera', {})
    rec_cfg = cfg.get('recognition', {})
    notif_cfg = cfg.get('notifications', {})
    sec_cfg = cfg.get('security', {})
    cloud_cfg = cfg.get('cloudinary', {})
    blacklist_str = ', '.join(sec_cfg.get('blacklist', []))
    from utils.cloud_storage import is_configured as cloud_ok
    return render_template('settings.html', t=t, lang=lang,
                           cam=cam_cfg, rec=rec_cfg,
                           webhook_url=notif_cfg.get('webhook_url', ''),
                           blacklist_str=blacklist_str,
                           cloud=cloud_cfg, cloud_connected=cloud_ok(),
                           saved=saved, totp_enabled=TOTP_ENABLED,
                           username=AUTH_USERNAME)


@app.route('/settings/test_cloud')
@login_required
def test_cloud():
    from utils.cloud_storage import is_configured, _ensure_configured
    if not _ensure_configured():
        return jsonify({'ok': False, 'error': 'Not configured'})
    try:
        import cloudinary.api
        usage = cloudinary.api.usage()
        ping  = cloudinary.api.ping()
        return jsonify({
            'ok': True,
            'plan': usage.get('plan', '—'),
            'credits_used': usage.get('credits', {}).get('used', '—'),
            'storage_mb': round(usage.get('storage', {}).get('usage', 0) / 1_048_576, 2),
            'images': usage.get('resources', 0),
            'transformations': usage.get('transformations', {}).get('usage', 0),
            'status': ping.get('status', 'ok'),
        })
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)})


@app.route('/change_password', methods=['POST'])
@login_required
def change_password():
    from werkzeug.security import generate_password_hash
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    current = request.form.get('current_password', '')
    new_pw  = request.form.get('new_password', '')
    confirm = request.form.get('confirm_password', '')

    error = None
    if not (AUTH_PASSWORD_HASH and check_password_hash(AUTH_PASSWORD_HASH, current)):
        error = t['password_wrong_current']
    elif new_pw != confirm:
        error = t['password_mismatch']
    elif len(new_pw) < 8:
        error = t['password_too_short']

    if error:
        cfg = _load_cfg()
        return render_template('settings.html', t=t, lang=lang, saved=False,
                               pw_error=error, **_settings_ctx(cfg))

    cfg = _load_cfg()
    cfg.setdefault('auth', {})['password_hash'] = generate_password_hash(new_pw)
    _save_cfg(cfg)
    _reload_auth_globals()

    cfg2 = _load_cfg()
    return render_template('settings.html', t=t, lang=lang, saved=False,
                           pw_saved=True, **_settings_ctx(cfg2))


@app.route('/change_username', methods=['POST'])
@login_required
def change_username():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    current_pw  = request.form.get('current_password', '')
    new_username = request.form.get('new_username', '').strip()

    error = None
    if not (AUTH_PASSWORD_HASH and check_password_hash(AUTH_PASSWORD_HASH, current_pw)):
        error = t['password_wrong_current']
    elif len(new_username) < 3:
        error = t['username_too_short']
    elif not re.fullmatch(r'[A-Za-z0-9._-]+', new_username):
        error = t['username_invalid']

    if error:
        cfg = _load_cfg()
        return render_template('settings.html', t=t, lang=lang, saved=False,
                               user_error=error, **_settings_ctx(cfg))

    cfg = _load_cfg()
    cfg.setdefault('auth', {})['username'] = new_username
    _save_cfg(cfg)
    _reload_auth_globals()

    cfg2 = _load_cfg()
    return render_template('settings.html', t=t, lang=lang, saved=False,
                           user_saved=True, **_settings_ctx(cfg2))


# ── Dashboard ─────────────────────────────────────────────────────────────────

@app.route('/')
@login_required
def index():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    emb_info = {'exists': False, 'names': []}
    _, names_arr = load_embeddings('embeddings.npz')
    if names_arr is not None:
        emb_info['exists'] = True
        emb_info['names'] = list(names_arr)
    cameras = get_cameras_config()
    cam_statuses = [{'id': c.get('id', i), 'name': c.get('name', f'Camera {i+1}'),
                     'running': is_camera_running(c.get('id', i))}
                    for i, c in enumerate(cameras)]
    any_running = any(c['running'] for c in cam_statuses)
    resp = make_response(render_template(
        'index.html', camera_running=any_running,
        cameras=cam_statuses, emb=emb_info, t=t, lang=lang))
    if request.args.get('lang'):
        resp.set_cookie('lang', lang, max_age=60 * 60 * 24 * 365)
    return resp


@app.route('/camera/<int:cam_id>')
@login_required
def camera_page(cam_id: int):
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    cameras = get_cameras_config()
    cam_cfg = next((c for c in cameras if c.get('id', 0) == cam_id), None)
    if cam_cfg is None:
        return redirect(url_for('index', lang=lang))
    cam = {'id': cam_id,
           'name': cam_cfg.get('name', f'Camera {cam_id + 1}'),
           'running': is_camera_running(cam_id)}
    return render_template('camera.html', cam=cam, t=t, lang=lang)


@app.route('/monitor')
@login_required
def monitor():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    cameras_cfg = get_cameras_config()
    cam_list = []
    for i, c in enumerate(cameras_cfg):
        cid = c.get('id', i)
        cam_list.append({
            'id': cid,
            'name': c.get('name', f'Camera {i+1}'),
            'running': is_camera_running(cid),
        })
    return render_template('monitor.html', cameras=cam_list, t=t, lang=lang)


@app.route('/add-camera', methods=['POST'])
@login_required
def add_camera():
    name     = request.form.get('name', '').strip() or 'Camera'
    cam_type = request.form.get('cam_type', 'usb')
    width    = int(request.form.get('width',  640))
    height   = int(request.form.get('height', 480))

    cfg     = _load_cfg()
    cameras = cfg.get('cameras', [])
    new_id  = (max((c.get('id', 0) for c in cameras), default=-1) + 1)

    if cam_type == 'usb':
        index = int(request.form.get('index', 0))
        new_cam = {'id': new_id, 'name': name, 'index': index,
                   'width': width, 'height': height, 'fps': 30, 'codec': 'AUTO'}
    else:
        url = request.form.get('url', '').strip()
        new_cam = {'id': new_id, 'name': name, 'index': url,
                   'width': width, 'height': height, 'fps': 30}

    cameras.append(new_cam)
    cfg['cameras'] = cameras
    _save_cfg(cfg)
    return redirect(url_for('monitor', lang=_get_lang()))


@app.route('/test-camera', methods=['POST'])
@login_required
def test_camera_connection():
    data   = request.get_json(silent=True) or {}
    source = data.get('source', 0)
    try:
        import cv2 as _cv2
        src = int(source) if str(source).isdigit() else source
        cap = _cv2.VideoCapture(src)
        ret, _ = cap.read()
        cap.release()
        if ret:
            return jsonify({'ok': True,  'msg': 'Camera connected successfully!'})
        return jsonify({'ok': False, 'msg': 'Camera found but returned no frames'})
    except Exception as e:
        return jsonify({'ok': False, 'msg': str(e)})


@app.route('/delete-camera/<int:cam_id>', methods=['POST'])
@login_required
def delete_camera(cam_id: int):
    stop_camera_process(cam_id)
    cfg = _load_cfg()
    cams = cfg.get('cameras', [])
    cfg['cameras'] = [c for c in cams if c.get('id') != cam_id]
    _save_cfg(cfg)
    lang = _get_lang()
    return redirect(url_for('monitor', lang=lang))




@app.route('/start_camera', methods=['POST'])
@login_required
def start_camera():
    cam_id = int(request.form.get('cam_id', 0))
    cameras = get_cameras_config()
    cam = next((c for c in cameras if c.get('id', 0) == cam_id), cameras[0] if cameras else {})
    lang = _get_lang()
    index_val = cam.get('index', cam_id)
    extra: dict = {'index': str(index_val)}  # str: supports both numeric index and RTSP URL
    # skip width/height/fps for network cameras — they don't support CAP_PROP
    is_network = isinstance(index_val, str) and not str(index_val).isdigit()
    if not is_network:
        for key in ('width', 'height', 'fps'):
            val = cam.get(key)
            if val is not None:
                extra[key] = val
        codec = cam.get('codec', 'AUTO')
        if codec and codec.upper() != 'AUTO':
            extra['codec'] = codec
    start_camera_process(cam_id=cam_id, extra_args=extra)
    return redirect(url_for('monitor', lang=lang))


@app.route('/stop_camera', methods=['POST'])
@login_required
def stop_camera():
    cam_id = int(request.form.get('cam_id', 0))
    stop_camera_process(cam_id=cam_id)
    lang = _get_lang()
    return redirect(url_for('index', lang=lang))


# ── Export logs ──────────────────────────────────────────────────────────────

@app.route('/logs/export')
@login_required
def export_logs():
    import csv
    fmt = request.args.get('format', 'csv').lower()
    logpath = 'log.txt'
    lines: list[str] = []
    if os.path.isfile(logpath):
        with open(logpath, 'r', encoding='utf-8') as f:
            lines = [ln.rstrip('\n') for ln in f if ln.strip()]

    if fmt == 'txt':
        content = '\n'.join(lines)
        resp = make_response(content)
        resp.headers['Content-Type'] = 'text/plain; charset=utf-8'
        resp.headers['Content-Disposition'] = 'attachment; filename="log.txt"'
        return resp

    # default: CSV
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['timestamp', 'name', 'event'])
    for ln in lines:
        parts = ln.split(' - ', 2)
        if len(parts) == 3:
            writer.writerow(parts)
        else:
            writer.writerow([ln, '', ''])
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'text/csv; charset=utf-8'
    resp.headers['Content-Disposition'] = 'attachment; filename="log.csv"'
    return resp


# ── Analytics ────────────────────────────────────────────────────────────────

def _parse_log() -> list[dict]:
    """Parse log.txt into a list of dicts: {ts, name, event}."""
    import re
    entries = []
    logpath = 'log.txt'
    if not os.path.isfile(logpath):
        return entries
    pat = re.compile(r'^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})?\s*-\s*(.+?)\s*-\s*(.+)$')
    with open(logpath, 'r', encoding='utf-8') as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            m = pat.match(ln)
            if m:
                entries.append({
                    'date': m.group(1),
                    'time': m.group(2) or '',
                    'name': m.group(3),
                    'event': m.group(4),
                })
            else:
                # fallback: split on ' - '
                parts = ln.split(' - ', 2)
                if len(parts) >= 3:
                    ts_parts = parts[0].strip().split()
                    entries.append({
                        'date': ts_parts[0] if ts_parts else '',
                        'time': ts_parts[1] if len(ts_parts) > 1 else '',
                        'name': parts[1].strip(),
                        'event': parts[2].strip(),
                    })
    return entries


@app.route('/analytics')
@login_required
def analytics():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    return render_template('analytics.html', t=t, lang=lang)


@app.route('/analytics/data')
@login_required
def analytics_data():
    from collections import Counter
    import datetime

    lang = _get_lang()
    t = TRANSLATIONS[lang]
    entries = _parse_log()
    today = datetime.date.today()
    days_range = [(today - datetime.timedelta(days=i)).isoformat() for i in range(29, -1, -1)]

    empty = {
        'per_person': {}, 'per_day': {d: 0 for d in days_range},
        'event_types': {}, 'total': 0, 'unique_persons': 0,
        'busiest_day': None, 'most_frequent': None,
        'per_hour': {str(h): 0 for h in range(24)},
        'avg_duration': {},
    }
    if not entries:
        return jsonify(empty)

    per_person: Counter = Counter()
    per_day: Counter = Counter()
    event_types: Counter = Counter()
    per_hour: Counter = Counter()

    # Track enter/leave times per name for avg duration
    pending_enter: dict = {}   # name -> last enter timestamp
    durations: dict = {}       # name -> list of seconds

    for e in entries:
        name = e['name']
        per_person[name] += 1
        if e['date']:
            per_day[e['date']] += 1
        if e['time']:
            try:
                hour = int(e['time'].split(':')[0])
                per_hour[str(hour)] += 1
            except Exception:
                pass
        ev = e['event'].lower()
        if 'enter' in ev or 'вход' in ev or 'увійш' in ev:
            event_types[t['event_entered']] += 1
            if e['date'] and e['time']:
                try:
                    ts = datetime.datetime.fromisoformat(f"{e['date']}T{e['time']}")
                    pending_enter[name] = ts
                except Exception:
                    pass
        elif 'left' in ev or 'вийш' in ev or 'покин' in ev:
            event_types[t['event_left']] += 1
            if name in pending_enter and e['date'] and e['time']:
                try:
                    ts = datetime.datetime.fromisoformat(f"{e['date']}T{e['time']}")
                    sec = (ts - pending_enter.pop(name)).total_seconds()
                    if 0 < sec < 86400:
                        durations.setdefault(name, []).append(sec)
                except Exception:
                    pass
        else:
            event_types[e['event']] += 1

    per_day_30 = {d: per_day.get(d, 0) for d in days_range}
    per_hour_full = {str(h): per_hour.get(str(h), 0) for h in range(24)}
    avg_dur = {n: int(sum(v) / len(v)) for n, v in durations.items() if v}

    busiest = max(per_day, key=per_day.get) if per_day else None
    most_freq = max(per_person, key=per_person.get) if per_person else None

    return jsonify({
        'per_person': dict(per_person.most_common()),
        'per_day': per_day_30,
        'event_types': dict(event_types),
        'total': len(entries),
        'unique_persons': len(per_person),
        'busiest_day': busiest,
        'most_frequent': most_freq,
        'per_hour': per_hour_full,
        'avg_duration': avg_dur,
    })


# ── Logs ──────────────────────────────────────────────────────────────────────

PAGE_SIZE = 50


@app.route('/logs')
@login_required
def logs():
    logpath = 'log.txt'
    all_lines: list[str] = []
    if os.path.isfile(logpath):
        with open(logpath, 'r', encoding='utf-8') as f:
            all_lines = [ln.rstrip('\n') for ln in f if ln.strip()]

    # collect unique names for filter dropdown
    names: list[str] = []
    seen: set[str] = set()
    for ln in all_lines:
        parts = ln.split(' - ', 2)
        if len(parts) >= 2:
            n = parts[1].strip().lstrip('⚠ ')
            if n and n not in seen:
                seen.add(n)
                names.append(n)
    names.sort()

    # date filter
    date_from = request.args.get('date_from', '')
    date_to   = request.args.get('date_to', '')
    filtered = all_lines
    if date_from:
        filtered = [ln for ln in filtered if ln[:10] >= date_from]
    if date_to:
        filtered = [ln for ln in filtered if ln[:10] <= date_to]

    # pagination (newest first)
    filtered = list(reversed(filtered))
    total = len(filtered)
    try:
        page = max(1, int(request.args.get('page', 1)))
    except ValueError:
        page = 1
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, total_pages)
    start = (page - 1) * PAGE_SIZE
    page_lines = filtered[start: start + PAGE_SIZE]

    lang = _get_lang()
    t = TRANSLATIONS[lang]
    return render_template('logs.html',
                           lines=page_lines, names=names,
                           page=page, total_pages=total_pages, total=total,
                           date_from=date_from, date_to=date_to,
                           t=t, lang=lang)


# ── Enroll / add user ─────────────────────────────────────────────────────────

@app.route('/enroll', methods=['GET', 'POST'])
@login_required
def enroll():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    embs, names_arr = load_embeddings('embeddings.npz')
    existing_names = sorted(set(names_arr.tolist())) if names_arr is not None else []
    if request.method == 'POST':
        raw_name = request.form.get('name', '')
        try:
            name = validate_name(raw_name)
        except ValueError as e:
            return render_template('enroll.html', t=t, lang=lang,
                                   error=str(e), form_name=raw_name,
                                   existing_names=existing_names)
        duplicate_warning = _duplicate_warning(name, t)
        subprocess.Popen([sys.executable, 'enroll.py', '--name', name])
        return render_template('enroll_started.html', name=name, t=t, lang=lang,
                               duplicate_warning=duplicate_warning)
    return render_template('enroll.html', t=t, lang=lang, existing_names=existing_names)


@app.route('/add_user', methods=['GET', 'POST'])
@login_required
def add_user():
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    if request.method == 'POST':
        raw_name = request.form.get('name', '')
        try:
            name = validate_name(raw_name)
        except ValueError as e:
            return render_template('add_user.html', t=t, lang=lang,
                                   error=str(e), form_name=raw_name)
        try:
            count = max(1, min(int(request.form.get('count', '5')), 100))
        except (ValueError, TypeError):
            count = 5
        rebuild = request.form.get('rebuild') == 'on'
        duplicate_warning = _duplicate_warning(name, t)
        cmd = [sys.executable, 'add_user.py', '--name', name,
               '--count', str(count)]
        if rebuild:
            cmd.append('--rebuild')
        subprocess.Popen(cmd)
        return render_template('add_user_started.html', name=name, t=t, lang=lang,
                               duplicate_warning=duplicate_warning, rebuild=rebuild)
    return redirect(url_for('upload_photos', lang=lang, tab='camera'))


# ── Embeddings ────────────────────────────────────────────────────────────────

@app.route('/rebuild_embeddings', methods=['POST'])
@login_required
def rebuild_embeddings():
    try:
        log_file = open('build_embeddings.log', 'a', encoding='utf-8')
        subprocess.Popen(
            [sys.executable, 'build_embeddings.py', '--sources', 'faces',
             '--out', 'embeddings.npz'],
            stdout=log_file, stderr=subprocess.STDOUT)
    except Exception as e:
        try:
            with open('build_embeddings.log', 'a', encoding='utf-8') as lf:
                lf.write(f'Failed to start build_embeddings: {e}\n')
        except Exception:
            pass
    lang = _get_lang()
    return redirect(url_for('index', lang=lang))


@app.route('/camera_status')
@login_required
def camera_status():
    cameras = get_cameras_config()
    statuses = [{'id': c.get('id', i), 'running': is_camera_running(c.get('id', i))}
                for i, c in enumerate(cameras)]
    # backward compat: single camera check
    any_running = any(s['running'] for s in statuses)
    return jsonify({'running': any_running, 'cameras': statuses})


_STREAM_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            'static', 'stream', 'latest.jpg')
_PLACEHOLDER  = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             'static', 'img', 'face_icon.png')

def _mjpeg_generate():
    import time as _time
    while True:
        try:
            path = _STREAM_FILE if os.path.isfile(_STREAM_FILE) else _PLACEHOLDER
            with open(path, 'rb') as f:
                frame = f.read()
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')
        except Exception:
            pass
        _time.sleep(0.05)

@app.route('/snapshot/<int:cam_id>')
@login_required
def snapshot(cam_id: int = 0):
    """Single JPEG frame — used by JS polling instead of MJPEG stream."""
    base = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(base, 'static', 'stream', f'cam{cam_id}.jpg')
    if not os.path.isfile(path):
        path = os.path.join(base, 'static', 'img', 'face_icon.png')
    try:
        with open(path, 'rb') as f:
            data = f.read()
        return Response(data, mimetype='image/jpeg',
                        headers={'Cache-Control': 'no-store'})
    except Exception:
        return '', 204


_stream_sems: dict = {}   # cam_id → Semaphore(max 3 viewers)
_stream_sem_lock = threading.Lock()

def _get_stream_sem(cam_id: int) -> threading.Semaphore:
    with _stream_sem_lock:
        if cam_id not in _stream_sems:
            _stream_sems[cam_id] = threading.Semaphore(3)
        return _stream_sems[cam_id]

@app.route('/video_feed')
@app.route('/video_feed/<int:cam_id>')
@login_required
def video_feed(cam_id: int = 0):
    """MJPEG stream — max 3 viewers per camera, auto-closes after 10 min."""
    sem = _get_stream_sem(cam_id)
    if not sem.acquire(blocking=False):
        return 'Too many viewers', 429

    base        = os.path.dirname(os.path.abspath(__file__))
    stream_file = os.path.join(base, 'static', 'stream', f'cam{cam_id}.jpg')
    placeholder = os.path.join(base, 'static', 'img', 'face_icon.png')

    def _gen():
        try:
            deadline = time.time() + 600   # 10 хвилин максимум
            while time.time() < deadline:
                try:
                    path = stream_file if os.path.isfile(stream_file) else placeholder
                    with open(path, 'rb') as f:
                        frame = f.read()
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n'
                           + frame + b'\r\n')
                except Exception:
                    pass
                time.sleep(0.04)   # ~25 fps
        finally:
            sem.release()

    return Response(_gen(),
                    mimetype='multipart/x-mixed-replace; boundary=frame',
                    headers={'Cache-Control': 'no-cache',
                             'X-Accel-Buffering': 'no'})


@app.route('/embeddings')
@login_required
def embeddings():
    info = {'exists': False, 'count': 0, 'names': []}
    embs, names_arr = load_embeddings('embeddings.npz')
    if names_arr is not None:
        info['exists'] = True
        info['names'] = list(names_arr)
        info['count'] = int(embs.shape[0]) if embs is not None else 0
    return jsonify(info)


@app.route('/rename_person', methods=['POST'])
@login_required
def rename_person():
    import numpy as np
    from utils.embeddings import save_embeddings
    old_name = request.form.get('old_name', '').strip()
    new_name = request.form.get('new_name', '').strip()
    lang = _get_lang()
    if not old_name or not new_name or old_name == new_name:
        return redirect(url_for('index', lang=lang))

    try:
        new_name = validate_name(new_name)
    except ValueError:
        return redirect(url_for('index', lang=lang))

    base_dir = os.path.dirname(os.path.abspath(__file__))

    # rename faces directory
    old_dir = os.path.join(base_dir, 'faces', old_name)
    new_dir = os.path.join(base_dir, 'faces', new_name)
    if os.path.isdir(old_dir) and not os.path.exists(new_dir):
        os.rename(old_dir, new_dir)

    # update embeddings
    embs, names_arr = load_embeddings('embeddings.npz')
    if names_arr is not None and embs is not None:
        names_arr = np.where(names_arr == old_name, new_name, names_arr)
        save_embeddings('embeddings.npz', embs, names_arr)

    return redirect(url_for('index', lang=lang))


@app.route('/person/<name>/photos')
@login_required
def person_photos(name: str):
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    base_dir = os.path.dirname(os.path.abspath(__file__))
    faces_root = os.path.join(base_dir, 'faces')

    # Try Cloudinary first
    from utils.cloud_storage import list_photos as cloud_list, is_configured as cloud_ok
    cloud_photos = cloud_list(name) if cloud_ok() else []

    if cloud_photos:
        photos = cloud_photos
        source = 'cloud'
    else:
        photos = []
        source = 'local'
        # name variants: "Mazur_" also matches files named "Mazur_*.jpg" or "Mazur.jpg"
        name_norm = name.rstrip('_')
        prefixes = {name, name_norm}

        # 1. subdir: faces/<name>/  or faces/<name_norm>/
        for candidate in prefixes:
            person_dir = os.path.join(faces_root, candidate)
            if os.path.isdir(person_dir):
                for fn in sorted(os.listdir(person_dir)):
                    if os.path.splitext(fn)[1].lower() in _ALLOWED_IMG:
                        photos.append({'fn': fn,
                                       'url': f'/person/{candidate}/photo-file/{fn}'})

        # 2. flat files: faces/<name>*.jpg (exact stem OR stem starts with name + '_')
        seen = set()
        if os.path.isdir(faces_root):
            for fn in sorted(os.listdir(faces_root)):
                if fn in seen or not os.path.isfile(os.path.join(faces_root, fn)):
                    continue
                stem, ext = os.path.splitext(fn)
                if ext.lower() not in _ALLOWED_IMG:
                    continue
                if any(stem == p
                       or stem.startswith(p + '_')
                       or stem.startswith(p.rstrip('_') + '_')
                       or (stem.startswith(p) and stem[len(p):].lstrip('_').isdigit())
                       for p in prefixes):
                    photos.append({'fn': fn, 'url': f'/faces-img/{fn}'})
                    seen.add(fn)

    return render_template('person_photos.html', name=name, photos=photos,
                           source=source, t=t, lang=lang)


@app.route('/person/<name>/sync_cloud', methods=['POST'])
@login_required
def sync_person_to_cloud(name: str):
    """Upload all local photos for a person to Cloudinary."""
    from utils.cloud_storage import upload_photo, is_configured as cloud_ok
    if not cloud_ok():
        return jsonify({'ok': False, 'error': 'Cloudinary not configured'})

    base_dir = os.path.dirname(os.path.abspath(__file__))
    faces_root = os.path.join(base_dir, 'faces')
    name_norm = name.rstrip('_')
    prefixes = {name, name_norm}

    to_upload = []
    # subdir
    for p in prefixes:
        d = os.path.join(faces_root, p)
        if os.path.isdir(d):
            for fn in os.listdir(d):
                if os.path.splitext(fn)[1].lower() in _ALLOWED_IMG:
                    to_upload.append(os.path.join(d, fn))
    # flat files
    if os.path.isdir(faces_root):
        for fn in os.listdir(faces_root):
            fpath = os.path.join(faces_root, fn)
            if not os.path.isfile(fpath):
                continue
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in _ALLOWED_IMG:
                continue
            if any(stem == p or stem.startswith(p + '_') or stem.startswith(p.rstrip('_') + '_')
                   for p in prefixes):
                to_upload.append(fpath)

    if not to_upload:
        return jsonify({'ok': False, 'error': 'No local photos found'})

    uploaded = 0
    errors = 0
    for path in to_upload:
        url = upload_photo(path, name)
        if url:
            uploaded += 1
        else:
            errors += 1

    return jsonify({'ok': True, 'uploaded': uploaded, 'errors': errors, 'total': len(to_upload)})


@app.route('/sync_all_to_cloud', methods=['POST'])
@login_required
def sync_all_to_cloud():
    """Upload all local photos for ALL persons to Cloudinary."""
    from utils.cloud_storage import upload_photo, is_configured as cloud_ok
    if not cloud_ok():
        return jsonify({'ok': False, 'error': 'Cloudinary not configured'})

    base_dir = os.path.dirname(os.path.abspath(__file__))
    faces_root = os.path.join(base_dir, 'faces')

    embs, names_arr = load_embeddings('embeddings.npz')
    persons = sorted(set(names_arr.tolist())) if names_arr is not None else []

    results = {}
    # Collect all image files grouped by best-matching person
    flat_files = {}
    if os.path.isdir(faces_root):
        for fn in os.listdir(faces_root):
            fpath = os.path.join(faces_root, fn)
            if not os.path.isfile(fpath):
                continue
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in _ALLOWED_IMG:
                continue
            # find best matching person
            matched = None
            for p in persons:
                p_norm = p.rstrip('_')
                if stem == p or stem == p_norm or \
                   stem.startswith(p + '_') or stem.startswith(p_norm + '_'):
                    matched = p
                    break
            if matched:
                flat_files.setdefault(matched, []).append(fpath)

    for person in persons:
        paths = []
        # subdir
        for candidate in {person, person.rstrip('_')}:
            d = os.path.join(faces_root, candidate)
            if os.path.isdir(d):
                for fn in os.listdir(d):
                    if os.path.splitext(fn)[1].lower() in _ALLOWED_IMG:
                        paths.append(os.path.join(d, fn))
        paths += flat_files.get(person, [])

        uploaded = sum(1 for p in paths if upload_photo(p, person))
        results[person] = {'total': len(paths), 'uploaded': uploaded}

    total_up = sum(v['uploaded'] for v in results.values())
    total_all = sum(v['total'] for v in results.values())
    return jsonify({'ok': True, 'persons': len(persons),
                    'uploaded': total_up, 'total': total_all, 'details': results})


@app.route('/person/<name>/photo-file/<filename>')
@login_required
def person_photo_file(name: str, filename: str):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(base_dir, 'faces', name, os.path.basename(filename))
    if not os.path.isfile(path):
        return '', 404
    ext = os.path.splitext(path)[1].lower()
    mime = 'image/jpeg' if ext in ('.jpg', '.jpeg') else 'image/png'
    with open(path, 'rb') as f:
        data = f.read()
    return make_response(data), 200, {'Content-Type': mime}


@app.route('/faces-img/<filename>')
@login_required
def faces_img(filename: str):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(base_dir, 'faces', os.path.basename(filename))
    if not os.path.isfile(path):
        return '', 404
    ext = os.path.splitext(path)[1].lower()
    mime = 'image/jpeg' if ext in ('.jpg', '.jpeg') else 'image/png'
    with open(path, 'rb') as f:
        data = f.read()
    return make_response(data), 200, {'Content-Type': mime}


@app.route('/person/<name>/avatar')
@login_required
def person_avatar(name: str):
    """Return first photo for a person — used as avatar in index page."""
    from utils.cloud_storage import list_photos as cloud_list, is_configured as cloud_ok
    # Try Cloudinary first
    if cloud_ok():
        photos = cloud_list(name)
        if photos:
            return redirect(photos[0]['url'])
    # Fallback: local files
    base_dir = os.path.dirname(os.path.abspath(__file__))
    faces_root = os.path.join(base_dir, 'faces')
    name_norm = name.rstrip('_')
    # subdir
    for candidate in {name, name_norm}:
        d = os.path.join(faces_root, candidate)
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if os.path.splitext(fn)[1].lower() in _ALLOWED_IMG:
                    return redirect(f'/person/{candidate}/photo-file/{fn}')
    # flat files
    if os.path.isdir(faces_root):
        for fn in sorted(os.listdir(faces_root)):
            fpath = os.path.join(faces_root, fn)
            if not os.path.isfile(fpath):
                continue
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in _ALLOWED_IMG:
                continue
            if stem == name or stem == name_norm or \
               stem.startswith(name + '_') or stem.startswith(name_norm + '_'):
                return redirect(f'/faces-img/{fn}')
    return redirect('/static/img/face_icon.png')


@app.route('/person/<name>/delete_photo', methods=['POST'])
@login_required
def delete_photo(name: str):
    from utils.cloud_storage import delete_photo as cloud_delete, is_configured as cloud_ok
    public_id = request.form.get('public_id', '').strip()
    filename  = request.form.get('filename', '').strip()
    lang = _get_lang()

    if public_id and cloud_ok():
        cloud_delete(public_id)
    elif filename:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        # try subdir
        for candidate in {name, name.rstrip('_')}:
            p = os.path.join(base_dir, 'faces', candidate, os.path.basename(filename))
            if os.path.isfile(p):
                os.remove(p)
                break
        else:
            p = os.path.join(base_dir, 'faces', os.path.basename(filename))
            if os.path.isfile(p):
                os.remove(p)

    return redirect(url_for('person_photos', name=name, lang=lang))


@app.route('/delete_person', methods=['POST'])
@login_required
def delete_person():
    import numpy as np
    from utils.embeddings import save_embeddings
    name = request.form.get('name', '').strip()
    if not name:
        return redirect(url_for('index', lang=_get_lang()))
    embs, names_arr = load_embeddings('embeddings.npz')
    if names_arr is None or embs is None:
        return redirect(url_for('index', lang=_get_lang()))
    mask = names_arr != name
    save_embeddings('embeddings.npz', embs[mask], names_arr[mask])
    return redirect(url_for('index', lang=_get_lang()))


# ── Upload photos ─────────────────────────────────────────────────────────────

_ALLOWED_IMG = {'.jpg', '.jpeg', '.png'}


@app.route('/upload_photos', methods=['GET', 'POST'])
@login_required
def upload_photos():
    import zipfile
    lang = _get_lang()
    t = TRANSLATIONS[lang]

    embs, names_arr = load_embeddings('embeddings.npz')
    existing_names = sorted(set(names_arr.tolist())) if names_arr is not None else []

    if request.method == 'POST':
        raw_name = request.form.get('name', '')
        try:
            name = validate_name(raw_name)
        except ValueError:
            return render_template('upload_photos.html', t=t, lang=lang,
                                   error=t['upload_invalid_name'], form_name=raw_name,
                                   existing_names=existing_names, active_tab='upload')

        base_dir = os.path.dirname(os.path.abspath(__file__))
        dest_dir = os.path.join(base_dir, 'faces', name)
        os.makedirs(dest_dir, exist_ok=True)

        files = request.files.getlist('photos')
        saved = 0

        for fobj in files:
            filename = fobj.filename or ''
            ext = os.path.splitext(filename)[1].lower()

            if ext == '.zip':
                try:
                    with zipfile.ZipFile(fobj.stream) as zf:
                        for member in zf.namelist():
                            mext = os.path.splitext(member)[1].lower()
                            if mext in _ALLOWED_IMG:
                                member_name = os.path.basename(member)
                                if not member_name:
                                    continue
                                safe = f'{saved:04d}_{member_name}'
                                target = os.path.join(dest_dir, safe)
                                with zf.open(member) as src, open(target, 'wb') as dst:
                                    dst.write(src.read())
                                saved += 1
                except zipfile.BadZipFile:
                    pass
            elif ext in _ALLOWED_IMG:
                safe = f'{saved:04d}_{os.path.basename(filename)}'
                fobj.save(os.path.join(dest_dir, safe))
                saved += 1

        if saved == 0:
            return render_template('upload_photos.html', t=t, lang=lang,
                                   error=t['upload_no_files'], form_name=name,
                                   existing_names=existing_names, active_tab='upload')

        # Upload saved files to Cloudinary in background
        from utils.cloud_storage import upload_photo, is_configured as cloud_ok
        if cloud_ok():
            saved_paths = [
                os.path.join(dest_dir, f)
                for f in os.listdir(dest_dir)
                if os.path.splitext(f)[1].lower() in _ALLOWED_IMG
            ]
            def _upload_all(paths, pname):
                for p in paths:
                    upload_photo(p, pname)
            import threading
            threading.Thread(target=_upload_all, args=(saved_paths, name), daemon=True).start()

        rebuild = request.form.get('rebuild') == 'on'
        if rebuild:
            try:
                log_file = open('build_embeddings.log', 'a', encoding='utf-8')
                subprocess.Popen(
                    [sys.executable, 'build_embeddings.py',
                     '--sources', 'faces', '--out', 'embeddings.npz'],
                    stdout=log_file, stderr=subprocess.STDOUT)
            except Exception:
                pass

        msg = t['upload_success'].format(count=saved, name=name)
        return render_template('upload_photos.html', t=t, lang=lang,
                               success=msg, rebuild=rebuild,
                               existing_names=existing_names, active_tab='upload')

    active_tab = request.args.get('tab', 'upload')
    return render_template('upload_photos.html', t=t, lang=lang,
                           existing_names=existing_names, active_tab=active_tab)


@app.errorhandler(404)
def page_not_found(e):
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    return render_template('404.html', t=t, lang=lang), 404


@app.errorhandler(413)
def file_too_large(e):
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    return render_template('upload_photos.html', t=t, lang=lang,
                           error=t.get('upload_too_large', 'File too large (max 64 MB).'),
                           existing_names=[]), 413


@app.errorhandler(500)
def internal_error(e):
    lang = _get_lang()
    t = TRANSLATIONS[lang]
    return render_template('500.html', t=t, lang=lang), 500


def _autostart_cameras():
    """Автоматично запускає камери які були активні до останнього рестарту."""
    cameras = get_cameras_config()
    for cam in cameras:
        cam_id = cam.get('id', 0)
        pid_file = _pid_file(cam_id)
        # Якщо pid-файл існує але процес мертвий — значить камера була запущена
        if os.path.isfile(pid_file) and not is_camera_running(cam_id):
            index_val = cam.get('index', cam_id)
            extra: dict = {'index': str(index_val)}
            is_network = isinstance(index_val, str) and not str(index_val).isdigit()
            if not is_network:
                for key in ('width', 'height', 'fps'):
                    val = cam.get(key)
                    if val is not None:
                        extra[key] = val
            start_camera_process(cam_id=cam_id, extra_args=extra)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=5000)
    args = parser.parse_args()
    base = os.path.dirname(os.path.abspath(__file__))
    cert = os.path.join(base, 'cert.pem')
    key  = os.path.join(base, 'key.pem')
    _autostart_cameras()
    from waitress import serve
    print(f' * Running on http://127.0.0.1:{args.port}')
    serve(app, host='127.0.0.1', port=args.port, threads=16,
          channel_timeout=120, cleanup_interval=30)
