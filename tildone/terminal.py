"""Questions to the user."""


def confirmed(question):
    """No answer, as without a terminal, is no."""
    print(f"{question} [y/N] ", end="", flush=True)
    try:
        answer = input()
    except EOFError:
        answer = ""
    return answer.strip().lower() in ("y", "yes")
