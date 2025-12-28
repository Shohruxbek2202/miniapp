#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Improved Telegram Bot - Robust Single File Implementation
Enhanced with better error handling and admin auto-detection
"""

import asyncio
import json
import logging
import os
import re
import base64
import hashlib
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, List, Dict, Any, Union

import aiofiles

from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# Telethon imports at top level to avoid repeated imports
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import (
    FloodWaitError, 
    ChatWriteForbiddenError, 
    PeerFloodError, 
    PeerIdInvalidError,
    PasswordHashInvalidError,
    UserBannedInChannelError,
    ChatAdminRequiredError,
    UserNotParticipantError,
    AuthKeyUnregisteredError,
    SessionPasswordNeededError,
    PhoneNumberInvalidError,
    PhoneCodeInvalidError,
    PhoneCodeExpiredError
)
from telethon.tl.types import Channel, Chat, User

# Load environment variables
from dotenv import load_dotenv
load_dotenv()

# Import configuration from environment variables
try:
    BOT_TOKEN = os.getenv('BOT_TOKEN')
    API_ID = int(os.getenv('API_ID', '0'))
    API_HASH = os.getenv('API_HASH')
    FIRST_ADMIN_ID = int(os.getenv('FIRST_ADMIN_ID', '0'))
    ENCRYPTION_KEY = os.getenv('ENCRYPTION_KEY')

    if not all([BOT_TOKEN, API_ID, API_HASH, FIRST_ADMIN_ID, ENCRYPTION_KEY]):
        raise ValueError("Missing required environment variables in .env file")
except (ValueError, TypeError) as e:
    print(f"❌ .env faylini to'g'ri to'ldiring! Error: {e}")
    print("📝 .env.example faylidan nusxa oling va ma'lumotlarni kiriting")
    exit(1)

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize bot
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Global variables
active_tasks = {}
active_tasks_lock = asyncio.Lock()  # Lock for race condition protection
DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

# Constants (to avoid magic numbers)
MIN_FOLDER_NAME_LENGTH = 2
MAX_FOLDER_NAME_LENGTH = 50
MIN_MESSAGE_LENGTH = 5
MAX_MESSAGE_LENGTH = 4000
SCHEDULER_INTERVAL_SECONDS = 30
MAX_OTP_ATTEMPTS = 3
FLOOD_WAIT_THRESHOLD = 60
CACHE_TTL_SECONDS = 60

# Encryption utilities
def get_cipher_key():
    """Get encryption key from environment"""
    key = ENCRYPTION_KEY.encode()
    # Ensure key is 32 bytes for secure encryption
    return hashlib.sha256(key).digest()

def encrypt_session(session_string: str) -> str:
    """Encrypt session string for secure storage"""
    if not session_string:
        return ""
    try:
        key = get_cipher_key()
        # Simple XOR encryption with key rotation
        encrypted = bytearray()
        session_bytes = session_string.encode('utf-8')
        for i, byte in enumerate(session_bytes):
            encrypted.append(byte ^ key[i % len(key)])
        return base64.b64encode(encrypted).decode('utf-8')
    except Exception as e:
        logger.error(f"Encryption error: {e}")
        return session_string  # Fallback to unencrypted

def decrypt_session(encrypted_session: str) -> str:
    """Decrypt session string from storage"""
    if not encrypted_session:
        return ""
    try:
        key = get_cipher_key()
        # Reverse XOR encryption
        encrypted_bytes = base64.b64decode(encrypted_session.encode('utf-8'))
        decrypted = bytearray()
        for i, byte in enumerate(encrypted_bytes):
            decrypted.append(byte ^ key[i % len(key)])
        return decrypted.decode('utf-8')
    except Exception as e:
        logger.error(f"Decryption error: {e}")
        # Try to return as-is (might be unencrypted old data)
        return encrypted_session

# Language support
LANGUAGES = {
    'uz_latin': {
        'welcome': '👋 Assalomu alaykum! Bot ishlatish uchun telefon raqamingizni kiriting.',
        'phone_example': '📞 Masalan: +998901234567',
        'admin_approval': '⚠️ Diqqat: Admin tasdiqlagach botdan foydalana olasiz.',
        'profile': '📱 Profil',
        'groups': '👥 Guruhlar',
        'folders': '📂 Folderlar',
        'post': '📨 Post',
        'schedule': '⏱ Rejalashtirish',
        'stop': '⏹ To\'xtatish',
        'status': 'ℹ️ Status',
        'logout': '🚪 Chiqish',
        'back': '🔙 Orqaga',
        'main_menu': '📱 Asosiy menyu',
        'admin_panel': '👨‍💼 Admin panel',
        'create_folder': '📁 Folder yaratish',
        'manage_folders': '📂 Folderlarni boshqarish',
        'send_to_folder': '📤 Folderga yuborish',
        'select_groups': '👥 Guruhlarni tanlang',
        'all_groups': '✅ Barcha guruhlar',
        'send': '📤 Yuborish',
        'cancel': '🚫 Bekor qilish'
    },
    'uz_cyrillic': {
        'welcome': '👋 Ассалому алайкум! Бот ишлатиш учун телефон рақамингизни киритинг.',
        'phone_example': '📞 Масалан: +998901234567',
        'admin_approval': '⚠️ Диққат: Админ тасдиқлагач ботдан фойдалана оласиз.',
        'profile': '📱 Профил',
        'groups': '👥 Гуруҳлар',
        'folders': '📂 Фолдерлар',
        'post': '📨 Пост',
        'schedule': '⏱ Режалаштириш',
        'stop': '⏹ Тўхтатиш',
        'status': 'ℹ️ Статус',
        'logout': '🚪 Чиқиш',
        'back': '🔙 Орқага',
        'main_menu': '📱 Асосий меню',
        'admin_panel': '👨‍💼 Админ панел',
        'create_folder': '📁 Фолдер яратиш',
        'manage_folders': '📂 Фолдерларни бошқариш',
        'send_to_folder': '📤 Фолдерга юбориш',
        'select_groups': '👥 Гуруҳларни танланг',
        'all_groups': '✅ Барча гуруҳлар',
        'send': '📤 Юбориш',
        'cancel': '🚫 Бекор қилиш'
    },
    'russian': {
        'welcome': '👋 Добро пожаловать! Введите ваш номер телефона для использования бота.',
        'phone_example': '📞 Например: +998901234567',
        'admin_approval': '⚠️ Внимание: Вы сможете пользоваться ботом после одобрения админом.',
        'profile': '📱 Профиль',
        'groups': '👥 Группы',
        'folders': '📂 Папки',
        'post': '📨 Пост',
        'schedule': '⏱ Планирование',
        'stop': '⏹ Остановить',
        'status': 'ℹ️ Статус',
        'logout': '🚪 Выход',
        'back': '🔙 Назад',
        'main_menu': '📱 Главное меню',
        'admin_panel': '👨‍💼 Админ панель',
        'create_folder': '📁 Создать папку',
        'manage_folders': '📂 Управление папками',
        'send_to_folder': '📤 Отправить в папку',
        'select_groups': '👥 Выберите группы',
        'all_groups': '✅ Все группы',
        'send': '📤 Отправить',
        'cancel': '🚫 Отмена'
    }
}

# Language detection functions
def detect_language(text):
    """Detect language based on text content"""
    if not text:
        return 'uz_latin'
    
    # Cyrillic characters detection
    cyrillic_chars = set('абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ')
    latin_chars = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ')
    
    text_chars = set(text)
    
    if cyrillic_chars & text_chars:
        # Check for Uzbek cyrillic specific letters
        uzbek_cyrillic = set('ғқҳўҒҚҲЎ')
        if uzbek_cyrillic & text_chars:
            return 'uz_cyrillic'
        return 'russian'
    elif latin_chars & text_chars:
        # Check for Uzbek latin specific letters
        uzbek_latin = set('oʻgʻshchOʻGʻSHCH')
        if uzbek_latin & text_chars or "'" in text:
            return 'uz_latin'
        return 'uz_latin'  # Default to uzbek latin for latin text
    
    return 'uz_latin'  # Default fallback

def get_user_language(user_id):
    """Get user's preferred language"""
    users = load_users()
    user_data = users.get(str(user_id), {})
    return user_data.get('language', 'uz_latin')

def set_user_language(user_id, language):
    """Set user's preferred language"""
    users = load_users()
    if str(user_id) in users:
        users[str(user_id)]['language'] = language
        save_users(users)

def t(user_id, key):
    """Translation helper function"""
    lang = get_user_language(user_id)
    return LANGUAGES.get(lang, LANGUAGES['uz_latin']).get(key, key)

# States
class AuthStates(StatesGroup):
    waiting_phone = State()
    waiting_otp = State()
    waiting_2fa = State()

class UserStates(StatesGroup):
    typing_message = State()
    creating_folder = State()
    selecting_groups_for_folder = State()
    editing_folder = State()
    selecting_folder_for_send = State()

class AdminStates(StatesGroup):
    broadcast_message = State()

# Utility functions for handling Telegram group IDs
def get_display_id(entity_id):
    """Convert Telegram entity ID to human-readable format"""
    # Use entity ID as-is for display
    return entity_id

def get_send_id(entity_id):
    """Get the correct ID for sending messages"""
    # Use entity ID as-is for sending
    return entity_id

def format_group_id_for_display(group_id):
    """Format group ID for user display"""
    # Display ID as-is (both positive and negative IDs are valid)
    return str(group_id)

def is_valid_group_id(group_id):
    """Check if ID is potentially a valid group ID"""
    try:
        # Both positive (regular groups) and negative (supergroups) IDs are valid
        # Regular groups: positive integers
        # Supergroups: negative integers (usually -100XXXXXXXXX format)
        return isinstance(group_id, int) and group_id != 0
    except:
        return False

# Input validation and sanitization utilities
def sanitize_text_input(text: str, max_length: int = 100) -> str:
    """Sanitize user text input to prevent injection attacks"""
    if not text:
        return ""
    # Remove potentially dangerous characters for Telegram markdown
    text = text.strip()
    # Remove HTML/script tags
    text = re.sub(r'<[^>]*>', '', text)
    # Limit length
    return text[:max_length]

def validate_folder_name(folder_name: str) -> tuple[bool, str]:
    """Validate folder name"""
    if not folder_name:
        return False, "❌ Folder nomi bo'sh bo'lishi mumkin emas!"

    folder_name = sanitize_text_input(folder_name, MAX_FOLDER_NAME_LENGTH)

    if len(folder_name) < MIN_FOLDER_NAME_LENGTH:
        return False, f"❌ Folder nomi kamida {MIN_FOLDER_NAME_LENGTH} ta belgidan iborat bo'lishi kerak!"

    if len(folder_name) > MAX_FOLDER_NAME_LENGTH:
        return False, f"❌ Folder nomi {MAX_FOLDER_NAME_LENGTH} ta belgidan oshmasligi kerak!"

    return True, folder_name

def validate_message_text(text: str) -> tuple[bool, str]:
    """Validate message text"""
    if not text:
        return False, "❌ Xabar matni bo'sh bo'lishi mumkin emas!"

    text = text.strip()

    if len(text) < MIN_MESSAGE_LENGTH:
        return False, f"❌ Xabar kamida {MIN_MESSAGE_LENGTH} ta belgidan iborat bo'lishi kerak!"

    if len(text) > MAX_MESSAGE_LENGTH:
        return False, f"❌ Xabar {MAX_MESSAGE_LENGTH} ta belgidan oshmasligi kerak!"

    return True, text

def safe_callback_data_split(callback_data: str, expected_parts: int) -> list:
    """Safely split callback data and validate format"""
    try:
        parts = callback_data.split("_")
        if len(parts) < expected_parts:
            raise ValueError(f"Expected {expected_parts} parts, got {len(parts)}")
        return parts
    except Exception as e:
        logger.error(f"Callback data split error: {e}")
        return []

# Data functions with async file I/O and caching
_users_cache = {}
_users_cache_time = 0
_admins_cache = []
_admins_cache_time = 0

async def load_users() -> dict:
    """Load users from JSON with caching and async I/O"""
    global _users_cache, _users_cache_time

    # Check cache
    current_time = time.time()
    if current_time - _users_cache_time < CACHE_TTL_SECONDS and _users_cache:
        return _users_cache

    file_path = DATA_DIR / "users.json"
    if file_path.exists():
        try:
            async with aiofiles.open(file_path, 'r', encoding='utf-8') as f:
                content = await f.read()
                users = json.loads(content)

                # Decrypt session strings
                for user_id, user_data in users.items():
                    if 'session_string' in user_data and user_data['session_string']:
                        user_data['session_string'] = decrypt_session(user_data['session_string'])

                _users_cache = users
                _users_cache_time = current_time
                return users
        except Exception as e:
            logger.error(f"Error loading users: {e}")
    return {}

async def save_users(users: dict) -> bool:
    """Save users to JSON with encryption and async I/O"""
    global _users_cache, _users_cache_time

    try:
        # Encrypt session strings before saving
        users_to_save = {}
        for user_id, user_data in users.items():
            user_copy = user_data.copy()
            if 'session_string' in user_copy and user_copy['session_string']:
                user_copy['session_string'] = encrypt_session(user_copy['session_string'])
            users_to_save[user_id] = user_copy

        async with aiofiles.open(DATA_DIR / "users.json", 'w', encoding='utf-8') as f:
            await f.write(json.dumps(users_to_save, ensure_ascii=False, indent=2))

        # Update cache
        _users_cache = users
        _users_cache_time = time.time()
        return True
    except Exception as e:
        logger.error(f"Save error: {e}")
        return False

async def load_admins() -> list:
    """Load admins from JSON with caching and async I/O"""
    global _admins_cache, _admins_cache_time

    # Check cache
    current_time = time.time()
    if current_time - _admins_cache_time < CACHE_TTL_SECONDS and _admins_cache:
        return _admins_cache

    file_path = DATA_DIR / "admins.json"
    if file_path.exists():
        try:
            async with aiofiles.open(file_path, 'r', encoding='utf-8') as f:
                content = await f.read()
                data = json.loads(content)
                admins = data.get("admins", [])
                _admins_cache = admins
                _admins_cache_time = current_time
                return admins
        except Exception as e:
            logger.error(f"Error loading admins: {e}")
    return []

async def save_admins(admins: list) -> bool:
    """Save admins to JSON with async I/O"""
    global _admins_cache, _admins_cache_time

    try:
        async with aiofiles.open(DATA_DIR / "admins.json", 'w', encoding='utf-8') as f:
            await f.write(json.dumps({"admins": admins}, ensure_ascii=False, indent=2))
        _admins_cache = admins
        _admins_cache_time = time.time()
        return True
    except Exception as e:
        logger.error(f"Save admins error: {e}")
        return False

async def is_admin(user_id: int) -> bool:
    """Check if user is admin"""
    admins = await load_admins()
    return user_id in admins

async def get_user_status(user_id: int) -> str:
    """Get user status"""
    users = await load_users()
    return users.get(str(user_id), {}).get("status", "new")

async def add_admin(user_id: int) -> bool:
    """Add user as admin"""
    admins = await load_admins()
    if user_id not in admins:
        admins.append(user_id)
        await save_admins(admins)
        logger.info(f"New admin added: {user_id}")
        return True
    return False

# Folder management functions
async def load_folders(user_id: int) -> dict:
    """Load user's folders"""
    users = await load_users()
    user_data = users.get(str(user_id), {})
    return user_data.get('folders', {})

async def save_user_folders(user_id: int, folders: dict) -> bool:
    """Save user's folders"""
    users = await load_users()
    if str(user_id) in users:
        users[str(user_id)]['folders'] = folders
        await save_users(users)
        return True
    return False

def create_folder(user_id, folder_name, group_ids):
    """Create a new folder with selected groups"""
    folders = load_folders(user_id)
    folder_id = str(len(folders) + 1)
    folders[folder_id] = {
        'name': folder_name,
        'groups': group_ids,
        'created_at': datetime.now().isoformat()
    }
    return save_user_folders(user_id, folders)

def get_folder_groups(user_id, folder_id):
    """Get groups in a specific folder"""
    folders = load_folders(user_id)
    folder = folders.get(str(folder_id), {})
    return folder.get('groups', [])

def delete_folder(user_id, folder_id):
    """Delete a folder"""
    folders = load_folders(user_id)
    if str(folder_id) in folders:
        del folders[str(folder_id)]
        return save_user_folders(user_id, folders)
    return False

def add_groups_to_folder(user_id, folder_id, group_ids):
    """Add groups to existing folder"""
    folders = load_folders(user_id)
    if str(folder_id) in folders:
        current_groups = set(folders[str(folder_id)].get('groups', []))
        current_groups.update(group_ids)
        folders[str(folder_id)]['groups'] = list(current_groups)
        return save_user_folders(user_id, folders)
    return False

def remove_groups_from_folder(user_id, folder_id, group_ids):
    """Remove groups from folder"""
    folders = load_folders(user_id)
    if str(folder_id) in folders:
        current_groups = set(folders[str(folder_id)].get('groups', []))
        current_groups -= set(group_ids)
        folders[str(folder_id)]['groups'] = list(current_groups)
        return save_user_folders(user_id, folders)
    return False

# Keyboard layouts with multilingual support
def get_user_menu(user_id=None):
    """Get user main menu with language support"""
    if user_id:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=t(user_id, 'profile'), callback_data="profile"),
             InlineKeyboardButton(text=t(user_id, 'groups'), callback_data="groups")],
            [InlineKeyboardButton(text=t(user_id, 'folders'), callback_data="folders"),
             InlineKeyboardButton(text=t(user_id, 'post'), callback_data="post")],
            [InlineKeyboardButton(text=t(user_id, 'schedule'), callback_data="schedule"),
             InlineKeyboardButton(text=t(user_id, 'stop'), callback_data="stop")],
            [InlineKeyboardButton(text="🌐 Til / Language", callback_data="select_language"),
             InlineKeyboardButton(text=t(user_id, 'status'), callback_data="status")]
        ])
    else:
        # Fallback for compatibility
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📱 Profil", callback_data="profile"),
             InlineKeyboardButton(text="👥 Guruhlar", callback_data="groups")],
            [InlineKeyboardButton(text="📂 Folderlar", callback_data="folders"),
             InlineKeyboardButton(text="📨 Post", callback_data="post")],
            [InlineKeyboardButton(text="⏱ Rejalashtirish", callback_data="schedule"),
             InlineKeyboardButton(text="⏹ To'xtatish", callback_data="stop")],
            [InlineKeyboardButton(text="🌐 Til / Language", callback_data="select_language"),
             InlineKeyboardButton(text="ℹ️ Status", callback_data="status")]
        ])

def get_admin_menu(user_id=None):
    """Get admin menu with language support"""
    if user_id:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data="admin_approve"),
             InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stats")],
            [InlineKeyboardButton(text="📢 Broadcast", callback_data="admin_broadcast"),
             InlineKeyboardButton(text="👮 Admin qo'shish", callback_data="add_admin")],
            [InlineKeyboardButton(text="📄 Foydalanuvchilar", callback_data="manage_users"),
             InlineKeyboardButton(text="🚫 Foydalanuvchi o'chirish", callback_data="remove_user")],
            [InlineKeyboardButton(text="🔙 User Menu", callback_data="back_to_user")]
        ])
    else:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data="admin_approve"),
             InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stats")],
            [InlineKeyboardButton(text="📢 Broadcast", callback_data="admin_broadcast"),
             InlineKeyboardButton(text="👮 Admin qo'shish", callback_data="add_admin")],
            [InlineKeyboardButton(text="📄 Foydalanuvchilar", callback_data="manage_users"),
             InlineKeyboardButton(text="🚫 Foydalanuvchi o'chirish", callback_data="remove_user")],
            [InlineKeyboardButton(text="🔙 User Menu", callback_data="back_to_user")]
        ])

