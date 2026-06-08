"""
AutoCAD Architect Pro - v2.0
An intelligent, industrial-grade automation suite for AutoCAD Web.

This script refactors the original concept into a robust, class-based application
with enhanced image processing, a more professional user experience, and greater
control over the drawing process.

Key Enhancements in v2.0:
-   **Class-Based Architecture:** Encapsulates all logic within an `AutoCADArchitect`
    class, eliminating global state for improved stability and maintainability.
-   **Professional UX/UI:** Rich, clear console output for status, progress,
    and instructions, providing the feel of an industrial application.
-   **Advanced Image Pre-processing:**
    -   **Automatic Deskewing:** Automatically detects and corrects the rotation of
        input images to ensure lines are perfectly level.
    -   **Noise Reduction:** Applies image filtering to improve the accuracy of
        line detection.
-   **Smarter Drawing Logic:**
    -   **Spline Command Removed:** Exclusively uses `LINE` and `POLYLINE` for
        predictable and clean geometry.
    -   **Architectural Priority Sorting:** Continues to use the intelligent
        system to draw large foundational structures first.
-   **Enhanced User Control:**
    -   **Ortho (F8) & Snap (F7) Toggles:** Adds dedicated functions to toggle
        AutoCAD's Ortho and Snap modes during operation. The script will
        display their status.
"""

import os
import sys  # unused (candidate for removal)
import time
import random
import atexit
import shutil
import argparse
import webbrowser  # unused (candidate for removal)
import importlib.util  # unused (candidate for removal)
import re  # unused (candidate for removal)
import ctypes
from dataclasses import dataclass  # unused (candidate for removal)
from typing import Any, Dict, List, Optional, Tuple

# Third-party libraries (ensure installed: pip install pyautogui pynput pillow opencv-python)
try:
    import pyautogui as pag
    HAVE_PYAUTOGUI = True
except Exception:
    # pyautogui is not available in this environment (e.g. headless container).
    # Provide a minimal stub so the rest of the module can be imported and analyzed
    # without raising ImportError. This stub does NOT perform real GUI actions.
    HAVE_PYAUTOGUI = False
    print("Warning: pyautogui not found. GUI automation disabled. Install with `pip install pyautogui` for full functionality.")

    from PIL import Image as _PILImage

    class _PyAutoGuiStub:
        FAILSAFE = False
        PAUSE = 0.0

        @staticmethod
        def position():
            return (0, 0)

        @staticmethod
        def size():
            return (1024, 768)

        @staticmethod
        def click(x=None, y=None):
            # no-op for missing pyautogui
            return None

        @staticmethod
        def press(key):
            return None

        @staticmethod
        def moveTo(x, y=None, duration=0, tween=None):
            return None

        @staticmethod
        def moveRel(dx, dy, duration=0, tween=None):
            return None

        @staticmethod
        def mouseDown(button='left'):
            return None

        @staticmethod
        def mouseUp(button='left'):
            return None

        @staticmethod
        def screenshot():
            # return a neutral gray image matching the stub screen size
            w, h = _PyAutoGuiStub.size()
            return _PILImage.new("RGB", (w, h), color=(128, 128, 128))

        @staticmethod
        def easeInOutQuad(t):
            # simple identity tween placeholder
            return t

    pag = _PyAutoGuiStub()

from PIL import Image, ImageDraw, ImageTk  # ImageDraw, ImageTk unused
import tkinter as tk
from tkinter import filedialog

# Conditional imports for robustness
try:
    from pynput import keyboard
except ImportError:
    print("Warning: pynput not found. Hotkeys will be disabled. `pip install pynput`")
    keyboard = None

try:
    import cv2
    import numpy as np
    HAVE_OPENCV = True
except ImportError:
    print("Warning: opencv-python not found. Advanced image processing (deskew, analysis) will be disabled. `pip install opencv-python`")
    HAVE_OPENCV = False

# OpenAI is no longer used in this version
# try:
#     # Lazy OpenAI import: avoid static import errors by importing at runtime.
#     OpenAI = None
# except ImportError:
#     pass

# ============================================================================
# CONFIGURATION
# ============================================================================

class Config:
    """Static configuration class."""
    # AutoCAD Desktop is assumed to be open, so no URL is needed.
    # AUTOCAD_URL = "https://web.autocad.com/"
    
    # AI provider info is removed as we are focusing on static image tracing.
    # PROVIDER = "perplexity"
    # API_KEY = "..."
    # PERPLEXITY_IMAGE_MODEL = "sonar-pro"

    # Timing & Performance - Optimized for speed and precision
    DELAY_COMMAND_CHAR = (0.005, 0.01)    # Time between typing characters in a command
    DELAY_COMMAND_CONFIRM = (0.03, 0.05)  # Pause after hitting enter on a command
    DELAY_AFTER_CLICK = (0.005, 0.01)     # Pause after a mouse click - FASTER
    DELAY_AFTER_KEY = (0.005, 0.01)       # Pause after a key press like 'enter' or 'esc'
    DELAY_AFTER_MOVE = (0.005, 0.01)      # Small settle after mouse movement - FASTER
    MOUSE_DURATION = (0.08, 0.15)         # Duration of mouse movement for a smoother glide
    PAN_DURATION = (1.5, 2.0)             # Base duration of panning drag (slower for stability)
    SETTLE_DELAY = 0.5                    # Settle time after large pans/zooms
    START_DELAY = 5.0                     # Delay before starting automation loop
    EDGE_MARGIN = 50
    SAFE_ZONE_MARGIN = 150                # Extra safety margin to keep cursor well within bounds
    
    # Workspace dimensions - STRICT 1100x1100 square
    WORKSPACE_WIDTH = 1100
    WORKSPACE_HEIGHT = 1100

    # Batch Strategy - Larger batches for efficiency
    BATCH_SIZE = 300
    MIN_BATCH_DELAY = 0.3
    
    # Grid-based sectional drawing
    GRID_ROWS = 3
    GRID_COLS = 3
    SECTION_OVERLAP = 10  # Pixels of overlap between sections to avoid gaps

    # Paths
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    SCREENSHOT_DIR = os.path.join(SCRIPT_DIR, "autocad_screenshots")
    TARGET_IMAGES_DIR = os.path.join(SCRIPT_DIR, "target_images")
    LOG_FILE = os.path.join(SCRIPT_DIR, "architect_pro.log")

    # Image Processing
    IMAGE_SIZE = (800, 600)
    DESKEW_THRESHOLD = 0.5  # Angle in degrees to trigger deskew
    LINE_DETECTION_THRESHOLD = 20  # Lower threshold for more detail capture
    COLLINEARITY_THRESHOLD_SQ = 25 # Threshold for determining if a polyline is straight
    MIN_LINE_LENGTH_FOR_POLYLINE = 20 # Lines shorter than this will be single lines if possible
    
    # Contour Simplification - Precision focused
    CONTOUR_EPSILON_FACTOR = 0.001  # Very precise contour approximation
    MIN_ANGLE_CHANGE_DEGREES = 2.0  # Capture fine detail
    MAX_SEGMENT_LENGTH = 15  # Short segments for maximum precision
    MIN_CONTOUR_LENGTH = 5  # Capture small features

    # AutoCAD Commands & Keys
    COMMANDS = {
        "L": "Line", "C": "Circle", "REC": "Rectangle", "PL": "Polyline",
        "A": "Arc", "EL": "Ellipse", "H": "Hatch", "M": "Move", "CO": "Copy",
        "TR": "Trim", "O": "Offset", "E": "Erase", "Z": "Zoom", "P": "Pan"
    }
    KEYS = ["enter", "space", "tab", "esc", "f7", "f8"]


