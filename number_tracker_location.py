import phonenumbers
from phonenumbers import geocoder, carrier, timezone

print("\n📍 Number Location Tracker (Legal & Safe)\n")

number = input("Enter phone number with country code (+91…): ").strip()

try:
    phone = phonenumbers.parse(number)

    print("🔍 Fetching details...\n")

    # Valid number?
    print("✔ Valid Number:", phonenumbers.is_valid_number(phone))

    # Possible?
    print("✔ Possible Number:", phonenumbers.is_possible_number(phone))

    # Country / Region
    region = geocoder.description_for_number(phone, "en")
    print("🌍 Country / Region:", region if region else "Unknown")

    # Telecom Operator
    sim = carrier.name_for_number(phone, "en")
    print("📡 Carrier:", sim if sim else "Unknown")

    # Timezone
    zones = timezone.time_zones_for_number(phone)
    print("⏱ Timezones:", ", ".join(zones))

    # Approx STATE location (legal)
    state = geocoder.description_for_number(phone, "en")
    print("📍 Approx State Location:", state if state else "Not Available")

    print("\n✅ Location lookup completed!")

except Exception as e:
    print("\n❌ Error:", e)