def get_language_keyboard():
    """Get language selection keyboard"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🇺🇿 O'zbek (Lotin)", callback_data="lang_uz_latin"),
         InlineKeyboardButton(text="🇺🇿 Ўзбек (Крил)", callback_data="lang_uz_cyrillic")],
        [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_russian")]
    ])

def get_approval_keyboard(user_id):
    """Get approval keyboard"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"approve_{user_id}"),
         InlineKeyboardButton(text="❌ Rad etish", callback_data=f"reject_{user_id}")]
    ])

def get_back_keyboard():
    """Get back button"""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="main_menu")]
    ])

# Helper functions
def safe_callback_data_split(callback_data, index, default="0"):
    """Safely split callback data"""
    try:
        if callback_data:
            parts = callback_data.split("_")
            if len(parts) > index:
                return parts[index]
        return default
    except Exception:
        return default

async def create_and_validate_session(session_string: str) -> Tuple[Optional[TelegramClient], Optional[str]]:
    """Create and validate Telethon client session"""
    if not session_string:
        return None, "❌ Sessiya topilmadi! /start buyrug'ini qaytadan yuboring."
    
    try:
        client = TelegramClient(
            StringSession(session_string),
            API_ID,
            API_HASH
        )
        
        await client.connect()
        
        # Verify session is valid
        if not await client.is_user_authorized():
            await client.disconnect()
            return None, "❌ Sessiya yaroqsiz! Qaytadan /start buyrug'ini yuboring."
        
        return client, None
        
    except PhoneNumberInvalidError:
        return None, "❌ Telefon raqam yaroqsiz! Qaytadan /start yuboring."
    except SessionPasswordNeededError:
        return None, "❌ 2FA parol kerak! Qaytadan autentifikatsiya qiling."
    except AuthKeyUnregisteredError:
        return None, "❌ Sessiya yaroqsiz! Qaytadan /start yuboring."
    except Exception as e:
        logger.error(f"Session validation error: {e}")
        error_msg = str(e)
        if "PHONE_NUMBER_INVALID" in error_msg:
            return None, "❌ Telefon raqam yaroqsiz! Qaytadan /start yuboring."
        elif "SESSION_PASSWORD_NEEDED" in error_msg:
            return None, "❌ 2FA parol kerak! Qaytadan autentifikatsiya qiling."
        elif "AUTH_KEY_UNREGISTERED" in error_msg:
            return None, "❌ Sessiya yaroqsiz! Qaytadan /start yuboring."
        else:
            return None, f"❌ Xatolik yuz berdi: {error_msg[:100]}"

async def handle_message_send_error(e: Exception, group_id: int, group_name: Optional[str] = None) -> Tuple[str, str, int]:
    """Standardized error handling for message sending"""
    
    if group_name is None:
        group_name = f"Guruh {group_id}"
    
    error_type = type(e).__name__
    error_msg = str(e)
    
    # Handle specific Telethon errors
    if isinstance(e, ChatWriteForbiddenError):
        return "yozish_taqiqlangan", f"{group_name} (yozish taqiqlangan)", 0
    elif isinstance(e, FloodWaitError):
        wait_seconds = getattr(e, 'seconds', 60)  # Safe attribute access
        return "flood_wait", f"{group_name} (flood: {wait_seconds}s)", wait_seconds
    elif isinstance(e, PeerFloodError):
        return "peer_flood", f"{group_name} (peer flood)", 0
    elif isinstance(e, (PeerIdInvalidError, ValueError)) and ("PEER_ID_INVALID" in error_msg or "Could not find the input entity" in error_msg):
        return "invalid_peer", f"{group_name} (guruh ID yaroqsiz)", 0
    elif isinstance(e, UserBannedInChannelError) or "USER_BANNED_IN_CHANNEL" in error_msg:
        return "user_banned", f"{group_name} (ban qilingan)", 0
    elif "CHAT_WRITE_FORBIDDEN" in error_msg:
        return "write_forbidden", f"{group_name} (yozish taqiq)", 0
    elif isinstance(e, UserNotParticipantError) or "USER_NOT_PARTICIPANT" in error_msg:
        return "not_member", f"{group_name} (a'zo emas)", 0
    elif isinstance(e, ChatAdminRequiredError) or "CHAT_ADMIN_REQUIRED" in error_msg:
        return "admin_required", f"{group_name} (admin huquqi kerak)", 0
    elif "ConnectionError" in error_type or "TimeoutError" in error_type:
        return "network_error", f"{group_name} (tarmoq xatolik)", 5
    elif "ValueError" in error_type and "entity" in error_msg.lower():
        return "entity_error", f"{group_name} (entity xatolik)", 0
    else:
        return "unknown_error", f"{group_name} ({error_type[:20]})", 0

async def send_single_message_safe(client: TelegramClient, group_id: int, message_content: str, group_name: Optional[str] = None) -> Tuple[bool, Optional[str], Optional[int]]:
    """Safely send a single message with comprehensive error handling"""
    try:
        await client.send_message(group_id, message_content)
        return True, None, None
    except Exception as e:
        error_type, error_description, wait_time = await handle_message_send_error(e, group_id, group_name)
        logger.error(f"Message send error to {group_id}: {e}")
        return False, error_description, wait_time

async def refresh_user_groups_and_cleanup(user_id: int, session_string: str) -> Dict[str, Any]:
    """Refresh user's groups and cleanup invalid ones from folders"""
    try:
        # Get current groups from Telegram
        client, error_msg = await create_and_validate_session(session_string)
        if not client:
            return {"success": False, "error": error_msg}
        
        dialogs = await client.get_dialogs()
        current_groups = set()
        
        for dialog in dialogs:
            entity = dialog.entity
            
            if isinstance(entity, Chat):
                current_groups.add(entity.id)
            elif isinstance(entity, Channel) and not entity.broadcast and getattr(entity, 'megagroup', False):
                current_groups.add(entity.id)
        
        await client.disconnect()
        
        # Cleanup folders
        folders = load_folders(user_id)
        cleaned_folders = {}
        total_removed = 0
        
        for folder_id, folder_data in folders.items():
            folder_groups = folder_data.get('groups', [])
            valid_groups = [gid for gid in folder_groups if gid in current_groups]
            removed_count = len(folder_groups) - len(valid_groups)
            total_removed += removed_count
            
            if valid_groups:  # Only keep folders that have valid groups
                cleaned_folders[folder_id] = {
                    **folder_data,
                    'groups': valid_groups
                }
        
        # Save cleaned folders
        save_user_folders(user_id, cleaned_folders)
        
        return {
            "success": True,
            "current_groups": len(current_groups),
            "folders_cleaned": len(folders) - len(cleaned_folders),
            "groups_removed": total_removed,
            "valid_folders": len(cleaned_folders)
        }
        
    except Exception as e:
        logger.error(f"Group refresh error for user {user_id}: {e}")
        return {"success": False, "error": str(e)}

async def ensure_client_connected(client: Optional[TelegramClient]) -> bool:
    """Ensure client is connected, reconnect if needed"""
    if not client:
        return False
        
    try:
        if not client.is_connected():
            await client.connect()
            # Additional check after reconnection
            if not await client.is_user_authorized():
                return False
        return True
    except Exception as e:
        logger.error(f"Client connection error: {e}")
        return False

async def validate_group_ids(session_string: str, group_ids: List[int]) -> List[int]:
    """Validate that group IDs are actual groups/supergroups and not users"""
    if not session_string or not group_ids:
        return []
    
    try:
        # Create and validate session
        client, error_msg = await create_and_validate_session(session_string)
        if not client:
            logger.error(f"Session validation failed during group validation: {error_msg}")
            return group_ids  # Return original list if session validation fails
        
        valid_groups = []
        invalid_groups = []
        
        for group_id in group_ids:
            try:
                entity = await client.get_entity(group_id)
                
                # Comprehensive entity validation
                if isinstance(entity, Chat):
                    # Regular groups are always valid
                    valid_groups.append(group_id)
                    logger.debug(f"Validated regular group: {entity.title} (ID: {group_id})")
                elif isinstance(entity, Channel):
                    if entity.broadcast:
                        # Broadcast channels - cannot send messages to them
                        invalid_groups.append(group_id)
                        logger.warning(f"Skipped broadcast channel: {entity.title} (ID: {group_id})")
                    elif getattr(entity, 'megagroup', False):
                        # Supergroups are valid
                        valid_groups.append(group_id)
                        logger.debug(f"Validated supergroup: {entity.title} (ID: {group_id})")
                    else:
                        # Other channel types
                        invalid_groups.append(group_id)
                        logger.warning(f"Skipped channel (not supergroup): {entity.title} (ID: {group_id})")
                elif isinstance(entity, User):
                    # Users are not valid for group messaging
                    invalid_groups.append(group_id)
                    logger.warning(f"Skipped user: {getattr(entity, 'first_name', '')} {getattr(entity, 'last_name', '')} (ID: {group_id})")
                else:
                    # Unknown entity types
                    invalid_groups.append(group_id)
                    logger.warning(f"Skipped unknown entity type: {type(entity).__name__} (ID: {group_id})")
                    
            except (ValueError, PeerIdInvalidError) as e:
                # Entity not found or invalid ID
                invalid_groups.append(group_id)
                logger.warning(f"Entity not found for ID {group_id}: {e}")
                continue
            except Exception as e:
                # Other errors - log but continue
                error_type = type(e).__name__
                if "PEER_ID_INVALID" in str(e):
                    invalid_groups.append(group_id)
                    logger.warning(f"Invalid peer ID {group_id}: {e}")
                elif "Could not find the input entity" in str(e):
                    invalid_groups.append(group_id)
                    logger.warning(f"Could not resolve entity for ID {group_id}: {e}")
                else:
                    # For unknown errors, include the group ID (might work during actual sending)
                    valid_groups.append(group_id)
                    logger.warning(f"Validation error for ID {group_id} ({error_type}), including anyway: {e}")
                continue
        
        await client.disconnect()
        
        # Log validation results
        if invalid_groups:
            invalid_count = len(invalid_groups)
            valid_count = len(valid_groups)
            
            logger.warning(f"Group validation completed: {valid_count} valid, {invalid_count} invalid groups")
        
        return valid_groups
        
    except Exception as e:
        logger.error(f"Group validation error: {e}")
        # Return original list if validation fails completely
        return group_ids

async def clean_folder_data(user_id, session_string):
    """Clean corrupted folder data by removing invalid group IDs"""
    try:
        users = load_users()
        user_data = users.get(str(user_id), {})
        folders = user_data.get('folders', {})
        
        if not folders:
            return False, "No folders found"
        
        cleaned_folders = {}
        total_cleaned = 0
        
        for folder_id, folder_data in folders.items():
            folder_name = folder_data.get('name', 'Nomsiz')
            old_groups = folder_data.get('groups', [])
            
            if old_groups:
                # Validate group IDs
                valid_groups = await validate_group_ids(session_string, old_groups)
                removed_count = len(old_groups) - len(valid_groups)
                total_cleaned += removed_count
                
                if valid_groups:
                    # Keep folder with valid groups only
                    cleaned_folders[folder_id] = {
                        'name': folder_name,
                        'groups': valid_groups,
                        'created_at': folder_data.get('created_at', datetime.now().isoformat()),
                        'cleaned_at': datetime.now().isoformat()
                    }
                    logger.info(f"Folder '{folder_name}' cleaned: {removed_count} invalid IDs removed, {len(valid_groups)} valid groups kept")
                else:
                    logger.warning(f"Folder '{folder_name}' completely removed: all {len(old_groups)} IDs were invalid")
            else:
                # Empty folder - remove it
                logger.info(f"Empty folder '{folder_name}' removed")
        
        # Update user data
        users[str(user_id)]['folders'] = cleaned_folders
        save_users(users)
        
        logger.info(f"Folder cleanup completed for user {user_id}: {total_cleaned} invalid IDs removed")
        return True, f"{total_cleaned} invalid IDs cleaned, {len(cleaned_folders)} folders remain"
        
    except Exception as e:
        logger.error(f"Error cleaning folder data for user {user_id}: {e}")
        return False, f"Cleanup failed: {str(e)}"

async def migrate_user_data(user_id):
    """Migrate user data to fix any corrupted folder information"""
    try:
        users = load_users()
        user_data = users.get(str(user_id), {})
        session_string = user_data.get('session_string')
        
        if not session_string:
            return False, "Session string not found"
        
        # Clean folder data
        success, message = await clean_folder_data(user_id, session_string)
        
        if success:
            return True, f"Data migration successful: {message}"
        else:
            return False, f"Migration failed: {message}"
            
    except Exception as e:
        logger.error(f"Error migrating user data for {user_id}: {e}")
        return False, f"Migration error: {str(e)}"

# Message handlers
@dp.message(CommandStart())
async def start_handler(message: Message, state: FSMContext):
    """Handle /start command with multilingual support"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    user_status = get_user_status(user_id)
    
    # Auto-detect language from user's message or set default
    detected_lang = detect_language(message.text or '')
    if str(user_id) not in load_users():
        set_user_language(user_id, detected_lang)
    
    # Auto-add first user as admin
    if not load_admins():
        add_admin(user_id)
        
        welcome_admin_text = {
            'uz_latin': "🎉 Siz birinchi foydalanuvchi sifatida avtomatik admin bo'ldingiz!\n\n🔧 Admin paneli uchun /panel buyrug'ini yuboring.",
            'uz_cyrillic': "🎉 Сиз биринчи фойдаланувчи сифатида автоматик админ бўлдингиз!\n\n🔧 Админ панели учун /panel буйруғини юборинг.",
            'russian': "🎉 Вы стали админом как первый пользователь!\n\n🔧 Для админ-панели отправьте /panel."
        }
        
        lang_keyboard = get_language_keyboard()
        await message.answer(
            welcome_admin_text.get(detected_lang, welcome_admin_text['uz_latin']),
            reply_markup=lang_keyboard
        )
        return
    
    # Check if registration is allowed for new users
    if user_status == "new":
        # Check daily registration limit (non-admins only)
        if not is_admin(user_id):
            users = load_users()
            today = datetime.now().strftime('%Y-%m-%d')
            today_registrations = sum(1 for u in users.values() 
                                    if u.get("created_at", "").startswith(today))
            
            if today_registrations >= 10:  # Max 10 new users per day
                quota_text = {
                    'uz_latin': "⚠️ **Bugunlik quota tugadi**\n\nBugun juda ko'p yangi foydalanuvchi ro'yxatdan o'tdi.\nErtaga qaytadan urinib ko'ring.",
                    'uz_cyrillic': "⚠️ **Бугунлик квота тугади**\n\nБугун жуда кўп янги фойдаланувчи рўйхатдан ўтди.\nЭртага қайтадан уриниб кўринг.",
                    'russian': "⚠️ **Дневная квота исчерпана**\n\nСегодня слишком много новых пользователей.\nПопробуйте завтра."
                }
                await message.answer(quota_text.get(detected_lang, quota_text['uz_latin']))
                return
        
        # Show language selection first for new users
        welcome_new_text = {
            'uz_latin': "👋 Assalomu alaykum! Tilni tanlang / Тилни танланг / Выберите язык:",
            'uz_cyrillic': "👋 Ассалому алайкум! Тилни танланг / Tilni tanlang / Выберите язык:",
            'russian': "👋 Добро пожаловать! Выберите язык / Tilni tanlang / Тилни танланг:"
        }
        
        lang_keyboard = get_language_keyboard()
        await message.answer(
            welcome_new_text.get(detected_lang, welcome_new_text['uz_latin']),
            reply_markup=lang_keyboard
        )
        
        # Set state to wait for phone after language selection
        await state.set_state(AuthStates.waiting_phone)
        return
        
    elif user_status == "pending":
        pending_text = {
            'uz_latin': "⏳ Hisobingiz admin tomonidan tasdiqlanishini kuting...",
            'uz_cyrillic': "⏳ Ҳисобингиз админ томонидан тасдиқланишини кутинг...",
            'russian': "⏳ Ожидайте подтверждения от админа..."
        }
        await message.answer(pending_text.get(get_user_language(user_id), pending_text['uz_latin']))
        
    elif user_status == "approved":
        if is_admin(user_id):
            admin_welcome = {
                'uz_latin': "👨‍💼 Admin panel",
                'uz_cyrillic': "👨‍💼 Админ панел",
                'russian': "👨‍💼 Админ панель"
            }
            user_lang = get_user_language(user_id)
            await message.answer(
                admin_welcome.get(user_lang, admin_welcome['uz_latin']), 
                reply_markup=get_admin_menu(user_id)
            )
        else:
            user_lang = get_user_language(user_id)
            await message.answer(
                t(user_id, 'main_menu'), 
                reply_markup=get_user_menu(user_id)
            )
    else:
        blocked_text = {
            'uz_latin': "❌ Hisobingiz bloklangan. Admin bilan bog'laning.",
            'uz_cyrillic': "❌ Ҳисобингиз блокланган. Админ билан боғланинг.",
            'russian': "❌ Ваш аккаунт заблокирован. Обратитесь к админу."
        }
        await message.answer(blocked_text.get(get_user_language(user_id), blocked_text['uz_latin']))

@dp.message(Command("panel"))
async def panel_handler(message: Message):
    """Handle /panel command for admin access"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    
    # Check if user is admin
    if is_admin(user_id):
        await message.answer(
            "👨‍💼 Admin Panel\n\n"
            "Xush kelibsiz, Admin!",
            reply_markup=get_admin_menu()
        )
    else:
        await message.answer(
            "❌ Ruxsat yo'q!\n\n"
            "Bu buyruq faqat adminlar uchun.\n\n"
            "💡 Admin bo'lish uchun /admin buyrug'ini yuboring."
        )

@dp.message(Command("admin"))
async def admin_request_handler(message: Message):
    """Handle /admin command for admin requests"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    
    # If no admins exist, make this user admin
    if not load_admins():
        add_admin(user_id)
        await message.answer(
            "🎉 Admin huquqlari berildi!\n\n"
            "Siz birinchi admin bo'ldingiz.\n\n"
            "🔧 Admin paneli: /panel"
        )
        return
    
    # If already admin
    if is_admin(user_id):
        await message.answer(
            "✅ Siz allaqachon adminsiz!\n\n"
            "🔧 Admin paneli: /panel"
        )
        return
    
    # Request admin access
    await message.answer(
        "📨 Admin so'rovi yuborildi\n\n"
        "Boshqa adminlar sizni tasdiqlashini kuting."
    )
    
    # Notify existing admins
    user_info = (
        f"👤 Ism: {message.from_user.full_name or 'Nomalum'}\n"
        f"🆔 Username: @{message.from_user.username or 'yoq'}\n"
        f"🔢 ID: {user_id}"
    )
    
    admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Admin qilish", callback_data=f"make_admin_{user_id}"),
         InlineKeyboardButton(text="❌ Rad etish", callback_data=f"deny_admin_{user_id}")]
    ])
    
    for admin_id in load_admins():
        try:
            await bot.send_message(
                admin_id,
                f"🔔 **Yangi admin so'rovi:**\n\n{user_info}",
                reply_markup=admin_keyboard
            )
        except Exception as e:
            logger.error(f"Error notifying admin {admin_id}: {e}")

@dp.message(Command("help"))
async def help_handler(message: Message):
    """Handle /help command"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    
    if is_admin(user_id):
        help_text = (
            "🆘 **Buyruqlar ro'yxati:**\n\n"
            "👤 **Foydalanuvchi buyruqlari:**\n"
            "/start - Botni ishga tushirish\n"
            "/help - Yordam\n"
            "/refresh - Guruhlarni yangilash va tozalash\n\n"
            "👨‍💼 **Admin buyruqlari:**\n"
            "/panel - Admin paneliga kirish\n"
            "/admin - Admin so'rovi/status\n"
            "/checkgroups - Guruhlar tekshiruvi\n"
            "/help - Barcha buyruqlar"
        )
    else:
        help_text = (
            "🆘 **Buyruqlar ro'yxati:**\n\n"
            "/start - Botni ishga tushirish\n"
            "/help - Yordam\n"
            "/refresh - Guruhlarni yangilash\n"
            "/admin - Admin bo'lish so'rovi"
        )
    
    await message.answer(help_text)

