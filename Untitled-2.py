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
import sys
import time
import random
import atexit
import shutil
import argparse
import webbrowser
import importlib.util
import re
import ctypes
import base64
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

# Third-party libraries (ensure installed: pip install pyautogui pynput pillow opencv-python requests)
import pyautogui as pag
from PIL import Image, ImageDraw, ImageTk
import tkinter as tk
from tkinter import filedialog
import win32com.client

# For API requests
try:
    import requests
except ImportError:
    print("Warning: requests not found. Some API features may be disabled. `pip install requests`")
    requests = None

# Google Gemini API for image generation
try:
    from google import genai
    from google.genai import types
    HAVE_GEMINI = True
except ImportError:
    print("Warning: google-genai not found. Image generation will be disabled. `pip install google-genai`")
    HAVE_GEMINI = False
    genai = None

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
    # Google Gemini API Configuration
    GEMINI_API_KEY = "AIzaSyCDCaTRDEo3WqGfn7VKeVria1Oi_0WtZZQ"  # Set your Gemini API key
    GEMINI_IMAGE_MODEL = "gemini-2.0-flash-exp"  # Gemini image generation model
    GEMINI_CHAT_MODEL = "gemini-2.0-flash-exp"  # For context-aware descriptions
    
    # AutoCAD Desktop is assumed to be open, so no URL is needed.
    # AUTOCAD_URL = "https://web.autocad.com/"
    
    # AI provider info is removed as we are focusing on static image tracing.
    # PROVIDER = "perplexity"
    # API_KEY = "..."
    # PERPLEXITY_IMAGE_MODEL = "sonar-pro"

    # Timing & Performance - Optimized for a balance of speed and human-like feel
    DELAY_COMMAND_CHAR = (0.005, 0.015)   # Time between typing characters in a command
    DELAY_COMMAND_CONFIRM = (0.05, 0.1) # Pause after hitting enter on a command
    DELAY_AFTER_CLICK = (0.005, 0.015)    # Pause after a mouse click
    DELAY_AFTER_KEY = (0.005, 0.01)      # Pause after a key press like 'enter' or 'esc'
    MOUSE_DURATION = (0.05, 0.15)         # Duration of mouse movement for a smoother glide
    EDGE_MARGIN = 50

    # Batch Strategy
    BATCH_SIZE = 200
    MIN_BATCH_DELAY = 1.5
    MAX_ITERATIONS = 10  # Maximum passes through all lines
    DRAW_RETRY_ATTEMPTS = 3  # Retry drawing each line this many times
    
    # Workspace Configuration
    WORKSPACE_SIZE = 1024  # Fixed workspace: 1024x1024 pixels
    WORKSPACE_USABLE_PERCENT = 0.9  # Use 90% of workspace (922x922) for drawing area

    # Paths
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    SCREENSHOT_DIR = os.path.join(SCRIPT_DIR, "autocad_screenshots")
    TARGET_IMAGES_DIR = os.path.join(SCRIPT_DIR, "target_images")
    GENERATED_IMAGES_DIR = os.path.join(SCRIPT_DIR, "generated_images")
    LOG_FILE = os.path.join(SCRIPT_DIR, "architect_pro.log")

    # Image Processing
    PROCESSED_IMAGE_SIZE = (800, 600)
    DESKEW_THRESHOLD = 0.5  # Angle in degrees to trigger deskew
    LINE_DETECTION_THRESHOLD = 50
    COLLINEARITY_THRESHOLD_SQ = 25 # Threshold for determining if a polyline is straight
    MIN_LINE_LENGTH_FOR_POLYLINE = 20 # Lines shorter than this will be single lines if possible
    
    # Contour Filtering - Remove noise and unwanted artifacts
    MIN_CONTOUR_AREA = 25  # Minimum area in pixels to consider a contour (filters noise)
    MIN_CONTOUR_LENGTH = 10  # Minimum perimeter length in pixels
    MAX_ASPECT_RATIO = 100  # Filter out extremely thin artifacts
    
    # Contour Simplification - Higher values = fewer points = faster but less accurate
    CONTOUR_EPSILON_FACTOR = 0.002  # Balanced precision - removes noise while keeping details
    MIN_ANGLE_CHANGE_DEGREES = 2.0  # Filter out micro-angles (reduced unnecessary points)
    MAX_SEGMENT_LENGTH = 30  # Balanced segment density
    
    # Proximity-based drawing
    PROXIMITY_CLUSTER_ENABLED = True  # Use proximity-based line ordering

    # AutoCAD Commands & Keys
    COMMANDS = {
        "L": "Line", "C": "Circle", "REC": "Rectangle", "PL": "Polyline",
        "A": "Arc", "EL": "Ellipse", "H": "Hatch", "M": "Move", "CO": "Copy",
        "TR": "Trim", "O": "Offset", "E": "Erase", "Z": "Zoom", "P": "Pan"
    }
    KEYS = ["enter", "space", "tab", "esc", "f7", "f8"]


# ============================================================================
# IMAGE GENERATION WITH CONTEXT (Using Google Gemini)
# ============================================================================

# Global conversation history for multi-floor context
conversation_history = []

