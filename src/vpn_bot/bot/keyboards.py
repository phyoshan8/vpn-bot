from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="View Plans")],
            [KeyboardButton(text="Buy 80 GB"), KeyboardButton(text="Buy 120 GB")],
            [KeyboardButton(text="My Account"), KeyboardButton(text="Help")],
        ],
        resize_keyboard=True,
    )


def admin_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Pending Payments"), KeyboardButton(text="Search Customer")],
            [KeyboardButton(text="Retry Provisioning"), KeyboardButton(text="Resend Access")],
        ],
        resize_keyboard=True,
    )
