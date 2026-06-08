"""
AutoCAD Architect Pro - v3.0 COM API Edition
Background-capable automation suite using AutoCAD's COM interface.

Key Features in v3.0:
-   **COM API Integration:** Uses AutoCAD's native COM interface for direct drawing
-   **Background Operation:** Works with AutoCAD minimized - true multitasking
-   **10-100x Faster:** No mouse movement delays - instant coordinate-based drawing
-   **More Reliable:** No screen coordinate dependencies or click precision issues
-   **All Original Features:** Image processing, proximity ordering, noise filtering
"""

import os
import sys
import time
import random
import argparse
import shutil
import ctypes
import traceback
import threading
import io
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

# COM API for AutoCAD
import win32com.client
from win32com.client import VARIANT
import pythoncom

# Image processing
from PIL import Image
import tkinter as tk
from tkinter import filedialog, simpledialog
import math

# Google Gemini API for image generation
try:
    from google import genai
    from google.genai import types
    HAVE_GEMINI = True
except ImportError:
    print("Warning: google-genai not found. Image generation will be disabled. `pip install google-genai`")
    HAVE_GEMINI = False
    genai = None

# OpenCV for image processing
try:
    import cv2
    import numpy as np
    HAVE_OPENCV = True
except ImportError:
    print("Warning: opencv-python not found. Advanced image processing will be disabled. `pip install opencv-python`")
    HAVE_OPENCV = False

# ============================================================================
# CONFIGURATION
# ============================================================================

class Config:
    """Static configuration class."""
    # Google Gemini API Configuration
    GEMINI_API_KEY = None  # Legacy direct key (optional)
    GEMINI_IMAGE_MODEL = "gemini-2.0-flash-preview-image-generation"
    GEMINI_CHAT_MODEL = "gemini-2.0-flash-exp"
    GEMINI_MAX_RETRIES = 1
    GEMINI_RETRY_BASE_DELAY = 400.0  # seconds; will back off exponentially if 429
    
    # Drawing Strategy
    BATCH_SIZE = 500  # Increased from 200 - COM is much faster
    MAX_ITERATIONS = 10
    DRAW_RETRY_ATTEMPTS = 3
    
    # Grid Sectioning for Large Images - FULLY ADAPTIVE
    ENABLE_GRID_SECTIONING = False
    AUTO_GRID_SIZE = True  # Automatically determine grid size based on image dimensions
    MANUAL_GRID_ROWS = 3  # Used if AUTO_GRID_SIZE = False
    MANUAL_GRID_COLS = 3  # Used if AUTO_GRID_SIZE = False
    
    # Adaptive section sizing - NO HARD LIMITS
    TARGET_SECTION_SIZE = 800  # Target section dimension (width/height in pixels)
    MIN_SECTION_SIZE = 400     # Minimum section size
    MAX_SECTION_SIZE = 1200    # Maximum section size
    SECTION_OVERLAP = 20       # Pixel overlap between sections to avoid edge artifacts
    
    # Paths
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    TARGET_IMAGES_DIR = os.path.join(SCRIPT_DIR, "target_images")
    GENERATED_IMAGES_DIR = os.path.join(SCRIPT_DIR, "generated_images")
    LOG_FILE = os.path.join(SCRIPT_DIR, "architect_pro_com.log")
    
    # Image Processing - SIMPLE AND EFFECTIVE VECTORIZATION
    DESKEW_THRESHOLD = 0.5
    LINE_DETECTION_THRESHOLD = 50  # Threshold for binary conversion
    
    # Smart Vectorization Mode - Clean skeleton-based tracing
    ENABLE_SMART_VECTORIZATION = True  # Use skeleton tracing for clean output
    USE_SKELETON_CENTERLINE = True  # Extract single-pixel centerlines
    FORCE_STRAIGHT_PATHS = True  # Force nearly straight paths into perfect lines

    # Skeleton Tracing Parameters
    SKELETON_ITERATIONS = 100  # Max iterations for thinning algorithm
    TRACE_MIN_LENGTH = 5  # Minimum path length to keep (pixels)
    
    # Path Simplification - Reduce points while preserving shape
    SIMPLIFY_PATHS = True  # Simplify traced paths
    SIMPLIFICATION_TOLERANCE = 1.0  # Douglas-Peucker epsilon (pixels)
    STRAIGHT_LINE_MAX_DEVIATION = 0.3  # Max deviation (pixels) to consider a path straight
    
    # Legacy unused parameters (kept for compatibility)
    ADAPTIVE_THRESHOLD_BLOCK_SIZE = 11
    ADAPTIVE_THRESHOLD_C = 2
    DETECT_STRAIGHT_LINES = False  # Disabled - skeleton tracing is better
    HOUGH_THRESHOLD = 80
    HOUGH_MIN_LINE_LENGTH = 15
    HOUGH_MAX_LINE_GAP = 3
    MERGE_COLLINEAR_LINES = False
    COLLINEAR_ANGLE_THRESHOLD = 3.0
    COLLINEAR_DISTANCE_THRESHOLD = 8.0
    DETECT_CIRCLES = False
    CIRCLE_MIN_RADIUS = 5
    CIRCLE_MAX_RADIUS = 200
    CIRCLE_PARAM1 = 50
    CIRCLE_PARAM2 = 50
    DETECT_CORNERS = False
    CORNER_QUALITY = 0.01
    CORNER_MIN_DISTANCE = 10
    LINE_FITTING_TOLERANCE = 2.0
    ARC_FITTING_TOLERANCE = 2.0
    STRAIGHTNESS_THRESHOLD = 0.95
    
    # Contour Filtering - MINIMAL FILTERING - CAPTURE EVERYTHING
    MIN_CONTOUR_AREA = 3  # Capture even single pixels
    MIN_CONTOUR_LENGTH = 5  # Minimum contour length (increased to reduce noise)
    MAX_ASPECT_RATIO = 500  # Very high - capture very long thin lines
    
    # Contour Simplification - NO SIMPLIFICATION to preserve all detail
    CONTOUR_EPSILON_FACTOR = 0.5 # Disable simplification completely
    MIN_ANGLE_CHANGE_DEGREES = 0.2# Keep ALL points unless angle change is tiny
    MAX_SEGMENT_LENGTH = 1  # Every pixel (keeps short segments)
    USE_RDPS = True  # Disable Ramer-Douglas-Peucker simplification
    # Optional point smoothing (moving average) to reduce jaggedness
    ENABLE_POINT_SMOOTHING = False  # Disable smoothing to preserve exact pixels
    SMOOTHING_WINDOW = 1  # No smoothing
    
    # Pixel-center offset for smooth drawing
    PIXEL_CENTER_OFFSET = 0.5  # Draw from pixel centers instead of corners
    
    # Contour connectivity - chain adjacent segments into continuous splines
    CHAIN_ADJACENT_CONTOURS = True  # Merge nearby contour endpoints
    CHAIN_MAX_DISTANCE = 5.0  # Maximum pixel distance to chain contours together
    
    # Advanced Curve Detection - SIMPLE AND PRECISE
    USE_EDGE_DETECTION = True  # Primary method
    USE_SKELETON = True  # Disabled - simpler is better
    USE_MULTI_SCALE = True  # Disabled - single scale works best
    COMBINE_METHODS = True  # Use edge detection only
    POINT_SAMPLING_DENSITY = 1  # Every single pixel
    
    # Edge Detection - BALANCED SENSITIVITY
    CANNY_THRESHOLD1 = 50  # Balanced - not too sensitive
    CANNY_THRESHOLD2 = 100  # Good upper threshold
    CANNY_APERTURE = 3
    USE_MULTI_CANNY = False  # Single pass is cleaner
    
    # Drawing Configuration
    TARGET_DRAWING_WIDTH = None  # None = use image pixel dimensions (1:1 scale)
    MAINTAIN_ASPECT_RATIO = True
    FLIP_Y_AXIS = True
    CENTER_DRAWING = False  # Don't center - match image coordinates exactly
    
    # Drawing Speed Control - LIVE DRAWING MODE
    DRAW_DELAY = 0.0  # No delay for maximum speed
    BATCH_REGEN_INTERVAL = 50  # Regen frequently for live visual feedback
    ENABLE_LIVE_DRAWING = True  # Show drawing updates in real-time
    # Drawing Mode Selection - Choose between different line rendering methods
    # Options: "POLYLINE", "SPLINE", "SMOOTH_SPLINE"
    # POLYLINE: Fast, exact vertices, no smoothing (best for small pixel spacing)
    # SPLINE: AutoCAD splines through original pixels (smooth but may overshoot)
    # SMOOTH_SPLINE: Interpolated curve with extra points for ultra-smooth paths
    DRAWING_MODE = "POLYLINE"  # Choose: "POLYLINE", "SPLINE", or "SMOOTH_SPLINE"
    
    # Smooth Spline Interpolation Settings (only used when DRAWING_MODE = "SMOOTH_SPLINE")
    SMOOTH_INTERPOLATION_POINTS = 10  # Number of points to add between each pixel pair
    SMOOTH_CURVE_TYPE = "CATMULL_ROM"  # Options: "CATMULL_ROM", "CUBIC", "LINEAR"
    SMOOTH_CURVE_TENSION = 0.5  # 0.0 = loose, 1.0 = tight (for Catmull-Rom)
    
    # Legacy Spline Settings (used when DRAWING_MODE = "SPLINE")
    USE_SPLINES = True  # Use splines for smooth curves and lines
    USE_SMALL_SEGMENTS = True  # Enable spline-based small-segment drawing when needed
    SPLINE_POINT_SPACING = 0.1  # Ensure at most one pixel between spline fit points
    FORCE_PIXEL_SPLINES = True  # Keep spline fit points exactly as extracted
    AUTO_CLOSE_AUTOCAD = False  # Leave AutoCAD running unless explicitly requested

    # Corner tracing / straightening configuration
    FORCE_CORNER_VECTOR_TRACE = False  # Convert staircase pixel paths into corner-based vectors
    CORNER_SIMPLIFY_EPSILON = 0.75  # Pixel-space epsilon for poly simplification
    STRAIGHT_LINE_DISTANCE_THRESHOLD = 0.6  # Max deviation from straight line before preserving detail
    STRAIGHT_LINE_RELATIVE_TOLERANCE = 0.015  # Relative tolerance (percent of segment length)

    # Long line segmentation
    FORCE_LONG_LINE_PIXEL_SEGMENTS = True  # Break long vectors into pixel-aligned segments
    LONG_LINE_SEGMENT_MAX_LENGTH = 3.0  # Maximum segment length in source pixels
    LONG_LINE_MIN_LENGTH_FOR_SEGMENTS = 5.0  # Only segment paths longer than this (pixels)
    
    # Thick Line Filling - disabled to avoid hatch artifacts
    ENABLE_THICK_LINE_FILLING = False
    THICK_LINE_AREA_THRESHOLD = 100  # Min area to consider as thick
    THICK_LINE_ASPECT_RATIO_MIN = 3
    THICK_LINE_ASPECT_RATIO_MAX = 100
    USE_HATCH_FILL = False  # DISABLED - use centerline + parallel lines instead
    PARALLEL_LINE_SPACING = 3.0  # Spacing between parallel lines in thick areas (pixels)


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

