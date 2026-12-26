import os
import re
import pymupdf

def find_pdf(folder):
    for root, _, files in os.walk(folder):
        for file in files:
            if file.lower().endswith('.pdf'):
                return os.path.join(root, file) 

def pdf_to_text(file):
    if file is None:
        return ""

    try:
        doc = pymupdf.open(file)
        pages = []
        for page in doc:
            pages.append(page.get_text())
        doc.close()
        return "\n".join(pages)    
    except Exception:
        return ""

    

                

            