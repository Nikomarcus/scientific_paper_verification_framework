import os
import re

MAIN_NAMES = {
    "main.tex",
    "paper.tex",
    "article.tex",
    "ms.tex",
    "manuscript.tex"
}


def find_main_tex(folder):
    tex_files = []
    for root, _, files in os.walk(folder):
        for file in files:
            if file.endswith('.tex'):
                tex_files.append(os.path.join(root, file))

    if not tex_files:
        return None
    
    if len(tex_files) == 1:
        return tex_files[0]
    
    best_file = None
    best_score = -1

    for path in tex_files:
        score = 0
        filename = os.path.basename(path).lower()
        if filename in MAIN_NAMES:
            score += 100
        score += os.path.getsize(path) 
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                text = f.read(5000)
                if r"\documentclass" in text:
                    score += 200
                if r"\begin{document}" in text:
                    score += 200
                if r"\ProvidesPackages" in text:
                    score -= 100
                if r"newcommand" in text:
                    score -= 1
        except Exception:
            pass
        if score > best_score:
            best_score = score
            best_file = path
    return best_file

def find_all_main_tex(extracted_root):
    papers = {}
    for paper_id in os.listdir(extracted_root):
        paper_folder = os.path.join(extracted_root, paper_id)
        if not os.path.isdir(paper_folder):
            continue
        main = find_main_tex(paper_folder)
        if main is not None:
            papers[paper_id] = main
    return papers        

def read_tex(path):
    if not os.path.exists(path):
        return ""    
    with open(path, encoding='utf-8', errors="ignore") as f:
        return f.read()
    
def resolve_inputs(main_file):
    visited = set()

    def resolve(path):
        path = os.path.abspath(path)
        if path in visited:
            return ""
        visited.add(path)
        if not os.path.exists(path):
            return ""        
        text = read_tex(path)
        directory = os.path.dirname(path)
        pattern = r"\\(input|include)\{([^}])\}"

        def replace(match):
            filename = match.group(2)
            if not filename.endswith(".tex"):
                filename += ".tex"
            child = os.path.join(directory, filename)
            if not os.path.exists(child):
                return ""
            return resolve(child)
        return re.sub(pattern, replace, text)
    return resolve(main_file)
    



            

