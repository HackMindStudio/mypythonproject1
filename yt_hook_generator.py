import random
from pathlib import Path

hooks_data = {
    "educational": [
        "You are doing this wrong — let me fix it in 30 seconds",
        "One shortcut that will save you hours!",
        "This small trick will change everything you do",
        "A smarter way to learn fast — watch this!",
        "This single concept makes you 10x better"
    ],
    "shocking": [
        "You won’t believe what most people do wrong!",
        "This mistake can ruin your entire progress!",
        "Tutorials are hiding this from you!",
        "Don’t waste months on the wrong path!",
        "This hack is too powerful, use carefully!"
    ],
    "motivational": [
        "Don’t quit — you’re closer than you think",
        "Your small progress today = big success tomorrow",
        "If you can see this — you can succeed",
        "Struggle now, mastery later",
        "You are one move away from breakthrough!"
    ]
}

def get_mode_prefix(content_type):
    return "[SHORT]" if content_type == "shorts" else "[LONG]"

def generate_hooks(topic, mood, content_type, count):
    mood_list = hooks_data.get(mood, hooks_data["educational"])
    prefix = get_mode_prefix(content_type)
    return [f"{prefix} {topic.upper()}: {random.choice(mood_list)}" for _ in range(count)]

def save_hooks(hooks):
    out_dir = Path("Generated_Hooks")
    out_dir.mkdir(exist_ok=True)
    file_path = out_dir / "hooks.txt"
    with file_path.open("w", encoding="utf-8") as f:
        f.write("\n".join(hooks))
    return file_path

print("\n🎯 YouTube Viral Hook Generator\n")

topic = input("⭕ Enter your video topic: ").strip()
mood = input("⭕ Select style (educational / shocking / motivational): ").strip().lower()
content_type = input("⭕ Video type (shorts / long): ").strip().lower()
count = int(input("⭕ Number of hooks to generate (example: 10): "))

hooks = generate_hooks(topic, mood, content_type, count)

print("\n✨ Generated Hooks:\n")
for h in hooks:
    print(h)

path = save_hooks(hooks)
print(f"\n📁 Saved to: {path}\n")
input("👉 Press ENTER to exit...")
