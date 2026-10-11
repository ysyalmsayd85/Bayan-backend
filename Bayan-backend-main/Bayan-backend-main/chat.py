import os
import sys

from openai import OpenAI

# 1. جلب التوكن تلقائياً من الكود سبيس
github_token = os.environ.get("GITHUB_TOKEN")

if not github_token:
    print("❌ خطأ: لم يتم العثور على GITHUB_TOKEN في البيئة.")
    sys.exit(1)

# 2. إعداد العميل لـ GitHub Models
client = OpenAI(
    base_url="https://models.github.ai/inference",
    api_key=github_token,
)

# 3. مصفوفة لتخزين تاريخ المحادثة (الذاكرة)
messages = [{"role": "system", "content": "أنت مهندس برمجيات خبير ومساعد ذكي جداً."}]

print("==================================================")
print("  🟢 تم تشغيل الشات التفاعلي مع النموذج o3 مجاناً!  ")
print("     اكتب سؤالك واضغط Enter للبدء.               ")
print("     اكتب 'exit' أو 'quit' في أي وقت للخروج.      ")
print("==================================================")

while True:
    try:
        # استقبال المدخلات من المستخدم
        user_input = input("\n👤 أنت: ")

        # شرط الخروج من الشات
        if user_input.strip().lower() in ["exit", "quit"]:
            print("\n👋 مع السلامة! تم إغلاق الشات.")
            break

        if not user_input.strip():
            continue

        # إضافة سؤالك إلى تاريخ المحادثة
        messages.append({"role": "user", "content": user_input})

        print("\n🤖 جاري تفكير وتحليل o3... 🤔")

        # إرسال المحادثة كاملة للنموذج لكي يفهم السياق
        response = client.chat.completions.create(
            model="openai/o3",
            messages=messages,
        )

        # استخراج الإجابة
        assistant_reply = response.choices[0].message.content

        print(f"\n🤖 o3:\n{assistant_reply}")
        print("\n" + "_" * 50)

        # إضافة إجابة البوت إلى الذاكرة لكي يتذكرها في السؤال القادم
        messages.append({"role": "assistant", "content": assistant_reply})

    except KeyboardInterrupt:
        print("\n\n👋 تم إنهاء الشات بشكل مفاجئ. مع السلامة!")
        break
    except Exception as e:
        print(f"\n❌ حدث خطأ أثناء الاتصال بالنموذج: {e}")
