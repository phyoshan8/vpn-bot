from __future__ import annotations


def tr(locale: str, my: str, en: str) -> str:
    return my if locale == "my" else en


MENU_LABELS = {
    "orders": {"en": "🧾 My Orders", "my": "🧾 ကျွန်ုပ်၏အော်ဒါများ"},
    "plans": {"my": "💳 Package များ", "en": "💳 Packages"},
    "account": {"my": "👤 အကောင့်", "en": "👤 My Account"},
    "usage": {"my": "📊 အသုံးပြုမှု", "en": "📊 Usage"},
    "resend": {"my": "🔗 Link ပြန်ပို့ရန်", "en": "🔗 Resend Link"},
    "renew": {"my": "🔄 သက်တမ်းတိုးရန်", "en": "🔄 Renew"},
    "setup": {"my": "📱 အသုံးပြုနည်း", "en": "📱 Setup Guide"},
    "support": {"my": "🆘 အကူအညီ", "en": "🆘 Support"},
    "language": {"my": "🌐 ဘာသာစကား", "en": "🌐 Language"},
}


def label(key: str, locale: str) -> str:
    return MENU_LABELS[key]["my" if locale == "my" else "en"]
