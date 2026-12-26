import re

REMOVE_ENVIRONMENT = [
    "figure", "figure*", "table", "table*",
    "equation", "equation*", "align", "align*",
    "algorithm", "lstlisting"
]


def remove_environment(text, env):
    pattern = (
        r"\\begin\{" + re.escape(env) + r"\}.*?\\end\{" + re.escape(env) + r"\}"
    )
    return re.sub(pattern, "", text, flags=re.S)


def clean_latex(text):

    if not text:
        return ""

    # remove environments
    for env in REMOVE_ENVIRONMENT:
        text = remove_environment(text, env)

    # remove comments
    text = re.sub(r"(?<!\\)%.*$", "", text, flags=re.MULTILINE)

    # remove citations (safe)
    text = re.sub(r"\\cite[a-zA-Z]*\{[^}]*\}", "", text)

    # REMOVE COMMANDS but keep words inside {}
    text = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", text)

    # remove remaining commands
    text = re.sub(r"\\[a-zA-Z]+\*?", "", text)

    # normalize whitespace
    text = re.sub(r"\s+", " ", text)

    return text.strip()