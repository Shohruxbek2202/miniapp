# Telegram Bot - Foydalanuvchi Autentifikatsiya va Xabar Rejalashtirish

Bu bot foydalanuvchilarni OTP orqali ulaydi, admin tasdiqlagach guruhlarga xabar yuborish va rejalashtirish imkonini beradi.

## 🚀 O'rnatish

### 1. Talablar

- Python 3.10+
- Telegram bot tokeni
- Telegram API kredensiallar

### 2. Kerakli paketlarni o'rnatish

```bash
pip install -r requirements.txt
```

### 3. Konfiguratsiya

`config.py` faylini tahrirlang:

```python
# Bot tokeni (@BotFather dan oling)
BOT_TOKEN = "1234567890:ABCdefGHIjklMNOpqrSTUvwxYZ"

# API kredensiallar (https://my.telegram.org/apps dan oling)
API_ID = 12345
API_HASH = "abcdef1234567890abcdef1234567890"

# Birinchi admin ID (@userinfobot dan oling)
FIRST_ADMIN_ID = 123456789
```

### 4. Botni ishga tushirish

```bash
python bot.py
```

## 📋 Xususiyatlar

### Foydalanuvchi imkoniyatlari:

- 📱 **Profil ulash**: Telefon raqami va OTP orqali
- 👥 **Guruhlarni ko'rish**: Akkaunt a'zo bo'lgan guruhlar
- 📂 **Folder yaratish**: Guruhlarni guruhlash
- 📨 **Post yuborish**: Tanlangan guruhlarga
- ⏱ **Rejalashtirish**: Avtomatik xabar yuborish
- ⏹ **To'xtatish**: Faol vazifalarni bekor qilish
- ℹ️ **Status ko'rish**: Hozirgi holat haqida ma'lumot
- 🚪 **Chiqish**: Tizimdan chiqish

### Admin imkoniyatlari:

- ✅ **Tasdiqlash**: Yangi foydalanuvchilarni tasdiqlash/rad etish
- 👮 **Adminlar**: Admin qo'shish/olib tashlash
- 📢 **Broadcast**: Barcha foydalanuvchilarga xabar
- 📊 **Statistika**: Foydalanuvchilar va faollik
- 📌 **Kanallar**: Majburiy kanallarni boshqarish

## 🔧 Ishlatish

### 1. Foydalanuvchi uchun:

1. Botga `/start` yuboring
2. Telefon raqamingizni kiriting: `+998901234567`
3. SMS orqali kelgan kodni kiriting: `1 2 3 4 5`
4. Agar 2FA parol bo'lsa, uni ham kiriting
5. Admin tasdiqini kuting
6. Tasdiqlangach, asosiy menyudan foydalaning

### 2. Admin uchun:

1. Yangi foydalanuvchi so'rovlari avtomatik keladi
2. ✅/❌ tugmalar orqali tasdiqlang yoki rad eting
3. Admin panelidan boshqa imkoniyatlardan foydalaning

### 3. Xabar rejalashtirish:

1. ⏱ "Rejalashtirish" tugmasini bosing
2. Xabar matnini yozing
3. Yuborish intervalini tanlang (1, 5, 10, 30 daqiqa yoki 1 soat)
4. Bot avtomatik yuborishni boshlaydi
5. ⏹ "To'xtatish" orqali bekor qiling

## 📁 Fayl tuzilishi

```
Mini App/
├── bot.py              # Asosiy bot kodi
├── config.py           # Konfiguratsiya
├── requirements.txt    # Talablar
├── README.md          # Qo'llanma
├── data/              # Ma'lumotlar papkasi
│   ├── users.json     # Foydalanuvchilar
│   ├── admins.json    # Adminlar
│   └── settings.json  # Sozlamalar
└── sessions/          # Telethon sessiyalar
```

## ⚙️ Sozlamalar

### users.json formatı:
```json
{
  "123456789": {
    "phone": "+998901234567",
    "status": "approved",
    "username": "username",
    "full_name": "Ism Familiya",
    "created_at": "2024-01-01T12:00:00",
    "session_string": "...",
    "folders": {},
    "active_task": null
  }
}
```

### admins.json formatı:
```json
{
  "admins": [123456789, 987654321]
}
```

## 🔒 Xavfsizlik

- OTP urinishlari cheklangan
- FloodWait himoyasi mavjud
- Parollar saqlanmaydi
- Sessiyalar himoyalangan
- Faqat adminlar tasdiqlashi mumkin

## 🆘 Muammolarni hal qilish

### Bot ishlamayotgan bo'lsa:

1. `config.py` dagi ma'lumotlarni tekshiring
2. Bot tokenini yangilang
3. API kredensiallarni tasdiqlang
4. Internetga ulanishni tekshiring

### Xatoliklar:

- `Invalid token`: Bot tokenini tekshiring
- `API ID/Hash invalid`: Telegram.org dan qayta oling
- `Flood wait`: Biroz kutib qaytadan urinib ko'ring

## 📞 Yordam

Muammolar yuz berganda:
1. Loglarni tekshiring
2. Konfiguratsiyani qayta ko'rib chiqing
3. Dependencylarni qayta o'rnating: `pip install -r requirements.txt --force-reinstall`

## 📜 Litsenziya

Bu loyiha MIT litsenziyasi ostida tarqatiladi.