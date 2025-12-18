import random

patterns = [
    "Top {kw} Tips You Need To Know!",
    "How To Use {kw} Like A Pro",
    "{kw} Tutorial For Beginners",
    "Stop Doing These {kw} Mistakes!",
    "The Ultimate {kw} Guide (2025)"
]

desc_template = """
🔥 {KW} - Full Guide

In this video, we explore {kw} with powerful tips to improve your skills.

What you learn:
• What is {kw}
• Why it matters
• Secret tricks & pro tips

Subscribe for more amazing content!
"""

def generate(kw):
    titles = [p.format(kw=kw.title()) for p in random.sample(patterns, 5)]
    description = desc_template.replace("{kw}", kw).replace("{KW}", kw.upper())

    print("\n🎯 Titles:\n")
    for t in titles:
        print("• " + t)

    print("\n📝 Description:\n")
    print(description)

if __name__ == "__main__":
    print("=== YouTube Title + Description Generator ===")
    topic = input("Enter topic keyword: ").strip()
    if topic:
        generate(topic)
    else:
        print("❌ No keyword entered!")
