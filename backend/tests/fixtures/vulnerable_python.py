# ruff: noqa
"""Intentionally buggy Python file used as a test fixture.

Contains known bugs and vulnerabilities so we can verify the scanners
detect them. Do NOT run this file.
"""

import hashlib
import os
import pickle
import random
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import requests


# --- Bug: mutable default ---
def accumulate(items=[]):
    items.append(1)
    return items


# --- Bug: bare except + swallow ---
def broken_parse(data):
    try:
        return int(data)
    except:
        pass


# --- Bug: subprocess without check ---
def run_external(cmd):
    return subprocess.run(cmd)


# --- Bug: float equality ---
def is_half(x):
    return x == 0.5


# --- Security: hardcoded credential ---
API_KEY = "sk-live-abcdef1234567890"
password = "supersecret123"


# --- Security: os.system ---
def dangerous(cmd):
    return os.system(cmd)


# --- Security: unsafe deserialization ---
def load_pickle(data):
    return pickle.loads(data)


# --- Security: insecure random for token ---
def make_token():
    return random.choice(["token"])


# --- Security: weak hash ---
def weak_digest(s):
    return hashlib.md5(s.encode()).hexdigest()


# --- Security: SSRF via variable URL ---
def fetch(url):
    return requests.get(url)


# --- Security: insecure temp file ---
def create_temp():
    return tempfile.mktemp()


# --- Security: XXE risk ---
def parse_xml(data):
    return ET.fromstring(data)


# --- Security: ECB mode ---
def encrypt_ecb(data, key):
    mode = "ecb"
    return key, data, mode


# --- Quality: debug print ---
def debug_handler(x):
    print(f"processing {x}")
    return x


# --- Quality: TODO marker ---
def unfinished():
    # TODO: implement proper error handling
    raise NotImplementedError


# --- Bug: assert in production ---
def validate_positive(n):
    assert n > 0
    return n


# --- Quality: long function (>50 lines) ---
def long_process(data):
    """Intentionally long function to trigger the long_function rule."""
    results = []
    i = 0
    while i < 55:
        if i % 2 == 0:
            results.append(i)
        elif i % 3 == 0:
            results.append(i * 2)
        else:
            results.append(i * 3)
        i += 1
        if i % 5 == 0:
            results.append(i * 10)
        elif i % 7 == 0:
            results.append(i * 7)
        i += 1
        if i % 11 == 0:
            results.append(i * 11)
        i += 1
        if i % 13 == 0:
            results.append(i * 13)
        i += 1
        if i % 17 == 0:
            results.append(i * 17)
        i += 1
        if i % 19 == 0:
            results.append(i * 19)
        i += 1
        if i % 23 == 0:
            results.append(i * 23)
        i += 1
        if i % 29 == 0:
            results.append(i * 29)
        i += 1
        if i % 31 == 0:
            results.append(i * 31)
        i += 1
        if i % 37 == 0:
            results.append(i * 37)
        i += 1
        if i % 41 == 0:
            results.append(i * 41)
        i += 1
        if i % 43 == 0:
            results.append(i * 43)
        i += 1
        if i % 47 == 0:
            results.append(i * 47)
        i += 1
        if i % 53 == 0:
            results.append(i * 53)
        i += 1
        if i % 59 == 0:
            results.append(i * 59)
        i += 1
        if i % 61 == 0:
            results.append(i * 61)
        i += 1
        if i % 67 == 0:
            results.append(i * 67)
        i += 1
        if i % 71 == 0:
            results.append(i * 71)
        i += 1
        if i % 73 == 0:
            results.append(i * 73)
        i += 1
        if i % 79 == 0:
            results.append(i * 79)
        i += 1
    return results