# Global flag to control animation
_animation_active = True
_animation_thread = None

def _animate_spinner(message: str, animation_chars: str = "|/-\\"):
    """Displays an animated spinner in the console."""
    global _animation_active
    idx = 0
    while _animation_active:
        sys.stdout.write(f'\r{message} {animation_chars[idx % len(animation_chars)]}')
        sys.stdout.flush()
        time.sleep(0.1)
        idx += 1
    sys.stdout.write('\r' + ' ' * (len(message) + 5) + '\r')  # Clear line
    sys.stdout.flush()

def start_animation(message: str, animation_chars: str = "|/-\\"):
    """Starts an animated spinner in a separate thread."""
    global _animation_active, _animation_thread
    _animation_active = True
    _animation_thread = threading.Thread(target=_animate_spinner, args=(message, animation_chars))
    _animation_thread.daemon = True
    _animation_thread.start()

def stop_animation():
    """Stops the animated spinner."""
    global _animation_active, _animation_thread
    _animation_active = False
    if _animation_thread:
        _animation_thread.join(timeout=1)

def show_progress_bar(current: int, total: int, label: str = "Progress", bar_length: int = 50):
    """Displays a progress bar in the console with ASCII fallback for non-UTF consoles."""
    if total == 0:
        return

    percent = current / total
    filled_length = int(bar_length * percent)

    # Preferred Unicode bar
    bar_unicode = '█' * filled_length + '░' * (bar_length - filled_length)
    msg_unicode = f'\r{label}: [{bar_unicode}] {current}/{total} ({percent*100:.1f}%)'

    # ASCII fallback
    bar_ascii = '#' * filled_length + '-' * (bar_length - filled_length)
    msg_ascii = f'\r{label}: [{bar_ascii}] {current}/{total} ({percent*100:.1f}%)'

    try:
        sys.stdout.write(msg_unicode)
    except UnicodeEncodeError:
        sys.stdout.write(msg_ascii)
    sys.stdout.flush()

    if current >= total:
        try:
            # Try to end the line respecting console encoding
            sys.stdout.write('\n')
        except UnicodeEncodeError:
            sys.stdout.write('\r\n')
        sys.stdout.flush()

def log_message(message: str, silent: bool = False):
    """Logs a message to file only (not console during animations)."""
    # Replace all unicode characters with ASCII equivalents
    safe_message = (message
                    .replace('✓', '[OK]')
                    .replace('⚠', '[WARNING]')
                    .replace('❌', '[ERROR]')
                    .replace('→', '->')
                    .replace('×', 'x')
                    .replace('°', ' deg'))
    
    # Encode to ASCII, replacing any remaining unicode
    safe_message = safe_message.encode('ascii', 'replace').decode('ascii')
    
    if not silent:
        # Only print if not in animation mode
        if not _animation_active:
            print(safe_message)
    
    try:
        with open(Config.LOG_FILE, "a", encoding="utf-8", errors='replace') as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {safe_message}\n")
    except Exception as e:
        if not silent:
            print(f"[Warning: Could not write to log file: {e}]")