@dp.message(Command('refresh'))
async def refresh_groups_command(message: Message):
    """Refresh user's groups and clean up invalid ones"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await message.answer("❌ Ruxsat yo'q!")
        return
    
    session_string = user_data.get('session_string')
    if not session_string:
        await message.answer("❌ Sessiya topilmadi! /start buyrug'ini qaytadan yuboring.")
        return
    
    progress_msg = await message.answer("🔄 **Guruhlar yangilanmoqda...**\n\nIltimos kuting...")
    
    try:
        result = await refresh_user_groups_and_cleanup(user_id, session_string)
        
        if result["success"]:
            result_text = (
                f"✅ **Guruhlar muvaffaqiyatli yangilandi!**\n\n"
                f"📊 **Natijalar:**\n"
                f"• Hozirgi guruhlar: {result['current_groups']} ta\n"
                f"• Tozalangan folderlar: {result['folders_cleaned']} ta\n"
                f"• O'chirilgan guruhlar: {result['groups_removed']} ta\n"
                f"• Yaroqli folderlar: {result['valid_folders']} ta\n\n"
                f"💡 **Tavsiya:** Endi qaytadan xabar yuborishga harakat qiling!\n\n"
                f"📝 **Xatoliklarni hal qilish:**\n"
                f"• PeerIdInvalidError: Guruh ID yaroqsiz\n"
                f"• EntityNotFound: Guruh topilmadi\n"
                f"• UserNotParticipant: Guruhga a'zo emas\n"
                f"• ChatWriteForbidden: Yozish taqiqlangan"
            )
        else:
            result_text = (
                f"❌ **Yangilashda xatolik!**\n\n"
                f"Sabab: {result['error'][:100]}\n\n"
                f"🔄 Qaytadan /start buyrug'ini yuboring."
            )
        
        await progress_msg.edit_text(result_text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"Refresh command error: {e}")
        await progress_msg.edit_text(
            f"❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)[:100]}"
        )

@dp.message(Command("checkgroups"))
async def checkgroups_command_handler(message: Message):
    """Debug command to check user's actual group IDs"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await message.answer("❌ Ruxsat yo'q!")
        return
    
    try:
        session_string = user_data.get('session_string')
        if not session_string:
            await message.answer("❌ Sessiya topilmadi! /start buyrug'ini qaytadan yuboring.")
            return
        
        await message.answer("🔍 Guruhlar tekshirilmoqda...\n\nIltimos kuting...")
        
        client = TelegramClient(StringSession(session_string), API_ID, API_HASH)
        await client.connect()
        
        dialogs = await client.get_dialogs()
        groups_info = []
        
        for dialog in dialogs:
            entity = dialog.entity
            if isinstance(entity, Chat):
                # Regular group
                groups_info.append({
                    'title': entity.title,
                    'id': entity.id,
                    'type': 'Oddiy guruh (Chat)',
                    'formatted_id': format_group_id_for_display(entity.id)
                })
            elif isinstance(entity, Channel) and not entity.broadcast and getattr(entity, 'megagroup', False):
                # Supergroup
                groups_info.append({
                    'title': entity.title,
                    'id': entity.id,
                    'type': 'Superguruh (Channel)',
                    'formatted_id': format_group_id_for_display(entity.id)
                })
        
        await client.disconnect()
        
        if not groups_info:
            await message.answer(
                "📄 **Guruhlar hisoboti:**\n\n"
                "❌ Hech qanday yaroqli guruh topilmadi.\n\n"
                "Siz hech qanday guruhga a'zo emassiz yoki barcha guruhlar yaroqsiz."
            )
            return
        
        # Create detailed report
        report_text = (
            f"📄 **Guruhlar hisoboti:**\n\n"
            f"📊 Jami yaroqli guruhlar: {len(groups_info)}\n\n"
        )
        
        for i, group in enumerate(groups_info[:10], 1):  # Limit to 10 groups
            emoji = "💬" if "Oddiy" in group['type'] else "👥"
            report_text += (
                f"{emoji} **{i}. {group['title']}**\n"
                f"   ID: `{group['id']}`\n"
                f"   Turi: {group['type']}\n\n"
            )
        
        if len(groups_info) > 10:
            report_text += f"... va yana {len(groups_info) - 10} ta guruh\n\n"
        
        report_text += (
            "📝 **Eslatma:**\n"
            "- Manfiy ID'lar superguruhlar uchun normal\n"
            "- Musbat ID'lar oddiy guruhlar uchun\n"
            "- Folder yaratishda bu ID'lar ishlatiladi"
        )
        
        await message.answer(report_text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"Check groups command error for user {user_id}: {e}")
        await message.answer(
            f"❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}"
        )

@dp.message(Command("fixdata"))
async def fixdata_command_handler(message: Message):
    """Handle /fixdata command for users to clean their own folder data"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await message.answer("❌ Ruxsat yo'q!")
        return
    
    try:
        await message.answer(
            "🔄 **Ma'lumotlarni tekshirayapman...**\n\n"
            "⏳ Iltimos kuting..."
        )
        
        session_string = user_data.get('session_string')
        if not session_string:
            await message.answer("❌ Sessiya topilmadi! /start buyrug'ini qaytadan yuboring.")
            return
        
        # Clean user's folder data
        success, result_message = await migrate_user_data(user_id)
        
        if success:
            await message.answer(
                f"✅ **Ma'lumotlar tuzatildi!**\n\n"
                f"📁 {result_message}\n\n"
                f"📝 Endi yangi folderlar yaratishda faqat yaroqli guruhlar ko'rsatiladi."
            )
        else:
            await message.answer(
                f"❌ **Tuzatishda xatolik!**\n\n"
                f"😞 Sabab: {result_message}\n\n"
                f"📄 Agar muammo davom etsa, admin bilan bog'laning."
            )
        
    except Exception as e:
        logger.error(f"Fixdata command error for user {user_id}: {e}")
        await message.answer(
            f"❌ **Xatolik yuz berdi!**\n\n"
            f"😞 Sabab: {str(e)}\n\n"
            f"📄 Admin bilan bog'laning."
        )

@dp.message(Command("stop"))
async def stop_command_handler(message: Message):
    """Handle /stop command"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    
    if user_id in active_tasks:
        try:
            # Cancel the task
            task = active_tasks[user_id]
            task.cancel()
            
            # Wait a moment for cleanup
            await asyncio.sleep(0.5)
            
            # Remove from active tasks
            if user_id in active_tasks:
                del active_tasks[user_id]
            
            await message.answer(
                "⏹ Rejalashtirish to'xtatildi!\n\n"
                "✅ Barcha faol vazifalar bekor qilindi.",
                reply_markup=get_user_menu(user_id)
            )
            
        except Exception as e:
            logger.error(f"Stop command error: {e}")
            # Force cleanup
            if user_id in active_tasks:
                del active_tasks[user_id]
            await message.answer("✅ To'xtatildi!")
    else:
        await message.answer("⚠️ Faol rejalashtirish topilmadi!")

