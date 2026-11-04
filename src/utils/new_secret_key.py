from django.core.management.utils import get_random_secret_key
from pathlib import Path

secret_key_file = Path((__file__)).parent.parent.parent / "secret_key.txt"

with open(secret_key_file, "w+") as file:
    file.write(get_random_secret_key())
