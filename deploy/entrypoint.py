"""The runtime image has no shell."""

import os
import sys

import django
from django.core.management import call_command

sys.path.insert(0, os.getcwd())  # The entrypoint lives outside the Django project.
django.setup()
call_command("migrate", interactive=False)
call_command("collectstatic", interactive=False, verbosity=0)
os.execvp(sys.argv[1], sys.argv[1:])