def enhance_prompt_with_context(user_description: str, floor_number: int) -> str:
    """
    Uses Gemini to enhance the prompt with context from previous floors.
    Returns an optimized prompt for image generation.
    """
    if not HAVE_GEMINI:
        return user_description
    
    try:
        # Configure Gemini client
        client = genai.Client(api_key=Config.GEMINI_API_KEY)
        
        # Build context-aware system message with precise architectural specifications
        system_msg = (
            "You are an architectural AI assistant helping to create floor plans for a multi-story building. "
            "The user will describe a floor, and you should create a detailed, technical prompt "
            "to generate an architectural floor plan. Maintain consistency with previous floors mentioned in the conversation. "
            "Your response should be a single, detailed prompt optimized for floor plan generation.\n\n"
            "CRITICAL: Always include these specifications in your prompt:\n"
            "Generate a detailed, architect-designed floor plan with a black background and sharp white lines. "
            "Use consistent line widths—main walls at 0.8-1.2 mm, secondary walls and fixtures at 0.3-0.5 mm, "
            "and doors/windows clearly defined. Include accurate room layouts, dimensions, furniture, and architectural symbols. "
            "The plan must be ready for real use, precise, and free from random or AI-generated inaccuracies."
        )
        
        # Build conversation context
        if not conversation_history:
            conversation_history.append({"role": "user", "parts": [system_msg]})
        
        # Add user message with floor context
        user_msg = f"Floor {floor_number}: {user_description}"
        conversation_history.append({"role": "user", "parts": [user_msg]})
        
        # Build messages for Gemini
        contents = []
        for msg in conversation_history:
            contents.append(msg["parts"][0])
        
        log_message("Enhancing prompt with AI context...")
        response = client.models.generate_content(
            model=Config.GEMINI_CHAT_MODEL,
            contents="\n\n".join(contents)
        )
        
        enhanced_prompt = response.text.strip()
        
        # Add assistant response to history
        conversation_history.append({"role": "model", "parts": [enhanced_prompt]})
        
        log_message(f"Enhanced prompt: {enhanced_prompt}")
        return enhanced_prompt
            
    except Exception as e:
        log_message(f"Error enhancing prompt: {e}")
        return user_description


def generate_image_from_prompt(prompt: str, floor_number: int = 1, use_context: bool = False) -> Optional[str]:
    """
    Generates an image using Google Gemini from a text prompt.
    Optionally uses Gemini context for multi-floor consistency.
    Returns the path to the saved image file.
    """
    if not HAVE_GEMINI:
        log_message("ERROR: google-genai library not installed. Cannot generate image.")
        log_message("Install with: pip install google-genai")
        return None
    
    if not Config.GEMINI_API_KEY or Config.GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
        log_message("ERROR: GEMINI_API_KEY not set in Config class.")
        return None
    
    # Enhance prompt with context if requested
    if use_context:
        prompt = enhance_prompt_with_context(prompt, floor_number)
    else:
        # Add architectural specifications to direct prompts
        prompt = (
            f"Generate a detailed, architect-designed floor plan with a black background and sharp white lines. "
            f"Use consistent line widths—main walls at 0.8-1.2 mm, secondary walls and fixtures at 0.3-0.5 mm, "
            f"and doors/windows clearly defined. Include accurate room layouts, dimensions, furniture, and architectural symbols. "
            f"The plan must be ready for real use, precise, and free from random or AI-generated inaccuracies. "
            f"{prompt}"
        )
    
    log_message(f"Generating Floor {floor_number} image from prompt: '{prompt}'")
    
    try:
        # Configure Gemini client
        client = genai.Client(api_key=Config.GEMINI_API_KEY)
        
        log_message("Sending request to Gemini API...")
        response = client.models.generate_content(
            model=Config.GEMINI_IMAGE_MODEL,
            contents=prompt
        )
        
        # Extract image data from response
        image_parts = [
            part
            for part in response.parts
            if part.inline_data
        ]
        
        if not image_parts:
            log_message("ERROR: No image data in Gemini API response")
            return None
        
        # Get the first image
        image_part = image_parts[0]
        image = image_part.as_image()
        
        # Save the image
        os.makedirs(Config.GENERATED_IMAGES_DIR, exist_ok=True)
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        filename = f"floor_{floor_number}_{timestamp}.png"
        filepath = os.path.join(Config.GENERATED_IMAGES_DIR, filename)
        
        image.save(filepath)
        
        log_message(f"Image generated successfully: {filepath}")
        
        return filepath
        
    except Exception as e:
        log_message(f"ERROR: Image generation failed: {e}")
        import traceback
        log_message(traceback.format_exc())
        return None


# ============================================================================
# UI COMPONENTS
# ============================================================================