# ============================================================================
# UI COMPONENTS
# ============================================================================

def prompt_for_image_file() -> Optional[str]:
    """Opens a GUI dialog to select an image file."""
    try:
        root = tk.Tk()
        root.withdraw()  # Hide the main window
        # Ask for the file
        filepath = filedialog.askopenfilename(
            title="Select a Floor Plan Image to Trace",
            filetypes=[("Image Files", "*.png *.jpg *.jpeg *.bmp"), ("All files", "*.*")]
        )
        root.destroy()
        return filepath if filepath else None
    except Exception as e:
        # In headless environments (no DISPLAY), fall back to console input
        log_message(f"GUI file dialog unavailable ({e}). Please type the image path.")
        try:
            path = input("Enter path to image file (.png/.jpg/.jpeg/.bmp): ").strip()
            return path if path else None
        except Exception:
            return None

# ============================================================================
# UTILITY & HELPER FUNCTIONS
# ============================================================================

def print_header(title: str):
    """Prints a formatted header to the console."""
    print("\n" + "=" * 80)
    print(f"    {title.upper()}")
    print("=" * 80)

def print_status(key: str, value: str, indent=2):
    """Prints a formatted status line."""
    print(f"{' ' * indent}• {key:<25}: {value}")

def log_message(message: str):
    """Logs a message to the console and a file."""
    print(message)
    with open(Config.LOG_FILE, "a") as f:
        f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")

# ----------------------------------------------------------------------------
# Speed profiles: allow users to run without unnecessary pauses
# ----------------------------------------------------------------------------
def apply_speed_profile(speed: str):
    s = (speed or "").lower()
    if s in ("fast", "max", "turbo"):
        Config.DELAY_COMMAND_CHAR = (0.0, 0.001)
        Config.DELAY_COMMAND_CONFIRM = (0.0, 0.01)
        Config.DELAY_AFTER_CLICK = (0.0, 0.003)
        Config.DELAY_AFTER_KEY = (0.0, 0.003)
        Config.DELAY_AFTER_MOVE = (0.0, 0.005)
        Config.MOUSE_DURATION = (0.0, 0.02)
        Config.PAN_DURATION = (0.02, 0.06)
        Config.SETTLE_DELAY = 0.03
        Config.START_DELAY = 0.2
        Config.MIN_BATCH_DELAY = 0.0
    elif s in ("human", "slow"):
        # Slightly more deliberate
        Config.DELAY_COMMAND_CHAR = (0.01, 0.02)
        Config.DELAY_COMMAND_CONFIRM = (0.08, 0.12)
        Config.DELAY_AFTER_CLICK = (0.01, 0.02)
        Config.DELAY_AFTER_KEY = (0.01, 0.015)
        Config.DELAY_AFTER_MOVE = (0.01, 0.02)
        Config.MOUSE_DURATION = (0.08, 0.2)
        Config.PAN_DURATION = (0.4, 0.8)
        Config.SETTLE_DELAY = 0.5
        Config.START_DELAY = 3.0
        Config.MIN_BATCH_DELAY = 0.5
    else:
        # Normal defaults (similar to previous behavior)
        Config.DELAY_COMMAND_CHAR = (0.003, 0.01)
        Config.DELAY_COMMAND_CONFIRM = (0.02, 0.06)
        Config.DELAY_AFTER_CLICK = (0.003, 0.01)
        Config.DELAY_AFTER_KEY = (0.003, 0.008)
        Config.DELAY_AFTER_MOVE = (0.003, 0.008)
        Config.MOUSE_DURATION = (0.02, 0.06)
        Config.PAN_DURATION = (0.15, 0.28)
        Config.SETTLE_DELAY = 0.08
        Config.START_DELAY = 1.0
        Config.MIN_BATCH_DELAY = 0.0

# ============================================================================
# THE CORE APPLICATION CLASS
# ============================================================================

