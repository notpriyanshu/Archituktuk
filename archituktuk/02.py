"""Gemini automation script (steps 1–5).

Notes:
- Step 1 (open Gemini in Chrome) is already working in your environment.
	This script only attaches to that running Chrome via remote debugging on
	127.0.0.1:9222. It does NOT attempt to launch Chrome.
- Steps 2–5 are implemented here: prompt dialog, send to Gemini, wait for an
	image and download, run 01.py, then exit.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

import requests
import tkinter as tk
from tkinter import messagebox, simpledialog

import chromedriver_autoinstaller
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver import Chrome
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


# -------------------- configuration --------------------
GEMINI_URL = "https://gemini.google.com/"
DEBUG_PORT = 9222  # Step 1 already launches Chrome with this

SYSTEM_PROMPT_DEFAULT = '''Create a 2D architectural plan according to the "brief" , top-down schematic view. The visual style must be monochrome, high-contrast, white-on-black. All elements should be rendered as crisp, clean, precise white line art on a solid black background.
The design should resemble a professional CAD drawing or an inverted blueprint.
Layout Description:

Brief: [provided but the user in the prompt dialog box]
Style Requirements:

View: 2D, top-down, schematic.
Lines: Crisp, uniform-weight, technical lines.
Symbols: Use standard architectural labels and plants.
Negative Keywords: No color, no shading, no gradients, no 3D, no isometric views, no textures, no photorealism, no furniture (desks, chairs, sofas, tables), fixtures (toilets, sinks), """'''
PROMPT_TEMPLATE = "userprompt: {user}\nsystemprompt: {system}"
IMAGE_TIMEOUT_SECONDS = 120
DOWNLOAD_DIR = Path.home() / "Downloads"

# Prompt and submit selectors cover both textarea and contenteditable Gemini UIs
PROMPT_SELECTORS = [
	"textarea[aria-label='Enter a prompt here']",
	"textarea[aria-label='Enter prompt']",
	"textarea[aria-label*='prompt']",
	"div[contenteditable='true'][role='textbox']",
	"div[aria-label*='prompt'][contenteditable='true']",
	"div[aria-label='Enter a prompt here'][contenteditable='true']",
]

SUBMIT_BUTTON_SELECTORS = [
	"button[aria-label*='Submit']",
	"button[aria-label*='Send']",
	"button[jsname][type='button']",
	"button[type='submit']",
]

IMAGE_SELECTORS = [
	"article img",
	"div[aria-live='polite'] img",
	"img[src^='https://']",
	"img[src^='data:image']",
]

FOLLOW_UP_SCRIPT = Path(r"C:\Users\notre\Desktop\autocliks\archituktuk\01.py")


# -------------------- prompt handling --------------------
@dataclass
class PromptPair:
	system_prompt: str
	user_prompt: str

	@property
	def combined(self) -> str:
		return PROMPT_TEMPLATE.format(
			user=self.user_prompt.strip(),
			system=self.system_prompt.strip(),
		)


def gather_prompts() -> PromptPair:
	root = tk.Tk()
	# Keep dialogs on top for visibility
	try:
		root.attributes("-topmost", True)
	except Exception:
		pass
	root.withdraw()
	try:
		system_prompt = simpledialog.askstring(
			"System Prompt",
			"System prompt to send to Gemini:",
			initialvalue=SYSTEM_PROMPT_DEFAULT,
			parent=root,
		)
		if not system_prompt:
			messagebox.showerror("Missing system prompt", "System prompt is required.")
			sys.exit(1)

		user_prompt = simpledialog.askstring(
			"User Prompt",
			"Enter the user prompt for Gemini:",
			parent=root,
		)
		if not user_prompt:
			messagebox.showerror("Missing user prompt", "User prompt is required.")
			sys.exit(1)

		return PromptPair(system_prompt.strip(), user_prompt.strip())
	finally:
		root.destroy()


# -------------------- chrome attach (step 1 assumed working) --------------------
def build_driver() -> Chrome:
	"""Attach to the existing Chrome (launched with --remote-debugging-port=9222).

	Does not attempt to start Chrome. If not attachable, instructs the user.
	"""
	chromedriver_autoinstaller.install()

	options = Options()
	options.add_experimental_option("debuggerAddress", f"127.0.0.1:{DEBUG_PORT}")
	print("[Chrome] Connecting to existing Chrome on 127.0.0.1:9222 ...")

	driver = webdriver.Chrome(service=Service(), options=options)
	print(f"[Chrome] Connected. Current URL: {driver.current_url}")

	# Navigate to Gemini if not already there
	if "gemini.google.com" not in driver.current_url.lower():
		print("[Chrome] Navigating to Gemini...")
		driver.get(GEMINI_URL)
		time.sleep(2)
	return driver


# -------------------- gemini actions (steps 2 & 3) --------------------
def send_prompt(driver: Chrome, prompt_text: str) -> None:
	print("[Gemini] Locating prompt input...")
	wait = WebDriverWait(driver, 25)

	# Find a viable input element
	element: Optional[object] = None
	chosen_selector: Optional[str] = None
	for selector in PROMPT_SELECTORS:
		try:
			element = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, selector)))
			element = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, selector)))
			chosen_selector = selector
			print(f"[Gemini] Using input selector: {selector}")
			break
		except TimeoutException:
			continue

	if element is None:
		raise RuntimeError("Could not locate Gemini prompt input. UI may have changed.")

	# Focus and clear (handle both textarea and contenteditable)
	try:
		driver.execute_script("arguments[0].focus();", element)
	except Exception:
		pass

	time.sleep(0.2)
	try:
		element.clear()  # works for textarea
	except Exception:
		element.send_keys(Keys.CONTROL, "a")
		element.send_keys(Keys.DELETE)

	# Type the full combined prompt
	element.send_keys(prompt_text)
	time.sleep(0.4)

	# Prefer clicking a submit button if present
	for selector in SUBMIT_BUTTON_SELECTORS:
		try:
			btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, selector)))
			btn.click()
			print("[Gemini] Prompt submitted via button.")
			return
		except (TimeoutException, NoSuchElementException):
			continue

	# Fallback: press Enter
	print("[Gemini] Submitting via Enter key...")
	element.send_keys(Keys.ENTER)


def _extract_image_src(driver: Chrome) -> Optional[str]:
	for selector in IMAGE_SELECTORS:
		nodes = driver.find_elements(By.CSS_SELECTOR, selector)
		for n in nodes:
			src = n.get_attribute("src")
			if src and not src.startswith("data:image/gif"):
				return src
	return None


def wait_for_image(driver: Chrome, timeout: int = IMAGE_TIMEOUT_SECONDS) -> str:
	print("[Gemini] Waiting for image response...")
	deadline = time.time() + timeout
	while time.time() < deadline:
		# Light scroll to encourage lazy-load content
		try:
			driver.execute_script("window.scrollTo(0, document.body.scrollHeight)")
		except Exception:
			pass
		src = _extract_image_src(driver)
		if src:
			return src
		time.sleep(1)
	raise TimeoutError("Timed out waiting for Gemini to return an image.")


# -------------------- download (step 3) --------------------
def download_image(image_src: str, download_dir: Path) -> Path:
	download_dir.mkdir(parents=True, exist_ok=True)
	timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
	out_path = download_dir / f"gemini_image_{timestamp}.png"

	if image_src.startswith("data:image"):
		_, payload = image_src.split(",", 1)
		out_path.write_bytes(base64.b64decode(payload))
	else:
		resp = requests.get(image_src, timeout=60)
		resp.raise_for_status()
		out_path.write_bytes(resp.content)
	return out_path


# -------------------- follow-up (steps 4 & 5) --------------------
def launch_follow_up_script() -> None:
	if not FOLLOW_UP_SCRIPT.exists():
		raise FileNotFoundError(f"Cannot locate follow-up script: {FOLLOW_UP_SCRIPT}")
	subprocess.Popen([sys.executable, str(FOLLOW_UP_SCRIPT)])


def main() -> None:
	driver: Optional[Chrome] = None
	try:
		# Step 1: attach to the already-running Chrome/Gemini
		driver = build_driver()

		# Step 2: prompt dialog and combine messages
		prompts = gather_prompts()

		# Step 3: send to Gemini, wait for image, download
		send_prompt(driver, prompts.combined)
		image_src = wait_for_image(driver, IMAGE_TIMEOUT_SECONDS)
		saved = download_image(image_src, DOWNLOAD_DIR)
		print(f"[Gemini] Image saved to: {saved}")

		# Step 4: open local 01.py
		print("[Follow-up] Launching 01.py...")
		launch_follow_up_script()

		# Step 5: exit (do not close Chrome)
		print("[Follow-up] Handoff complete. Exiting 02.py.")
	finally:
		# Intentionally avoid driver.quit() to keep user's Chrome open
		if driver:
			print("[Chrome] Leaving Chrome session open.")


if __name__ == "__main__":
	main()