def print_header(title: str):
    """Prints a formatted header."""
    print("\n" + "=" * 80)
    print(f"    {title.upper()}")
    print("=" * 80)


# ============================================================================
# IMAGE GENERATION (Same as before)
# ============================================================================

conversation_history = []

def generate_image_from_prompt(prompt: str, floor_number: int = 1) -> Optional[str]:
    """Generates an image using Google Gemini."""
    if not HAVE_GEMINI:
        log_message("ERROR: google-genai library not installed.")
        return None
    
    print("[AI] Connecting to Gemini API...")
    log_message("Gemini status: initializing client connection", silent=True)

    api_key = (
        os.environ.get("GOOGLE_CLOUD_API_KEY")
        or Config.GOOGLE_CLOUD_API_KEY
        or os.environ.get("GEMINI_API_KEY")
        or Config.GEMINI_API_KEY
    )
    if not api_key:
        log_message("ERROR: Gemini API key missing. Set GOOGLE_CLOUD_API_KEY (Vertex) or GEMINI_API_KEY.")
        return None

    client_kwargs: Dict[str, Any] = {"api_key": api_key}
    if Config.USE_VERTEX_AI:
        client_kwargs["vertexai"] = True
        project = os.environ.get("GOOGLE_CLOUD_PROJECT") or Config.GOOGLE_CLOUD_PROJECT
        location = os.environ.get("GOOGLE_CLOUD_LOCATION") or Config.GOOGLE_CLOUD_LOCATION
        if project:
            client_kwargs["project"] = project
        if location:
            client_kwargs["location"] = location
    else:
        os.environ.setdefault("GEMINI_API_KEY", api_key)

    try:
        client = genai.Client(**client_kwargs)
    except Exception as conn_err:
        log_message(f"ERROR: Gemini client init failed: {conn_err}")
        return None

    print("[AI] Gemini connected. Sending prompt...")
    log_message("Gemini status: client ready, sending prompt", silent=True)
    print("[AI] Prompt sent to Gemini. Waiting for generation...")
    start_animation("Gemini generating")

    try:
        contents = [
            types.Content(
                role="user",
                parts=[types.Part(text=prompt)],
            )
        ]
        config = types.GenerateContentConfig(
            temperature=0.8,
            top_p=0.95,
            max_output_tokens=8192,
            response_mime_type="image/png",
        )

        stream = client.models.generate_content_stream(
            model=Config.GEMINI_IMAGE_MODEL,
            contents=contents,
            config=config,
        )

        image_bytes = bytearray()
        text_parts: List[str] = []

        for chunk in stream:
            if not chunk.candidates:
                continue
            candidate = chunk.candidates[0]
            if not candidate.content or not candidate.content.parts:
                continue
            for part in candidate.content.parts:
                inline = getattr(part, "inline_data", None)
                if inline and getattr(inline, "data", None):
                    image_bytes.extend(inline.data)
                elif getattr(part, "text", None):
                    text_parts.append(part.text)

    finally:
        stop_animation()

    if text_parts:
        for text_piece in text_parts:
            print(f"[AI] Gemini status: {text_piece}")
        log_message("Gemini supplemental text: " + " ".join(text_parts), silent=True)

    if not image_bytes:
        log_message("ERROR: No image data in response")
        return None

    print("[AI] Gemini finished generation. Processing response...")
    log_message("Gemini status: prompt completed, parsing response", silent=True)

    os.makedirs(Config.GENERATED_IMAGES_DIR, exist_ok=True)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"floor_{floor_number}_{timestamp}.png"
    filepath = os.path.join(Config.GENERATED_IMAGES_DIR, filename)

    image_saved = False
    # Use the bytes collected from the streaming response to save the image.
    # The streaming loop above appended binary image chunks into `image_bytes`.
    if image_bytes:
        try:
            buffer = io.BytesIO(image_bytes)
            image = Image.open(buffer)
            image.save(filepath)
            image_saved = True
            print("[AI] Gemini returned an image. Saving result...")
            log_message(f"Image generated: {filepath}")
        except Exception as e:
            log_message(f"ERROR saving generated image: {e}")
    else:
        # If no binary image data but there were text parts, log them (already printed above)
        if text_parts:
            for text_piece in text_parts:
                print(f"[AI] Gemini text response: {text_piece}")
                log_message(f"Gemini text response: {text_piece}", silent=True)
 
    if image_saved:
        return filepath
 
    log_message("ERROR: No image data in response", silent=False)
    return None


def prompt_for_image_file() -> Optional[str]:
    """Opens file dialog for image selection."""
    root = tk.Tk()
    root.withdraw()
    filepath = filedialog.askopenfilename(
        title="Select a Floor Plan Image to Trace",
        filetypes=[("Image Files", "*.png *.jpg *.jpeg *.bmp"), ("All files", "*.*")]
    )
    root.destroy()
    return filepath if filepath else None


# ============================================================================
# AUTOCAD COM API INTERFACE
# ============================================================================

