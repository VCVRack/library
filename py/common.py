import os
import re
import subprocess
import sys
import termios
import tty
from urllib.parse import urldefrag, urlsplit

import requests

from . import config


URL_CACHE = set()


def format_items(items):
	"""Formats an iterable of strings as an English list."""
	items = list(items)
	if len(items) <= 2:
		return " and ".join(items)
	return ", ".join(items[:-1]) + ", and " + items[-1]


def is_valid_slug(slug):
	return bool(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9_-]*[A-Za-z0-9])?", slug))


def is_valid_url(url):
	if any(character.isspace() for character in url):
		return False
	try:
		parts = urlsplit(url)
		if parts.scheme not in ("http", "https"):
			return False
		if not parts.hostname:
			return False
	except ValueError:
		return False
	return True


def review_url(url):
	if not is_valid_url(url):
		raise ValueError(f"`{url}` is not a valid HTTP or HTTPS URL.")
	request_url = urldefrag(url).url
	if request_url in URL_CACHE:
		return
	headers = {"User-Agent": config.HTTP_USER_AGENT}
	try:
		with requests.get(request_url, headers=headers, timeout=config.HTTP_TIMEOUT, stream=True) as response:
			response.raise_for_status()
	except requests.exceptions.HTTPError as error:
		raise ValueError(f"`{url}` returned HTTP status code {error.response.status_code}.") from error
	except requests.exceptions.Timeout as error:
		raise ValueError(f"The request to `{url}` timed out.") from error
	except requests.exceptions.TooManyRedirects as error:
		raise ValueError(f"`{url}` redirected too many times.") from error
	except requests.exceptions.InvalidURL as error:
		raise ValueError(f"`{url}` is not a valid HTTP or HTTPS URL.") from error
	except requests.exceptions.ConnectionError as error:
		raise ValueError(f"Could not connect to `{url}`.") from error
	except requests.exceptions.RequestException as error:
		raise ValueError(f"The request to `{url}` did not complete.") from error
	URL_CACHE.add(request_url)


def version_key(version):
	parts = []
	for part in version.split('.'):
		try:
			parts.append((1, int(part)))
		except ValueError:
			parts.append((0, part))
	return parts


def format_bullets(items):
	return "\n".join(f"- {item}" for item in items)


def info(message):
	print(f"\033[34m{message}\033[0m")


def warn(message):
	print(f"\033[33m{message}\033[0m")


def error(message):
	print(f"\033[31m{message}\033[0m")


def choose(prompt, choices):
	fd = sys.stdin.fileno()
	settings = termios.tcgetattr(fd)
	print(prompt, end="", flush=True)
	try:
		# cbreak mode disables line buffering and terminal echo while keeping Ctrl+C enabled.
		tty.setcbreak(fd)
		while True:
			choice = sys.stdin.read(1).lower()
			if choice and choice in choices:
				print(choice, end="" if choice == "\n" else "\n")
				return choice
	finally:
		termios.tcsetattr(fd, termios.TCSADRAIN, settings)


def run(command, *args, stdin=None, cwd=None, env=None):
	"""Returns stdout or raises subprocess.CalledProcessError with stdout and stderr on a nonzero exit code."""
	environ = os.environ.copy()
	if env:
		environ.update(env)
	if cwd is not None:
		environ["PWD"] = os.path.abspath(cwd)
	result = subprocess.run([command, *args], capture_output=True, input=stdin, check=True, cwd=cwd, env=environ, text=True)
	return result.stdout


def retry(func, allow_ignore=True):
	"""Calls func() and prompts to retry if it raises an exception.
	Returns its result on success or None if the user ignores a failure.
	"""
	while True:
		try:
			return func()
		except Exception as exception:
			warn(exception)
			if allow_ignore:
				if choose("[r]etry, [i]gnore, Ctrl+C to exit: ", "ri") == "i":
					return None
			else:
				choose("[r]etry, Ctrl+C to exit: ", "r")


def run_retry(*args, allow_ignore=True, **kwargs):
	"""Calls run() and prompts to retry if the command fails.
	Returns stdout on success or None if the user ignores a failure.
	"""
	def f():
		try:
			return run(*args, **kwargs)
		except subprocess.CalledProcessError as exception:
			raise RuntimeError(f"{exception}\n{exception.stderr.rstrip()}") from exception

	return retry(f, allow_ignore)
