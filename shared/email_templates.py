from __future__ import annotations

VERIFICATION_EMAIL_AR = """\
مرحباً،

رمز التحقق الخاص بك هو: {code}

هذا الرمز صالح لمدة {ttl_minutes} دقائق.

إذا لم تقم بطلب هذا الرمز، يرجى تجاهل هذه الرسالة.

شكراً لاستخدامك مكتبة زمزم.
"""

VERIFICATION_EMAIL_EN = """\
Hello,

Your verification code is: {code}

This code is valid for {ttl_minutes} minutes.

If you did not request this code, please ignore this message.

Thank you for using Zamzam Library.
"""

WELCOME_EMAIL_AR = """\
مرحباً {name},

تم تأكيد بريدك الإلكتروني بنجاح!

يمكنك الآن استخدام جميع ميزات مكتبة زمزم.

شكراً لانضمامك إلينا.
"""

WELCOME_EMAIL_EN = """\
Hello {name},

Your email has been successfully verified!

You can now use all features of Zamzam Library.

Thank you for joining us.
"""


def render_verification_email(code: str, ttl_minutes: int, lang: str = "ar") -> str:
    template = VERIFICATION_EMAIL_AR if lang == "ar" else VERIFICATION_EMAIL_EN
    return template.format(code=code, ttl_minutes=ttl_minutes)


def render_welcome_email(name: str, lang: str = "ar") -> str:
    template = WELCOME_EMAIL_AR if lang == "ar" else WELCOME_EMAIL_EN
    return template.format(name=name)