@dp.message(Command("test"))
async def test_groups_handler(message: Message):
    """Test group connectivity"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await message.answer("❌ Ruxsat yo'q!")
        return
    
    session_string = user_data.get("session_string")
    if not session_string:
        await message.answer("❌ Sessiya topilmadi! /start buyrug'ini qaytadan yuboring.")
        return
    
    try:
        await message.answer("🔍 **Guruhlar tekshirilmoqda...**\n\nIltimos kuting...")
        
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        from telethon.tl.types import Channel, Chat, User
        
        client = TelegramClient(StringSession(session_string), API_ID, API_HASH)
        await client.connect()
        
        dialogs = await client.get_dialogs()
        groups_info = []
        
        for dialog in dialogs:
            entity = dialog.entity
            if isinstance(entity, Chat):
                # Regular group
                groups_info.append({
                    'title': entity.title,
                    'id': entity.id,
                    'type': 'Oddiy guruh (Chat)',
                    'formatted_id': format_group_id_for_display(entity.id)
                })
            elif isinstance(entity, Channel) and not entity.broadcast:
                # Supergroup
                groups_info.append({
                    'title': entity.title,
                    'id': entity.id,
                    'type': 'Superguruh (Channel)',
                    'formatted_id': format_group_id_for_display(entity.id)
                })
        
        await client.disconnect()
        
        if not groups_info:
            await message.answer(
                "📄 **Guruhlar hisoboti:**\n\n"
                "❌ Hech qanday yaroqli guruh topilmadi.\n\n"
                "Siz hech qanday guruhga a'zo emassiz yoki barcha guruhlar yaroqsiz."
            )
            return
        
        # Create detailed report
        report_text = (
            f"📄 **Guruhlar hisoboti:**\n\n"
            f"📊 Jami yaroqli guruhlar: {len(groups_info)}\n\n"
        )
        
        for i, group in enumerate(groups_info[:10], 1):  # Show first 10
            report_text += (
                f"{i}. **{group['title'][:30]}**\n"
                f"   ID: `{group['formatted_id']}`\n"
                f"   Tur: {group['type']}\n\n"
            )
        
        if len(groups_info) > 10:
            report_text += f"... va yana {len(groups_info) - 10} ta guruh\n\n"
        
        report_text += (
            "📈 **ID turlari:**\n"
            "• Musbat ID: Oddiy guruhlar\n"
            "• Manfiy ID: Superguruhlar\n\n"
            "✅ Barcha ID'lar qo'llab-quvvatlanadi!"
        )
        
        await message.answer(report_text, parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"Test groups error: {e}")
        await message.answer(
            f"❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}"
        )

@dp.message(Command("id"))
async def id_handler(message: Message):
    """Handle /id command to show user ID"""
    if not message.from_user:
        return
        
    user_id = message.from_user.id
    username = message.from_user.username or "yo'q"
    full_name = message.from_user.full_name or "Noma'lum"
    
    await message.answer(
        f"🆔 **Sizning ma'lumotlaringiz:**\n\n"
        f"🔢 User ID: `{user_id}`\n"
        f"👤 Ism: {full_name}\n"
        f"🆔 Username: @{username}\n\n"
        f"📝 User ID ni config.py da FIRST_ADMIN_ID ga yozing."
    )

@dp.message(AuthStates.waiting_phone)
async def phone_handler(message: Message, state: FSMContext):
    """Handle phone number input"""
    if not message.text or not message.from_user:
        return
        
    # Check if user is admin - admins can bypass restrictions
    user_id = message.from_user.id
    if not is_admin(user_id):
        # Check pending users limit for non-admins
        users = load_users()
        pending_count = sum(1 for u in users.values() if u.get("status") == "pending")
        
        if pending_count >= 5:  # Limit to 5 pending users
            await message.answer(
                "⚠️ **Registration cheklangan**\n\n"
                "Hozirda juda ko'p kutayotgan foydalanuvchilar bor.\n"
                "Keyinroq qaytadan urinib ko'ring."
            )
            await state.clear()
            return
    
    phone = message.text.strip()
    
    # Validate phone format
    if not re.match(r'^\+\d{10,15}$', phone):
        await message.answer("❌ Noto'g'ri format! Masalan: +998901234567")
        return
    
    try:
        # Check if real API credentials are configured
        if API_ID == 12345 or API_HASH in ["your_api_hash_here", "YOUR_API_HASH_HERE"]:
            await message.answer(
                "❌ **API kredensiallar kerak!**\n\n"
                "Real Telegram hisobni ulash uchun:\n\n"
                "1️⃣ https://my.telegram.org/apps ga kiring\n"
                "2️⃣ Telefon raqam bilan login qiling\n"
                "3️⃣ 'Create Application' tugmasini bosing\n"
                "4️⃣ API ID va API Hash ni oling\n"
                "5️⃣ config.py ga yozing\n\n"
                "🔄 Keyin /start buyrug'ini qaytadan yuboring."
            )
            await state.clear()
            return
        
        # Create real Telethon client for user
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        
        # Create session directory
        session_dir = Path("sessions")
        session_dir.mkdir(exist_ok=True)
        
        # Create Telethon client
        client = TelegramClient(
            StringSession(),  # Use string session for better portability
            API_ID, 
            API_HASH
        )
        
        await client.connect()
        
        # Send real OTP via Telegram
        sent_code = await client.send_code_request(phone)
        
        # Store client temporarily with session string and phone_code_hash
        session_string = client.session.save()
        phone_code_hash = sent_code.phone_code_hash
        
        # Save user data with session
        users = load_users()
        users[str(user_id)] = {
            "phone": phone,
            "status": "authenticating",
            "username": message.from_user.username or "",
            "full_name": message.from_user.full_name or "",
            "created_at": datetime.now().isoformat(),
            "session_string": session_string,
            "temp_session": True  # Mark as temporary until verified
        }
        save_users(users)
        
        await client.disconnect()
        
        await state.update_data(phone=phone, session_string=session_string, phone_code_hash=phone_code_hash)
        await state.set_state(AuthStates.waiting_otp)
        
        await message.answer(
            "📱 **Real SMS kod yuborildi!**\n\n"
            "🔢 Telegram hisobingizga kelgan 5 xonali kodni kiriting:\n"
            "Masalan: 12345 (probelsiz)"
        )
        
    except Exception as e:
        logger.error(f"Real OTP sending error: {e}")
        await message.answer(
            "❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}\n\n"
            "Telefon raqamni to'g'ri kiriting va qaytadan urinib ko'ring."
        )
        await state.clear()

@dp.message(AuthStates.waiting_otp)
async def otp_handler(message: Message, state: FSMContext):
    """Handle real OTP input"""
    if not message.text or not message.from_user:
        return
        
    user_id = message.from_user.id
    otp_input = message.text.strip()
    
    # Remove spaces and validate OTP format
    otp_code = ''.join(otp_input.split())
    
    if not otp_code.isdigit() or len(otp_code) != 5:
        await message.answer("❌ Noto'g'ri format! 5 xonali kodni kiriting: 12345")
        return
    
    try:
        # Get session data
        data = await state.get_data()
        phone = data.get('phone')
        session_string = data.get('session_string')
        phone_code_hash = data.get('phone_code_hash')
        
        if not phone or not session_string or not phone_code_hash:
            await message.answer("❌ Sessiya tugagan. /start buyrug'ini qaytadan yuboring.")
            await state.clear()
            return
        
        # Create Telethon client with saved session
        client = TelegramClient(
            StringSession(session_string),
            API_ID,
            API_HASH
        )
        
        await client.connect()
        
        try:
            # Try to sign in with the OTP code and phone_code_hash
            await client.sign_in(phone, otp_code, phone_code_hash=phone_code_hash)
            
            # Success! Account connected
            await handle_successful_real_auth(user_id, client, state)
            
        except SessionPasswordNeededError:
            # 2FA is enabled, need password
            new_session = client.session.save()
            await state.update_data(session_string=new_session, needs_2fa=True)
            await state.set_state(AuthStates.waiting_2fa)
            
            await client.disconnect()
            
            await message.answer(
                "🔒 **2FA parol talab qilinadi**\n\n"
                "Telegram hisobingizda 2FA yoqilgan.\n"
                "🔑 Cloud Password ni kiriting:"
            )
            return
            
        except PhoneCodeInvalidError:
            await client.disconnect()
            await message.answer(
                "❌ **Noto'g'ri kod!**\n\n"
                "Qaytadan to'g'ri kodni kiriting yoki\n"
                "/start bilan qaytadan boshlang."
            )
            return
            
        except PhoneCodeExpiredError:
            await client.disconnect()
            await message.answer(
                "❌ **Kod vaqti tugagan!**\n\n"
                "/start buyrug'i bilan qaytadan boshlang."
            )
            await state.clear()
            return
            
        except FloodWaitError as e:
            await client.disconnect()
            await message.answer(
                f"⚠️ **Juda ko'p urinish!**\n\n"
                f"{e.seconds} soniya kutib turing."
            )
            return
            
    except Exception as e:
        logger.error(f"Real OTP verification error: {e}")
        await message.answer(
            "❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}\n\n"
            "/start bilan qaytadan urinib ko'ring."
        )
        await state.clear()

@dp.message(AuthStates.waiting_2fa)
async def two_fa_handler(message: Message, state: FSMContext):
    """Handle 2FA password input"""
    if not message.text or not message.from_user:
        return
        
    user_id = message.from_user.id
    password = message.text.strip()
    
    try:
        # Get session data
        data = await state.get_data()
        session_string = data.get('session_string')
        
        if not session_string:
            await message.answer("❌ Sessiya tugagan. /start buyrug'ini qaytadan yuboring.")
            await state.clear()
            return
        
        # Create client with session
        client = TelegramClient(
            StringSession(session_string),
            API_ID,
            API_HASH
        )
        
        await client.connect()
        
        try:
            # Try to complete authentication with 2FA password
            await client.sign_in(password=password)
            
            # Success!
            await handle_successful_real_auth(user_id, client, state)
            
        except PasswordHashInvalidError:
            await client.disconnect()
            await message.answer(
                "❌ **Noto'g'ri parol!**\n\n"
                "2FA parolni qaytadan kiriting yoki\n"
                "/start bilan qaytadan boshlang."
            )
            return
            
        except FloodWaitError as e:
            await client.disconnect()
            await message.answer(
                f"⚠️ **Juda ko'p urinish!**\n\n"
                f"{e.seconds} soniya kutib turing."
            )
            return
            
    except Exception as e:
        logger.error(f"2FA authentication error: {e}")
        await message.answer(
            "❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}\n\n"
            "/start bilan qaytadan urinib ko'ring."
        )
        await state.clear()

async def handle_successful_real_auth(user_id: int, client, state: FSMContext):
    """Handle successful real Telegram authentication"""
    try:
        # Get user info from Telegram
        me = await client.get_me()
        
        # Save the final session string
        final_session = client.session.save()
        
        # Update user with complete info
        users = load_users()
        users[str(user_id)].update({
            "status": "pending",
            "session_string": final_session,
            "telegram_id": me.id,
            "telegram_username": me.username or "",
            "telegram_first_name": me.first_name or "",
            "telegram_last_name": me.last_name or "",
            "verified_at": datetime.now().isoformat(),
            "temp_session": False
        })
        save_users(users)
        
        await client.disconnect()
        await state.clear()
        
        # Success message
        await bot.send_message(
            user_id,
            f"✅ **Telegram hisob muvaffaqiyatli ulandi!**\n\n"
            f"👤 Hisob: {me.first_name} {me.last_name or ''}\n"
            f"🆔 Username: @{me.username or 'yoq'}\n"
            f"🔢 ID: {me.id}\n\n"
            f"⏳ Admin tasdiqini kuting..."
        )
        
        # Notify admins about verified user
        await notify_admins_new_user(user_id)
        
    except Exception as e:
        logger.error(f"Auth completion error: {e}")
        await bot.send_message(
            user_id, 
            "❌ Xatolik yuz berdi. Qaytadan urinib ko'ring."
        )
        await state.clear()

async def notify_admins_new_user(user_id):
    """Notify admins about new user"""
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    notification_text = (
        f"🔔 Yangi foydalanuvchi:\n\n"
        f"👤 {user_data.get('full_name', 'Nomalum')}\n"
        f"📞 {user_data.get('phone', '')}\n"
        f"🆔 @{user_data.get('username', 'username yoq')}\n"
        f"🕰 {user_data.get('created_at', '')}"
    )
    
    for admin_id in load_admins():
        try:
            await bot.send_message(
                admin_id,
                notification_text,
                reply_markup=get_approval_keyboard(user_id)
            )
        except Exception as e:
            logger.error(f"Error notifying admin {admin_id}: {e}")

# Callback handlers with better error handling
@dp.callback_query(F.data.startswith("approve_"))
async def approve_user_callback(callback: CallbackQuery):
    """Handle user approval"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        user_id = int(safe_callback_data_split(callback.data, 1))
        
        # Update user status
        users = load_users()
        if str(user_id) in users:
            users[str(user_id)]["status"] = "approved"
            save_users(users)
            
            # Notify user
            try:
                await bot.send_message(
                    user_id,
                    "✅ Hisobingiz tasdiqlandi!\n\n"
                    "📱 /start buyrug'ini yuboring.",
                    reply_markup=get_user_menu()
                )
            except Exception as e:
                logger.error(f"Error notifying approved user: {e}")
            
            await callback.message.edit_text(
                f"✅ **Foydalanuvchi tasdiqlandi**\n\n"
                f"Admin: {callback.from_user.full_name}"
            )
            await callback.answer("✅ Foydalanuvchi tasdiqlandi!")
        else:
            await callback.answer("❌ Foydalanuvchi topilmadi!", show_alert=True)
    except Exception as e:
        logger.error(f"Approve callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("reject_"))
async def reject_user_callback(callback: CallbackQuery):
    """Handle user rejection"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        user_id = int(safe_callback_data_split(callback.data, 1))
        
        # Update user status
        users = load_users()
        if str(user_id) in users:
            users[str(user_id)]["status"] = "rejected"
            save_users(users)
            
            # Notify user
            try:
                await bot.send_message(
                    user_id,
                    "❌ Hisobingiz rad etildi. Admin bilan bog'laning."
                )
            except Exception as e:
                logger.error(f"Error notifying rejected user: {e}")
            
            await callback.message.edit_text(
                f"❌ **Foydalanuvchi rad etildi**\n\n"
                f"Admin: {callback.from_user.full_name}"
            )
            await callback.answer("❌ Foydalanuvchi rad etildi!")
        else:
            await callback.answer("❌ Foydalanuvchi topilmadi!", show_alert=True)
    except Exception as e:
        logger.error(f"Reject callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("make_admin_"))
async def make_admin_callback(callback: CallbackQuery):
    """Handle making user admin"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        user_id = int(safe_callback_data_split(callback.data, 2))
        
        if add_admin(user_id):
            # Notify new admin
            try:
                await bot.send_message(
                    user_id,
                    "🎉 **Admin huquqlari berildi!**\n\n"
                    "Sizga admin huquqlari berildi.\n\n"
                    "🔧 Admin paneli: /panel"
                )
            except Exception as e:
                logger.error(f"Error notifying new admin: {e}")
            
            await callback.message.edit_text(
                f"✅ **Admin qo'shildi**\n\n"
                f"Tasdiqlagan: {callback.from_user.full_name}"
            )
            await callback.answer("✅ Yangi admin qo'shildi!")
        else:
            await callback.answer("⚠️ Allaqachon admin!", show_alert=True)
    except Exception as e:
        logger.error(f"Make admin error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("deny_admin_"))
async def deny_admin_callback(callback: CallbackQuery):
    """Handle denying admin request"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        user_id = int(safe_callback_data_split(callback.data, 2))
        
        # Notify user
        try:
            await bot.send_message(
                user_id,
                "❌ **Admin so'rovi rad etildi**\n\n"
                "Admin huquqlari berilmadi."
            )
        except Exception as e:
            logger.error(f"Error notifying denied user: {e}")
        
        await callback.message.edit_text(
            f"❌ **Admin so'rovi rad etildi**\n\n"
            f"Rad etgan: {callback.from_user.full_name}"
        )
        await callback.answer("❌ Admin so'rovi rad etildi!")
    except Exception as e:
        logger.error(f"Deny admin error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "main_menu")
async def main_menu_callback(callback: CallbackQuery):
    """Return to main menu"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        if is_admin(callback.from_user.id):
            await callback.message.edit_text("👨‍💼 Admin panel", reply_markup=get_admin_menu())
        else:
            await callback.message.edit_text("📱 Asosiy menyu", reply_markup=get_user_menu())
        await callback.answer()
    except Exception as e:
        logger.error(f"Main menu error: {e}")

@dp.callback_query(F.data == "back_to_user")
async def back_to_user_callback(callback: CallbackQuery):
    """Back to user menu"""
    if not callback.message:
        return
        
    try:
        await callback.message.edit_text("📱 Asosiy menyu", reply_markup=get_user_menu())
        await callback.answer()
    except Exception as e:
        logger.error(f"Back to user error: {e}")

@dp.callback_query(F.data == "admin_stats")
async def admin_stats_callback(callback: CallbackQuery):
    """Show admin statistics with data migration option"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        users = load_users()
        total_users = len(users)
        approved_users = sum(1 for u in users.values() if u.get("status") == "approved")
        pending_users = sum(1 for u in users.values() if u.get("status") == "pending")
        
        # Count corrupted folder data
        corrupted_folders = 0
        for user_id, user_data in users.items():
            folders = user_data.get('folders', {})
            for folder_data in folders.values():
                groups = folder_data.get('groups', [])
                if groups:
                    corrupted_folders += 1  # We'll validate this properly in migration
        
        stats_text = (
            f"📊 **Statistika:**\n\n"
            f"👥 Jami foydalanuvchilar: {total_users}\n"
            f"✅ Tasdiqlangan: {approved_users}\n"
            f"⏳ Kutayotgan: {pending_users}\n"
            f"⚙️ Faol vazifalar: {len(active_tasks)}\n"
            f"👨‍💼 Adminlar: {len(load_admins())}\n"
            f"📂 Folderlar: {corrupted_folders}\n\n"
            f"🔧 **Admin amallar:**"
        )
        
        admin_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔧 Ma'lumotlarni tuzatish", callback_data="fix_data"),
             InlineKeyboardButton(text="🔄 Folder tozalash", callback_data="clean_folders")],
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(stats_text, reply_markup=admin_keyboard)
        await callback.answer()
    except Exception as e:
        logger.error(f"Stats error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "fix_data")
async def fix_data_callback(callback: CallbackQuery):
    """Fix corrupted user data"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        await callback.message.edit_text(
            "🔄 **Ma'lumotlarni tuzatish boshlandi...**\n\n"
            "⏳ Iltimos kuting..."
        )
        
        users = load_users()
        fixed_count = 0
        total_errors = 0
        
        for user_id, user_data in users.items():
            session_string = user_data.get('session_string')
            if session_string:
                try:
                    success, message = await migrate_user_data(int(user_id))
                    if success:
                        fixed_count += 1
                    else:
                        total_errors += 1
                        logger.warning(f"Migration failed for user {user_id}: {message}")
                except Exception as e:
                    total_errors += 1
                    logger.error(f"Migration error for user {user_id}: {e}")
        
        result_text = (
            f"✅ **Ma'lumotlar tuzatish tugallandi!**\n\n"
            f"🔧 Tuzatilgan foydalanuvchilar: {fixed_count}\n"
            f"❌ Xatoliklar: {total_errors}\n\n"
            f"📝 Barcha yaroqsiz folder ma'lumotlari tozalandi."
        )
        
        back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stats"),
             InlineKeyboardButton(text="🔙 Admin Panel", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(result_text, reply_markup=back_keyboard)
        await callback.answer("✅ Ma'lumotlar tuzatildi!")
        
    except Exception as e:
        logger.error(f"Fix data error: {e}")
        await callback.answer("❌ Tuzatishda xatolik!", show_alert=True)

@dp.callback_query(F.data == "clean_folders")
async def clean_folders_callback(callback: CallbackQuery):
    """Clean all user folders from invalid group IDs"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        await callback.message.edit_text(
            "🧹 **Folderlarni tozalash boshlandi...**\n\n"
            "⏳ Barcha yaroqsiz guruh ID'larini olib tashlaydi..."
        )
        
        users = load_users()
        cleaned_users = 0
        total_removed = 0
        
        for user_id, user_data in users.items():
            session_string = user_data.get('session_string')
            if session_string:
                try:
                    success, message = await clean_folder_data(int(user_id), session_string)
                    if success:
                        cleaned_users += 1
                        # Extract number from message if available
                        import re
                        numbers = re.findall(r'\d+', message)
                        if numbers:
                            total_removed += int(numbers[0])
                except Exception as e:
                    logger.error(f"Folder cleaning error for user {user_id}: {e}")
        
        result_text = (
            f"✅ **Folder tozalash tugallandi!**\n\n"
            f"👥 Tozalangan foydalanuvchilar: {cleaned_users}\n"
            f"🗑 Olib tashlangan yaroqsiz ID'lar: {total_removed}\n\n"
            f"📁 Endi barcha folderlar faqat yaroqli guruhlarni o'z ichiga oladi."
        )
        
        back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📊 Statistika", callback_data="admin_stats"),
             InlineKeyboardButton(text="🔙 Admin Panel", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(result_text, reply_markup=back_keyboard)
        await callback.answer("✅ Folderlar tozalandi!")
        
    except Exception as e:
        logger.error(f"Clean folders error: {e}")
        await callback.answer("❌ Tozalashda xatolik!", show_alert=True)

# Simple demo scheduler
async def demo_scheduler(user_id, message_text):
    """Demo scheduler function"""
    try:
        count = 0
        while user_id in active_tasks:
            count += 1
            try:
                await bot.send_message(
                    user_id,
                    f"🤖 **Demo xabar #{count}:**\n\n{message_text}\n\n"
                    f"⏰ Vaqt: {datetime.now().strftime('%H:%M:%S')}"
                )
                await asyncio.sleep(30)  # 30 seconds interval
            except Exception as e:
                logger.error(f"Scheduler error: {e}")
                break
    except asyncio.CancelledError:
        pass
    finally:
        if user_id in active_tasks:
            del active_tasks[user_id]

@dp.callback_query(F.data == "create_folder_force")
async def create_folder_force_callback(callback: CallbackQuery, state: FSMContext):
    """Force create folder with only valid groups"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    
    try:
        data = await state.get_data()
        folder_name = data.get('folder_name')
        valid_groups = data.get('valid_groups', [])
        
        if not folder_name or not valid_groups:
            await callback.answer("❌ Ma'lumotlar topilmadi!", show_alert=True)
            return
        
        # Create folder with only valid groups
        if create_folder(user_id, folder_name, valid_groups):
            success_text = (
                f"✅ **Folder yaratildi!**\n\n"
                f"📁 Nom: {folder_name}\n"
                f"👥 Yaroqli guruhlar: {len(valid_groups)} ta\n\n"
                f"📤 Endi bu folderga xabar yuborishingiz mumkin!"
            )
            
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📂 Folderlar", callback_data="folders"),
                 InlineKeyboardButton(text="📱 Bosh menyu", callback_data="main_menu")]
            ])
            
            await callback.message.edit_text(success_text, reply_markup=keyboard)
            await state.clear()
            await callback.answer("✅ Folder yaratildi!")
        else:
            await callback.answer("❌ Folder yaratishda xatolik!", show_alert=True)
        
    except Exception as e:
        logger.error(f"Force create folder error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.message(UserStates.creating_folder)
async def handle_folder_name(message: Message, state: FSMContext):
    """Handle folder name input"""
    if not message.text or not message.from_user:
        return
        
    user_id = message.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await message.answer("❌ Ruxsat yo'q!")
        await state.clear()
        return
    
    folder_name = message.text.strip()
    
    if len(folder_name) < 2:
        await message.answer("❌ Folder nomi juda qisqa! Kamida 2 ta harf kiriting.")
        return
    
    if len(folder_name) > 50:
        await message.answer("❌ Folder nomi juda uzun! Maksimal 50 ta harf.")
        return
    
    # Check if folder name already exists
    folders = load_folders(user_id)
    for folder_data in folders.values():
        if folder_data.get('name', '').lower() == folder_name.lower():
            await message.answer("❌ Bu nom allaqachon mavjud! Boshqa nom tanlang.")
            return
    
    try:
        # Get user's groups for selection
        session_string = user_data.get("session_string")
        if not session_string:
            await message.answer("❌ Sessiya topilmadi! /start buyrug'ini qaytadan yuboring.")
            await state.clear()
            return
        
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        from telethon.tl.types import Channel, Chat, User
        
        client = TelegramClient(StringSession(session_string), API_ID, API_HASH)
        await client.connect()
        
        dialogs = await client.get_dialogs()
        available_groups = []
        
        for dialog in dialogs:
            entity = dialog.entity
            # Only include actual groups and supergroups, strictly exclude users and broadcast channels
            if isinstance(entity, Chat):
                # Regular groups (Chat type)
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'group'
                })
                logger.debug(f"Added regular group: {entity.title} (ID: {entity.id})")
            elif isinstance(entity, Channel) and not entity.broadcast and getattr(entity, 'megagroup', False):
                # Supergroups (Channel type but with megagroup=True and broadcast=False)
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'supergroup'
                })
                logger.debug(f"Added supergroup: {entity.title} (ID: {entity.id})")
            else:
                # Skip users, broadcast channels, and other types
                entity_type = "User" if isinstance(entity, User) else "Channel" if isinstance(entity, Channel) else "Other"
                logger.debug(f"Skipped entity: {getattr(entity, 'title', getattr(entity, 'first_name', 'Unknown'))} (Type: {entity_type}, ID: {entity.id})")
        
        await client.disconnect()
        
        if not available_groups:
            await message.answer(
                "❌ Ma'lumotlar topilmadi!\n\n"
                "Siz hech qanday guruhga a'zo emassiz yoki barcha guruhlar yaroqsiz.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=f"🔙 Orqaga", callback_data="folders")]
                ])
            )
            await state.clear()
            return
        
        # Show group selection
        select_text = (
            f"✅ Folder nomi qabul qilindi!\n\n"
            f"📁 Nom: {folder_name}\n"
            f"✅ Tanlangan: 0 ta guruh\n\n"
            f"👥 Guruhlarni tanlang:\n"
            f"📊 Jami: {len(available_groups)} ta yaroqli guruh mavjud"
        )
        
        # Create group selection keyboard with checkmarks
        keyboard_buttons = []
        for group in available_groups:
            emoji = "💬" if group['type'] == 'group' else "👥"
            group_title = group['title'][:20] if len(group['title']) > 20 else group['title']
            if len(group['title']) > 20:
                group_title += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"⬜ {emoji} {group_title}",
                    callback_data=f"select_for_folder_{group['id']}"
                )
            ])
        
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha guruhlar", callback_data="select_all_for_folder"),
             InlineKeyboardButton(text="❌ Hech qaysi", callback_data="deselect_all_for_folder")],
            [InlineKeyboardButton(text=f"📁 Folder yaratish (0 guruh)", callback_data="create_folder_confirm"),
             InlineKeyboardButton(text=f"🚫 {t(user_id, 'cancel')}", callback_data="folders")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await state.update_data(
            folder_name=folder_name,
            available_groups=available_groups,
            selected_groups=[]
        )
        await state.set_state(UserStates.selecting_groups_for_folder)
        
        await message.answer(select_text, reply_markup=keyboard)
        
    except Exception as e:
        logger.error(f"Handle folder name error: {e}")
        await message.answer(
            f"❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="folders")]
            ])
        )
        await state.clear()

