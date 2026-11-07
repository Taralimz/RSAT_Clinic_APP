from config.settings import *  # noqa: F403
from config.settings import INSTALLED_APPS

# Adds a sample service table, since no real one exists yet.
INSTALLED_APPS = [*INSTALLED_APPS, "tests.sample"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