class AutoCADArchitect:
    """
    The main controller for the AutoCAD automation process.
    Manages state, UI, and all interactions with AutoCAD.
    """
    
    # Windows constants for preventing sleep
    ES_CONTINUOUS = 0x80000000
    ES_SYSTEM_REQUIRED = 0x00000001
    ES_DISPLAY_REQUIRED = 0x00000002

    def __init__(self, image_path: Optional[str]):
        # Core state
        self.static_image_path = image_path
        self.stop_event = False
        self.pause_event = True  # Start paused, waiting for F1

        # Workspace & Image Scaling
        self.workspace_center: Optional[Tuple[int, int]] = None
        self.workspace_dims: Optional[Tuple[int, int]] = None
        self.image_dims: Optional[Tuple[int, int]] = None
        self.pixels_per_mm = 1.0  # Default scale

        # AutoCAD state toggles
        self.is_ortho_on = False
        self.is_snap_on = False
        self.is_polar_on = False
        self.is_osnap_on = False

        # Drawing state (loose typing to avoid np dependency on import)
        self.drawn_mask = None  # type: ignore
        self.batch_count = 0
        self.total_steps_executed = 0
        self.current_target_lines = None
        self.current_target_offset = 0

        # Single workspace drawing (no panning/sections)
        self.last_drawn_point: Optional[Tuple[int, int]] = None
        self._pending_last_draw_point: Optional[Tuple[int, int]] = None

        # Initialize environment
        self._setup()

    def _prevent_sleep(self):
        """Prevents Windows from going to sleep or turning off the display."""
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(
                self.ES_CONTINUOUS | self.ES_SYSTEM_REQUIRED | self.ES_DISPLAY_REQUIRED
            )
            log_message("Sleep prevention activated - PC will stay awake during script execution.")
        except Exception as e:
            log_message(f"Warning: Could not prevent sleep mode: {e}")

    def _allow_sleep(self):
        """Allows Windows to resume normal sleep/display settings."""
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(self.ES_CONTINUOUS)
            log_message("Sleep prevention deactivated - PC can sleep normally.")
        except Exception as e:
            log_message(f"Warning: Could not restore sleep settings: {e}")

    def _setup(self):
        """Initial setup: clear cache, setup hotkeys, and print banner."""
        pag.FAILSAFE = False
        pag.PAUSE = 0.0
        self._cleanup_cache()
        atexit.register(self._cleanup_cache)
        atexit.register(self._allow_sleep)  # Restore sleep settings on exit
        
        # Prevent computer from sleeping during execution
        self._prevent_sleep()

        if keyboard:
            listener = keyboard.Listener(on_press=self._on_key)
            listener.start()

        self._print_crazy_banner()
        print_header("AutoCAD Architect Pro v2.0")
        log_message("System initialized.")

    def _cleanup_cache(self):
        """Removes temporary files and directories."""
        for path in [Config.SCREENSHOT_DIR, Config.TARGET_IMAGES_DIR]:
            if os.path.isdir(path):
                try:
                    shutil.rmtree(path)
                    log_message(f"Cleared cache directory: {path}")
                except Exception as e:
                    log_message(f"Error clearing cache {path}: {e}")
        # Reset in-memory state
        self.current_target_lines = None
        self.current_target_offset = 0
        self.grid_sections = None
        self.current_section_index = 0
        self.current_section_bounds = None

    def _on_key(self, key):
        """Handles global hotkey presses."""
        try:
            if key == keyboard.Key.f2:
                log_message("F2 pressed: Stop signal received.")
                self.stop_event = True
            elif key == keyboard.Key.f1:
                # F1 is ONLY for initial calibration, not for pause/resume
                if not self._workspace_ready():
                    if self.workspace_center is None:
                        self.workspace_center = pag.position()
                        log_message(f"F1 pressed: Workspace center calibrated at {self.workspace_center}")
                        
            elif key == keyboard.Key.f8:
                self.toggle_ortho()
            elif key == keyboard.Key.f7:
                self.toggle_snap()
            elif key == keyboard.Key.f3:
                self.toggle_osnap()
            elif key == keyboard.Key.f10:
                self.toggle_polar()
        except Exception as e:
            log_message(f"Error in hotkey handler: {e}")

    def _workspace_ready(self) -> bool:
        """Checks if the workspace has been calibrated."""
        return self.workspace_center is not None and self.workspace_dims is not None

    def _print_crazy_banner(self):
        """Prints the glorious ASCII art banner."""
        banner = (
            "  #### AUTOCLIKS by PRIPRI ####\n"
			  "* * * * * * * * * * * * * * *\n"
			  "A U T O C L I K S   B Y   P R I P R I\n"
			  "* * * * * * * * * * * * * * *\n"
			  "##############################\n"
            "\n"
            "   $$$$$$  AUTOCLIKS BY PRI  $$$$$$\n"
            "   ARCHITECT PRO v2.0\n"
        )
        print(banner)

    def run(self):
        """The main execution loop."""
        print_status("Mode", "Static Image Tracing")
        print_status("Input", self.static_image_path)
        print("-" * 80)

        # self._open_autocad() # Removed for desktop usage
        self._calibrate_workspace()

        if self.stop_event:
            log_message("Calibration cancelled. Exiting.")
            return

        if self.workspace_center:
            log_message("Clicking center to focus AutoCAD window.")
            pag.click(self.workspace_center[0], self.workspace_center[1])

        if Config.START_DELAY > 0:
            log_message(f"Starting automation loop in {Config.START_DELAY:.2f} seconds...")
            time.sleep(Config.START_DELAY)

        while not self.stop_event:
            steps = self._get_next_batch()

            if not steps:
                log_message("No more steps to execute. Process finished.")
                break

            executed_count = self._execute_batch(steps)
            if executed_count == 0 and not self.stop_event:
                log_message("Batch failed to execute any steps. Retrying...")
                time.sleep(Config.MIN_BATCH_DELAY)

        print_header("Automation Complete")
        self._allow_sleep()  # Allow sleep when done

    def _open_autocad(self):
        """DEPRECATED: This is no longer needed for AutoCAD Desktop."""
        log_message("Assuming AutoCAD Desktop is open and active.")
        pass

    def _calibrate_workspace(self):
        """Guides the user through the new F1-based workspace calibration."""
        print_header("Workspace Calibration")
        print_status("Action", "Move your mouse to the desired CENTER of your drawing area.")
        print_status("Keystroke", "Press F1 to set the center point and begin.")
        print_status("Hotkeys", "F2: Stop Script")
        print_status("Toggles", "F3: Osnap | F7: Snap | F8: Ortho | F10: Polar")
        print("-" * 80)

        while self.workspace_center is None and not self.stop_event:
            time.sleep(0.1)

        if self.workspace_center:
            log_message(f"Workspace center calibrated at: {self.workspace_center}")
            # Set STRICT 1100x1100 square workspace
            self.workspace_dims = (Config.WORKSPACE_WIDTH, Config.WORKSPACE_HEIGHT)
            log_message(f"Workspace dimensions set to STRICT square: {self.workspace_dims[0]}x{self.workspace_dims[1]} pixels")
            log_message(f"Safe zone has {Config.SAFE_ZONE_MARGIN}px margin from all edges")
            log_message("Single-workspace mode: entire plan will be drawn in one view (no panning)")

    def _get_next_batch(self) -> List[Dict]:
        """Gets the next batch of drawing steps from the image - all in single workspace."""
        
        # If this is the first run, process the image
        if self.current_target_lines is None:
            log_message(f"Processing static image: {self.static_image_path}")
            
            processed_image_path, self.image_dims = self._process_image(self.static_image_path)
            if not processed_image_path:
                log_message("FATAL: Image processing failed. Cannot extract lines.")
                self.stop_event = True
                return []
            
            # Initialize the drawn mask with the same dimensions as the image
            self.drawn_mask = np.zeros((self.image_dims[1], self.image_dims[0]), dtype=np.uint8)
                
            self.current_target_lines = self._extract_lines_from_image(processed_image_path)
            if not self.current_target_lines:
                log_message("FATAL: No lines were detected in the image.")
                self.stop_event = True
                return []

            log_message(f"Detected and sorted {len(self.current_target_lines)} shapes by architectural priority.")
            
            # Calculate scale to fit entire image in workspace
            if self.workspace_dims and self.image_dims:
                workspace_w, workspace_h = self.workspace_dims
                img_w, img_h = self.image_dims
                
                # Scale to fit with margin
                scale_x = (workspace_w - 2 * Config.SAFE_ZONE_MARGIN) / img_w
                scale_y = (workspace_h - 2 * Config.SAFE_ZONE_MARGIN) / img_h
                self.pixels_per_mm = min(scale_x, scale_y)
                
                log_message(f"Image will be scaled to fit workspace: {self.pixels_per_mm:.4f} screen pixels per image pixel")
            
            self.current_target_offset = 0
            self.last_drawn_point = (self.image_dims[0] // 2, self.image_dims[1] // 2) if self.image_dims else None
            log_message("Single-workspace drawing initialized - entire plan will be drawn at once")
        
        # Get remaining undrawn lines from ALL lines, not just from offset
        remaining_lines = []
        for idx, line in enumerate(self.current_target_lines):
            if not self._is_line_drawn(line):
                remaining_lines.append(line)
        
        if not remaining_lines:
            log_message(f"All lines have been drawn! Total lines processed: {len(self.current_target_lines)}")
            return []
        
        log_message(f"Remaining undrawn lines: {len(remaining_lines)}/{len(self.current_target_lines)}")
        
        # Build a batch of steps
        steps, lines_processed, last_endpoint = self._build_steps_from_lines_batch(remaining_lines, Config.BATCH_SIZE)
        
        if steps:
            self._pending_last_draw_point = last_endpoint
            return steps
        
        # If no steps but still have remaining lines, something went wrong
        if remaining_lines:
            log_message(f"WARNING: {len(remaining_lines)} lines remain but no steps generated. Continuing...")
        
        return []

    def _execute_command(self, name: str):
        """Executes an AutoCAD command shortcut."""
        name = str(name).strip().upper()
        if not name or name not in Config.COMMANDS:
            log_message(f"Invalid command: '{name}'")
            return False
        
        log_message(f"Command: {name} ({Config.COMMANDS[name]})")
        
        # Press ESC to cancel any active tool
        pag.press("esc")
        time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))
        
        for char in name.lower():
            pag.press(char)
            time.sleep(random.uniform(*Config.DELAY_COMMAND_CHAR))
        
        pag.press("enter")
        time.sleep(random.uniform(*Config.DELAY_COMMAND_CONFIRM))
        return True

    def _execute_key(self, key: str):
        """Presses a special key."""
        key = str(key).strip().lower()
        if key not in Config.KEYS:
            log_message(f"Invalid key: '{key}'")
            return False
        
        pag.press(key)
        # Normal post-key delay
        time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))
        # When exiting a drawing tool, AutoCAD often needs a touch more time to
        # finalize the command state before the next move. Give it the command
        # confirmation delay as well when the key is Enter.
        if key == "enter":
            time.sleep(random.uniform(*Config.DELAY_COMMAND_CONFIRM))
        return True

    def _execute_move(self, mode: str, params: Dict):
        """Moves the mouse with precision and human-like motion, strictly within workspace bounds."""
        if not self._workspace_ready(): return False

        # For autonomous mode, all moves are absolute based on calculation
        target_x, target_y = int(params.get("x", 0)), int(params.get("y", 0))
        
        # ALWAYS clamp to workspace boundaries before ANY movement
        target_x, target_y = self._clamp_point(target_x, target_y)

        try:
            # Get current position
            current_x, current_y = pag.position()
            
            # Calculate distance for duration scaling
            dx = target_x - current_x
            dy = target_y - current_y
            distance = (dx * dx + dy * dy) ** 0.5
            
            # Scale duration based on distance (longer moves = more time)
            base_duration = random.uniform(*Config.MOUSE_DURATION)
            distance_factor = min(distance / 300, 1.5)  # Faster scaling for efficiency
            move_duration = base_duration * (0.3 + distance_factor)
            
            # Human-like gliding movement with smooth acceleration/deceleration
            if distance > 10:  # Only use smooth path for moves > 10 pixels (faster for small moves)
                # Create intermediate waypoints for more natural arc
                num_waypoints = max(2, int(distance / 150))  # Fewer waypoints for faster movement
                
                for i in range(1, num_waypoints + 1):
                    progress = i / num_waypoints
                    # Add slight curve/arc to the path (more human-like)
                    curve_offset = distance * 0.05 * (progress * (1 - progress)) * random.choice([-1, 1])
                    
                    # Calculate intermediate position with curve
                    inter_x = current_x + dx * progress + curve_offset * (-dy / max(distance, 1))
                    inter_y = current_y + dy * progress + curve_offset * (dx / max(distance, 1))
                    
                    # Clamp intermediate point
                    inter_x, inter_y = self._clamp_point(int(inter_x), int(inter_y))
                    
                    # Move to intermediate point
                    segment_duration = move_duration / num_waypoints
                    pag.moveTo(inter_x, inter_y, duration=segment_duration, tween=pag.easeInOutQuad)
            else:
                # Short move - direct path
                pag.moveTo(target_x, target_y, duration=move_duration, tween=pag.easeInOutQuad)
            
            time.sleep(random.uniform(*Config.DELAY_AFTER_MOVE))
            
            # Precision correction: ensure exact position (and re-clamp for safety)
            actual_x, actual_y = pag.position()
            if abs(actual_x - target_x) > 2 or abs(actual_y - target_y) > 2:
                # Re-clamp the target position
                target_x, target_y = self._clamp_point(target_x, target_y)
                # Direct move to exact position with slower movement
                pag.moveTo(target_x, target_y, duration=0.1, tween=pag.easeInOutQuad)
                time.sleep(random.uniform(*Config.DELAY_AFTER_MOVE))
            
            return True
        except Exception as e:
            log_message(f"Mouse move failed: {e}")
            return False

    def _execute_click(self):
        """Executes a click at the current mouse position."""
        if not self._workspace_ready(): return False
        
        time.sleep(random.uniform(0.005, 0.01)) # Minimal pre-click settle for speed
        pag.click()
        time.sleep(random.uniform(*Config.DELAY_AFTER_CLICK))
        return True

    def _execute_batch(self, steps: List[Dict]) -> int:
        """Executes a list of drawing steps."""
        self.batch_count += 1
        total_in_batch = len(steps)
        executed_count = 0

        print_header(f"Executing Batch #{self.batch_count} ({total_in_batch} steps)")

        for i, step in enumerate(steps, 1):
            if self.stop_event:
                log_message("Stop event received, aborting batch.")
                break
            while self.pause_event:
                time.sleep(0.1)

            progress = f"[{i}/{total_in_batch}] ({(i / total_in_batch) * 100:.1f}%)"  # reserved for future progress UI
            action = step.get("a", "")
            success = False
            
            if action == "cmd":
                success = self._execute_command(step.get("n"))
            elif action == "key":
                success = self._execute_key(step.get("k"))
            elif action == "mov":
                success = self._execute_move(step.get("m"), step)
            elif action == "clk":
                success = self._execute_click()
            
            if success:
                executed_count += 1
            else:
                log_message(f"Step failed: {step}. Skipping rest of batch.")
                break

        log_message(f"Batch #{self.batch_count} complete. Executed {executed_count}/{total_in_batch} steps.")
        if executed_count > 0 and self._pending_last_draw_point:
            self.last_drawn_point = self._pending_last_draw_point
        self._pending_last_draw_point = None
        self._capture_screenshot()
        return executed_count

    def _is_mostly_linear(self, pts: List[Tuple[int, int]]) -> bool:
        """Checks if a series of points are roughly collinear."""
        if len(pts) < 3:
            return True
        (x0, y0), (x1, y1) = pts[0], pts[-1]
        dx, dy = x1 - x0, y1 - y0
        length_sq = dx*dx + dy*dy
        if length_sq == 0: return True # All points are the same

        max_dev_sq = 0.0
        for (x, y) in pts[1:-1]:
            # Calculate distance squared from point to the line segment
            cross_product = (x - x0) * dy - (y - y0) * dx
            dist_sq = (cross_product * cross_product) / length_sq
            if dist_sq > max_dev_sq:
                max_dev_sq = dist_sq
        
        return max_dev_sq < Config.COLLINEARITY_THRESHOLD_SQ

    def _simplify_contour_by_angle(self, points: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
        """
        Intelligently reduces points by removing those where angle doesn't change significantly.
        Always keeps first and last points.
        """
        if len(points) <= 2:
            return points
        
        simplified = [points[0]]  # Always keep first point
        
        for i in range(1, len(points) - 1):
            p_prev = simplified[-1]
            p_curr = points[i]
            p_next = points[i + 1]
            
            # Calculate vectors
            v1_x, v1_y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
            v2_x, v2_y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
            
            # Skip if either vector is too short (nearly same point)
            len1_sq = v1_x * v1_x + v1_y * v1_y
            len2_sq = v2_x * v2_x + v2_y * v2_y
            if len1_sq < 4 or len2_sq < 4:  # Less than 2 pixels
                continue
            
            # Calculate angle between vectors using dot product
            dot_product = v1_x * v2_x + v1_y * v2_y
            len1 = len1_sq ** 0.5
            len2 = len2_sq ** 0.5
            
            # cos(angle) = dot / (len1 * len2)
            cos_angle = dot_product / (len1 * len2)
            cos_angle = max(-1.0, min(1.0, cos_angle))  # Clamp to [-1, 1]
            
            # Calculate angle in degrees
            angle_rad = np.arccos(cos_angle)
            angle_deg = np.degrees(angle_rad)
            
            # Keep point if angle change is significant
            if angle_deg >= Config.MIN_ANGLE_CHANGE_DEGREES:
                simplified.append(p_curr)
        
        simplified.append(points[-1])  # Always keep last point
        
        return simplified

    def _ensure_segment_density(self, points: List[Tuple[int, int]]) -> List[Tuple[int, int]]:
        """
        Ensures no segment is too long by adding intermediate points where needed.
        This improves precision on curves while keeping straight lines efficient.
        """
        if len(points) < 2:
            return points
        
        result = [points[0]]
        
        for i in range(len(points) - 1):
            p1 = points[i]
            p2 = points[i + 1]
            
            # Calculate distance between points
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            distance = (dx * dx + dy * dy) ** 0.5
            
            # If segment is too long, add intermediate points
            if distance > Config.MAX_SEGMENT_LENGTH:
                # Calculate how many subdivisions we need
                num_subdivisions = int(np.ceil(distance / Config.MAX_SEGMENT_LENGTH))
                
                # Add intermediate points
                for j in range(1, num_subdivisions):
                    t = j / num_subdivisions
                    intermediate_x = int(p1[0] + dx * t)
                    intermediate_y = int(p1[1] + dy * t)
                    result.append((intermediate_x, intermediate_y))
            
            result.append(p2)
        
        return result

    def _create_grid_sections(self, img_width: int, img_height: int) -> List[Dict]:
        """
        Divides the image into a grid of sections for sequential drawing.
        Returns a list of section dictionaries with bounds and center points.
        """
        sections = []
        section_width = img_width / Config.GRID_COLS
        section_height = img_height / Config.GRID_ROWS
        
        for row in range(Config.GRID_ROWS):
            for col in range(Config.GRID_COLS):
                # Calculate bounds with overlap
                x_start = max(0, int(col * section_width - Config.SECTION_OVERLAP))
                y_start = max(0, int(row * section_height - Config.SECTION_OVERLAP))
                x_end = min(img_width, int((col + 1) * section_width + Config.SECTION_OVERLAP))
                y_end = min(img_height, int((row + 1) * section_height + Config.SECTION_OVERLAP))
                
                # Center of the section in image coordinates
                center_x = (x_start + x_end) // 2
                center_y = (y_start + y_end) // 2
                
                section = {
                    'index': len(sections),
                    'row': row,
                    'col': col,
                    'bounds': (x_start, y_start, x_end, y_end),
                    'center': (center_x, center_y),
                    'width': x_end - x_start,
                    'height': y_end - y_start
                }
                sections.append(section)
        
        log_message(f"Created {len(sections)} grid sections ({Config.GRID_ROWS}x{Config.GRID_COLS})")
        return sections

    def _is_line_in_section(self, line_points: List[Tuple[int, int]], section_bounds: Tuple[int, int, int, int]) -> bool:
        """
        Checks if a line has any points within a section's bounds.
        """
        x_start, y_start, x_end, y_end = section_bounds
        
        for x, y in line_points:
            if x_start <= x <= x_end and y_start <= y <= y_end:
                return True
        return False

    @staticmethod
    def _distance_sq(p1: Tuple[int, int], p2: Tuple[int, int]) -> float:
        """Returns squared distance between two points."""
        dx = p1[0] - p2[0]
        dy = p1[1] - p2[1]
        return dx * dx + dy * dy

    def _order_lines_spatially(self, lines: List[List[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
        """Orders lines to minimise cursor travel between consecutive draws."""
        if not lines:
            return []

        # Determine starting reference point in image space
        if self.last_drawn_point:
            current_point = self.last_drawn_point
        elif self.current_section_bounds:
            x_start, y_start, x_end, y_end = self.current_section_bounds
            current_point = ((x_start + x_end) // 2, (y_start + y_end) // 2)
        elif self.image_dims:
            current_point = (self.image_dims[0] // 2, self.image_dims[1] // 2)
        else:
            current_point = lines[0][0]

        remaining = [list(line) for line in lines]
        ordered: List[List[Tuple[int, int]]] = []

        while remaining:
            best_idx = 0
            best_dist = float("inf")
            best_direction = 1

            for idx, pts in enumerate(remaining):
                if not pts:
                    continue
                dist_first = self._distance_sq(current_point, pts[0])
                dist_last = self._distance_sq(current_point, pts[-1])

                if dist_first < best_dist:
                    best_dist = dist_first
                    best_idx = idx
                    best_direction = 1

                if dist_last < best_dist:
                    best_dist = dist_last
                    best_idx = idx
                    best_direction = -1

            selected = remaining.pop(best_idx)
            if best_direction == -1:
                selected = list(reversed(selected))

            ordered.append(selected)
            current_point = selected[-1]

        return ordered

    def _navigate_to_section(self, section: Dict):
        """
        Pans the canvas to center on a specific grid section using absolute pan tracking.
        """
        section_center_img = section['center']
        
        log_message(f"Navigating to section {section['index']+1}/{len(self.grid_sections)} (Row {section['row']+1}, Col {section['col']+1})")

        # FIRST: Move cursor to workspace center (safe known position) before doing anything
        if self.workspace_center:
            log_message(f"Recentering cursor to workspace center: {self.workspace_center}")
            pag.moveTo(self.workspace_center[0], self.workspace_center[1], duration=0.5, tween=pag.easeInOutQuad)
            time.sleep(0.3)

        # Exit any active tool
        pag.press("esc")
        time.sleep(0.1)
        pag.press("enter")
        time.sleep(random.uniform(*Config.DELAY_COMMAND_CONFIRM))
        
        # Calculate where this section center SHOULD be on screen if we pan correctly
        # Map with current cumulative offset
        if not self.image_dims or not self.initial_workspace_center:
            log_message("Cannot navigate - missing image dims or initial center")
            return
            
        img_w, img_h = self.image_dims
        
        # Calculate where section center is in image space (relative to image center)
        img_center_x, img_center_y = img_w / 2.0, img_h / 2.0
        section_offset_x = float(section_center_img[0]) - img_center_x
        section_offset_y = float(section_center_img[1]) - img_center_y
        
        # Scale to screen space
        screen_offset_x = section_offset_x / self.pixels_per_mm
        screen_offset_y = section_offset_y / self.pixels_per_mm
        
        # Where section center SHOULD appear (relative to initial workspace center)
        target_screen_x = self.initial_workspace_center[0] + screen_offset_x
        target_screen_y = self.initial_workspace_center[1] + screen_offset_y
        
        # Where section center CURRENTLY appears (with cumulative pan offset)
        current_screen_x = target_screen_x - self.cumulative_pan_offset_x
        current_screen_y = target_screen_y - self.cumulative_pan_offset_y
        
        # Screen center where we want to bring it
        screen_center_x, screen_center_y = pag.size()[0] // 2, pag.size()[1] // 2
        
        # Pan delta needed
        pan_dx = screen_center_x - current_screen_x
        pan_dy = screen_center_y - current_screen_y
        
        log_message(f"Section center in image: {section_center_img}")
        log_message(f"Current cumulative pan offset: ({self.cumulative_pan_offset_x}, {self.cumulative_pan_offset_y})")
        log_message(f"Required pan delta: ({pan_dx:.1f}, {pan_dy:.1f})")
        
        # Perform the pan if needed
        if abs(pan_dx) > 5 or abs(pan_dy) > 5:
            log_message(f"Executing middle-button pan by ({pan_dx:.0f}, {pan_dy:.0f})...")
            
            try:
                # Use workspace center as the safe pan anchor (inside the drawing area)
                # This ensures we never drag outside AutoCAD's canvas
                safe_start_x = self.workspace_center[0]
                safe_start_y = self.workspace_center[1]
                
                # CRITICAL: Clamp start position to workspace with safety margin
                safe_start_x, safe_start_y = self._clamp_point(safe_start_x, safe_start_y)
                
                # Calculate end position
                safe_end_x = safe_start_x + int(pan_dx)
                safe_end_y = safe_start_y + int(pan_dy)
                
                # CRITICAL: Clamp end position with even stricter bounds for pan operations
                if self.workspace_dims:
                    w, h = self.workspace_dims
                    cx, cy = self.workspace_center
                    # Use double the safety margin for pan endpoints
                    pan_margin = Config.SAFE_ZONE_MARGIN * 1.5
                    
                    min_x = int(cx - w / 2 + pan_margin)
                    max_x = int(cx + w / 2 - pan_margin)
                    min_y = int(cy - h / 2 + pan_margin)
                    max_y = int(cy + h / 2 - pan_margin)
                    
                    safe_end_x = max(min_x, min(safe_end_x, max_x))
                    safe_end_y = max(min_y, min(safe_end_y, max_y))
                
                # Recalculate actual pan delta after clamping
                actual_pan_dx = safe_end_x - safe_start_x
                actual_pan_dy = safe_end_y - safe_start_y
                
                log_message(f"Safe pan: start ({safe_start_x}, {safe_start_y}) -> end ({safe_end_x}, {safe_end_y})")
                log_message(f"Actual pan delta after clamping: ({actual_pan_dx}, {actual_pan_dy})")
                
                # Move to safe start position VERY SLOWLY to ensure we're in the right spot
                pag.moveTo(safe_start_x, safe_start_y, duration=0.5, tween=pag.easeInOutQuad)
                time.sleep(0.3)
                
                # Hold middle button and drag
                pag.mouseDown(button='middle')
                time.sleep(0.3)
                
                # Drag by the clamped amount - VERY SLOW for maximum stability
                pan_duration = random.uniform(*Config.PAN_DURATION) * 2.5  # Even slower
                pag.moveRel(actual_pan_dx, actual_pan_dy, duration=pan_duration, tween=pag.easeInOutQuad)
                time.sleep(0.3)
                
                # Release
                pag.mouseUp(button='middle')
                time.sleep(0.5)
                
                # Update cumulative offset with the ACTUAL pan performed
                self.cumulative_pan_offset_x += actual_pan_dx
                self.cumulative_pan_offset_y += actual_pan_dy
                
                # Update workspace center for current view
                self.workspace_center = (
                    self.initial_workspace_center[0] + int(self.cumulative_pan_offset_x),
                    self.initial_workspace_center[1] + int(self.cumulative_pan_offset_y)
                )
                
                log_message(f"Pan complete. New cumulative offset: ({self.cumulative_pan_offset_x:.1f}, {self.cumulative_pan_offset_y:.1f})")
                
                # Settle
                if Config.SETTLE_DELAY > 0:
                    time.sleep(Config.SETTLE_DELAY)
                    
            except Exception as e:
                log_message(f"Pan failed: {e}")
        else:
            log_message("Section already centered, no pan needed")
        
        log_message(f"Section {section['index']+1} ready")

    def _build_steps_from_lines(self, lines: List[List[Tuple[int, int]]]) -> Tuple[List[Dict], int]:
        """
        Converts detected lines into AutoCAD steps, preventing duplicates.
        Uses only LINE and POLYLINE.
        """
        steps: List[Dict] = []
        lines_processed_count = 0
        
        for line_points in self._order_lines_spatially(lines):
            lines_processed_count += 1
            if len(line_points) < 2:
                continue

            # Check if this line has already been substantially drawn
            if self._is_line_drawn(line_points):
                continue

            # Use LINE for 2-point segments, POLYLINE for everything else
            is_simple_line = len(line_points) == 2
            
            # Generate steps for the points
            points_to_draw = [line_points[0], line_points[-1]] if is_simple_line else line_points
            
            # Start the appropriate command
            steps.append({"a": "cmd", "n": "L" if is_simple_line else "PL"})

            for point in points_to_draw:
                # Map point to screen coordinates
                screen_point = self._map_point_to_screen(point)
                steps.append({"a": "mov", "m": "abs", "x": screen_point[0], "y": screen_point[1]})
                steps.append({"a": "clk"})
            
            steps.append({"a": "key", "k": "enter"}) # End the command

            # Mark this line as drawn to prevent duplicates
            self._mark_line_as_drawn(line_points)
            
            # Stop adding steps if the batch is getting too large
            if len(steps) > Config.BATCH_SIZE:
                break
        
        return steps, lines_processed_count

    def _build_steps_from_lines_batch(
        self,
        lines: List[List[Tuple[int, int]]],
        max_steps: int
    ) -> Tuple[List[Dict], int, Optional[Tuple[int, int]]]:
        """Builds a step batch prioritising nearby geometry."""
        steps: List[Dict] = []
        lines_processed_count = 0
        last_endpoint: Optional[Tuple[int, int]] = None

        for line_points in self._order_lines_spatially(lines):
            if len(line_points) < 2:
                continue

            if self._is_line_drawn(line_points):
                continue

            is_simple_line = len(line_points) == 2
            points_to_draw = [line_points[0], line_points[-1]] if is_simple_line else line_points

            steps.append({"a": "cmd", "n": "L" if is_simple_line else "PL"})

            for point in points_to_draw:
                screen_point = self._map_point_to_screen(point)
                steps.append({"a": "mov", "m": "abs", "x": screen_point[0], "y": screen_point[1]})
                steps.append({"a": "clk"})

            steps.append({"a": "key", "k": "enter"})

            self._mark_line_as_drawn(line_points)
            lines_processed_count += 1
            last_endpoint = line_points[-1]

            if len(steps) >= max_steps:
                break

        return steps, lines_processed_count, last_endpoint

    def _is_point_in_view(self, screen_point: Tuple[int, int]) -> bool:
        """Checks if a screen point is within the visible workspace."""
        if not self.workspace_dims: return False
        sx, sy = screen_point
        cx, cy = pag.size()[0] // 2, pag.size()[1] // 2 # Assume current view is centered
        w, h = self.workspace_dims
        
        return (cx - w/2 + Config.EDGE_MARGIN < sx < cx + w/2 - Config.EDGE_MARGIN and
                cy - h/2 + Config.EDGE_MARGIN < sy < cy + h/2 - Config.EDGE_MARGIN)

    def _pan_to_point(self, target_screen_point: Tuple[int, int]) -> List[Dict]:
        """
        Generates steps to pan the AutoCAD canvas to bring a target point into view.
        This simulates holding the middle mouse button and dragging.
        """
        log_message(f"Target point {target_screen_point} is off-screen. Panning canvas.")
        screen_center_x, screen_center_y = pag.size()[0] // 2, pag.size()[1] // 2

        # Vector needed to bring target to center
        drag_vector_x = screen_center_x - target_screen_point[0]
        drag_vector_y = screen_center_y - target_screen_point[1]

        # Steps list (for logging/external consistency even though panning is direct)
        steps = [{"a": "mov", "m": "abs", "x": screen_center_x, "y": screen_center_y}]

        # Perform one continuous middle-button drag from screen center by the required vector
        try:
            pag.moveTo(screen_center_x, screen_center_y, duration=0.05)
            time.sleep(random.uniform(*Config.DELAY_AFTER_MOVE))
            pag.mouseDown(button='middle')
            pan_duration = random.uniform(*Config.PAN_DURATION) * 2.0
            pag.moveRel(drag_vector_x, drag_vector_y, duration=pan_duration, tween=pag.easeInOutQuad)
            time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))
            pag.mouseUp(button='middle')
        except Exception as e:
            log_message(f"Pan drag failed: {e}")
        
        # Update our internal model of where the workspace center is now
        if self.workspace_center:
            self.workspace_center = (
                self.workspace_center[0] - drag_vector_x,
                self.workspace_center[1] - drag_vector_y
            )
            log_message(f"Internal workspace center updated to {self.workspace_center} after pan.")

        return steps

    def _is_line_drawn(self, line_points: List[Tuple[int, int]]) -> bool:
        """Checks the drawn_mask to see if a line has already been drawn."""
        if self.drawn_mask is None or len(line_points) < 2:
            return False
        
        # Check multiple points along the line for better accuracy
        num_checks = min(5, len(line_points))
        points_to_check = []
        
        for i in range(num_checks):
            idx = int(i * (len(line_points) - 1) / (num_checks - 1))
            points_to_check.append(line_points[idx])
        
        # Count how many points are already drawn
        drawn_count = 0
        for x, y in points_to_check:
            # Bounds check
            if 0 <= y < self.drawn_mask.shape[0] and 0 <= x < self.drawn_mask.shape[1]:
                if self.drawn_mask[y, x] > 0:
                    drawn_count += 1
        
        # If at least 60% of checked points are drawn, consider it drawn
        return drawn_count >= (num_checks * 0.6)

    def _mark_line_as_drawn(self, line_points: List[Tuple[int, int]]):
        """Marks a line as drawn on the internal mask."""
        if self.drawn_mask is None:
            return
        
        # Convert points to a numpy array for OpenCV
        pts = np.array(line_points, dtype=np.int32).reshape((-1, 1, 2))
        # Draw the polyline on the mask. Thickness > 1 helps cover near-misses.
        cv2.polylines(self.drawn_mask, [pts], isClosed=False, color=255, thickness=3)

    def _clamp_point(self, x: int, y: int) -> Tuple[int, int]:
        """Clamps a point to the workspace boundaries with strict safety margins."""
        if not self.workspace_center or not self.workspace_dims:
            # Fallback to screen boundaries with margin
            sw, sh = pag.size()
            margin = Config.SAFE_ZONE_MARGIN
            return (
                max(margin, min(x, sw - margin)),
                max(margin, min(y, sh - margin))
            )
        
        # Strict clamping to workspace dimensions with safety zone
        cx, cy = self.workspace_center
        w, h = self.workspace_dims
        
        # Use the larger safety margin to keep cursor well within bounds
        safety_margin = Config.SAFE_ZONE_MARGIN
        
        min_x = int(cx - w / 2 + safety_margin)
        max_x = int(cx + w / 2 - safety_margin)
        min_y = int(cy - h / 2 + safety_margin)
        max_y = int(cy + h / 2 - safety_margin)
        
        clamped_x = max(min_x, min(x, max_x))
        clamped_y = max(min_y, min(y, max_y))
        
        return (clamped_x, clamped_y)

    def _map_point_to_screen(self, img_point: Tuple[int, int]) -> Tuple[int, int]:
        """Maps a point from image coordinates to screen coordinates - single workspace, no panning."""
        if not self._workspace_ready() or not self.image_dims:
            return (0, 0)

        img_x, img_y = img_point
        img_w, img_h = self.image_dims
        
        # Calculate offset from image center
        img_center_x, img_center_y = img_w / 2.0, img_h / 2.0
        offset_x = float(img_x) - img_center_x
        offset_y = float(img_y) - img_center_y
        
        # Scale to screen coordinates (entire image fits in workspace)
        screen_offset_x = offset_x * self.pixels_per_mm
        screen_offset_y = offset_y * self.pixels_per_mm
        
        # Map to workspace center (no panning, single workspace)
        work_x = int(round(self.workspace_center[0] + screen_offset_x))
        work_y = int(round(self.workspace_center[1] + screen_offset_y))

        return self._clamp_point(work_x, work_y)

    def _process_image(self, image_path: str) -> Tuple[Optional[str], Optional[Tuple[int, int]]]:
        """Deskews, cleans, and returns the path and dimensions of the processed image."""
        if not HAVE_OPENCV:
            log_message("OpenCV not found. Skipping image processing.")
            try:
                with Image.open(image_path) as img:
                    return image_path, img.size
            except Exception as e:
                log_message(f"Failed to get image size with PIL: {e}")
                return None, None
        
        try:
            log_message(f"Processing image: {image_path}")
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                log_message("Failed to load image for processing.")
                return None, None

            h, w = img.shape
            dims = (w, h)

            # 1. Deskew
            angle = self._get_skew_angle(img)
            if abs(angle) > Config.DESKEW_THRESHOLD:
                log_message(f"Image is skewed by {angle:.2f} degrees. Correcting...")
                img = self._rotate_image(img, angle)
            else:
                log_message("Image orientation is acceptable. No deskew needed.")

            # 2. Minimal noise reduction - preserve detail
            img = cv2.medianBlur(img, 3)
            
            # 3. Light sharpening only
            kernel = np.array([[0,-1,0],
                              [-1, 5,-1],
                              [0,-1,0]])
            img = cv2.filter2D(img, -1, kernel)

            # Save the processed image
            os.makedirs(Config.TARGET_IMAGES_DIR, exist_ok=True)
            processed_path = os.path.join(Config.TARGET_IMAGES_DIR, "processed_image.png")
            cv2.imwrite(processed_path, img)
            log_message(f"Processed image saved to: {processed_path}")
            return processed_path, dims

        except Exception as e:
            log_message(f"Error during image processing: {e}")
            return None, None

    def _get_skew_angle(self, img: "Any") -> float:
        """Calculates the skew angle of the image using Hough Line Transform."""
        # Invert image (lines are white on black) and find edges
        img_inv = cv2.bitwise_not(img)
        edges = cv2.Canny(img_inv, 50, 150, apertureSize=3)
        
        lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=100, minLineLength=100, maxLineGap=10)
        if lines is None:
            return 0.0

        angles = []
        for line in lines:
            x1, y1, x2, y2 = line[0]
            angle = np.rad2deg(np.arctan2(y2 - y1, x2 - x1))
            angles.append(angle)

        # We are interested in lines close to horizontal or vertical
        filtered_angles = [a for a in angles if abs(a) < 45 or abs(abs(a) - 90) < 45]
        if not filtered_angles:
            return 0.0
            
        # Get the median angle to find the dominant orientation
        median_angle = np.median(filtered_angles)
        
        # Correct for near-90-degree angles
        if abs(median_angle) > 45:
            median_angle = -(90 - abs(median_angle)) * np.sign(median_angle)
            
        return median_angle

    def _rotate_image(self, img: "Any", angle: float) -> "Any":
        """Rotates the image to correct for skew."""
        (h, w) = img.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        # Use black background for rotated image
        return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)

    def _extract_lines_from_image(self, image_path: str) -> List[List[Tuple[int, int]]]:
        """Extracts line segments from a processed image."""
        if not HAVE_OPENCV:
            log_message("OpenCV not found. Cannot extract lines.")
            return []
        
        try:
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            
            # Simple binary thresholding - no morphological operations
            _, binary = cv2.threshold(img, Config.LINE_DETECTION_THRESHOLD, 255, cv2.THRESH_BINARY_INV)
            
            # Find contours with maximum precision - no approximation during detection
            contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
            
            lines = []
            total_contours = len(contours)
            
            for idx, contour in enumerate(contours):
                if len(contour) < 2:
                    continue
                
                # Calculate perimeter and skip very small contours
                perimeter = cv2.arcLength(contour, closed=False)
                if perimeter < Config.MIN_CONTOUR_LENGTH:
                    continue
                
                # Apply Douglas-Peucker with adaptive epsilon
                epsilon = Config.CONTOUR_EPSILON_FACTOR * perimeter
                simplified_contour = cv2.approxPolyDP(contour, epsilon, closed=False)
                
                # Convert to list of tuples
                points = [tuple(p[0]) for p in simplified_contour]
                
                # Apply angle-based filtering to remove zigzags
                if len(points) > 2:
                    points = self._simplify_contour_by_angle(points)
                
                # Add intermediate points only for very long segments
                if len(points) > 2:
                    points = self._ensure_segment_density(points)
                
                # Final validation - must have at least 2 points
                if len(points) >= 2:
                    lines.append(points)
            
            log_message(f"Extracted {len(lines)} valid lines from {total_contours} contours")
            
            # Sort lines by architectural priority (large structures first)
            return self._sort_lines_by_priority(lines)

        except Exception as e:
            log_message(f"Error extracting lines: {e}")
            return []

    def _sort_lines_by_priority(self, lines: List[List[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
        """Sorts lines based on size to draw large structures first."""
        if not lines: return []

        shape_data = []
        for line in lines:
            xs = [p[0] for p in line]
            ys = [p[1] for p in line]
            width = max(xs) - min(xs)
            height = max(ys) - min(ys)
            # Use diagonal of bounding box as a measure of size
            size = (width**2 + height**2)**0.5
            shape_data.append({'line': line, 'size': size})
        
        # Sort descending by size
        shape_data.sort(key=lambda s: s['size'], reverse=True)
        
        return [s['line'] for s in shape_data]

    def _capture_screenshot(self) -> Optional[str]:
        """Captures the full screen."""
        try:
            img = pag.screenshot()
            os.makedirs(Config.SCREENSHOT_DIR, exist_ok=True)
            filename = f"batch_{self.batch_count:03d}_snapshot.png"
            path = os.path.join(Config.SCREENSHOT_DIR, filename)
            img.save(path)
            log_message(f"Screenshot saved: {filename}")
            return path
        except Exception as e:
            log_message(f"Screenshot failed: {e}")
            return None

    def toggle_polar(self):
        """Toggles AutoCAD's Polar Tracking mode (F10)."""
        self.is_polar_on = not self.is_polar_on
        log_message(f"F10 pressed: Toggling Polar Tracking -> {'ON' if self.is_polar_on else 'OFF'}")
        pag.press('f10')
        time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))

    def toggle_osnap(self):
        """Toggles AutoCAD's Object Snap mode (F3)."""
        self.is_osnap_on = not self.is_osnap_on
        log_message(f"F3 pressed: Toggling Object Snap -> {'ON' if self.is_osnap_on else 'OFF'}")
        pag.press('f3')
        time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))

    def toggle_ortho(self):
        """Toggles AutoCAD's Ortho mode (F8)."""
        self.is_ortho_on = not self.is_ortho_on
        log_message(f"F8 pressed: Toggling Ortho Mode -> {'ON' if self.is_ortho_on else 'OFF'}")
        pag.press('f8')
        time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))

    def toggle_snap(self):
        """Toggles AutoCAD's Grid Snap mode (F7)."""
        self.is_snap_on = not self.is_snap_on
        log_message(f"F7 pressed: Toggling Snap Mode -> {'ON' if self.is_snap_on else 'OFF'}")
        pag.press('f7')
        time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))


def main():
    """Entry point and argument parsing."""
    parser = argparse.ArgumentParser(description="AutoCAD Architect Pro v2.0")
    parser.add_argument("--image", help="Path to a local PNG/JPG image to trace.")
    parser.add_argument("--speed", choices=["fast","normal","human","slow","max","turbo"], default="normal",
                        help="Speed profile: fast/max/turbo for minimal delays, normal for balanced, human/slow for visible pacing.")
    args = parser.parse_args()

    image_file = args.image
    if not image_file:
        log_message("No image provided via command line. Opening file dialog...")
        image_file = prompt_for_image_file()

    if not image_file:
        log_message("No image selected. Exiting.")
        return

    # Apply chosen speed profile before constructing the app so all timing is in place
    apply_speed_profile(args.speed)

    try:
        log_message(f"Speed profile set: {args.speed}")
        app = AutoCADArchitect(image_path=image_file)
        app.run()
    except Exception as e:
        log_message(f"\nFATAL ERROR: An unexpected error occurred: {e}")
        import traceback
        log_message(traceback.format_exc())
    finally:
        log_message("Script finished.")


if __name__ == "__main__":
    main()