# Enhanced group selection callbacks for folder creation
@dp.callback_query(F.data.startswith("select_for_folder_"))
async def select_for_folder_callback(callback: CallbackQuery, state: FSMContext):
    """Handle group selection for folder creation with visual feedback"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        group_id = int(callback.data.split("_")[3])
        data = await state.get_data()
        selected_groups = data.get('selected_groups', [])
        available_groups = data.get('available_groups', [])
        folder_name = data.get('folder_name', '')
        
        if group_id in selected_groups:
            selected_groups.remove(group_id)
            action = "olib tashlandi"
        else:
            selected_groups.append(group_id)
            action = "tanlandi"
        
        await state.update_data(selected_groups=selected_groups)
        
        # Update the display with checkmarks
        select_text = (
            f"✅ **Folder nomi qabul qilindi!**\n\n"
            f"📁 Nom: {folder_name}\n"
            f"✅ Tanlangan: {len(selected_groups)} ta guruh\n\n"
            f"👥 **Guruhlarni tanlang:**\n"
            f"📊 Jami: {len(available_groups)} ta guruh mavjud"
        )
        
        # Create group selection keyboard with checkmarks
        keyboard_buttons = []
        for group in available_groups:
            emoji = "💬" if group['type'] == 'group' else "👥"
            check_mark = "✅ " if group['id'] in selected_groups else "⬜ "
            
            group_title = group['title'][:20] if len(group['title']) > 20 else group['title']
            if len(group['title']) > 20:
                group_title += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"{check_mark}{emoji} {group_title}",
                    callback_data=f"select_for_folder_{group['id']}"
                )
            ])
        
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha guruhlar", callback_data="select_all_for_folder"),
             InlineKeyboardButton(text="❌ Hech qaysi", callback_data="deselect_all_for_folder")],
            [InlineKeyboardButton(text=f"📁 Folder yaratish ({len(selected_groups)} guruh)", callback_data="create_folder_confirm"),
             InlineKeyboardButton(text=f"🚫 Bekor qilish", callback_data="folders")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(select_text, reply_markup=keyboard)
        await callback.answer(f"✅ Guruh {action}")
        
    except Exception as e:
        logger.error(f"Select for folder error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "deselect_all_for_folder")
async def deselect_all_for_folder_callback(callback: CallbackQuery, state: FSMContext):
    """Deselect all groups for folder creation"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        await state.update_data(selected_groups=[])
        
        # Refresh the display
        data = await state.get_data()
        folder_name = data.get('folder_name', '')
        available_groups = data.get('available_groups', [])
        
        select_text = (
            f"✅ **Folder nomi qabul qilindi!**\n\n"
            f"📁 Nom: {folder_name}\n"
            f"✅ Tanlangan: 0 ta guruh\n\n"
            f"👥 **Guruhlarni tanlang:**\n"
            f"📊 Jami: {len(available_groups)} ta guruh mavjud"
        )
        
        keyboard_buttons = []
        for group in available_groups:
            emoji = "💬" if group['type'] == 'group' else "👥"
            group_title = group['title'][:20] if len(group['title']) > 20 else group['title']
            if len(group['title']) > 20:
                group_title += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"⬜ {emoji} {group_title}",
                    callback_data=f"select_for_folder_{group['id']}"
                )
            ])
        
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha guruhlar", callback_data="select_all_for_folder"),
             InlineKeyboardButton(text="❌ Hech qaysi", callback_data="deselect_all_for_folder")],
            [InlineKeyboardButton(text=f"📁 Folder yaratish (0 guruh)", callback_data="create_folder_confirm"),
             InlineKeyboardButton(text=f"🚫 Bekor qilish", callback_data="folders")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(select_text, reply_markup=keyboard)
        await callback.answer("❌ Barcha tanlovlar bekor qilindi")
        
    except Exception as e:
        logger.error(f"Deselect all for folder error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "select_all_for_folder")
async def select_all_for_folder_callback(callback: CallbackQuery, state: FSMContext):
    """Select all groups for folder creation"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        data = await state.get_data()
        available_groups = data.get('available_groups', [])
        all_group_ids = [group['id'] for group in available_groups]
        
        await state.update_data(selected_groups=all_group_ids)
        await callback.answer(f"✅ Barcha {len(all_group_ids)} ta guruh tanlandi!")
        
    except Exception as e:
        logger.error(f"Select all for folder error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "create_folder_confirm")
async def create_folder_confirm_callback(callback: CallbackQuery, state: FSMContext):
    """Confirm folder creation with group validation"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    try:
        data = await state.get_data()
        folder_name = data.get('folder_name')
        selected_groups = data.get('selected_groups', [])
        
        if not folder_name:
            await callback.answer("❌ Folder nomi topilmadi!", show_alert=True)
            return
        
        if not selected_groups:
            await callback.answer("❌ Hech qanday guruh tanlanmagan!", show_alert=True)
            return
        
        # Validate group IDs before creating folder
        session_string = user_data.get("session_string")
        if session_string:
            valid_groups = await validate_group_ids(session_string, selected_groups)
            if len(valid_groups) != len(selected_groups):
                invalid_count = len(selected_groups) - len(valid_groups)
                await callback.message.edit_text(
                    f"⚠️ **Ba'zi guruhlar yaroqsiz!**\n\n"
                    f"📝 Jami tanlangan: {len(selected_groups)}\n"
                    f"✅ Yaroqli: {len(valid_groups)}\n"
                    f"❌ Yaroqsiz: {invalid_count}\n\n"
                    f"Yaroqli guruhlar bilan davom etasizmi?",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text="✅ Ha, davom eting", callback_data="create_folder_force"),
                         InlineKeyboardButton(text="❌ Bekor qilish", callback_data="folders")]
                    ])
                )
                await state.update_data(valid_groups=valid_groups)
                return
            selected_groups = valid_groups
        
        # Create folder
        if create_folder(user_id, folder_name, selected_groups):
            success_text = (
                f"✅ **Folder yaratildi!**\n\n"
                f"📁 Nom: {folder_name}\n"
                f"👥 Guruhlar: {len(selected_groups)} ta\n\n"
                f"📤 Endi bu folderga xabar yuborishingiz mumkin!"
            )
            
            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📂 Folderlar", callback_data="folders"),
                 InlineKeyboardButton(text="📱 Bosh menyu", callback_data="main_menu")]
            ])
            
            await callback.message.edit_text(success_text, reply_markup=keyboard)
            await state.clear()
            await callback.answer("✅ Folder yaratildi!")
        else:
            await callback.answer("❌ Folder yaratishda xatolik!", show_alert=True)
        
    except Exception as e:
        logger.error(f"Create folder confirm error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)
@dp.message(UserStates.typing_message)
async def handle_post_message(message: Message, state: FSMContext):
    """Handle post message input with folder support"""
    if not message.text or not message.from_user:
        return
        
    user_id = message.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await message.answer("❌ Ruxsat yo'q!")
        await state.clear()
        return
    
    post_content = message.text.strip()
    
    if len(post_content) < 5:
        await message.answer("❌ Xabar juda qisqa! Kamida 5 ta belgi kiriting.")
        return
    
    if len(post_content) > 4000:
        await message.answer("❌ Xabar juda uzun! Maksimal 4000 ta belgi.")
        return
    
    # Get state data to check context
    data = await state.get_data()
    is_scheduling = data.get('is_scheduling', False)
    send_to_folder = data.get('send_to_folder')
    folder_groups = data.get('folder_groups', [])
    
    # Save message content
    await state.update_data(post_content=post_content)
    
    # Handle folder sending
    if send_to_folder and folder_groups:
        try:
            session_string = user_data.get("session_string")
            
            # Get folder info
            folders = load_folders(user_id)
            folder_data = folders.get(send_to_folder, {})
            folder_name = folder_data.get('name', 'Nomsiz')
            
            # Use the standardized send_message_to_groups function
            progress_message = await message.answer(
                f"📤 **Folderga yuborilmoqda...**\n\n"
                f"📁 Folder: {folder_name}\n"
                f"📝 Matn: {post_content[:50]}{'...' if len(post_content) > 50 else ''}\n"
                f"👥 Guruhlar: {len(folder_groups)} ta\n\n"
                f"⏳ Iltimos kuting..."
            )
            
            # Use the improved helper function
            await send_message_to_groups(
                user_id, user_data, post_content, folder_groups, 
                progress_message, state, f"📁 {folder_name}"
            )
            
            return
            
        except Exception as e:
            logger.error(f"Send to folder error: {e}")
            await message.answer(
                f"❌ **Xatolik yuz berdi!**\n\n"
                f"Sabab: {str(e)[:100]}",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="main_menu")]
                ])
            )
            await state.clear()
            return
    
    # Handle scheduling
    if is_scheduling:
        # Check if target is already selected
        schedule_target = data.get('schedule_target')
        schedule_groups = data.get('schedule_groups', [])
        schedule_target_name = data.get('schedule_target_name')
        
        if schedule_target and schedule_groups:
            # Target already selected, show interval selection
            interval_keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="⏱ 1 daqiqa", callback_data="interval_1"),
                 InlineKeyboardButton(text="⏱ 5 daqiqa", callback_data="interval_5")],
                [InlineKeyboardButton(text="⏱ 10 daqiqa", callback_data="interval_10"),
                 InlineKeyboardButton(text="⏱ 30 daqiqa", callback_data="interval_30")],
                [InlineKeyboardButton(text="⏱ 1 soat", callback_data="interval_60"),
                 InlineKeyboardButton(text="⏱ 3 soat", callback_data="interval_180")],
                [InlineKeyboardButton(text=f"🔙 {t(user_id, 'cancel')}", callback_data="main_menu")]
            ])
            
            preview_text = post_content[:100] + "..." if len(post_content) > 100 else post_content
            
            interval_text = (
                f"✅ **Xabar qabul qilindi!**\n\n"
                f"📝 **Xabar matni:**\n{preview_text}\n\n"
                f"🎯 **Manzil:** {schedule_target_name}\n"
                f"👥 **Guruhlar:** {len(schedule_groups)} ta\n\n"
                f"⏰ **Yuborish intervalini tanlang:**\n"
                f"ℹ️ Xabar aynan yozgan ko'rinishda yuboriladi"
            )
            
            await message.answer(interval_text, reply_markup=interval_keyboard)
            return
        else:
            # No target selected, redirect to target selection
            await message.answer(
                f"⚠️ **Manzil tanlanmagan!**\n\n"
                f"Rejalashtirish uchun avval manzilni tanlang.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔙 Manzil tanlash", callback_data="schedule")]
                ])
            )
            return
    
    # Regular posting - show posting options
    session_string = user_data.get("session_string")
    if not session_string:
        await message.answer("❌ Sessiya topilmadi! /start buyrug'ini qaytadan yuboring.")
        await state.clear()
        return
    
    try:
        # Get folders and groups
        folders = load_folders(user_id)
        
        client = TelegramClient(StringSession(session_string), API_ID, API_HASH)
        await client.connect()
        dialogs = await client.get_dialogs()
        await client.disconnect()
        
        # Filter groups and channels with proper validation
        available_groups = []
        for dialog in dialogs:
            entity = dialog.entity
            # Only include actual groups and supergroups, strictly exclude users and broadcast channels
            if isinstance(entity, Chat):
                # Regular groups (Chat type)
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'group'
                })
            elif isinstance(entity, Channel) and not entity.broadcast and getattr(entity, 'megagroup', False):
                # Supergroups (Channel type but with megagroup=True and broadcast=False)
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'supergroup'
                })
        
        if not available_groups and not folders:
            await message.answer(
                "❌ **Guruh va folder topilmadi!**\n\n"
                "Siz hech qanday guruhga a'zo emassiz va folderlar ham yo'q.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="main_menu")]
                ])
            )
            await state.clear()
            return
        
        # Show posting options
        preview_text = post_content[:100] + "..." if len(post_content) > 100 else post_content
        
        options_text = (
            f"✅ **Xabar qabul qilindi!**\n\n"
            f"📝 **Xabar matni:**\n{preview_text}\n\n"
            f"🎯 **Yuborish variantini tanlang:**"
        )
        
        keyboard_buttons = []
        
        # Add folder options
        if folders:
            folder_count = len(folders)
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"📂 Folderlar ({folder_count} ta)", 
                    callback_data="show_folders_for_send"
                )
            ])
        
        # Add individual group selection option
        if available_groups:
            group_count = len(available_groups)
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"👥 Guruh tanlash ({group_count} ta)", 
                    callback_data="show_groups_for_send"
                )
            ])
        
        # Add quick send to all groups option
        if available_groups:
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"⚡ Barcha guruhlarga ({len(available_groups)} ta)", 
                    callback_data="send_to_all_groups"
                )
            ])
        
        keyboard_buttons.append([
            InlineKeyboardButton(text=f"🚫 {t(user_id, 'cancel')}", callback_data="main_menu")
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        # Save data for next steps
        await state.update_data(available_groups=available_groups)
        
        await message.answer(options_text, reply_markup=keyboard)
        
    except Exception as e:
        logger.error(f"Handle post message error: {e}")
        await message.answer(
            f"❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="main_menu")]
            ])
        )
        await state.clear()

# Enhanced posting callbacks
@dp.callback_query(F.data == "show_folders_for_send")
async def show_folders_for_send_callback(callback: CallbackQuery, state: FSMContext):
    """Show folders for message sending"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    folders = load_folders(user_id)
    
    if not folders:
        await callback.answer("❌ Folder topilmadi!", show_alert=True)
        return
    
    try:
        folder_text = (
            f"📂 **Folder tanlang:**\n\n"
            f"📊 Jami: {len(folders)} ta folder mavjud"
        )
        
        keyboard_buttons = []
        for folder_id, folder_data in folders.items():
            folder_name = folder_data.get('name', 'Nomsiz')
            group_count = len(folder_data.get('groups', []))
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"📁 {folder_name} ({group_count} guruh)",
                    callback_data=f"send_to_folder_direct_{folder_id}"
                )
            ])
        
        keyboard_buttons.append([
            InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="back_to_post_options")
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(folder_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Show folders for send error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("send_to_folder_direct_"))
async def send_to_folder_direct_callback(callback: CallbackQuery, state: FSMContext):
    """Send message directly to folder"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        folder_id = callback.data.split("_")[4]
        folders = load_folders(user_id)
        folder_data = folders.get(folder_id, {})
        
        if not folder_data:
            await callback.answer("❌ Folder topilmadi!", show_alert=True)
            return
        
        folder_groups = folder_data.get('groups', [])
        if not folder_groups:
            await callback.answer("❌ Folderda guruh yo'q!", show_alert=True)
            return
        
        # Get message content
        data = await state.get_data()
        post_content = data.get('post_content')
        
        if not post_content:
            await callback.answer("❌ Xabar matni topilmadi!", show_alert=True)
            return
        
        # Send to folder
        await send_message_to_groups(
            user_id, user_data, post_content, folder_groups, 
            callback.message, state, folder_data.get('name', 'Folder')
        )
        
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Send to folder direct error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "show_groups_for_send")
async def show_groups_for_send_callback(callback: CallbackQuery, state: FSMContext):
    """Show individual groups for selection with checkmarks"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    
    try:
        data = await state.get_data()
        available_groups = data.get('available_groups', [])
        selected_groups = data.get('selected_groups', [])
        
        if not available_groups:
            await callback.answer("❌ Guruh topilmadi!", show_alert=True)
            return
        
        group_text = (
            f"👥 **Guruhlarni tanlang:**\n\n"
            f"📊 Jami: {len(available_groups)} ta guruh mavjud\n"
            f"✅ Tanlangan: {len(selected_groups)} ta\n\n"
            f"ℹ️ Bir nechta guruh tanlashingiz mumkin"
        )
        
        # Create group selection keyboard with checkmarks
        keyboard_buttons = []
        
        # Show all groups with selection status
        for group in available_groups:
            emoji = "💬" if group['type'] == 'group' else "👥"
            check_mark = "✅ " if group['id'] in selected_groups else "⬜ "
            
            group_title = group['title'][:22] if len(group['title']) > 22 else group['title']
            if len(group['title']) > 22:
                group_title += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"{check_mark}{emoji} {group_title}",
                    callback_data=f"toggle_group_{group['id']}"
                )
            ])
        
        # Add control buttons
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha guruhlar", callback_data="select_all_groups"),
             InlineKeyboardButton(text="❌ Hech qaysi", callback_data="deselect_all_groups")],
            [InlineKeyboardButton(text="📤 Tanlanganlarga yuborish", callback_data="send_to_selected")],
            [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="back_to_post_options")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(group_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Show groups for send error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("toggle_group_"))
async def toggle_group_callback(callback: CallbackQuery, state: FSMContext):
    """Toggle individual group selection"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        group_id = int(callback.data.split("_")[2])
        data = await state.get_data()
        selected_groups = data.get('selected_groups', [])
        available_groups = data.get('available_groups', [])
        
        if group_id in selected_groups:
            selected_groups.remove(group_id)
            action = "olib tashlandi"
        else:
            selected_groups.append(group_id)
            action = "tanlandi"
        
        await state.update_data(selected_groups=selected_groups)
        
        # Update the display
        user_id = callback.from_user.id
        group_text = (
            f"👥 **Guruhlarni tanlang:**\n\n"
            f"📊 Jami: {len(available_groups)} ta guruh mavjud\n"
            f"✅ Tanlangan: {len(selected_groups)} ta\n\n"
            f"ℹ️ Bir nechta guruh tanlashingiz mumkin"
        )
        
        # Recreate keyboard with updated selection
        keyboard_buttons = []
        for group in available_groups:
            emoji = "💬" if group['type'] == 'group' else "👥"
            check_mark = "✅ " if group['id'] in selected_groups else "⬜ "
            
            group_title = group['title'][:22] if len(group['title']) > 22 else group['title']
            if len(group['title']) > 22:
                group_title += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"{check_mark}{emoji} {group_title}",
                    callback_data=f"toggle_group_{group['id']}"
                )
            ])
        
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha guruhlar", callback_data="select_all_groups"),
             InlineKeyboardButton(text="❌ Hech qaysi", callback_data="deselect_all_groups")],
            [InlineKeyboardButton(text="📤 Tanlanganlarga yuborish", callback_data="send_to_selected")],
            [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="back_to_post_options")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(group_text, reply_markup=keyboard)
        await callback.answer(f"✅ Guruh {action}")
        
    except Exception as e:
        logger.error(f"Toggle group error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "deselect_all_groups")
async def deselect_all_groups_callback(callback: CallbackQuery, state: FSMContext):
    """Deselect all groups"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        await state.update_data(selected_groups=[])
        
        # Refresh the display
        await show_groups_for_send_callback(callback, state)
        await callback.answer("❌ Barcha tanlovlar bekor qilindi")
        
    except Exception as e:
        logger.error(f"Deselect all groups error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "send_to_all_groups")
async def send_to_all_groups_callback(callback: CallbackQuery, state: FSMContext):
    """Send message to all groups"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        data = await state.get_data()
        available_groups = data.get('available_groups', [])
        post_content = data.get('post_content')
        
        if not available_groups:
            await callback.answer("❌ Guruh topilmadi!", show_alert=True)
            return
        
        if not post_content:
            await callback.answer("❌ Xabar matni topilmadi!", show_alert=True)
            return
        
        all_group_ids = [group['id'] for group in available_groups]
        
        # Send to all groups
        await send_message_to_groups(
            user_id, user_data, post_content, all_group_ids, 
            callback.message, state, "Barcha guruhlar"
        )
        
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Send to all groups error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "back_to_post_options")
async def back_to_post_options_callback(callback: CallbackQuery, state: FSMContext):
    """Go back to post options"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    
    try:
        data = await state.get_data()
        post_content = data.get('post_content', '')
        available_groups = data.get('available_groups', [])
        folders = load_folders(user_id)
        
        preview_text = post_content[:100] + "..." if len(post_content) > 100 else post_content
        
        options_text = (
            f"📝 **Xabar matni:**\n{preview_text}\n\n"
            f"🎯 **Yuborish variantini tanlang:**"
        )
        
        keyboard_buttons = []
        
        # Add folder options
        if folders:
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"📂 Folderlar ({len(folders)} ta)", 
                    callback_data="show_folders_for_send"
                )
            ])
        
        # Add individual group selection option
        if available_groups:
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"👥 Guruh tanlash ({len(available_groups)} ta)", 
                    callback_data="show_groups_for_send"
                )
            ])
        
        # Add quick send to all groups option
        if available_groups:
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"⚡ Barcha guruhlarga ({len(available_groups)} ta)", 
                    callback_data="send_to_all_groups"
                )
            ])
        
        keyboard_buttons.append([
            InlineKeyboardButton(text=f"🚫 {t(user_id, 'cancel')}", callback_data="main_menu")
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(options_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Back to post options error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

# Helper function for sending messages
async def send_message_to_groups(user_id: int, user_data: dict, post_content: str, 
                                group_ids: list, message, state: FSMContext, target_name: str = "Guruhlar"):
    """Helper function to send message to multiple groups from user's account"""
    try:
        session_string = user_data.get("session_string")
        
        # Create and validate session
        client, error_msg = await create_and_validate_session(session_string)
        if not client:
            await message.edit_text(error_msg)
            await state.clear()
            return
        
        # Show progress
        progress_text = (
            f"📤 **Yuborilmoqda...**\n\n"
            f"🎯 Manzil: {target_name}\n"
            f"📝 Matn: {post_content[:50]}{'...' if len(post_content) > 50 else ''}\n"
            f"👥 Guruhlar: {len(group_ids)} ta\n\n"
            f"⏳ Iltimos kuting..."
        )
        
        await message.edit_text(progress_text)
        
        sent_count = 0
        failed_count = 0
        failed_groups = []
        network_retry_count = 0
        max_network_retries = 3
        
        # Get group details for better error reporting
        try:
            dialogs = await client.get_dialogs()
            group_names = {}
            for dialog in dialogs:
                if hasattr(dialog.entity, 'id'):
                    group_names[dialog.entity.id] = getattr(dialog.entity, 'title', f'Guruh {dialog.entity.id}')
        except Exception as e:
            logger.warning(f"Could not fetch group names: {e}")
            group_names = {}
        
        for i, group_id in enumerate(group_ids, 1):
            try:
                # Ensure client is connected
                if not await ensure_client_connected(client):
                    failed_count += 1
                    group_name = group_names.get(group_id, f"Guruh {group_id}")
                    failed_groups.append(f"{group_name} (sessiya yaroqsiz)")
                    continue
                
                group_name = group_names.get(group_id, f"Guruh {group_id}")
                
                # Send message with comprehensive error handling
                success, error_description, wait_time = await send_single_message_safe(
                    client, group_id, post_content, group_name
                )
                
                if success:
                    sent_count += 1
                    logger.debug(f"Message sent successfully to {group_name} ({i}/{len(group_ids)})")
                else:
                    failed_count += 1
                    failed_groups.append(error_description)
                    
                    # Handle network errors with retry
                    if error_description and "tarmoq xatolik" in error_description and network_retry_count < max_network_retries:
                        network_retry_count += 1
                        logger.info(f"Network error, retrying connection... (attempt {network_retry_count})")
                        try:
                            if client:
                                await client.disconnect()
                            await asyncio.sleep(3)
                            client, error_msg = await create_and_validate_session(session_string or "")
                            if client:
                                # Retry the message
                                success_retry, _, _ = await send_single_message_safe(
                                    client, group_id, post_content, group_name
                                )
                                if success_retry:
                                    sent_count += 1
                                    failed_count -= 1
                                    failed_groups.pop()  # Remove the error from list
                                    logger.info(f"Retry successful for {group_name}")
                        except Exception as retry_error:
                            logger.error(f"Retry failed for {group_name}: {retry_error}")
                    
                    # Handle flood wait
                    elif wait_time and wait_time > 0:
                        if wait_time < 60:  # Only wait for short flood limits
                            logger.info(f"Waiting {wait_time}s for flood limit...")
                            await asyncio.sleep(wait_time)
                
                # 5 second delay between groups (except for last group)
                if i < len(group_ids):
                    await asyncio.sleep(5)
                
                # Update progress every 3 messages
                if sent_count % 3 == 0 and sent_count > 0:
                    try:
                        progress_update = (
                            f"📤 **Yuborilmoqda...**\n\n"
                            f"🎯 Manzil: {target_name}\n"
                            f"✅ Yuborildi: {sent_count}/{len(group_ids)}\n"
                            f"❌ Xatolik: {failed_count}\n\n"
                            f"⏳ Davom etmoqda..."
                        )
                        await message.edit_text(progress_update, parse_mode="Markdown")
                    except:
                        pass  # Ignore edit errors during progress updates
                
            except Exception as e:
                failed_count += 1
                group_name = group_names.get(group_id, f"Guruh {group_id}")
                failed_groups.append(f"{group_name} (kutilmagan xatolik: {str(e)[:20]})")
                logger.error(f"Unexpected error sending to group {group_id}: {e}")
        
        if client:
            await client.disconnect()
        
        # Show detailed results
        if sent_count > 0:
            success_rate = (sent_count / len(group_ids)) * 100
            
            if success_rate >= 80:
                status_emoji = "✅"
                status_text = "Muvaffaqiyatli"
            elif success_rate >= 50:
                status_emoji = "⚠️"
                status_text = "Qisman muvaffaqiyatli"
            else:
                status_emoji = "❌"
                status_text = "Ko'p xatoliklar"
            
            result_text = (
                f"{status_emoji} **Yuborish tugallandi!**\n\n"
                f"🎯 **Manzil:** {target_name}\n"
                f"✅ **Muvaffaqiyatli:** {sent_count} ta guruh\n"
                f"❌ **Xatolik:** {failed_count} ta guruh\n"
                f"📊 **Muvaffaqiyat:** {success_rate:.1f}%\n\n"
            )
            
            if failed_groups and len(failed_groups) <= 5:
                result_text += "❌ **Xatoliklar:**\n"
                for failed in failed_groups[:5]:
                    result_text += f"• {failed}\n"
                if len(failed_groups) > 5:
                    result_text += f"• va yana {len(failed_groups) - 5} ta...\n"
            elif failed_count > 0:
                result_text += f"❌ {failed_count} ta guruhda xatolik."
        else:
            result_text = (
                f"❌ **Yuborish amalga oshmadi!**\n\n"
                f"🎯 **Manzil:** {target_name}\n"
                f"❌ Barcha {len(group_ids)} ta guruhda xatolik yuz berdi.\n\n"
                f"📝 **Asosiy sabablar:**\n"
                f"• Guruhda yozish taqiqlangan\n"
                f"• Flood limit\n"
                f"• Guruh mavjud emas\n"
                f"• Sessiya muammosi\n\n"
                f"💡 **Tavsiya:** Guruh adminlari bilan bog'laning yoki qaytadan /start yuboring."
            )
        
        await message.edit_text(
            result_text,
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📱 Bosh menyu", callback_data="main_menu")]
            ])
        )
        
        await state.clear()
        
    except Exception as e:
        logger.error(f"Send message to groups error: {e}")
        error_msg = str(e)
        
        if "PHONE_NUMBER_INVALID" in error_msg:
            error_text = "❌ **Telefon raqam yaroqsiz!** Qaytadan /start yuboring."
        elif "SESSION_PASSWORD_NEEDED" in error_msg:
            error_text = "❌ **2FA parol kerak!** Qaytadan autentifikatsiya qiling."
        elif "AUTH_KEY_UNREGISTERED" in error_msg:
            error_text = "❌ **Sessiya yaroqsiz!** Qaytadan /start yuboring."
        else:
            error_text = f"❌ **Xatolik yuz berdi!**\n\nSabab: {error_msg[:100]}"
        
        await message.edit_text(
            error_text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📱 Bosh menyu", callback_data="main_menu")]
            ])
        )
        await state.clear()