class AutoCADCOM:
    """Handles all AutoCAD COM API interactions."""
    
    def __init__(self):
        self.acad_app = None
        self.doc = None
        self.model_space = None
        self.connected = False
        
    def connect(self) -> bool:
        """Connects to running AutoCAD instance."""
        print("Attempting to connect to AutoCAD...")
        try:
            # Try to get running instance
            self.acad_app = win32com.client.GetActiveObject("AutoCAD.Application")
            print("  Found running AutoCAD instance")
            log_message("Connected to existing AutoCAD instance", silent=True)
        except:
            print("  No running instance found, starting AutoCAD...")
            try:
                # Try to start new instance
                self.acad_app = win32com.client.Dispatch("AutoCAD.Application")
                print("  Started new AutoCAD instance")
                log_message("Started new AutoCAD instance", silent=True)
            except Exception as e:
                print(f"  [ERROR] Cannot start AutoCAD: {e}")
                log_message(f"ERROR: Cannot connect to AutoCAD: {e}")
                return False
        
        try:
            self.acad_app.Visible = True
            self.doc = self.acad_app.ActiveDocument
            self.model_space = self.doc.ModelSpace
            self.connected = True
            print(f"  Active document: {self.doc.Name}")
            log_message(f"Active document: {self.doc.Name}")
            return True
        except Exception as e:
            print(f"  [ERROR] Cannot access AutoCAD document: {e}")
            log_message(f"ERROR: Cannot access AutoCAD document: {e}")
            return False
    
    def draw_line(self, start: Tuple[float, float], end: Tuple[float, float]):
        """Draws a line using COM API."""
        if not self.connected:
            return None
        
        try:
            # Convert to 3D points (Z=0)
            start_point = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [start[0], start[1], 0.0])
            end_point = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [end[0], end[1], 0.0])
            
            # Create line
            line = self.model_space.AddLine(start_point, end_point)
            return line
        except Exception as e:
            log_message(f"ERROR drawing line: {e}")
            return None
    
    def draw_polyline(self, points: List[Tuple[float, float]]):
        """Draws a polyline using COM API - NO SMOOTHING, EXACT POINTS."""
        if not self.connected or len(points) < 2:
            return None
        
        try:
            # For maximum accuracy, use LWPolyline without any smoothing
            # Flatten points to 1D array [x1, y1, x2, y2, ...]
            flat_points = []
            for point in points:
                flat_points.extend([point[0], point[1]])
            
            # Create VARIANT array
            points_array = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, flat_points)
            
            # Create LWPolyline (2D) - NO SPLINE FITTING FOR ACCURACY
            polyline = self.model_space.AddLightWeightPolyline(points_array)
            
            # DO NOT apply spline fitting - keep exact vertices
            # Set constant width to ensure no width variation
            try:
                polyline.ConstantWidth = 0
            except:
                pass
            
            return polyline
        except Exception as e:
            # Fallback to individual line segments if polyline fails
            try:
                    log_message(f"Polyline failed, drawing as individual segments: {e}")
                    for i in range(len(points) - 1):
                        self.draw_line(points[i], points[i + 1])
                    return True
            except Exception as e2:
                log_message(f"ERROR drawing polyline segments: {e2}")
                return None
        
    def draw_spline(self, points: List[Tuple[float, float]]):
        """Draws a spline using AutoCAD COM. Does not fall back to polyline."""
        if not self.connected or len(points) < 2:
            return None

        try:
            # Respect configuration: either keep original pixel path or densify
            if Config.FORCE_PIXEL_SPLINES:
                densified: List[Tuple[float, float]] = []
                for p in points:
                    if not densified or (p[0] != densified[-1][0] or p[1] != densified[-1][1]):
                        densified.append((float(p[0]), float(p[1])))
            else:
                try:
                    spacing = float(Config.SPLINE_POINT_SPACING) if Config.SPLINE_POINT_SPACING else 0.0
                    if spacing > 0:
                        densified = ImageProcessor._densify_points(points, spacing)
                    else:
                        densified = [(float(p[0]), float(p[1])) for p in points]
                except Exception:
                    densified = [(float(p[0]), float(p[1])) for p in points]

            # Convert to 3D fit points for AutoCAD (Z=0) while maintaining order
            flat_3d: List[float] = []
            for p in densified:
                flat_3d.extend([float(p[0]), float(p[1]), 0.0])
            pts_var = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, flat_3d)

            # Provide null tangents (AutoCAD can compute reasonable tangents)
            null_vector = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [0.0, 0.0, 0.0])

            spline = self.model_space.AddSpline(pts_var, null_vector, null_vector)
            return spline

        except Exception as e:
            log_message(f"ERROR: Spline command failed: {e}")
            log_message(f"Failed points: {points}", silent=True)
            return None

    def draw_circle(self, center: Tuple[float, float], radius: float):
        """Draws a circle using COM API."""
        if not self.connected or radius <= 0:
            return None
        
        try:
            center_3d = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(center[0]), float(center[1]), 0.0])
            circle = self.model_space.AddCircle(center_3d, float(radius))
            return circle
        except Exception as e:
            log_message(f"ERROR: Circle command failed: {e}")
            return None

    def zoom_extents(self):
        """Zooms to show all objects in the drawing."""
        if not self.connected:
            return
        try:
            self.acad_app.ZoomExtents()
        except Exception as e:
            log_message(f"ERROR zooming: {e}")

    def regen(self):
        """Regenerates the drawing to refresh display."""
        if not self.connected:
            return
        try:
            self.doc.Regen(1)  # 1 = acActiveViewport
        except Exception as e:
            log_message(f"ERROR regenerating: {e}")

    def close(self):
        """Closes the AutoCAD document and application."""
        if not self.connected:
            return
        
        try:
            # Close document (without saving)
            self.doc.Close(False)
        except Exception as e:
            log_message(f"ERROR closing document: {e}")
        
        try:
            # Quit AutoCAD application
            self.acad_app.Quit()
        except Exception as e:
            log_message(f"ERROR quitting AutoCAD: {e}")
        
        self.connected = False
        log_message("AutoCAD connection closed")


# ============================================================================
# IMAGE PROCESSING
# ============================================================================