def prompt_for_description(floor_number: int = 1, has_previous_context: bool = False) -> Optional[str]:
    """Opens a GUI dialog to get a detailed description for image generation."""
    root = tk.Tk()
    root.title(f"AutoCAD Architect Pro - Floor {floor_number} Description")
    root.geometry("600x450")
    root.resizable(True, True)
    
    # Center the window
    root.update_idletasks()
    width = 600
    height = 450
    x = (root.winfo_screenwidth() // 2) - (width // 2)
    y = (root.winfo_screenheight() // 2) - (height // 2)
    root.geometry(f'{width}x{height}+{x}+{y}')
    
    result = {"description": None}
    
    # Title label
    title_text = f"Describe Floor {floor_number}" + (" (AI remembers previous floors)" if has_previous_context else "")
    title_label = tk.Label(
        root, 
        text=title_text,
        font=("Arial", 16, "bold"),
        pady=10
    )
    title_label.pack()
    
    # Instructions
    context_note = "\nAI will maintain consistency with previous floors." if has_previous_context else ""
    instructions = tk.Label(
        root,
        text=f"Provide a detailed description of Floor {floor_number}.\n"
             "Be specific about rooms, dimensions, features, and style.\n"
             f"Example: 'Office space with 3 meeting rooms, open workspace, bathrooms'{context_note}",
        font=("Arial", 9),
        justify=tk.LEFT,
        pady=5
    )
    instructions.pack()
    
    # Text area frame
    text_frame = tk.Frame(root)
    text_frame.pack(padx=20, pady=10, fill=tk.BOTH, expand=True)
    
    # Scrollbar
    scrollbar = tk.Scrollbar(text_frame)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    
    # Text widget
    text_widget = tk.Text(
        text_frame,
        font=("Arial", 10),
        wrap=tk.WORD,
        yscrollcommand=scrollbar.set,
        height=10
    )
    text_widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.config(command=text_widget.yview)
    text_widget.focus_set()  # Set focus to text widget
    
    # Button frame
    button_frame = tk.Frame(root)
    button_frame.pack(pady=10)
    
    def on_generate():
        description = text_widget.get("1.0", tk.END).strip()
        if description:
            result["description"] = description
            root.destroy()
        else:
            from tkinter import messagebox
            messagebox.showwarning("Input Required", "Please enter a description before generating.")
    
    def on_cancel():
        result["description"] = None
        root.destroy()
    
    # Generate button
    button_text = f"Generate Floor {floor_number} (HD 1024x1024)"
    generate_btn = tk.Button(
        button_frame,
        text=button_text,
        command=on_generate,
        font=("Arial", 11, "bold"),
        bg="#4CAF50",
        fg="white",
        padx=20,
        pady=10
    )
    generate_btn.pack(side=tk.LEFT, padx=5)
    
    # Cancel button
    cancel_btn = tk.Button(
        button_frame,
        text="Cancel",
        command=on_cancel,
        font=("Arial", 11),
        padx=20,
        pady=10
    )
    cancel_btn.pack(side=tk.LEFT, padx=5)
    
    # Info label
    context_info = " Context from previous floors will be used." if has_previous_context else ""
    info_label = tk.Label(
        root,
        text=f"Note: AI will generate Floor {floor_number} at maximum resolution.{context_info}",
        font=("Arial", 8),
        fg="gray"
    )
    info_label.pack(pady=5)
    
    # Keep window on top
    root.lift()
    root.attributes('-topmost', True)
    root.after_idle(root.attributes, '-topmost', False)
    
    root.mainloop()
    
    try:
        root.destroy()
    except:
        pass
    
    return result["description"]


def prompt_for_image_file() -> Optional[str]:
    """Opens a GUI dialog to select an image file."""
    root = tk.Tk()
    root.withdraw()  # Hold the main window
    
    # Ask for the file
    filepath = filedialog.askopenfilename(
        title="Select a Floor Plan Image to Trace",
        filetypes=[("Image Files", "*.png *.jpg *.jpeg *.bmp"), ("All files", "*.*")]
    )
    
    # If cancelled, show information dialog
    if not filepath:
        from tkinter import messagebox
        messagebox.showinfo(
            "AutoCAD Architect Pro",
            "AutoCAD Architect Pro - Floor Plan Automation\n\n"
            "This script automatically traces floor plans in AutoCAD.\n\n"
            "Usage:\n"
            "  • Interactive mode: python autocad_architect_pro.py\n"
            "  • With image file: python autocad_architect_pro.py --image <path>\n"
            "  • With AI generation: python autocad_architect_pro.py --prompt \"<description>\"\n"
            "  • AI interactive: python autocad_architect_pro.py --generate\n\n"
            "Features:\n"
            "  • Continuous iteration until all lines are drawn\n"
            "  • Entire floor plan fits in single 1024x1024 workspace\n"
            "  • Smart scaling for any image resolution\n"
            "  • Hotkeys: F1=Calibrate, F2=Stop, F3/F7/F8/F10=Toggles\n\n"
            "No image was selected. Script will now exit."
        )
    
    root.destroy()
    return filepath if filepath else None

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
    # Replace unicode characters that might cause encoding issues on Windows
    safe_message = message.replace('✓', '[OK]').replace('⚠', '[WARNING]').replace('❌', '[ERROR]')
    print(safe_message)
    with open(Config.LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {safe_message}\n")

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
        self.pause_event = False  # Start UNPAUSED - ready to execute immediately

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

        # Drawing state
        self.drawn_mask: Optional[np.ndarray] = None
        self.batch_count = 0
        self.total_steps_executed = 0
        self.current_target_lines: Optional[List] = None
        self.current_target_offset = 0
        self.iteration_count = 0
        self.line_attempt_counts: Dict[int, int] = {}  # Track attempts per line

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

    def _on_key(self, key):
        """Handles global hotkey presses."""
        try:
            if key == keyboard.Key.f2:
                log_message("F2 pressed: Stop signal received.")
                self.stop_event = True
            elif key == keyboard.Key.f1:
                # F1 is ONLY for initial calibration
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
            "  @@@@   @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@\n"
            " @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@\n"
            "@@      @@      @@      @@      @@      @@      @@      @@      @@      @@   \n"
            "@@  @@@ @@  @@@ @@  @@@ @@  @@@ @@  @@@ @@  @@@ @@  @@@ @@  @@@ @@  @@@ @@  \n"
            " @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@ @@  @@\n"
            "  @@@@   @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@  @@@@\n"
            "\n"
            "  ######   ##     ## ######## ########  ##       ##  ######  ##     ## ##\n"
            " ##    ##  ##     ##    ##    ##     ## ##       ## ##    ## ##     ## ##\n"
            " ##        ##     ##    ##    ##     ## ##       ## ##       ##     ## ##\n"
            " ##   #### ##     ##    ##    ########  ##       ## ##       ######### ##\n"
            " ##    ##  ##     ##    ##    ##   ##   ##       ## ##       ##     ## ##\n"
            " ##    ##  ##     ##    ##    ##    ##  ##       ## ##    ## ##     ## ##\n"
            "  ######    #######     ##    ##     ## ########  ##  ######  ##     ## ########\n"
            "\n"
            "  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$\n"
            " $$      $$      $$      $$      $$      $$      $$      $$      $$      $$      \n"
            " $$  $$$ $$  $$$ $$  $$$ $$  $$$ $$  $$$ $$  $$$ $$  $$$ $$  $$$ $$  $$$ $$  $$$\n"
            " $$   $$ $$   $$ $$   $$ $$   $$ $$   $$ $$   $$ $$   $$ $$   $$ $$   $$ $$   $$\n"
            "  $$$$$$   $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$  $$$$$$\n"
            "\n"
            "   AUTOCLIKS by PRI - ARCHITECT PRO v2.0\n"
        )
        print(banner)

    def run(self):
        """The main execution loop with continuous iteration."""
        print_status("Mode", "Static Image Tracing - CONTINUOUS ITERATION")
        print_status("Input", self.static_image_path)
        print("-" * 80)

        self._calibrate_workspace()

        if self.stop_event:
            log_message("Calibration cancelled. Exiting.")
            return

        if self.workspace_center:
            log_message("Clicking center to focus AutoCAD window.")
            pag.click(self.workspace_center[0], self.workspace_center[1])

        log_message("Starting automation loop in 5 seconds...")
        time.sleep(5)

        # CONTINUOUS ITERATION LOOP
        while not self.stop_event:
            self.iteration_count += 1
            log_message(f"\n{'='*80}")
            log_message(f"ITERATION {self.iteration_count} - Scanning for undrawn lines...")
            log_message(f"{'='*80}")
            
            iteration_lines_drawn = 0
            
            while not self.stop_event:
                steps = self._get_next_batch()

                if not steps:
                    # Check if truly complete
                    if self.current_target_lines:
                        total_undrawn = len([l for l in self.current_target_lines if not self._is_line_drawn(l)])
                        
                        if total_undrawn == 0:
                            log_message(f"[OK] ITERATION {self.iteration_count} COMPLETE - All {len(self.current_target_lines)} lines drawn!")
                            break
                        else:
                            log_message(f"Iteration {self.iteration_count} finished - {total_undrawn} lines still undrawn")
                            break
                    else:
                        log_message("No more steps to execute.")
                        break

                executed_count = self._execute_batch(steps)
                iteration_lines_drawn += executed_count
                
                if executed_count == 0 and not self.stop_event:
                    log_message("Batch failed to execute any steps. Continuing...")
                    time.sleep(Config.MIN_BATCH_DELAY)

            # Check if we should continue iterating
            if self.current_target_lines:
                total_undrawn = len([l for l in self.current_target_lines if not self._is_line_drawn(l)])
                
                if total_undrawn == 0:
                    log_message(f"\n{'='*80}")
                    log_message(f"SUCCESS! All {len(self.current_target_lines)} lines have been drawn!")
                    log_message(f"Total iterations: {self.iteration_count}")
                    log_message(f"{'='*80}\n")
                    
                    # Reset for verification pass
                    log_message("Resetting mask for verification pass...")
                    time.sleep(2)
                    self.drawn_mask = np.zeros((self.image_dims[1], self.image_dims[0]), dtype=np.uint8)
                    self.line_attempt_counts.clear()
                    self.current_target_offset = 0
                    self.iteration_count = 0
                    continue
                
                if self.iteration_count >= Config.MAX_ITERATIONS:
                    log_message(f"\n{'='*80}")
                    log_message(f"WARNING: Reached maximum iterations ({Config.MAX_ITERATIONS})")
                    log_message(f"Lines still undrawn: {total_undrawn}/{len(self.current_target_lines)}")
                    log_message(f"{'='*80}\n")
                    
                    # Reset and try again
                    log_message("Resetting and starting fresh iteration cycle...")
                    time.sleep(2)
                    self.drawn_mask = np.zeros((self.image_dims[1], self.image_dims[0]), dtype=np.uint8)
                    self.line_attempt_counts.clear()
                    self.current_target_offset = 0
                    self.iteration_count = 0
                    continue

        print_header("Script Stopped (F2 pressed)")
        self._allow_sleep()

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
            # Fixed workspace dimensions: 1024x1024 pixels
            self.workspace_dims = (1024, 1024)
            log_message(f"Workspace dimensions set to: {self.workspace_dims[0]}x{self.workspace_dims[1]} pixels")

    def _get_next_batch(self) -> List[Dict]:
        """Gets the next batch of drawing steps from the image - entire image fits in 1024x1024 workspace."""
        
        # If this is the first run, process the image and calculate scale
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
            if self.workspace_dims:
                usable_size = Config.WORKSPACE_SIZE * Config.WORKSPACE_USABLE_PERCENT  # 922x922 pixels
                scale_x = self.image_dims[0] / usable_size
                scale_y = self.image_dims[1] / usable_size
                self.pixels_per_mm = max(scale_x, scale_y)
                log_message(f"Entire image will fit in {Config.WORKSPACE_SIZE}x{Config.WORKSPACE_SIZE} workspace")
                log_message(f"Image dimensions: {self.image_dims[0]}x{self.image_dims[1]} pixels")
                log_message(f"Scale: 1mm = {self.pixels_per_mm:.4f} image pixels")
            
            self.current_target_offset = 0
        
        # Get undrawn lines from current offset
        remaining_lines = []
        for i in range(self.current_target_offset, len(self.current_target_lines)):
            line = self.current_target_lines[i]
            if not self._is_line_drawn(line):
                remaining_lines.append(line)
        
        if not remaining_lines:
            log_message("All lines have been drawn!")
            return []
        
        # Build a batch of steps
        steps, lines_used = self._build_steps_from_lines_batch(remaining_lines, Config.BATCH_SIZE)
        self.current_target_offset += lines_used
        
        return steps

    def _execute_command(self, name: str):
        """Executes an AutoCAD command shortcut."""
        name = str(name).strip().upper()
        if not name or name not in Config.COMMANDS:
            log_message(f"Invalid command: '{name}'")
            return False
        
        log_message(f"Command: {name} ({Config.COMMANDS[name]})")
        
        # Press ESC to cancel any active tool
        pag.press("esc")
        time.sleep(0.1)
        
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
        time.sleep(random.uniform(*Config.DELAY_AFTER_KEY))
        return True

    def _execute_move(self, mode: str, params: Dict):
        """Moves the mouse with precision and human-like motion."""
        if not self._workspace_ready(): return False

        # For autonomous mode, all moves are absolute based on calculation
        x, y = int(params.get("x", 0)), int(params.get("y", 0))

        try:
            # Use easeInOutQuad for smooth, human-like acceleration and deceleration
            pag.moveTo(x, y, duration=random.uniform(*Config.MOUSE_DURATION), tween=pag.easeInOutQuad)
            time.sleep(0.01)
            
            # Precision correction: ensure exact position
            actual_x, actual_y = pag.position()
            if abs(actual_x - x) > 1 or abs(actual_y - y) > 1:
                # Direct move to exact position
                pag.moveTo(x, y, duration=0.02)
                time.sleep(0.01)
            
            return True
        except Exception as e:
            log_message(f"Mouse move failed: {e}")
            return False

    def _execute_click(self):
        """Executes a click at the current mouse position."""
        if not self._workspace_ready(): return False
        
        time.sleep(random.uniform(0.01, 0.03)) # Pre-click settle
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

            progress = f"[{i}/{total_in_batch}] ({(i / total_in_batch) * 100:.1f}%)"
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
            if len1_sq < 9 or len2_sq < 9:  # Less than 3 pixels (increased from 2)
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
            
            # Keep point if angle change is significant OR if segments are long enough
            # This prevents removing important points on long straight sections
            if angle_deg >= Config.MIN_ANGLE_CHANGE_DEGREES or (len1 > 50 and len2 > 50):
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

    def _build_steps_from_lines(self, lines: List[List[Tuple[int, int]]]) -> Tuple[List[Dict], int]:
        """
        Converts detected lines into AutoCAD steps, preventing duplicates.
        Uses only LINE and POLYLINE.
        """
        steps: List[Dict] = []
        lines_processed_count = 0
        
        for line_points in lines:
            lines_processed_count += 1
            if len(line_points) < 2:
                continue

            # Check if this line has already been substantially drawn
            if self._is_line_drawn(line_points):
                continue

            # Ensure left-to-right drawing for consistency
            if line_points[0][0] > line_points[-1][0]:
                line_points.reverse()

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

    def _build_steps_from_lines_batch(self, lines: List[List[Tuple[int, int]]], max_steps: int) -> Tuple[List[Dict], int]:
        """
        Builds a batch of steps from lines, respecting the max_steps limit.
        Tracks attempt counts and retries failed lines.
        """
        steps: List[Dict] = []
        lines_processed_count = 0
        
        for line_idx, line_points in enumerate(lines):
            if len(line_points) < 2:
                continue

            # Check if already drawn
            if self._is_line_drawn(line_points):
                continue
            
            # Track attempts for this line
            line_id = id(line_points)  # Use object id as unique identifier
            if line_id not in self.line_attempt_counts:
                self.line_attempt_counts[line_id] = 0
            
            # Skip if we've exceeded retry attempts
            if self.line_attempt_counts[line_id] >= Config.DRAW_RETRY_ATTEMPTS:
                continue
            
            # Increment attempt count
            self.line_attempt_counts[line_id] += 1

            # Ensure left-to-right drawing
            if line_points[0][0] > line_points[-1][0]:
                line_points.reverse()

            # Use LINE for 2-point segments, POLYLINE for everything else
            is_simple_line = len(line_points) == 2
            points_to_draw = [line_points[0], line_points[-1]] if is_simple_line else line_points
            
            # Start the appropriate command
            steps.append({"a": "cmd", "n": "L" if is_simple_line else "PL"})

            for point in points_to_draw:
                screen_point = self._map_point_to_screen(point)
                steps.append({"a": "mov", "m": "abs", "x": screen_point[0], "y": screen_point[1]})
                steps.append({"a": "clk"})
            
            steps.append({"a": "key", "k": "enter"})

            # Mark as drawn
            self._mark_line_as_drawn(line_points)
            lines_processed_count += 1
            
            # Check if we've hit the batch limit
            if len(steps) >= max_steps:
                break
        
        return steps, lines_processed_count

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
        
        # Calculate vector from where the point is to where we want it (the center)
        drag_vector_x = screen_center_x - target_screen_point[0]
        drag_vector_y = screen_center_y - target_screen_point[1]

        # The drag starts from the current mouse position, let's move it to the target first
        start_drag_pos_x, start_drag_pos_y = target_screen_point
        
        # The end position for the drag operation
        end_drag_pos_x = start_drag_pos_x + drag_vector_x
        end_drag_pos_y = start_drag_pos_y + drag_vector_y

        steps = [
            # Move to the point we want to drag
            {"a": "mov", "m": "abs", "x": start_drag_pos_x, "y": start_drag_pos_y},
        ]

        # Simulate middle-mouse-button drag
        pag.mouseDown(button='middle')
        time.sleep(0.1)
        pag.moveTo(end_drag_pos_x, end_drag_pos_y, duration=0.5, tween=pag.easeInOutQuad)
        time.sleep(0.1)
        pag.mouseUp(button='middle')
        
        # Update our internal model of where the workspace center is now
        if self.workspace_center:
            self.workspace_center = (
                self.workspace_center[0] - drag_vector_x,
                self.workspace_center[1] - drag_vector_y
            )
            log_message(f"Internal workspace center updated to {self.workspace_center} after pan.")

        return steps

    def _is_line_drawn(self, line_points: List[Tuple[int, int]]) -> bool:
        """Checks the drawn_mask to see if a line has already been drawn - STRICT checking."""
        if self.drawn_mask is None or len(line_points) < 2:
            return False
        
        # Check MORE points for thorough verification
        num_checks = min(7, len(line_points))
        drawn_count = 0
        
        for i in range(num_checks):
            idx = int(i * (len(line_points) - 1) / (num_checks - 1)) if num_checks > 1 else 0
            x, y = line_points[idx]
            
            # Bounds check
            if 0 <= y < self.drawn_mask.shape[0] and 0 <= x < self.drawn_mask.shape[1]:
                if self.drawn_mask[y, x] > 0:
                    drawn_count += 1

        # Require 80% of points to be marked as drawn (stricter)
        return drawn_count >= num_checks * 0.8

    def _mark_line_as_drawn(self, line_points: List[Tuple[int, int]]):
        """Marks a line as drawn on the internal mask."""
        if self.drawn_mask is None:
            return
        
        # Convert points to a numpy array for OpenCV
        pts = np.array(line_points, dtype=np.int32).reshape((-1, 1, 2))
        # Draw the polyline on the mask. Thickness > 1 helps cover near-misses.
        cv2.polylines(self.drawn_mask, [pts], isClosed=False, color=255, thickness=3)

    def _clamp_point(self, x: int, y: int) -> Tuple[int, int]:
        """Clamps a point to the workspace boundaries."""
        if not self.workspace_center or not self.workspace_dims:
            # Fallback to screen boundaries
            sw, sh = pag.size()
            return (max(0, min(x, sw - 1)), max(0, min(y, sh - 1)))
        
        # Clamp to workspace dimensions
        cx, cy = self.workspace_center
        w, h = self.workspace_dims
        
        min_x = int(cx - w / 2 + Config.EDGE_MARGIN)
        max_x = int(cx + w / 2 - Config.EDGE_MARGIN)
        min_y = int(cy - h / 2 + Config.EDGE_MARGIN)
        max_y = int(cy + h / 2 - Config.EDGE_MARGIN)
        
        clamped_x = max(min_x, min(x, max_x))
        clamped_y = max(min_y, min(y, max_y))
        
        return (clamped_x, clamped_y)

    def _map_point_to_screen(self, img_point: Tuple[int, int]) -> Tuple[int, int]:
        """Maps a point from image coordinates to absolute screen coordinates with high precision."""
        if not self._workspace_ready() or not self.image_dims: return (0, 0)
        
        img_x, img_y = img_point
        img_w, img_h = self.image_dims
        
        # Center the image coordinate system around (0,0) with float precision
        img_x_centered = float(img_x) - (img_w / 2.0)
        img_y_centered = float(img_y) - (img_h / 2.0)
        
        # Apply scale
        screen_dx = img_x_centered / self.pixels_per_mm
        screen_dy = img_y_centered / self.pixels_per_mm
        
        # Calculate absolute screen coordinates and round
        work_x = int(round(self.workspace_center[0] + screen_dx))
        work_y = int(round(self.workspace_center[1] + screen_dy))
        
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

            # 2. Enhanced Noise Reduction
            # Apply bilateral filter to preserve edges while removing noise
            img = cv2.bilateralFilter(img, 5, 50, 50)
            
            # Apply median blur to remove salt-and-pepper noise
            img = cv2.medianBlur(img, 3)
            
            # Sharpen the image slightly to make lines more distinct
            kernel_sharpen = np.array([[-1,-1,-1],
                                       [-1, 9,-1],
                                       [-1,-1,-1]])
            img = cv2.filter2D(img, -1, kernel_sharpen)

            # Save the processed image
            os.makedirs(Config.TARGET_IMAGES_DIR, exist_ok=True)
            processed_path = os.path.join(Config.TARGET_IMAGES_DIR, "processed_image.png")
            cv2.imwrite(processed_path, img)
            log_message(f"Processed image saved to: {processed_path}")
            return processed_path, dims

        except Exception as e:
            log_message(f"Error during image processing: {e}")
            return None, None

    def _get_skew_angle(self, img: np.ndarray) -> float:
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

    def _rotate_image(self, img: np.ndarray, angle: float) -> np.ndarray:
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
            # Threshold to get black lines on white background, then invert
            _, binary = cv2.threshold(img, Config.LINE_DETECTION_THRESHOLD, 255, cv2.THRESH_BINARY_INV)
            
            # Morphological operations to clean up noise and connect broken lines
            kernel = np.ones((2, 2), np.uint8)
            binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=1)  # Close small gaps
            binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel, iterations=1)   # Remove small noise
            
            # Find contours - Start with CHAIN_APPROX_SIMPLE for better initial reduction
            contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            
            lines = []
            filtered_out = 0
            
            for contour in contours:
                if len(contour) < 2:
                    continue
                
                # Calculate contour properties for filtering
                area = cv2.contourArea(contour)
                perimeter = cv2.arcLength(contour, closed=False)
                
                # Filter 1: Remove tiny noise contours
                if area < Config.MIN_CONTOUR_AREA and perimeter < Config.MIN_CONTOUR_LENGTH:
                    filtered_out += 1
                    continue
                
                # Filter 2: Remove extremely thin artifacts (aspect ratio check)
                x, y, w, h = cv2.boundingRect(contour)
                if w > 0 and h > 0:
                    aspect_ratio = max(w/h, h/w)
                    if aspect_ratio > Config.MAX_ASPECT_RATIO and area < 100:
                        filtered_out += 1
                        continue
                
                # Apply Douglas-Peucker algorithm for initial simplification
                epsilon = Config.CONTOUR_EPSILON_FACTOR * perimeter
                simplified_contour = cv2.approxPolyDP(contour, epsilon, closed=False)
                
                # Convert to list of tuples
                points = [tuple(p[0]) for p in simplified_contour]
                
                # Apply angle-based filtering for even better reduction
                if len(points) > 2:
                    points = self._simplify_contour_by_angle(points)
                
                # Ensure adequate point density on curves
                if len(points) > 2:
                    points = self._ensure_segment_density(points)
                
                if len(points) >= 2:
                    lines.append(points)
            
            log_message(f"Extracted {len(lines)} valid contours (filtered out {filtered_out} noise artifacts)")
            
            # Filter out isolated lines far from main cluster
            lines = self._filter_isolated_lines(lines)
            
            # Sort lines by proximity for natural drawing order
            return self._sort_lines_by_priority(lines)

        except Exception as e:
            log_message(f"Error extracting lines: {e}")
            return []

    def _filter_isolated_lines(self, lines: List[List[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
        """
        Filters out isolated lines that are far from the main cluster.
        These are often noise artifacts or accidental contours.
        """
        if len(lines) < 3:  # Not enough lines to determine isolation
            return lines
        
        # Calculate center of mass for all lines
        all_centers = [self._get_line_center(line) for line in lines]
        
        # Find the median center (robust to outliers)
        median_x = sorted([c[0] for c in all_centers])[len(all_centers) // 2]
        median_y = sorted([c[1] for c in all_centers])[len(all_centers) // 2]
        median_center = (median_x, median_y)
        
        # Calculate typical distance to median center
        distances = []
        for center in all_centers:
            dist = ((center[0] - median_center[0])**2 + (center[1] - median_center[1])**2)**0.5
            distances.append(dist)
        
        distances.sort()
        # Use 75th percentile as threshold (robust outlier detection)
        threshold_idx = int(len(distances) * 0.75)
        distance_threshold = distances[threshold_idx] * 2.5  # 2.5x the typical distance
        
        # Filter out lines that are too far from the main cluster
        filtered_lines = []
        isolated_count = 0
        
        for i, line in enumerate(lines):
            center = all_centers[i]
            dist_to_median = ((center[0] - median_center[0])**2 + (center[1] - median_center[1])**2)**0.5
            
            if dist_to_median < distance_threshold:
                filtered_lines.append(line)
            else:
                isolated_count += 1
        
        if isolated_count > 0:
            log_message(f"Filtered out {isolated_count} isolated lines far from main cluster")
        
        return filtered_lines
    
    def _get_line_center(self, line: List[Tuple[int, int]]) -> Tuple[float, float]:
        """Calculate the center point of a line."""
        xs = [p[0] for p in line]
        ys = [p[1] for p in line]
        return (sum(xs) / len(xs), sum(ys) / len(ys))
    
    def _get_line_distance(self, line1: List[Tuple[int, int]], line2: List[Tuple[int, int]]) -> float:
        """Calculate minimum distance between two lines."""
        # Get all points from both lines
        min_dist = float('inf')
        
        # Check distance between endpoints (faster approximation)
        for p1 in [line1[0], line1[-1]]:
            for p2 in [line2[0], line2[-1]]:
                dist = ((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2)**0.5
                if dist < min_dist:
                    min_dist = dist
        
        return min_dist
    
    def _sort_lines_by_proximity(self, lines: List[List[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
        """
        Sorts lines using proximity-based clustering.
        Draws lines that are close together first, preventing long diagonal artifacts.
        """
        if not lines: return []
        if len(lines) == 1: return lines
        
        # Calculate centers and sizes for all lines
        line_data = []
        for line in lines:
            xs = [p[0] for p in line]
            ys = [p[1] for p in line]
            width = max(xs) - min(xs)
            height = max(ys) - min(ys)
            size = (width**2 + height**2)**0.5
            center = self._get_line_center(line)
            line_data.append({
                'line': line,
                'size': size,
                'center': center,
                'drawn': False
            })
        
        # Sort by size first to identify major structures
        line_data.sort(key=lambda s: s['size'], reverse=True)
        
        # Start with the largest line (usually a major wall)
        sorted_lines = [line_data[0]['line']]
        line_data[0]['drawn'] = True
        
        # Proximity-based drawing order
        while len(sorted_lines) < len(line_data):
            last_line = sorted_lines[-1]
            min_distance = float('inf')
            nearest_idx = -1
            
            # Find the nearest undrawn line
            for i, data in enumerate(line_data):
                if data['drawn']:
                    continue
                
                distance = self._get_line_distance(last_line, data['line'])
                
                # Prioritize nearby lines, but also consider size (larger = more important)
                # Weight: distance is primary, but large structures get bonus
                weighted_score = distance - (data['size'] * 0.01)
                
                if weighted_score < min_distance:
                    min_distance = weighted_score
                    nearest_idx = i
            
            if nearest_idx >= 0:
                sorted_lines.append(line_data[nearest_idx]['line'])
                line_data[nearest_idx]['drawn'] = True
            else:
                break
        
        log_message(f"Lines sorted by proximity clustering for natural drawing order")
        return sorted_lines
    
    def _sort_lines_by_priority(self, lines: List[List[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
        """Wrapper that uses proximity-based sorting for better drawing order."""
        return self._sort_lines_by_proximity(lines)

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


def ask_continue_next_floor() -> bool:
    """Asks user if they want to create another floor."""
    root = tk.Tk()
    root.withdraw()
    from tkinter import messagebox
    
    result = messagebox.askyesno(
        "Floor Complete",
        "Current floor drawing complete!\n\n"
        "Would you like to create another floor?\n\n"
        "The AI will remember the context from previous floors\n"
        "to maintain architectural consistency.",
        icon='question'
    )
    
    root.destroy()
    return result


def main():
    """Entry point and argument parsing."""
    parser = argparse.ArgumentParser(description="AutoCAD Architect Pro v2.0")
    parser.add_argument("--image", help="Path to a local PNG/JPG image to trace.")
    parser.add_argument("--prompt", help="Text prompt to generate floor plan image using ChatGPT API.")
    parser.add_argument("--generate", action="store_true", help="Interactive mode: prompts for detailed description and generates high-res image.")
    args = parser.parse_args()

    image_file = args.image
    floor_number = 1
    use_context = False
    
    # Multi-floor generation loop
    while True:
        # If --generate flag is used, open interactive description dialog
        if args.generate:
            log_message(f"Interactive AI generation mode - Floor {floor_number}...")
            description = prompt_for_description(floor_number, has_previous_context=use_context)
            if description:
                log_message(f"Generating Floor {floor_number} from description: '{description}'")
                image_file = generate_image_from_prompt(description, floor_number, use_context=use_context)
                if not image_file:
                    log_message("Image generation failed. Exiting.")
                    return
                log_message(f"Using generated image: {image_file}")
                use_context = True  # Enable context for subsequent floors
            else:
                log_message("No description provided. Exiting.")
                return
        # If prompt is provided via command line, generate image first
        elif args.prompt and floor_number == 1:
            log_message(f"Prompt mode: Generating image from prompt...")
            image_file = generate_image_from_prompt(args.prompt, floor_number, use_context=False)
            if not image_file:
                log_message("Image generation failed. Exiting.")
                return
            log_message(f"Using generated image: {image_file}")
        
        # If no image and no prompt and no generate flag, open file dialog
        if not image_file and floor_number == 1:
            log_message("No image or prompt provided. Opening file dialog...")
            image_file = prompt_for_image_file()

        if not image_file:
            log_message("No image selected. Exiting.")
            return

        try:
            app = AutoCADArchitect(image_path=image_file)
            app.run()
            
            # After completing a floor in --generate mode, ask if user wants to continue
            if args.generate:
                if ask_continue_next_floor():
                    floor_number += 1
                    image_file = None  # Reset for next floor
                    log_message(f"\n{'='*80}\nStarting Floor {floor_number}...\n{'='*80}\n")
                    continue
                else:
                    log_message("Multi-floor generation complete. Exiting.")
                    break
            else:
                # Single-floor mode, exit after completion
                break
                
        except Exception as e:
            log_message(f"\nFATAL ERROR: An unexpected error occurred: {e}")
            import traceback
            log_message(traceback.format_exc())
            break
    
    log_message("Script finished.")


if __name__ == "__main__":
    main()

def draw_line_com(start, end):
    acad = win32com.client.Dispatch("AutoCAD.Application")
    doc = acad.ActiveDocument
    model_space = doc.ModelSpace
    
    # Draw line using coordinates, not mouse clicks
    line = model_space.AddLine(start, end)
    doc.Regen(1)