@dp.callback_query(F.data.startswith("select_group_"))
async def select_group_callback(callback: CallbackQuery, state: FSMContext):
    """Handle individual group selection"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        group_id = int(callback.data.split("_")[2])
        data = await state.get_data()
        selected_groups = data.get('selected_groups', [])
        
        if group_id in selected_groups:
            selected_groups.remove(group_id)
            await callback.answer("❌ Guruh olib tashlandi")
        else:
            selected_groups.append(group_id)
            await callback.answer("✅ Guruh tanlandi")
        
        await state.update_data(selected_groups=selected_groups)
        
    except Exception as e:
        logger.error(f"Select group error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "select_all_groups")
async def select_all_groups_callback(callback: CallbackQuery, state: FSMContext):
    """Select all available groups"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        data = await state.get_data()
        available_groups = data.get('available_groups', [])
        all_group_ids = [group['id'] for group in available_groups]
        
        await state.update_data(selected_groups=all_group_ids)
        await callback.answer(f"✅ Barcha {len(all_group_ids)} ta guruh tanlandi!")
        
    except Exception as e:
        logger.error(f"Select all groups error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "send_to_selected")
async def send_to_selected_callback(callback: CallbackQuery, state: FSMContext):
    """Send message to selected groups"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        data = await state.get_data()
        post_content = data.get('post_content')
        selected_groups = data.get('selected_groups', [])
        
        if not post_content:
            await callback.answer("❌ Xabar matni topilmadi!", show_alert=True)
            return
        
        if not selected_groups:
            await callback.answer("❌ Hech qanday guruh tanlanmagan!", show_alert=True)
            return
        
        # Use the standardized send_message_to_groups function
        await send_message_to_groups(
            user_id, user_data, post_content, selected_groups, 
            callback.message, state, f"Tanlangan guruhlar ({len(selected_groups)} ta)"
        )
        
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Send to selected error: {e}")
        await callback.message.edit_text(
            f"❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)[:100]}",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔙 Bosh menyu", callback_data="main_menu")]
            ])
        )
        await state.clear()
        await callback.answer()

@dp.callback_query(F.data.startswith("interval_"))
async def interval_selection_callback(callback: CallbackQuery, state: FSMContext):
    """Handle interval selection for scheduling with target support"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    if user_id in active_tasks:
        await callback.answer("⚠️ Allaqachon rejalashtirish faol!", show_alert=True)
        return
    
    try:
        # Extract interval minutes
        interval_minutes = int(callback.data.split("_")[1])
        
        # Get message content and target data
        data = await state.get_data()
        post_content = data.get('post_content')
        schedule_target = data.get('schedule_target')
        schedule_groups = data.get('schedule_groups', [])
        schedule_target_name = data.get('schedule_target_name', 'Guruhlar')
        
        if not post_content:
            await callback.answer("❌ Xabar matni topilmadi!", show_alert=True)
            return
        
        if not schedule_groups:
            await callback.answer("❌ Manzil guruhlar topilmadi!", show_alert=True)
            return
        
        # Get user's session
        session_string = user_data.get("session_string")
        if not session_string:
            await callback.answer("❌ Sessiya topilmadi!", show_alert=True)
            return
        
        # Prepare target data for scheduler
        target_data = {
            'name': schedule_target_name,
            'groups': schedule_groups,
            'type': schedule_target
        }
        
        # Start the scheduling task with new parameters
        task = asyncio.create_task(
            schedule_message_sender(user_id, post_content, interval_minutes, session_string, target_data)
        )
        active_tasks[user_id] = task
        
        # Show confirmation
        interval_text = {
            1: "1 daqiqa",
            5: "5 daqiqa", 
            10: "10 daqiqa",
            30: "30 daqiqa",
            60: "1 soat",
            180: "3 soat"
        }.get(interval_minutes, f"{interval_minutes} daqiqa")
        
        preview_content = post_content[:80] + "..." if len(post_content) > 80 else post_content
        
        success_text = (
            f"✅ **Rejalashtirish boshlandi!**\n\n"
            f"📝 **Xabar:** {preview_content}\n\n"
            f"🎯 **Manzil:** {schedule_target_name}\n"
            f"👥 **Guruhlar:** {len(schedule_groups)} ta\n"
            f"⏰ **Interval:** {interval_text}\n"
            f"⏳ **Guruhlar orasida:** 5 soniya kutish\n\n"
            f"⚠️ **Xabar aynan yozgan ko'rinishda yuboriladi**\n\n"
            f"⏹ To'xtatish uchun '⏹ To'xtatish' tugmasini bosing."
        )
        
        stop_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏹ To'xtatish", callback_data="stop")],
            [InlineKeyboardButton(text="📱 Bosh menyu", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(success_text, reply_markup=stop_keyboard, parse_mode="Markdown")
        await state.clear()
        await callback.answer(f"✅ {interval_text} intervalda rejalashtirish boshlandi!")
        
    except Exception as e:
        logger.error(f"Interval selection error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

async def schedule_message_sender(user_id: int, message_content: str, interval_minutes: int, session_string: str, target_data: dict):
    """Background task for sending scheduled messages to selected targets"""
    count = 0
    target_name = target_data.get('name', 'Guruhlar')
    target_groups = target_data.get('groups', [])
    client = None
    network_retry_count = 0
    max_network_retries = 3
    
    try:
        # Initial session validation
        client, error_msg = await create_and_validate_session(session_string)
        if not client:
            try:
                await bot.send_message(
                    user_id,
                    f"❌ Rejalashtirish to'xtatildi\n\n{error_msg}"
                )
            except:
                pass
            return
        
        logger.info(f"Scheduler started for user {user_id} with {len(target_groups)} groups")
        
        while user_id in active_tasks:
            count += 1
            
            # Check if task was cancelled
            if user_id not in active_tasks:
                break
            
            sent_count = 0
            failed_count = 0
            failed_groups = []
            
            logger.info(f"Starting iteration #{count} for user {user_id}")
            
            # Get group names for better error reporting
            try:
                if await ensure_client_connected(client):
                    dialogs = await client.get_dialogs()
                    group_names = {}
                    for dialog in dialogs:
                        if hasattr(dialog.entity, 'id'):
                            group_names[dialog.entity.id] = getattr(dialog.entity, 'title', f'Guruh {dialog.entity.id}')
                else:
                    # Session is invalid, try to recreate
                    await client.disconnect()
                    client, error_msg = await create_and_validate_session(session_string)
                    if not client:
                        break
                    group_names = {}
            except Exception as e:
                logger.warning(f"Could not fetch group names: {e}")
                group_names = {}
            
            # Send to all target groups
            for i, group_id in enumerate(target_groups, 1):
                try:
                    # Check cancellation before each message
                    if user_id not in active_tasks:
                        break
                    
                    # Ensure client is still connected
                    if not await ensure_client_connected(client):
                        failed_count += 1
                        group_name = group_names.get(group_id, f"ID {group_id}")
                        failed_groups.append(f"{group_name} (sessiya yaroqsiz)")
                        continue
                    
                    group_name = group_names.get(group_id, f"ID {group_id}")
                    
                    # Send message with comprehensive error handling
                    success, error_description, wait_time = await send_single_message_safe(
                        client, group_id, message_content, group_name
                    )
                    
                    if success:
                        sent_count += 1
                        logger.debug(f"Message sent to {group_name} ({i}/{len(target_groups)})")
                    else:
                        failed_count += 1
                        failed_groups.append(error_description)
                        
                        # Handle network errors with retry
                        if "tarmoq xatolik" in error_description and network_retry_count < max_network_retries:
                            network_retry_count += 1
                            logger.info(f"Network error, retrying... (attempt {network_retry_count})")
                            try:
                                await client.disconnect()
                                await asyncio.sleep(3)
                                client, retry_error_msg = await create_and_validate_session(session_string)
                                if client:
                                    # Retry the message
                                    success_retry, _, _ = await send_single_message_safe(
                                        client, group_id, message_content, group_name
                                    )
                                    if success_retry:
                                        logger.info(f"Message sent successfully to group {group_id} after retry")
                                        return True, None, None
                            except Exception as e:
                                logger.error(f"Failed to retry sending to group {group_id}: {e}")

                        # Handle flood wait
                        elif wait_time > 0 and wait_time < 120:  # Only wait for reasonable flood limits
                            logger.info(f"Waiting {wait_time}s for flood limit...")
                            await asyncio.sleep(wait_time)

                    # 5 second delay between groups
                    if i < len(target_groups):
                        await asyncio.sleep(5)

                except Exception as e:
                    failed_count += 1
                    group_name = group_names.get(group_id, f"ID {group_id}")
                    failed_groups.append(f"{group_name} (kutilmagan xatolik)")
                    logger.error(f"Unexpected error sending to {group_id}: {e}")
            
            # Check if task was cancelled during sending
            if user_id not in active_tasks:
                break
            
            # Calculate success rate and prepare notification
            total_groups = len(target_groups)
            success_rate = (sent_count / total_groups) * 100 if total_groups > 0 else 0
            
            if success_rate >= 80:
                status_emoji = "✅"
                status_text = "Muvaffaqiyatli"
            elif success_rate >= 50:
                status_emoji = "⚠️" 
                status_text = "Qisman muvaffaqiyatli"
            else:
                status_emoji = "❌"
                status_text = "Xatoliklar ko'p"
            
            # Send notification to user
            try:
                notification_text = (
                    f"{status_emoji} Rejalashtirish #{count} - {status_text}\n\n"
                    f"🎯 Manzil: {target_name}\n"
                    f"✅ Yuborildi: {sent_count}/{total_groups} ({success_rate:.1f}%)\n"
                    f"❌ Xatolik: {failed_count}\n"
                    f"⏰ Keyingi: {interval_minutes} daqiqadan so'ng\n\n"
                    f"⏹ To'xtatish: '⏹ To'xtatish' tugmasi"
                )
                
                # Add failed groups info if any (limit to 3 for readability)
                if failed_groups and len(failed_groups) <= 3:
                    notification_text += "\n\n❌ Xatoliklar:\n"
                    for failed in failed_groups[:3]:
                        notification_text += f"• {failed}\n"
                elif failed_count > 0:
                    notification_text += f"\n\n❌ {failed_count} ta guruhda xatolik"
                
                await bot.send_message(user_id, notification_text)
                
            except Exception as e:
                logger.error(f"Notification error for user {user_id}: {e}")
                # Continue even if notification fails
            
            # Wait for next interval with cancellation checks
            logger.info(f"Waiting {interval_minutes} minutes for next iteration...")
            
            remaining_time = interval_minutes * 60  # Convert to seconds
            check_interval = 10  # Check every 10 seconds
            
            while remaining_time > 0 and user_id in active_tasks:
                sleep_time = min(check_interval, remaining_time)
                await asyncio.sleep(sleep_time)
                remaining_time -= sleep_time
                
    except asyncio.CancelledError:
        # Task was cancelled
        try:
            await bot.send_message(
                user_id,
                f"⏹ Rejalashtirish to'xtatildi\n\n"
                f"🎯 Manzil: {target_name}\n"
                f"✅ Jami yuborilgan: {count} marta\n\n"
                f"✅ Barcha faol vazifalar bekor qilindi."
            )
        except Exception as e:
            logger.error(f"Cancellation notification error: {e}")
    except Exception as e:
        logger.error(f"Scheduler error: {e}")
        try:
            error_type = "Sessiya muammosi" if "session" in str(e).lower() or "auth" in str(e).lower() else "Tarmoq muammosi"
            await bot.send_message(
                user_id,
                f"❌ Rejalashtirish xatolik bilan to'xtadi\n\n"
                f"🎯 Manzil: {target_name}\n"
                f"📊 Bajarilgan: {count} marta\n"
                f"❌ Sabab: {error_type}\n\n"
                f"💡 Tavsiya: Qaytadan /start buyrug'ini yuboring."
            )
        except Exception as notify_error:
            logger.error(f"Error notification failed: {notify_error}")
    finally:
        # Ensure cleanup
        if client is not None:
            try:
                await client.disconnect()
            except:
                pass
        # Clean up active tasks
        if user_id in active_tasks:
            del active_tasks[user_id]
        logger.info(f"Scheduler cleanup completed for user {user_id}")

@dp.callback_query(F.data == "profile")
async def profile_callback(callback: CallbackQuery):
    """Show user profile"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    profile_text = (
        f"👤 **Profil ma'lumotlari:**\n\n"
        f"📞 Telefon: {user_data.get('phone', 'Nomalum')}\n"
        f"👨 Ism: {user_data.get('full_name', 'Nomalum')}\n"
        f"🆔 Username: @{user_data.get('username', 'yoq')}\n"
        f"📅 Qo'shilgan: {user_data.get('created_at', '')}\n"
        f"⚙️ Status: {user_data.get('status', '')}"
    )
    
    back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="main_menu")]
    ])
    
    try:
        await callback.message.edit_text(profile_text, reply_markup=back_keyboard)
        await callback.answer()
    except Exception as e:
        logger.error(f"Profile callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "groups")
async def groups_callback(callback: CallbackQuery):
    """Show user groups"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    # Get user's session to fetch real groups
    session_string = user_data.get("session_string")
    if not session_string:
        await callback.answer("❌ Sessiya topilmadi! Qaytadan /start yuboring.", show_alert=True)
        return
    
    try:
        # Create client with user's session
        client, error_msg = await create_and_validate_session(session_string)
        if not client:
            await callback.answer(f"❌ {error_msg}", show_alert=True)
            return
        
        # Get user's dialogs (chats and channels)
        dialogs = await client.get_dialogs()
        
        # Filter groups and channels
        groups = []
        channels = []
        
        for dialog in dialogs:
            entity = dialog.entity
            if isinstance(entity, Chat):  # Regular group
                groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'group',
                    'members': getattr(entity, 'participants_count', 'N/A')
                })
            elif isinstance(entity, Channel):
                if entity.broadcast:  # Broadcast channel
                    channels.append({
                        'id': entity.id,
                        'title': entity.title,
                        'type': 'channel',
                        'members': getattr(entity, 'participants_count', 'N/A')
                    })
                else:  # Supergroup (non-broadcast channel)
                    groups.append({
                        'id': entity.id,
                        'title': entity.title,
                        'type': 'supergroup',
                        'members': getattr(entity, 'participants_count', 'N/A')
                    })
        
        await client.disconnect()
        
        # Format the response
        if not groups and not channels:
            groups_text = "👥 **Sizning guruh va kanallaringiz:**\n\n🚫 Hech qanday guruh yoki kanal topilmadi."
        else:
            groups_text = "👥 **Sizning guruh va kanallaringiz:**\n\n"
            
            if groups:
                groups_text += "💬 **Guruhlar:**\n"
                for i, group in enumerate(groups[:10], 1):  # Limit to 10
                    emoji = "💬" if group['type'] == 'group' else "👥"
                    groups_text += f"{emoji} {i}. {group['title']}\n"
                groups_text += "\n"
            
            if channels:
                groups_text += "📢 **Kanallar:**\n"
                for i, channel in enumerate(channels[:10], 1):  # Limit to 10
                    groups_text += f"📢 {i}. {channel['title']}\n"
                groups_text += "\n"
            
            groups_text += f"📊 Jami: {len(groups)} guruh, {len(channels)} kanal"
        
        # Create keyboard with options
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📨 Post yuborish", callback_data="post_to_groups")],
            [InlineKeyboardButton(text="🔄 Yangilash", callback_data="groups"),
             InlineKeyboardButton(text="🔙 Orqaga", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(groups_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Groups callback error: {e}")
        error_text = (
            "❌ **Xatolik yuz berdi!**\n\n"
            f"Sabab: {str(e)}\n\n"
            "Iltimos, qaytadan /start yuboring."
        )
        
        back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(error_text, reply_markup=back_keyboard)
        await callback.answer()

@dp.callback_query(F.data == "post")
async def post_callback(callback: CallbackQuery, state: FSMContext):
    """Handle post sending"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    post_text = (
        "📨 **Post yuborish:**\n\n"
        "📝 Yubormoqchi bo'lgan xabaringizni yozing:\n\n"
        "ℹ️ Xabar yozganingizdan so'ng, guruhlarni tanlash imkoniyati beriladi."
    )
    
    back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Bekor qilish", callback_data="main_menu")]
    ])
    
    try:
        await callback.message.edit_text(post_text, reply_markup=back_keyboard)
        await state.set_state(UserStates.typing_message)
        await callback.answer()
    except Exception as e:
        logger.error(f"Post callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "post_to_groups")
async def post_to_groups_callback(callback: CallbackQuery, state: FSMContext):
    """Start posting to groups"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    post_text = (
        "📨 **Guruhlarga post yuborish:**\n\n"
        "📝 Yubormoqchi bo'lgan xabaringizni yozing:\n\n"
        "ℹ️ Xabar yozganingizdan so'ng, guruhlarni tanlash imkoniyati beriladi."
    )
    
    back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="groups")]
    ])
    
    try:
        await callback.message.edit_text(post_text, reply_markup=back_keyboard)
        await state.set_state(UserStates.typing_message)
        await callback.answer()
    except Exception as e:
        logger.error(f"Post to groups callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "schedule")
async def schedule_callback(callback: CallbackQuery, state: FSMContext):
    """Start message scheduling with target selection"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    if user_id in active_tasks:
        await callback.answer("⚠️ Allaqachon rejalashtirish faol!", show_alert=True)
        return
    
    # Check if user has groups and folders
    session_string = user_data.get("session_string")
    if not session_string:
        await callback.answer("❌ Sessiya topilmadi!", show_alert=True)
        return
    
    try:
        # Get user's groups with better filtering
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        from telethon.tl.types import Channel, Chat, User
        
        client = TelegramClient(StringSession(session_string), API_ID, API_HASH)
        await client.connect()
        dialogs = await client.get_dialogs()
        await client.disconnect()
        
        available_groups = []
        for dialog in dialogs:
            entity = dialog.entity
            
            # Skip users entirely - they're not valid targets
            if isinstance(entity, User):
                continue
                
            # Include all Chat types (regular groups)
            if isinstance(entity, Chat):
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'group'
                })
            # Include non-broadcast Channels (supergroups)
            elif isinstance(entity, Channel) and not entity.broadcast:
                # This includes all supergroups, regardless of megagroup flag
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'supergroup'
                })
            # Skip broadcast channels and other entity types
        
        folders = load_folders(user_id)
        
        if not available_groups and not folders:
            await callback.answer("❌ Guruh va folder topilmadi!", show_alert=True)
            return
        
        schedule_text = (
            f"⏱ **Xabar rejalashtirish:**\n\n"
            f"📨 Avtomatik xabar yuborish tizimi\n"
            f"⏰ Tanlangan intervalda takrorlanadi\n"
            f"👥 Tanlangan guruh/folderlarga yuboriladi\n\n"
            f"🎯 **Manzilni tanlang:**"
        )
        
        keyboard_buttons = []
        
        # Add folder options if available
        if folders:
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"📂 Folderlar ({len(folders)} ta)", 
                    callback_data="schedule_select_folders"
                )
            ])
        
        # Add group selection option if available
        if available_groups:
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"👥 Guruhlar ({len(available_groups)} ta)", 
                    callback_data="schedule_select_groups"
                )
            ])
        
        # Add all groups option if available
        if available_groups:
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"⚡ Barcha guruhlarga ({len(available_groups)} ta)", 
                    callback_data="schedule_all_groups"
                )
            ])
        
        keyboard_buttons.append([
            InlineKeyboardButton(text="🔙 Bekor qilish", callback_data="main_menu")
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        # Save available data for next steps
        await state.update_data(
            available_groups=available_groups,
            folders=folders,
            is_scheduling=True
        )
        
        await callback.message.edit_text(schedule_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Schedule callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

# Scheduling target selection callbacks
@dp.callback_query(F.data == "schedule_select_folders")
async def schedule_select_folders_callback(callback: CallbackQuery, state: FSMContext):
    """Show folders for scheduling selection"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    data = await state.get_data()
    folders = data.get('folders', {})
    
    if not folders:
        await callback.answer("❌ Folder topilmadi!", show_alert=True)
        return
    
    try:
        folder_text = (
            f"📂 **Rejalashtirish uchun folder tanlang:**\n\n"
            f"📊 Jami: {len(folders)} ta folder mavjud"
        )
        
        keyboard_buttons = []
        for folder_id, folder_data in folders.items():
            folder_name = folder_data.get('name', 'Nomsiz')
            group_count = len(folder_data.get('groups', []))
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"📁 {folder_name} ({group_count} guruh)",
                    callback_data=f"schedule_folder_{folder_id}"
                )
            ])
        
        keyboard_buttons.append([
            InlineKeyboardButton(text="🔙 Orqaga", callback_data="schedule")
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(folder_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Schedule select folders error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("schedule_folder_"))
async def schedule_folder_callback(callback: CallbackQuery, state: FSMContext):
    """Handle folder selection for scheduling"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    
    try:
        folder_id = callback.data.split("_")[2]
        data = await state.get_data()
        folders = data.get('folders', {})
        folder_data = folders.get(folder_id, {})
        
        if not folder_data:
            await callback.answer("❌ Folder topilmadi!", show_alert=True)
            return
        
        folder_name = folder_data.get('name', 'Nomsiz')
        folder_groups = folder_data.get('groups', [])
        
        if not folder_groups:
            await callback.answer("❌ Folderda guruh yo'q!", show_alert=True)
            return
        
        # Set scheduling target
        await state.update_data(
            schedule_target="folder",
            schedule_target_id=folder_id,
            schedule_target_name=folder_name,
            schedule_groups=folder_groups
        )
        
        schedule_text = (
            f"⏱ **Rejalashtirish manzili tanlandi:**\n\n"
            f"📁 Folder: {folder_name}\n"
            f"👥 Guruhlar: {len(folder_groups)} ta\n\n"
            f"📝 Rejalashtirmoqchi bo'lgan xabaringizni yozing:\n\n"
            f"⚠️ Xabar aynan siz yozgan ko'rinishda yuboriladi."
        )
        
        back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="schedule_select_folders")]
        ])
        
        await callback.message.edit_text(schedule_text, reply_markup=back_keyboard)
        await state.set_state(UserStates.typing_message)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Schedule folder callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "schedule_select_groups")
async def schedule_select_groups_callback(callback: CallbackQuery, state: FSMContext):
    """Show groups for scheduling selection"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    data = await state.get_data()
    available_groups = data.get('available_groups', [])
    
    if not available_groups:
        await callback.answer("❌ Guruh topilmadi!", show_alert=True)
        return
    
    try:
        group_text = (
            f"👥 **Rejalashtirish uchun guruhlarni tanlang:**\n\n"
            f"📊 Jami: {len(available_groups)} ta guruh mavjud\n"
            f"✅ Tanlangan: 0 ta\n\n"
            f"ℹ️ Bir nechta guruh tanlashingiz mumkin"
        )
        
        # Create group selection keyboard with checkmarks
        keyboard_buttons = []
        for group in available_groups:
            emoji = "💬" if group['type'] == 'group' else "👥"
            group_title = group['title'][:22] if len(group['title']) > 22 else group['title']
            if len(group['title']) > 22:
                group_title += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"⬜ {emoji} {group_title}",
                    callback_data=f"schedule_toggle_{group['id']}"
                )
            ])
        
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha guruhlar", callback_data="schedule_select_all"),
             InlineKeyboardButton(text="❌ Hech qaysi", callback_data="schedule_deselect_all")],
            [InlineKeyboardButton(text="✅ Tanlash tugallandi", callback_data="schedule_groups_confirm")],
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="schedule")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        # Initialize selected groups for scheduling
        await state.update_data(
            schedule_selected_groups=[],
            schedule_target="groups"
        )
        
        await callback.message.edit_text(group_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Schedule select groups error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "schedule_all_groups")
