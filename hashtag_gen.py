import nltk
from nltk.corpus import wordnet
import random

nltk.download("wordnet", quiet=True)

def get_related_words(keyword):
    synsets = wordnet.synsets(keyword)
    words = set([keyword.lower()])
    for syn in synsets:
        for lemma in syn.lemmas():
            w = lemma.name().replace("_", "")
            if len(w) > 2:
                words.add(w.lower())
    return list(words)

def generate_hashtags(keyword, count=25):
    base_tags = [
        "trending", "viral", "explore", "reels", "shorts", "ytshorts",
        "fyp", "tiktok", "instareels", "newvideo", "follow", "subscribe"
    ]

    related = get_related_words(keyword)
    random.shuffle(related)

    tags = set()
    for w in related[:15]:
        tags.add(f"#{w}")
        tags.add(f"#{w}tips")
        tags.add(f"#{w}2025")

    for b in base_tags:
        tags.add(f"#{keyword}{b}")
        tags.add(f"#{b}")

    tags.add(f"#{keyword}")

    hashtags = list(tags)
    random.shuffle(hashtags)
    return hashtags[:count]

if __name__ == "__main__":
    print("\n🔥 AI Hashtag Generator (YT+Reels+TikTok)\n")
    keyword = input("Enter main topic keyword: ").strip().lower()
    result = generate_hashtags(keyword, 30)

    print("\n🔗 Copy & Paste Hashtags:\n")
    print(" ".join(result))
    print("\n✨ Hashtags Generated Successfully!")
