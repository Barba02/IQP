FACE = r"""
           _.-~~~~~~~-._
         .'             '.
        /                 \
       |   .---.   .---.   |
       |--/ (o) \-/ (o) \--|
       |  '-----' '-----'  |
       |         ^         |
        \      \___/      /
         '.             .'
           '-._______.-'

"""

AUTHOR = "Filippo Barbieri"

def banner() -> str:
    return (FACE
            + f"This compiler was created by {AUTHOR}.\n")