async def schedule_all_groups_callback(callback: CallbackQuery, state: FSMContext):
    """Select all groups for scheduling"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    data = await state.get_data()
    available_groups = data.get('available_groups', [])
    
    if not available_groups:
        await callback.answer("❌ Guruh topilmadi!", show_alert=True)
        return
    
    try:
        all_group_ids = [group['id'] for group in available_groups]
        
        # Set scheduling target to all groups
        await state.update_data(
            schedule_target="all_groups",
            schedule_target_name="Barcha guruhlar",
            schedule_groups=all_group_ids
        )
        
        schedule_text = (
            f"⏱ **Rejalashtirish manzili tanlandi:**\n\n"
            f"⚡ Manzil: Barcha guruhlar\n"
            f"👥 Guruhlar: {len(all_group_ids)} ta\n\n"
            f"📝 Rejalashtirmoqchi bo'lgan xabaringizni yozing:\n\n"
            f"⚠️ Xabar aynan siz yozgan ko'rinishda yuboriladi."
        )
        
        back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="schedule")]
        ])
        
        await callback.message.edit_text(schedule_text, reply_markup=back_keyboard)
        await state.set_state(UserStates.typing_message)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Schedule all groups error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "stop")
async def stop_callback(callback: CallbackQuery):
    """Stop message scheduling"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    
    if user_id in active_tasks:
        try:
            # Cancel the task
            task = active_tasks[user_id]
            task.cancel()
            
            # Wait a moment for cleanup
            await asyncio.sleep(0.5)
            
            # Remove from active tasks
            if user_id in active_tasks:
                del active_tasks[user_id]
            
            # Update UI
            await callback.message.edit_text(
                "⏹ Rejalashtirish to'xtatildi!\n\n"
                "✅ Barcha faol vazifalar bekor qilindi.",
                reply_markup=get_user_menu(user_id)
            )

            await callback.answer("✅ To'xtatildi!")
            
        except Exception as e:
            logger.error(f"Stop callback error: {e}")
            # Force cleanup
            if user_id in active_tasks:
                del active_tasks[user_id]
            await callback.answer("✅ To'xtatildi!")
    else:
        await callback.answer("⚠️ Faol rejalashtirish topilmadi!", show_alert=True)

@dp.callback_query(F.data == "status")
async def status_callback(callback: CallbackQuery):
    """Show user status"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    is_active = user_id in active_tasks
    
    status_text = (
        f"ℹ️ **Hozirgi holat:**\n\n"
        f"🔄 Rejalashtirish: {'Faol' if is_active else 'Nofaol'}\n"
        f"👤 Foydalanuvchi ID: {user_id}\n"
        f"⚙️ Status: {get_user_status(user_id)}"
    )
    
    back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Orqaga", callback_data="main_menu")]
    ])
    
    try:
        await callback.message.edit_text(status_text, reply_markup=back_keyboard)
        await callback.answer()
    except Exception as e:
        logger.error(f"Status callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

# Admin user management callbacks
@dp.callback_query(F.data == "manage_users")
async def manage_users_callback(callback: CallbackQuery):
    """Show all users for management"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        users = load_users()
        
        if not users:
            await callback.message.edit_text(
                "📄 **Foydalanuvchilar ro'yxati:**\n\n"
                "🚫 Hech qanday foydalanuvchi topilmadi.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔙 Admin Panel", callback_data="main_menu")]
                ])
            )
            return
        
        # Group users by status
        approved_users = []
        pending_users = []
        rejected_users = []
        
        for user_id, user_data in users.items():
            status = user_data.get('status', 'unknown')
            user_info = {
                'id': int(user_id),
                'name': user_data.get('full_name', 'Nomalum'),
                'username': user_data.get('username', ''),
                'phone': user_data.get('phone', ''),
                'created_at': user_data.get('created_at', '')
            }
            
            if status == 'approved':
                approved_users.append(user_info)
            elif status == 'pending':
                pending_users.append(user_info)
            elif status in ['rejected', 'blocked']:
                rejected_users.append(user_info)
        
        # Create user list text
        users_text = "📄 **Foydalanuvchilar ro'yxati:**\n\n"
        
        if approved_users:
            users_text += "✅ **Tasdiqlangan foydalanuvchilar:**\n"
            for user in approved_users[:5]:  # Show first 5
                admin_mark = "👨‍💼" if is_admin(user['id']) else "👤"
                users_text += f"{admin_mark} {user['name']} (@{user['username'] or 'username_yoq'})\n"
            if len(approved_users) > 5:
                users_text += f"... va yana {len(approved_users) - 5} ta\n"
            users_text += "\n"
        
        if pending_users:
            users_text += "⏳ **Kutayotgan foydalanuvchilar:**\n"
            for user in pending_users[:3]:  # Show first 3
                users_text += f"👤 {user['name']} (@{user['username'] or 'username_yoq'})\n"
            if len(pending_users) > 3:
                users_text += f"... va yana {len(pending_users) - 3} ta\n"
            users_text += "\n"
        
        if rejected_users:
            users_text += "❌ **Rad etilgan/Bloklangan:**\n"
            for user in rejected_users[:3]:  # Show first 3
                users_text += f"🚫 {user['name']} (@{user['username'] or 'username_yoq'})\n"
            if len(rejected_users) > 3:
                users_text += f"... va yana {len(rejected_users) - 3} ta\n"
            users_text += "\n"
        
        users_text += f"📊 **Jami:** {len(users)} ta foydalanuvchi"
        
        # Create management keyboard
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🚫 Foydalanuvchi o'chirish", callback_data="remove_user")],
            [InlineKeyboardButton(text="🔄 Yangilash", callback_data="manage_users"),
             InlineKeyboardButton(text="🔙 Admin Panel", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(users_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Manage users callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "remove_user")
async def remove_user_callback(callback: CallbackQuery, state: FSMContext):
    """Show users for removal"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        users = load_users()
        admins = load_admins()
        
        # Filter out current admin and get removable users
        removable_users = []
        for user_id, user_data in users.items():
            uid = int(user_id)
            # Don't allow removing current admin or other admins
            if uid != callback.from_user.id and uid not in admins:
                removable_users.append({
                    'id': uid,
                    'name': user_data.get('full_name', 'Nomalum'),
                    'username': user_data.get('username', ''),
                    'status': user_data.get('status', 'unknown')
                })
        
        if not removable_users:
            await callback.message.edit_text(
                "🚫 **Foydalanuvchi o'chirish:**\n\n"
                "❌ O'chirish mumkin bo'lgan foydalanuvchi topilmadi.\n\n"
                "💡 Adminlarni o'chirish mumkin emas.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="🔙 Orqaga", callback_data="manage_users")]
                ])
            )
            return
        
        # Show users for removal (first 10)
        remove_text = "🚫 **Foydalanuvchi o'chirish:**\n\n"
        remove_text += "⚠️ O'chirmoqchi bo'lgan foydalanuvchini tanlang:\n\n"
        
        keyboard_buttons = []
        for user in removable_users[:10]:  # Show first 10
            status_emoji = {
                'approved': '✅',
                'pending': '⏳',
                'rejected': '❌',
                'blocked': '🚫'
            }.get(user['status'], '❓')
            
            user_display = f"{status_emoji} {user['name'][:15]}"
            if len(user['name']) > 15:
                user_display += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=user_display,
                    callback_data=f"confirm_remove_{user['id']}"
                )
            ])
        
        if len(removable_users) > 10:
            remove_text += f"📝 Ko'rsatilgan: 10/{len(removable_users)} ta\n\n"
        
        keyboard_buttons.append([
            InlineKeyboardButton(text="🔙 Orqaga", callback_data="manage_users")
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(remove_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Remove user callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("confirm_remove_"))
async def confirm_remove_user_callback(callback: CallbackQuery):
    """Confirm user removal"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        user_id = int(callback.data.split("_")[2])
        users = load_users()
        
        if str(user_id) not in users:
            await callback.answer("❌ Foydalanuvchi topilmadi!", show_alert=True)
            return
        
        # Don't allow removing admins
        if is_admin(user_id):
            await callback.answer("❌ Adminni o'chirish mumkin emas!", show_alert=True)
            return
        
        user_data = users[str(user_id)]
        user_name = user_data.get('full_name', 'Nomalum')
        user_username = user_data.get('username', 'username_yoq')
        
        confirm_text = (
            f"⚠️ **Foydalanuvchini o'chirish tasdiqi:**\n\n"
            f"👤 **Ism:** {user_name}\n"
            f"🆔 **Username:** @{user_username}\n"
            f"🔢 **ID:** {user_id}\n\n"
            f"❗ Bu amalni qaytarib bo'lmaydi!\n"
            f"❗ Foydalanuvchining barcha ma'lumotlari o'chadi!"
        )
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🗑 Ha, o'chirish", callback_data=f"delete_user_{user_id}"),
             InlineKeyboardButton(text="🚫 Yo'q, bekor qilish", callback_data="remove_user")]
        ])
        
        await callback.message.edit_text(confirm_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Confirm remove user callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("delete_user_"))
