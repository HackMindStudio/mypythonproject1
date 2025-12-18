import pyperclip

text = input("Enter text: ")
times = int(input("Repeat how many times: "))

print("\nChoose output option:")
print("1 - Print only")
print("2 - Copy to clipboard")
print("3 - Save to file")
print("4 - Print + Copy + Save")

choice = input("Enter option (1/2/3/4): ")

result = ""
for i in range(1, times + 1):
    line = f"{i}. {text}"
    result += line + "\n"

if choice == "1":
    print("\n" + result)

elif choice == "2":
    pyperclip.copy(result)
    print("Copied to clipboard")

elif choice == "3":
    filename = input("Enter file name (example: output.txt): ")
    with open(filename, "w", encoding="utf-8") as f:
        f.write(result)
    print("Saved to file")

elif choice == "4":
    print("\n" + result)
    pyperclip.copy(result)
    filename = input("Enter file name (example: output.txt): ")
    with open(filename, "w", encoding="utf-8") as f:
        f.write(result)
    print("Printed + Copied + Saved")

else:
    print("Invalid option")
