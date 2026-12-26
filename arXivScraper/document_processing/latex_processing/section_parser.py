import re

def extract_sections(text):
    sections = []
    parts = re.split(r"\\section\*?\{([^}]*)\}", text)
    if len(parts) == 1:
        return [
            {
                "section": "unknown",
                "text": text.strip()
            }
        ]
    # pre-section content (usually abstract)
    pre = parts[0].strip()
    if pre:
        sections.append({
            "section": "pre_section",
            "text": pre
        })
    for i in range(1, len(parts), 2):
        title = parts[i]
        body = parts[i + 1] if i + 1 < len(parts) else ""
        sections.append({
            "section": title.strip(),
            "text": body.strip()
        })
    return sections