class ImageProcessor:
    """Handles image processing tasks."""

    @staticmethod
    def _densify_points(points: List[Tuple[float, float]], spacing: float) -> List[Tuple[float, float]]:
        """Densifies a list of points by inserting intermediate points."""
        if spacing <= 0:
            return list(points)
        
        densified = []
        for i in range(len(points) - 1):
            p1 = points[i]
            p2 = points[i + 1]
            densified.append(p1)
            
            # Calculate distance and add intermediate points if too far apart
            dist = math.dist(p1, p2)
            if dist > spacing:
                num_intermediate_points = max(1, int(dist / spacing))
                for j in range(1, num_intermediate_points):
                    interp_x = p1[0] + (p2[0] - p1[0]) * j / num_intermediate_points
                    interp_y = p1[1] + (p2[1] - p1[1]) * j / num_intermediate_points
                    densified.append((interp_x, interp_y))
        
        densified.append(points[-1])
        return densified

    @staticmethod
    def _smooth_points(points: List[Tuple[float, float]], window: int) -> List[Tuple[float, float]]:
        """Applies moving average smoothing to reduce pixel staircase effect."""
        if not points or window <= 1:
            return points

        if window % 2 == 0:
            window += 1

        half = window // 2
        smoothed = []
        n = len(points)

        for i in range(n):
            start = max(0, i - half)
            end = min(n, i + half + 1)
            count = end - start
            sx = sum(points[j][0] for j in range(start, end))
            sy = sum(points[j][1] for j in range(start, end))
            smoothed.append((sx / count, sy / count))

        return smoothed

    @staticmethod
    def _interpolate_smooth_curve(points: List[Tuple[float, float]], 
                                   num_points_per_segment: int = 10,
                                   curve_type: str = "CATMULL_ROM",
                                   tension: float = 0.5) -> List[Tuple[float, float]]:
        """
        Interpolates smooth curves between pixel points using various curve algorithms.
        Adds multiple intermediate points between each pixel pair for ultra-smooth drawing.
        
        Args:
            points: Original pixel coordinates
            num_points_per_segment: How many points to add between each pixel pair (default 10)
            curve_type: "CATMULL_ROM" (smooth), "CUBIC" (hermite), or "LINEAR" (straight)
            tension: Curve tension 0.0 (loose) to 1.0 (tight) - only for Catmull-Rom
            
        Returns:
            Densely interpolated point list that follows a smooth imaginary curve
        """
        if not points or len(points) < 2:
            return points
        
        if num_points_per_segment < 1:
            num_points_per_segment = 1
            
        if curve_type == "LINEAR" or len(points) == 2:
            # Simple linear interpolation between points
            result = []
            for i in range(len(points) - 1):
                p1, p2 = points[i], points[i + 1]
                for j in range(num_points_per_segment):
                    t = j / num_points_per_segment
                    x = p1[0] + (p2[0] - p1[0]) * t
                    y = p1[1] + (p2[1] - p1[1]) * t
                    result.append((x, y))
            result.append(points[-1])
            return result
            
        elif curve_type == "CATMULL_ROM":
            # Catmull-Rom spline - smooth curve through all points
            # Uses 4 control points at a time (previous, current, next, next+1)
            result = []
            
            # Extend points array for boundary conditions
            extended = [points[0]] + list(points) + [points[-1]]
            
            for i in range(1, len(extended) - 2):
                p0, p1, p2, p3 = extended[i-1], extended[i], extended[i+1], extended[i+2]
                
                # Add interpolated points for this segment
                for j in range(num_points_per_segment):
                    t = j / num_points_per_segment
                    t2 = t * t
                    t3 = t2 * t
                    
                    # Catmull-Rom basis functions with adjustable tension
                    # tension = 0.5 is standard Catmull-Rom
                    tau = tension
                    
                    # Calculate interpolated position
                    x = (
                        (-tau * p0[0] + (2 - tau) * p1[0] + (tau - 2) * p2[0] + tau * p3[0]) * t3 +
                        (2 * tau * p0[0] + (tau - 3) * p1[0] + (3 - 2 * tau) * p2[0] - tau * p3[0]) * t2 +
                        (-tau * p0[0] + tau * p2[0]) * t +
                        p1[0]
                    )
                    y = (
                        (-tau * p0[1] + (2 - tau) * p1[1] + (tau - 2) * p2[1] + tau * p3[1]) * t3 +
                        (2 * tau * p0[1] + (tau - 3) * p1[1] + (3 - 2 * tau) * p2[1] - tau * p3[1]) * t2 +
                        (-tau * p0[1] + tau * p2[1]) * t +
                        p1[1]
                    )
                    result.append((x, y))
            
            # Add final point
            result.append(points[-1])
            return result
            
        elif curve_type == "CUBIC":
            # Cubic Hermite interpolation with automatic tangent calculation
            result = []
            
            for i in range(len(points) - 1):
                p1, p2 = points[i], points[i + 1]
                
                # Calculate tangents (derivatives) at each point
                # Using finite differences with neighboring points
                if i == 0:
                    m1 = ((p2[0] - p1[0]), (p2[1] - p1[1]))
                else:
                    p0 = points[i - 1]
                    m1 = ((p2[0] - p0[0]) * 0.5, (p2[1] - p0[1]) * 0.5)
                
                if i == len(points) - 2:
                    m2 = ((p2[0] - p1[0]), (p2[1] - p1[1]))
                else:
                    p3 = points[i + 2]
                    m2 = ((p3[0] - p1[0]) * 0.5, (p3[1] - p1[1]) * 0.5)
                
                # Hermite basis functions
                for j in range(num_points_per_segment):
                    t = j / num_points_per_segment
                    t2 = t * t
                    t3 = t2 * t
                    
                    h00 = 2*t3 - 3*t2 + 1
                    h10 = t3 - 2*t2 + t
                    h01 = -2*t3 + 3*t2
                    h11 = t3 - t2
                    
                    x = h00 * p1[0] + h10 * m1[0] + h01 * p2[0] + h11 * m2[0]
                    y = h00 * p1[1] + h10 * m1[1] + h01 * p2[1] + h11 * m2[1]
                    result.append((x, y))
            
            result.append(points[-1])
            return result
        
        # Default fallback
        return points

    @staticmethod
    def _is_line_straight(points: List[Tuple[float, float]], tolerance: float = 2.0) -> bool:
        """
        Determines if a series of points forms a straight line using linear regression.
        Returns True if the path is essentially straight within tolerance.
        """
        if len(points) < 3:
            return True
        
        # Extract x and y coordinates
        xs = np.array([p[0] for p in points])
        ys = np.array([p[1] for p in points])
        
        # Check if vertical line (constant x)
        if np.std(xs) < 0.1:
            return True
        
        # Check if horizontal line (constant y)
        if np.std(ys) < 0.1:
            return True
        
        # Linear regression to fit line
        try:
            coeffs = np.polyfit(xs, ys, 1)
            y_pred = np.polyval(coeffs, xs)
            
            # Calculate R² (coefficient of determination)
            ss_res = np.sum((ys - y_pred) ** 2)
            ss_tot = np.sum((ys - np.mean(ys)) ** 2)
            
            if ss_tot < 0.001:  # Nearly constant y
                return True
            
            r_squared = 1 - (ss_res / ss_tot)
            
            # Also check maximum perpendicular distance
            max_dist = np.max(np.abs(ys - y_pred))
            
            return r_squared >= Config.STRAIGHTNESS_THRESHOLD or max_dist <= tolerance
        except:
            return False

    @staticmethod
    def _fit_line_to_points(points: List[Tuple[float, float]]) -> Tuple[Tuple[float, float], Tuple[float, float]]:
        """
        Fits a straight line through points, returning start and end coordinates aligned with the regression line.
        """
        if len(points) < 2:
            return (points[0], points[0]) if points else ((0, 0), (0, 0))
        
        xs = np.array([p[0] for p in points])
        ys = np.array([p[1] for p in points])
        first_point = points[0]
        last_point = points[-1]
        
        if np.std(xs) < 0.1:
            x_val = float(np.mean(xs))
            y_min, y_max = float(np.min(ys)), float(np.max(ys))
            start = (x_val, y_min)
            end = (x_val, y_max)
        else:
            coeffs = np.polyfit(xs, ys, 1)
            m, b = float(coeffs[0]), float(coeffs[1])
            x_min, x_max = float(np.min(xs)), float(np.max(xs))
            start = (x_min, m * x_min + b)
            end = (x_max, m * x_max + b)
        
        # Ensure ordering matches original path direction
        if math.dist(start, last_point) < math.dist(start, first_point):
            start, end = end, start
        
        return (start, end)

    @staticmethod
    def _force_straightened_path(points: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
        """Returns a straight line path if the points are nearly straight."""
        if not Config.FORCE_STRAIGHT_PATHS or len(points) < 3:
            return points

        if ImageProcessor._is_line_straight(points, Config.STRAIGHT_LINE_MAX_DEVIATION):
            start, end = ImageProcessor._fit_line_to_points(points)
            if math.dist(start, end) >= Config.TRACE_MIN_LENGTH:
                return [start, end]
        return points

    @staticmethod
    def _merge_collinear_segments(segments: List[Tuple[Tuple[float, float], Tuple[float, float]]]) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
        """
        Merges line segments that are nearly collinear and close together.
        Returns simplified list of merged line segments.
        """
        if not segments or len(segments) < 2:
            return segments
        
        def angle_between_segments(seg1, seg2):
            """Calculate angle between two line segments in degrees."""
            dx1, dy1 = seg1[1][0] - seg1[0][0], seg1[1][1] - seg1[0][1]
            dx2, dy2 = seg2[1][0] - seg2[0][0], seg2[1][1] - seg2[0][1]
            
            angle1 = math.atan2(dy1, dx1)
            angle2 = math.atan2(dy2, dx2)
            
            diff = abs(math.degrees(angle1 - angle2))
            # Normalize to 0-180
            if diff > 180:
                diff = 360 - diff
            return min(diff, 180 - diff)
        
        def point_distance(p1, p2):
            """Euclidean distance between two points."""
            return math.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2)
        
        merged = []
        used = [False] * len(segments)
        
        for i in range(len(segments)):
            if used[i]:
                continue
            
            current = segments[i]
            used[i] = True
            
            # Try to extend this segment by merging with nearby collinear segments
            extended = True
            while extended:
                extended = False
                for j in range(len(segments)):
                    if used[j]:
                        continue
                    
                    candidate = segments[j]
                    
                    # Check if segments are nearly collinear
                    angle_diff = angle_between_segments(current, candidate)
                    if angle_diff > Config.COLLINEAR_ANGLE_THRESHOLD:
                        continue
                    
                    # Check if segments are close enough to merge
                    # Check all four endpoint combinations
                    distances = [
                        point_distance(current[1], candidate[0]),
                        point_distance(current[1], candidate[1]),
                        point_distance(current[0], candidate[0]),
                        point_distance(current[0], candidate[1])
                    ]
                    min_dist = min(distances)
                    
                    if min_dist <= Config.COLLINEAR_DISTANCE_THRESHOLD:
                        # Merge segments - find the two farthest points
                        all_points = [current[0], current[1], candidate[0], candidate[1]]
                        max_dist = 0
                        best_pair = (current[0], current[1])
                        
                        for p1 in all_points:
                            for p2 in all_points:
                                d = point_distance(p1, p2)
                                if d > max_dist:
                                    max_dist = d
                                    best_pair = (p1, p2)
                        
                        current = best_pair
                        used[j] = True
                        extended = True
                        break
            
            merged.append(current)
        
        return merged

    @staticmethod
    def _extract_skeleton_centerline(img: np.ndarray) -> np.ndarray:
        """
        Extracts single-pixel skeleton centerlines using Zhang-Suen thinning.
        This produces clean, traceable paths.
        """
        # Ensure binary image
        _, binary = cv2.threshold(img, 1, 255, cv2.THRESH_BINARY)
        
        # Convert to binary (0 and 1)
        binary = binary // 255
        
        # Zhang-Suen thinning algorithm
        skeleton = binary.copy()
        
        def neighbors(x, y):
            """Get 8-neighbors in order: N, NE, E, SE, S, SW, W, NW"""
            return [skeleton[x-1, y], skeleton[x-1, y+1], skeleton[x, y+1], 
                    skeleton[x+1, y+1], skeleton[x+1, y], skeleton[x+1, y-1],
                    skeleton[x, y-1], skeleton[x-1, y-1]]
        
        def transitions(neighbors):
            """Count 0->1 transitions in neighbors"""
            n = neighbors + neighbors[0:1]  # Make circular
            return sum((n[i] == 0 and n[i+1] == 1) for i in range(8))
        
        changing = True
        iterations = 0
        max_iterations = Config.SKELETON_ITERATIONS
        
        while changing and iterations < max_iterations:
            changing = False
            iterations += 1
            
            # Step 1
            to_remove = []
            for i in range(1, skeleton.shape[0] - 1):
                for j in range(1, skeleton.shape[1] - 1):
                    if skeleton[i, j] == 0:
                        continue
                    
                    ns = neighbors(i, j)
                    if (2 <= sum(ns) <= 6 and
                        transitions(ns) == 1 and
                        ns[0] * ns[2] * ns[4] == 0 and
                        ns[2] * ns[4] * ns[6] == 0):
                        to_remove.append((i, j))
            
            for i, j in to_remove:
                skeleton[i, j] = 0
                changing = True
            
            # Step 2
            to_remove = []
            for i in range(1, skeleton.shape[0] - 1):
                for j in range(1, skeleton.shape[1] - 1):
                    if skeleton[i, j] == 0:
                        continue
                    
                    ns = neighbors(i, j)
                    if (2 <= sum(ns) <= 6 and
                        transitions(ns) == 1 and
                        ns[0] * ns[2] * ns[6] == 0 and
                        ns[0] * ns[4] * ns[6] == 0):
                        to_remove.append((i, j))
            
            for i, j in to_remove:
                skeleton[i, j] = 0
                changing = True
        
        # Convert back to 0-255
        return (skeleton * 255).astype(np.uint8)

    @staticmethod
    def _trace_skeleton_paths(skeleton: np.ndarray, image_height: int) -> List[List[Tuple[float, float]]]:
        """
        Traces skeleton to extract ordered polyline paths.
        Follows connected pixels to create continuous paths.
        """
        paths = []
        visited = np.zeros_like(skeleton, dtype=bool)
        
        def get_neighbors(y, x):
            """Get 8-connected neighbors"""
            neighbors = []
            for dy in [-1, 0, 1]:
                for dx in [-1, 0, 1]:
                    if dy == 0 and dx == 0:
                        continue
                    ny, nx = y + dy, x + dx
                    if (0 <= ny < skeleton.shape[0] and 
                        0 <= nx < skeleton.shape[1] and
                        skeleton[ny, nx] > 0 and
                        not visited[ny, nx]):
                        neighbors.append((ny, nx))
            return neighbors
        
        def trace_from(start_y, start_x):
            """Trace a path starting from a point"""
            path = [ImageProcessor._point_from_coords(start_x, start_y, image_height)]
            visited[start_y, start_x] = True
            
            current_y, current_x = start_y, start_x
            
            while True:
                neighbors = get_neighbors(current_y, current_x)
                if not neighbors:
                    break
                
                # Choose the neighbor that continues the straightest path if possible
                if len(path) >= 2:
                    # Prefer direction that continues current direction
                    last_dx = path[-1][0] - path[-2][0]
                    last_dy = path[-1][1] - path[-2][1]
                    
                    best_neighbor = None
                    best_score = -999
                    
                    for ny, nx in neighbors:
                        new_dx = float(nx) + 0.5 - path[-1][0]
                        new_dy = float(ny) + 0.5 - path[-1][1]
                        
                        # Dot product to prefer same direction
                        score = last_dx * new_dx + last_dy * new_dy
                        if score > best_score:
                            best_score = score
                            best_neighbor = (ny, nx)
                    
                    if best_neighbor:
                        current_y, current_x = best_neighbor
                    else:
                        current_y, current_x = neighbors[0]
                else:
                    current_y, current_x = neighbors[0]
                
                visited[current_y, current_x] = True
                path.append(ImageProcessor._point_from_coords(current_x, current_y, image_height))
            
            return path
        
        # Find all skeleton pixels and trace from each
        skeleton_pixels = np.argwhere(skeleton > 0)
        total_pixels = len(skeleton_pixels)
        
        for idx, (y, x) in enumerate(skeleton_pixels):
            if idx % 500 == 0:
                show_progress_bar(idx + 1, total_pixels, "Tracing paths")
            
            if visited[y, x]:
                continue
            
            path = trace_from(y, x)
            
            # Filter by minimum length
            if len(path) >= Config.TRACE_MIN_LENGTH:
                paths.append(path)
        
        if total_pixels > 0:
            print()  # New line after progress
        
        return paths

    @staticmethod
    def _point_from_coords(x: int, y: int, image_height: int) -> Tuple[float, float]:
        """Converts image coords to drawing coords with optional y-flip."""
        px = float(x) + 0.5
        py = float(image_height - (y + 0.5)) if Config.FLIP_Y_AXIS else float(y) + 0.5
        return (px, py)

    @staticmethod
    def _simplify_path(points: List[Tuple[float, float]], epsilon: float) -> List[Tuple[float, float]]:
        """
        Simplifies a path using Ramer-Douglas-Peucker algorithm.
        Reduces point count while preserving shape.
        """
        if len(points) < 3 or epsilon <= 0:
            return points
        
        # Convert to numpy array for processing
        points_array = np.array(points, dtype=np.float32).reshape((-1, 1, 2))
        
        # Apply Douglas-Peucker simplification
        simplified = cv2.approxPolyDP(points_array, epsilon, False)
        
        # Convert back to list of tuples
        result = [(float(p[0][0]), float(p[0][1])) for p in simplified]
        
        return result if len(result) >= 2 else points

    @staticmethod
    def _chain_adjacent_polylines(polylines: List[List[Tuple[float, float]]], max_distance: float) -> List[List[Tuple[float, float]]]:
        """Chains adjacent polylines into continuous splines when endpoints are within max_distance."""
        if not polylines or max_distance <= 0:
            return polylines

        # Build a list of chains; each chain is a list of points
        chains: List[List[Tuple[float, float]]] = []
        used = [False] * len(polylines)
        total_polylines = len(polylines)

        for i in range(total_polylines):
            # Show progress every 50 polylines or at completion
            if i % 50 == 0 or i == total_polylines - 1:
                show_progress_bar(i + 1, total_polylines, "Chaining segments")
            
            if used[i]:
                continue

            # Start a new chain with this polyline
            chain = list(polylines[i])
            used[i] = True

            # Keep extending the chain by finding adjacent polylines
            changed = True
            while changed:
                changed = False
                chain_end = chain[-1]

                # Find the nearest unused polyline to the current chain end
                best_idx = None
                best_dist = max_distance
                best_reverse = False

                for j in range(len(polylines)):
                    if used[j]:
                        continue

                    candidate = polylines[j]
                    # Check distance to both start and end of candidate
                    dist_to_start = math.dist(chain_end, candidate[0])
                    dist_to_end = math.dist(chain_end, candidate[-1])

                    if dist_to_start < best_dist:
                        best_dist = dist_to_start
                        best_idx = j
                        best_reverse = False
                    if dist_to_end < best_dist:
                        best_dist = dist_to_end
                        best_idx = j
                        best_reverse = True

                if best_idx is not None:
                    used[best_idx] = True
                    candidate = polylines[best_idx]
                    if best_reverse:
                        candidate = list(reversed(candidate))
                    # Merge candidate into chain (skip first point to avoid duplicate)
                    chain.extend(candidate[1:])
                    changed = True

            chains.append(chain)

        print()  # New line after progress bar
        log_message(f"Chained {len(polylines)} polylines into {len(chains)} continuous splines", silent=True)
        return chains

    @staticmethod
    def _sort_polylines_by_proximity(polylines: List[List[Tuple[float, float]]]) -> List[List[Tuple[float, float]]]:
        """Sorts polylines by proximity to minimize pen travel distance."""
        if len(polylines) <= 1:
            return polylines

        sorted_lines = [polylines[0]]
        remaining = set(range(1, len(polylines)))

        while remaining:
            last_line = sorted_lines[-1]
            last_point = last_line[-1]

            nearest_idx = None
            min_dist = float('inf')

            for idx in remaining:
                line = polylines[idx]
                # Check distance to both start and end of candidate line
                dist_to_start = math.dist(last_point, line[0])
                dist_to_end = math.dist(last_point, line[-1])
                closest = min(dist_to_start, dist_to_end)

                if closest < min_dist:
                    min_dist = closest
                    nearest_idx = idx

            if nearest_idx is not None:
                next_line = polylines[nearest_idx]
                # Reverse line if end is closer than start
                if math.dist(last_point, next_line[-1]) < math.dist(last_point, next_line[0]):
                    next_line = list(reversed(next_line))
                sorted_lines.append(next_line)
                remaining.remove(nearest_idx)

        return sorted_lines

    @staticmethod
    def process_image(image_path: str) -> List[List[Tuple[float, float]]]:
        """
        Extracts clean vector paths from floor plan images using skeleton tracing.
        This method produces accurate, clean reproduction of the input image.
        """
        log_message(f"Processing image: {image_path}")
        print("Loading image...")
        start_animation("Processing", ".|oO")

        if not HAVE_OPENCV:
            stop_animation()
            log_message("ERROR: OpenCV is required")
            return []

        try:
            # Read image
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                stop_animation()
                log_message(f"ERROR: Unable to read image: {image_path}")
                return []
            
            log_message(f"Image size: {img.shape[1]}x{img.shape[0]}", silent=True)
            
            # Convert to binary (white lines on black background)
            _, binary = cv2.threshold(img, 127, 255, cv2.THRESH_BINARY)
            
            stop_animation()
            print(f"Image loaded: {img.shape[1]}x{img.shape[0]} pixels")
            
            if Config.ENABLE_SMART_VECTORIZATION and Config.USE_SKELETON_CENTERLINE:
                # SKELETON TRACING METHOD - Clean and accurate
                print("Extracting centerlines (this may take a moment)...")
                start_animation("Thinning", "|/-\\")
                
                skeleton = ImageProcessor._extract_skeleton_centerline(binary)
                
                stop_animation()
                skeleton_pixels = np.count_nonzero(skeleton)
                log_message(f"Skeleton extracted: {skeleton_pixels} pixels", silent=True)
                print(f"Centerline extracted: {skeleton_pixels} pixels")
                
                # Trace skeleton to get ordered paths
                print("Tracing paths...")
                paths = ImageProcessor._trace_skeleton_paths(skeleton, img.shape[0])
                
                log_message(f"Traced {len(paths)} raw paths", silent=True)
                print(f"Traced {len(paths)} paths")
                
                # Simplify paths if enabled
                if Config.SIMPLIFY_PATHS and Config.SIMPLIFICATION_TOLERANCE > 0:
                    print(f"Simplifying paths (tolerance: {Config.SIMPLIFICATION_TOLERANCE}px)...")
                    simplified_paths = []
                    for idx, path in enumerate(paths):
                        if idx % 100 == 0:
                            show_progress_bar(idx + 1, len(paths), "Simplifying")
                        
                        simplified = ImageProcessor._simplify_path(path, Config.SIMPLIFICATION_TOLERANCE)
                        if len(simplified) >= 2:
                            simplified = ImageProcessor._force_straightened_path(simplified)
                            simplified_paths.append(simplified)
                    
                    print()
                    original_points = sum(len(p) for p in paths)
                    simplified_points = sum(len(p) for p in simplified_paths)
                    reduction = 100 * (1 - simplified_points / original_points) if original_points > 0 else 0
                    
                    log_message(f"Simplified: {original_points} -> {simplified_points} points ({reduction:.1f}% reduction)", silent=True)
                    print(f"Simplified: {original_points} -> {simplified_points} points ({reduction:.1f}% reduction)")
                    
                    paths = simplified_paths
                else:
                    if Config.FORCE_STRAIGHT_PATHS:
                        paths = [ImageProcessor._force_straightened_path(path) for path in paths]

                polylines = paths
                
            else:
                # LEGACY CONTOUR METHOD - Fallback
                log_message("Using legacy contour extraction", silent=True)
                contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
                
                polylines = []
                for idx, contour in enumerate(contours):
                    if idx % 100 == 0:
                        show_progress_bar(idx + 1, len(contours), "Processing")
                    
                    if len(contour) < 2:
                        continue
                    
                    reshaped = contour.reshape(-1, 2)
                    points = [ImageProcessor._point_from_coords(int(x), int(y), img.shape[0]) for x, y in reshaped]
                    
                    if len(points) >= 2:
                        polylines.append(points)
                
                print()
            
            # Chain adjacent paths if enabled
            if Config.CHAIN_ADJACENT_CONTOURS and polylines:
                print("Connecting adjacent paths...")
                original_count = len(polylines)
                polylines = ImageProcessor._chain_adjacent_polylines(polylines, Config.CHAIN_MAX_DISTANCE)
                log_message(f"Chained: {original_count} -> {len(polylines)} paths", silent=True)
                print(f"Connected: {original_count} -> {len(polylines)} paths")
            
            # Sort by proximity for efficient drawing
            if polylines and len(polylines) > 1:
                print("Optimizing drawing order...")
                polylines = ImageProcessor._sort_polylines_by_proximity(polylines)
            
            log_message(f"Final output: {len(polylines)} paths")
            print(f"\n[OK] Ready to draw {len(polylines)} paths")
            
            return polylines

        except Exception as e:
            stop_animation()
            log_message(f"ERROR: Processing failed: {e}")
            log_message(traceback.format_exc(), silent=True)
            print(f"\n[ERROR] {e}")
            return []


