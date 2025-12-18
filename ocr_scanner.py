import pytesseract
import tkinter as tk
from tkinter import filedialog
from PIL import Image, ImageFilter, ImageOps
import os

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

def extract_text():
    file_path = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.tiff")])
    if not file_path:
        return

    img = Image.open(file_path).convert("L")
    img = ImageOps.invert(img)
    img = img.filter(ImageFilter.SHARPEN)
    text = pytesseract.image_to_string(img)

    save_path = os.path.splitext(file_path)[0] + "_extracted.txt"
    with open(save_path, "w", encoding="utf-8") as f:
        f.write(text)

    output.delete(1.0, tk.END)
    output.insert(tk.END, text)

root = tk.Tk()
root.title("OCR Scanner")
root.geometry("600x600")
root.configure(bg="#1a1a1a")

tk.Button(root, text="Select Image", font=("Arial", 14), bg="#0066ff", fg="white",
          command=extract_text).pack(pady=10)

output = tk.Text(root, height=25, width=70, font=("Courier", 12), bg="black", fg="lightgreen")
output.pack()
root.mainloop()