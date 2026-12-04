"""
Make a password hash for a student/staff reporter account (REPORTER_ACCOUNTS_JSON in .env).

    python scripts/hash_reporter_password.py

Prompts for the password without echoing it and prints only the hash, e.g. to paste into:
    REPORTER_ACCOUNTS_JSON=[{"id":"1DS22CS001","name":"A Student","role":"student","password_hash":"pbkdf2_sha256$..."}]
"""

import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from reports.accounts import hash_password  # noqa: E402

pw = getpass.getpass("Password for the reporter account: ")
if len(pw) < 8:
    sys.exit("Use at least 8 characters.")
if getpass.getpass("Repeat it: ") != pw:
    sys.exit("The passwords did not match.")
print(hash_password(pw))