# ============================================================================
# MAIN LOGIC
# ============================================================================

def get_newest_image_from_downloads() -> Optional[str]:
    """Finds the newest image file in the Downloads folder."""
    downloads_dir = Path(r"C:\Users\notre\Downloads")
    
    if not downloads_dir.exists():
        log_message(f"ERROR: Downloads folder not found: {downloads_dir}")
        return None
    
    # Supported image extensions
    image_extensions = {'.png', '.jpg', '.jpeg', '.bmp', '.gif', '.tif', '.tiff'}
    
    # Find all image files
    image_files = []
    for ext in image_extensions:
        image_files.extend(downloads_dir.glob(f'*{ext}'))
        image_files.extend(downloads_dir.glob(f'*{ext.upper()}'))
    
    if not image_files:
        log_message(f"ERROR: No image files found in {downloads_dir}")
        return None
    
    # Sort by modification time (newest first)
    newest_image = max(image_files, key=lambda p: p.stat().st_mtime)
    
    log_message(f"Auto-selected newest image: {newest_image.name}")
    print(f"Auto-selected: {newest_image.name}")
    
    return str(newest_image)


def main():
    """Main entry point of the application."""
    print_header("Architec PRIPRIPRO - COM API Edition")

    # Automatically select the newest image from Downloads
    image_file = get_newest_image_from_downloads()

    if not image_file:
        log_message("No image found in Downloads. Exiting without changes.")
        return

    if not os.path.exists(image_file):
        log_message(f"ERROR: Image file not found: {image_file}")
        return

    acad = AutoCADCOM()
    print("\nConnecting to AutoCAD...")
    if not acad.connect():
        print("[ERROR] Failed to connect to AutoCAD")
        print("Please ensure AutoCAD is installed and try:")
        print("  1. Start AutoCAD manually")
        print("  2. Run this script again")
        log_message("ERROR: Failed to connect to AutoCAD")
        return

    print("[OK] Connected to AutoCAD")
    
    try:
        log_message(f"Processing image: {image_file}")
        lines = ImageProcessor.process_image(image_file)
        if not lines:
            log_message("WARNING: No lines detected in image")
        else:
            drawing_mode = Config.DRAWING_MODE.upper()
            mode_display = {
                "POLYLINE": "polylines (exact vertices)",
                "SPLINE": "splines (smooth through pixels)",
                "SMOOTH_SPLINE": "smooth interpolated splines"
            }.get(drawing_mode, "unknown mode")
            
            print(f"\nPreparing to draw {len(lines)} paths as {mode_display}...")
            log_message(f"Drawing {len(lines)} lines in AutoCAD using {drawing_mode} mode")
            
            total_lines = len(lines)
            for idx, line_pts in enumerate(lines):
                # Show progress bar every 10 lines or at key milestones
                if idx % 10 == 0 or idx == total_lines - 1:
                    show_progress_bar(idx + 1, total_lines, "Drafting")
                
                if not line_pts or len(line_pts) < 2:
                    continue
                
                pts_float = [(float(p[0]), float(p[1])) for p in line_pts]
                
                # Choose drawing method based on configuration
                if drawing_mode == "POLYLINE":
                    # Use polylines for exact pixel placement - best for small spacing
                    acad.draw_polyline(pts_float)
                    
                elif drawing_mode == "SMOOTH_SPLINE":
                    # Interpolate smooth curve with many intermediate points
                    smooth_pts = ImageProcessor._interpolate_smooth_curve(
                        pts_float,
                        num_points_per_segment=Config.SMOOTH_INTERPOLATION_POINTS,
                        curve_type=Config.SMOOTH_CURVE_TYPE,
                        tension=Config.SMOOTH_CURVE_TENSION
                    )
                    acad.draw_spline(smooth_pts)
                    
                else:  # "SPLINE" or default
                    # Use original spline drawing through pixel points
                    acad.draw_spline(pts_float)
                
                # Regen periodically for live visual feedback
                if Config.ENABLE_LIVE_DRAWING and (idx + 1) % Config.BATCH_REGEN_INTERVAL == 0:
                    acad.regen()
            
            print()  # New line after progress bar
            print("Finalizing drawing...")
            acad.regen()
            acad.zoom_extents()
            log_message("Drawing complete")
    except Exception as e:
        log_message(f"ERROR while drawing image: {e}")
    finally:
        if Config.AUTO_CLOSE_AUTOCAD:
            acad.close()
            log_message("AutoCAD closed per configuration")
        else:
            log_message("Leaving AutoCAD open per configuration")


if __name__ == "__main__":
    # Enable detailed logging to file
    import logging
    logging.basicConfig(filename=Config.LOG_FILE, level=logging.DEBUG, format='%(asctime)s %(levelname)s:%(message)s')
    
    try:
        log_message("Application started")
        main()
    except Exception as e:
        log_message(f"FATAL ERROR: {e}")
    finally:
        log_message("Application exited")