async def delete_user_callback(callback: CallbackQuery):
    """Actually delete the user"""
    if not callback.from_user or not callback.message:
        return
        
    if not is_admin(callback.from_user.id):
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        user_id = int(callback.data.split("_")[2])
        users = load_users()
        
        if str(user_id) not in users:
            await callback.answer("❌ Foydalanuvchi topilmadi!", show_alert=True)
            return
        
        # Don't allow removing admins
        if is_admin(user_id):
            await callback.answer("❌ Adminni o'chirish mumkin emas!", show_alert=True)
            return
        
        user_data = users[str(user_id)]
        user_name = user_data.get('full_name', 'Nomalum')
        
        # Remove user from users.json
        del users[str(user_id)]
        save_users(users)
        
        # Stop any active tasks for this user
        if user_id in active_tasks:
            active_tasks[user_id].cancel()
            del active_tasks[user_id]
        
        # Notify the deleted user
        try:
            await bot.send_message(
                user_id,
                "❌ **Hisobingiz o'chirildi**\n\n"
                "Admin tomonidan hisobingiz tizimdan o'chirildi.\n"
                "Agar bu xato deb hisoblasangiz, admin bilan bog'laning."
            )
        except Exception:
            pass  # Ignore if user blocked bot or deleted account
        
        success_text = (
            f"✅ **Foydalanuvchi o'chirildi!**\n\n"
            f"👤 **O'chirilgan:** {user_name}\n"
            f"🔢 **ID:** {user_id}\n\n"
            f"👨‍💼 **Admin:** {callback.from_user.full_name}\n"
            f"🕐 **Vaqt:** {datetime.now().strftime('%H:%M:%S')}"
        )
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📄 Foydalanuvchilar", callback_data="manage_users"),
             InlineKeyboardButton(text="🔙 Admin Panel", callback_data="main_menu")]
        ])
        
        await callback.message.edit_text(success_text, reply_markup=keyboard)
        await callback.answer("✅ Foydalanuvchi o'chirildi!")
        
        # Log the action
        logger.info(f"User {user_id} ({user_name}) deleted by admin {callback.from_user.id}")
        
    except Exception as e:
        logger.error(f"Delete user callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

# Folder management callbacks
@dp.callback_query(F.data == "folders")
async def folders_callback(callback: CallbackQuery):
    """Show folders management menu"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        folders = load_folders(user_id)
        
        if not folders:
            folders_text = (
                f"📂 **{t(user_id, 'folders')}:**\n\n"
                f"🚫 Hech qanday folder yaratilmagan.\n\n"
                f"📁 Yangi folder yaratish uchun tugmani bosing."
            )
        else:
            folders_text = f"📂 **{t(user_id, 'folders')}:**\n\n"
            for folder_id, folder_data in folders.items():
                folder_name = folder_data.get('name', 'Nomsiz')
                group_count = len(folder_data.get('groups', []))
                folders_text += f"📁 {folder_name} ({group_count} guruh)\n"
            folders_text += f"\n📊 Jami: {len(folders)} ta folder"
        
        # Create folder management keyboard
        keyboard_buttons = []
        
        # Show existing folders (first 5)
        for folder_id, folder_data in list(folders.items())[:5]:
            folder_name = folder_data.get('name', 'Nomsiz')
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"📁 {folder_name[:20]}{'...' if len(folder_name) > 20 else ''}",
                    callback_data=f"folder_manage_{folder_id}"
                )
            ])
        
        # Add management buttons
        keyboard_buttons.extend([
            [InlineKeyboardButton(text=f"➕ {t(user_id, 'create_folder')}", callback_data="folder_create")],
            [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="main_menu")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(folders_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Folders callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "folder_create")
async def folder_create_callback(callback: CallbackQuery, state: FSMContext):
    """Start folder creation process"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    create_text = (
        f"📁 **{t(user_id, 'create_folder')}:**\n\n"
        f"📝 Folder nomini yozing:\n\n"
        f"ℹ️ Nom qisqa va tushunarli bo'lishi kerak."
    )
    
    back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="folders")]
    ])
    
    try:
        await callback.message.edit_text(create_text, reply_markup=back_keyboard)
        await state.set_state(UserStates.creating_folder)
        await callback.answer()
    except Exception as e:
        logger.error(f"Folder create callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("folder_manage_"))
async def folder_manage_callback(callback: CallbackQuery):
    """Manage specific folder"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        folder_id = callback.data.split("_")[2]
        folders = load_folders(user_id)
        folder_data = folders.get(folder_id, {})
        
        if not folder_data:
            await callback.answer("❌ Folder topilmadi!", show_alert=True)
            return
        
        folder_name = folder_data.get('name', 'Nomsiz')
        groups = folder_data.get('groups', [])
        
        manage_text = (
            f"📁 **{folder_name}**\n\n"
            f"👥 Guruhlar soni: {len(groups)}\n"
            f"📅 Yaratilgan: {folder_data.get('created_at', '')[:10]}\n\n"
            f"🛠 Nima qilmoqchisiz?"
        )
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📤 Bu folderga yuborish", callback_data=f"send_to_folder_{folder_id}")],
            [InlineKeyboardButton(text="➕ Guruh qo'shish", callback_data=f"folder_add_groups_{folder_id}"),
             InlineKeyboardButton(text="➖ Guruh o'chirish", callback_data=f"folder_remove_groups_{folder_id}")],
            [InlineKeyboardButton(text="📝 Nom o'zgartirish", callback_data=f"folder_rename_{folder_id}"),
             InlineKeyboardButton(text="🗑 Folder o'chirish", callback_data=f"folder_delete_{folder_id}")],
            [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="folders")]
        ])
        
        await callback.message.edit_text(manage_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Folder manage callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("send_to_folder_"))
async def send_to_folder_callback(callback: CallbackQuery, state: FSMContext):
    """Start sending message to folder"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        folder_id = callback.data.split("_")[3]
        folders = load_folders(user_id)
        folder_data = folders.get(folder_id, {})
        
        if not folder_data:
            await callback.answer("❌ Folder topilmadi!", show_alert=True)
            return
        
        folder_name = folder_data.get('name', 'Nomsiz')
        groups = folder_data.get('groups', [])
        
        if not groups:
            await callback.answer("❌ Folderda guruh yo'q!", show_alert=True)
            return
        
        send_text = (
            f"📤 **Folderga yuborish:**\n\n"
            f"📁 Folder: {folder_name}\n"
            f"👥 Guruhlar: {len(groups)} ta\n\n"
            f"📝 Yubormoqchi bo'lgan xabaringizni yozing:"
        )
        
        back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data=f"folder_manage_{folder_id}")]
        ])
        
        await callback.message.edit_text(send_text, reply_markup=back_keyboard)
        await state.set_state(UserStates.typing_message)
        await state.update_data(send_to_folder=folder_id, folder_groups=groups)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Send to folder callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data.startswith("folder_add_groups_"))
async def folder_add_groups_callback(callback: CallbackQuery, state: FSMContext):
    """Add groups to folder"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    users = load_users()
    user_data = users.get(str(user_id), {})
    
    if user_data.get("status") != "approved":
        await callback.answer("❌ Ruxsat yo'q!", show_alert=True)
        return
    
    try:
        folder_id = callback.data.split("_")[3]
        
        # Get user's groups
        session_string = user_data.get("session_string")
        if not session_string:
            await callback.answer("❌ Sessiya topilmadi!", show_alert=True)
            return
        
        from telethon import TelegramClient
        from telethon.sessions import StringSession
        from telethon.tl.types import Channel, Chat, User
        
        client = TelegramClient(StringSession(session_string), API_ID, API_HASH)
        await client.connect()
        
        dialogs = await client.get_dialogs()
        available_groups = []
        
        for dialog in dialogs:
            entity = dialog.entity
            # Only include actual groups and supergroups, strictly exclude users and broadcast channels
            if isinstance(entity, Chat):
                # Regular groups (Chat type)
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'group'
                })
                logger.debug(f"Added regular group: {entity.title} (ID: {entity.id})")
            elif isinstance(entity, Channel) and not entity.broadcast and getattr(entity, 'megagroup', False):
                # Supergroups (Channel type but with megagroup=True and broadcast=False)
                available_groups.append({
                    'id': entity.id,
                    'title': entity.title,
                    'type': 'supergroup'
                })
                logger.debug(f"Added supergroup: {entity.title} (ID: {entity.id})")
            else:
                # Skip users, broadcast channels, and other types
                entity_type = "User" if isinstance(entity, User) else "Channel" if isinstance(entity, Channel) else "Other"
                logger.debug(f"Skipped entity: {getattr(entity, 'title', getattr(entity, 'first_name', 'Unknown'))} (Type: {entity_type}, ID: {entity.id})")
        
        await client.disconnect()
        
        if not available_groups:
            await callback.answer("❌ Guruh topilmadi!", show_alert=True)
            return
        
        # Get current folder groups to exclude
        folders = load_folders(user_id)
        current_groups = set(folders.get(folder_id, {}).get('groups', []))
        
        # Filter out already added groups
        new_groups = [g for g in available_groups if g['id'] not in current_groups]
        
        if not new_groups:
            await callback.answer("📝 Barcha guruhlar allaqachon qo'shilgan!", show_alert=True)
            return
        
        add_text = (
            f"➕ **Guruh qo'shish:**\n\n"
            f"📁 Folder: {folders.get(folder_id, {}).get('name', 'Nomsiz')}\n"
            f"👥 Qo'shish mumkin: {len(new_groups)} ta guruh\n\n"
            f"📋 Qo'shmoqchi bo'lgan guruhlarni tanlang:"
        )
        
        # Create selection keyboard
        keyboard_buttons = []
        for group in new_groups[:8]:  # Limit to 8 groups
            emoji = "💬" if group['type'] == 'group' else "👥"
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"{emoji} {group['title'][:25]}{'...' if len(group['title']) > 25 else ''}",
                    callback_data=f"add_group_to_folder_{folder_id}_{group['id']}"
                )
            ])
        
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha yangi guruhlar", callback_data=f"add_all_to_folder_{folder_id}")],
            [InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data=f"folder_manage_{folder_id}")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(add_text, reply_markup=keyboard)
        await state.update_data(available_new_groups=new_groups, current_folder_id=folder_id)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Folder add groups callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "select_language")
async def select_language_callback(callback: CallbackQuery):
    """Show language selection menu"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    current_lang = get_user_language(user_id)
    
    lang_names = {
        'uz_latin': "O'zbek (Lotin)",
        'uz_cyrillic': "Ўзбек (Крил)", 
        'russian': "Русский"
    }
    
    current_name = lang_names.get(current_lang, current_lang)
    
    try:
        lang_text = (
            f"🌐 **Til tanlash / Language Selection**\n\n"
            f"✅ Joriy til / Current: {current_name}\n\n"
            f"🔄 Yangi til tanlang / Choose new language:"
        )
        
        # Create language keyboard with current selection indicator
        keyboard_buttons = []
        for lang_code, lang_name in lang_names.items():
            if lang_code == current_lang:
                button_text = f"✅ {lang_name}"
            else:
                button_text = f"⬜ {lang_name}"
            
            keyboard_buttons.append([
                InlineKeyboardButton(text=button_text, callback_data=f"lang_{lang_code}")
            ])
        
        keyboard_buttons.append([
            InlineKeyboardButton(text=f"🔙 {t(user_id, 'back')}", callback_data="main_menu")
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(lang_text, reply_markup=keyboard)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Select language callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

# Language selection callbacks
@dp.callback_query(F.data.startswith("lang_"))
async def language_selection_callback(callback: CallbackQuery, state: FSMContext):
    """Handle language selection"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    language = callback.data.split("_", 1)[1]  # Get everything after 'lang_'
    
    if language in LANGUAGES:
        set_user_language(user_id, language)
        
        lang_names = {
            'uz_latin': "O'zbek (Lotin)",
            'uz_cyrillic': "Ўзбек (Крил)", 
            'russian': "Русский"
        }
        
        selected_name = lang_names.get(language, language)
        
        # Check user status
        user_status = get_user_status(user_id)
        
        try:
            if user_status == "new":
                # Show phone input for new users
                phone_text = (
                    f"✅ **Til tanlandi:** {selected_name}\n\n"
                    f"{t(user_id, 'welcome')}\n\n"
                    f"{t(user_id, 'phone_example')}\n\n"
                    f"{t(user_id, 'admin_approval')}"
                )
                
                await callback.message.edit_text(phone_text)
                await state.set_state(AuthStates.waiting_phone)
                
            elif user_status == "approved":
                # For approved users, just update language and show menu
                if is_admin(user_id):
                    await callback.message.edit_text(
                        f"✅ **Til o'zgartirildi:** {selected_name}\n\n"
                        f"{t(user_id, 'admin_panel')}",
                        reply_markup=get_admin_menu(user_id)
                    )
                else:
                    await callback.message.edit_text(
                        f"✅ **Til o'zgartirildi:** {selected_name}\n\n"
                        f"{t(user_id, 'main_menu')}",
                        reply_markup=get_user_menu(user_id)
                    )
            
            else:
                # For other statuses
                await callback.message.edit_text(
                    f"✅ **Til o'zgartirildi:** {selected_name}\n\n"
                    f"{t(user_id, 'welcome')}"
                )
            
            await callback.answer(f"✅ Til: {selected_name}")
            
        except Exception as e:
            logger.error(f"Language callback error: {e}")
            await callback.answer(f"✅ Til: {selected_name}")
    else:
        await callback.answer("❌ Noto'g'ri til!", show_alert=True)

@dp.callback_query(F.data.startswith("schedule_toggle_"))
async def schedule_toggle_callback(callback: CallbackQuery, state: FSMContext):
    """Toggle group selection for scheduling"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        group_id = int(callback.data.split("_")[2])
        data = await state.get_data()
        selected_groups = data.get('schedule_selected_groups', [])
        available_groups = data.get('available_groups', [])
        
        if group_id in selected_groups:
            selected_groups.remove(group_id)
            action = "olib tashlandi"
        else:
            selected_groups.append(group_id)
            action = "tanlandi"
        
        await state.update_data(schedule_selected_groups=selected_groups)
        
        # Update display
        user_id = callback.from_user.id
        group_text = (
            f"👥 Rejalashtirish uchun guruhlarni tanlang:\n\n"
            f"📊 Jami: {len(available_groups)} ta guruh mavjud\n"
            f"✅ Tanlangan: {len(selected_groups)} ta\n\n"
            f"ℹ️ Bir nechta guruh tanlashingiz mumkin"
        )
        
        # Recreate keyboard with updated selection
        keyboard_buttons = []
        for group in available_groups:
            emoji = "💬" if group['type'] == 'group' else "👥"
            check_mark = "✅ " if group['id'] in selected_groups else "⬜ "
            
            group_title = group['title'][:22] if len(group['title']) > 22 else group['title']
            if len(group['title']) > 22:
                group_title += "..."
            
            keyboard_buttons.append([
                InlineKeyboardButton(
                    text=f"{check_mark}{emoji} {group_title}",
                    callback_data=f"schedule_toggle_{group['id']}"
                )
            ])
        
        keyboard_buttons.extend([
            [InlineKeyboardButton(text="✅ Barcha guruhlar", callback_data="schedule_select_all"),
             InlineKeyboardButton(text="❌ Hech qaysi", callback_data="schedule_deselect_all")],
            [InlineKeyboardButton(text="✅ Tanlash tugallandi", callback_data="schedule_groups_confirm")],
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="schedule")]
        ])
        
        keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
        
        await callback.message.edit_text(group_text, reply_markup=keyboard)
        await callback.answer(f"✅ Guruh {action}")
        
    except Exception as e:
        logger.error(f"Schedule toggle callback error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "schedule_select_all")
async def schedule_select_all_callback(callback: CallbackQuery, state: FSMContext):
    """Select all groups for scheduling"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        data = await state.get_data()
        available_groups = data.get('available_groups', [])
        all_group_ids = [group['id'] for group in available_groups]
        
        await state.update_data(schedule_selected_groups=all_group_ids)
        
        # Refresh display
        await schedule_select_groups_callback(callback, state)
        await callback.answer(f"✅ Barcha {len(all_group_ids)} ta guruh tanlandi!")
        
    except Exception as e:
        logger.error(f"Schedule select all error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "schedule_deselect_all")
async def schedule_deselect_all_callback(callback: CallbackQuery, state: FSMContext):
    """Deselect all groups for scheduling"""
    if not callback.from_user or not callback.message:
        return
        
    try:
        await state.update_data(schedule_selected_groups=[])
        
        # Refresh display
        await schedule_select_groups_callback(callback, state)
        await callback.answer("❌ Barcha tanlovlar bekor qilindi")
        
    except Exception as e:
        logger.error(f"Schedule deselect all error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

@dp.callback_query(F.data == "schedule_groups_confirm")
async def schedule_groups_confirm_callback(callback: CallbackQuery, state: FSMContext):
    """Confirm selected groups for scheduling"""
    if not callback.from_user or not callback.message:
        return
        
    user_id = callback.from_user.id
    
    try:
        data = await state.get_data()
        selected_groups = data.get('schedule_selected_groups', [])
        
        if not selected_groups:
            await callback.answer("❌ Hech qanday guruh tanlanmagan!", show_alert=True)
            return
        
        # Set scheduling target
        await state.update_data(
            schedule_target="selected_groups",
            schedule_target_name=f"Tanlangan guruhlar ({len(selected_groups)} ta)",
            schedule_groups=selected_groups
        )
        
        schedule_text = (
            f"⏱ Rejalashtirish manzili tanlandi:\n\n"
            f"👥 Manzil: Tanlangan guruhlar\n"
            f"👥 Guruhlar: {len(selected_groups)} ta\n\n"
            f"📝 Rejalashtirmoqchi bo'lgan xabaringizni yozing:\n\n"
            f"⚠️ Xabar aynan siz yozgan ko'rinishda yuboriladi."
        )
        
        back_keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Orqaga", callback_data="schedule_select_groups")]
        ])
        
        await callback.message.edit_text(schedule_text, reply_markup=back_keyboard)
        await state.set_state(UserStates.typing_message)
        await callback.answer()
        
    except Exception as e:
        logger.error(f"Schedule groups confirm error: {e}")
        await callback.answer("❌ Xatolik yuz berdi!", show_alert=True)

# Error handler for unhandled updates
@dp.error()
async def error_handler(event, exception):
    """Handle all unhandled errors"""
    logger.error(f"Unhandled error: {exception}")
    
    # Try to notify user if possible
    if hasattr(event, 'update') and event.update:
        update = event.update
        
        # Handle message errors
        if hasattr(update, 'message') and update.message:
            try:
                await update.message.answer(
                    "❌ Xatolik yuz berdi. Iltimos, qaytadan urinib ko'ring.",
                    parse_mode=None
                )
            except:
                pass
        
        # Handle callback query errors  
        elif hasattr(update, 'callback_query') and update.callback_query:
            try:
                await update.callback_query.answer(
                    "❌ Xatolik yuz berdi!", 
                    show_alert=True
                )
            except:
                pass
    
    return True  # Mark as handled

# Other callback handlers (simplified for robustness)
@dp.callback_query()
async def handle_other_callbacks(callback: CallbackQuery):
    """Handle other callbacks safely"""
    try:
        await callback.answer("🚧 Bu funksiya hali ishlab chiqilmoqda...")
    except Exception as e:
        logger.error(f"Callback error: {e}")

# Main function
async def main():
    """Main function with improved error handling"""
    # Initialize admin with your ID
    admins = load_admins()
    if 6772074562 not in admins:
        admins.append(6772074562)
        save_admins(admins)
        logger.info(f"Admin added: 6772074562")
    
    logger.info("Bot starting...")
    print(f"🤖 Bot ishga tushdi!")
    print(f"📋 Bot username: @ShTargetolog1_Bot")
    print(f"👨‍💼 Admin ID: 6772074562")
    print(f"🔧 Admin panel: /panel")
    print(f"📚 Yordam: /help")
    
    try:
        # Start polling with better error handling
        await dp.start_polling(bot, handle_signals=False)
    except Exception as e:
        logger.error(f"Bot polling error: {e}")
        print(f"❌ Bot xatolik: {e}")
    finally:
        await bot.session.close()

if __name__ == "__main__":
    try:
        # Clean up any existing tasks first
        import signal
        import sys
        
        def signal_handler(sig, frame):
            print('\n👋 Bot to\'xtatildi')
            # Clean up active tasks
            for user_id, task in list(active_tasks.items()):
                try:
                    task.cancel()
                    del active_tasks[user_id]
                except:
                    pass
            sys.exit(0)
        
        signal.signal(signal.SIGINT, signal_handler)
        
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Bot to'xtatildi")
    except Exception as e:
        print(f"❌ Xatolik: {e}")
        logger.error(f"Bot error: {e}")
    finally:
        # Clean up active tasks
        for user_id, task in list(active_tasks.items()):
            try:
                task.cancel()
                del active_tasks[user_id]
            except:
                pass