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
    
    # Image Processing - ENHANCED FOR PRECISION
    DESKEW_THRESHOLD = 0.5
    LINE_DETECTION_THRESHOLD = 200  # Increased from 50 for better line detection
    ADAPTIVE_THRESHOLD_BLOCK_SIZE = 11  # For adaptive thresholding
    ADAPTIVE_THRESHOLD_C = 2
    # Anti-aliasing to reduce pixel stair-stepping before edge extraction
    ENABLE_ANTIALIASING = True
    ANTIALIAS_SCALE = 100  # Upscale factor applied before smoothing (>=1)
    ANTIALIAS_GAUSSIAN_KERNEL = 5  # Odd kernel size for Gaussian blur
    ANTIALIAS_GAUSSIAN_SIGMA = 1.0  # Standard deviation for blur
    
    # Contour Filtering - MINIMAL FILTERING - CAPTURE EVERYTHING
    MIN_CONTOUR_AREA = 2  # Capture even single pixels
    MIN_CONTOUR_LENGTH = 1  # Capture all segments
    MAX_ASPECT_RATIO = 500  # Very high - capture very long thin lines
    
    # Contour Simplification - NO SIMPLIFICATION to preserve all detail
    CONTOUR_EPSILON_FACTOR = 0.0  # Disable simplification completely
    MIN_ANGLE_CHANGE_DEGREES = 0.0  # Keep ALL points unless angle change is tiny
    MAX_SEGMENT_LENGTH = 1  # Every pixel (keeps short segments)
    USE_RDPS = True  # Disable Ramer-Douglas-Peucker simplification
    # Optional point smoothing (moving average) to reduce jaggedness
    ENABLE_POINT_SMOOTHING = True  # Disable smoothing to preserve exact pixels
    SMOOTHING_WINDOW = 1  # No smoothing
    
    # Pixel-center offset for smooth drawing
    PIXEL_CENTER_OFFSET = 0.4999  # Draw from pixel centers instead of corners
    
    # Contour connectivity - chain adjacent segments into continuous splines
    CHAIN_ADJACENT_CONTOURS = True  # Merge nearby contour endpoints
    CHAIN_MAX_DISTANCE = 2.0  # Maximum pixel distance to chain contours together
    
    # Advanced Curve Detection - SIMPLE AND PRECISE
    USE_EDGE_DETECTION = True  # Primary method
    USE_SKELETON = True  # Disabled - simpler is better
    USE_MULTI_SCALE = True  # Disabled - single scale works best
    COMBINE_METHODS = True  # Use edge detection only
    POINT_SAMPLING_DENSITY = 1  # Every single pixel
    
    # Edge Detection - BALANCED SENSITIVITY
    CANNY_THRESHOLD1 = 30  # Balanced - not too sensitive
    CANNY_THRESHOLD2 = 100  # Good upper threshold
    CANNY_APERTURE = 3
    USE_MULTI_CANNY = False  # Single pass is cleaner
    
    # Drawing Configuration
    TARGET_DRAWING_WIDTH = None  # None = use image pixel dimensions (1:1 scale)
    MAINTAIN_ASPECT_RATIO = True
    FLIP_Y_AXIS = True
    CENTER_DRAWING = False  # Don't center - match image coordinates exactly
    
    # Drawing Speed Control - OPTIMIZED FOR SPEED
    DRAW_DELAY = 0.0  # No delay for maximum speed
    BATCH_REGEN_INTERVAL = 500  # Regen less frequently for speed
    # Spline / small-segment drawing
    USE_SPLINES = True  # Use splines for smooth curves and lines
    USE_SMALL_SEGMENTS = True  # Enable spline-based small-segment drawing when needed
    SPLINE_POINT_SPACING = 0.5  # Ensure at most one pixel between spline fit points
    FORCE_PIXEL_SPLINES = True  # Keep spline fit points exactly as extracted
    AUTO_CLOSE_AUTOCAD = False  # Leave AutoCAD running unless explicitly requested

    # Corner tracing / straightening configuration
    FORCE_CORNER_VECTOR_TRACE = True  # Convert staircase pixel paths into corner-based vectors
    CORNER_SIMPLIFY_EPSILON = 0.75  # Pixel-space epsilon for poly simplification
    STRAIGHT_LINE_DISTANCE_THRESHOLD = 0.6  # Max deviation from straight line before preserving detail
    STRAIGHT_LINE_RELATIVE_TOLERANCE = 0.015  # Relative tolerance (percent of segment length)

    # Long line segmentation
    FORCE_LONG_LINE_PIXEL_SEGMENTS = True  # Break long vectors into pixel-aligned segments
    LONG_LINE_SEGMENT_MAX_LENGTH = 5.0  # Maximum segment length in source pixels
    LONG_LINE_MIN_LENGTH_FOR_SEGMENTS = 1.0  # Only segment paths longer than this (pixels)
    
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
        try:
            # Try to get running instance
            self.acad_app = win32com.client.GetActiveObject("AutoCAD.Application")
            log_message("Connected to existing AutoCAD instance", silent=True)
        except:
            try:
                # Try to start new instance
                self.acad_app = win32com.client.Dispatch("AutoCAD.Application")
                log_message("Started new AutoCAD instance", silent=True)
            except Exception as e:
                log_message(f"ERROR: Cannot connect to AutoCAD: {e}")
                return False
        
        try:
            self.acad_app.Visible = True
            self.doc = self.acad_app.ActiveDocument
            self.model_space = self.doc.ModelSpace
            self.connected = True
            log_message(f"Active document: {self.doc.Name}")
            return True
        except Exception as e:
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
        """Extracts polyline paths from the provided image."""
        log_message(f"Processing image for vector extraction: {image_path}")
        print("Thinking...")
        start_animation("Calculating", ".|oO")

        if not HAVE_OPENCV:
            stop_animation()
            log_message("ERROR: OpenCV is required for line extraction")
            return []

        try:
            img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
            if img is None:
                stop_animation()
                log_message(f"ERROR: Unable to read image: {image_path}")
                return []

            # Threshold to detect ALL non-black pixels (anything > 1)
            _, edges = cv2.threshold(img, 1, 255, cv2.THRESH_BINARY)
            
            log_message(f"Detected non-black pixels in image", silent=True)

            # Find all contours with CHAIN_APPROX_NONE to preserve every pixel
            contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
            
            stop_animation()
            log_message(f"Detected {len(contours)} raw contours")
            print(f"Extracted {len(contours)} contours from image")

            polylines: List[List[Tuple[float, float]]] = []
            total_contours = len(contours)
            
            for idx, contour in enumerate(contours):
                # Show progress every 100 contours or at key points
                if idx % 100 == 0 or idx == total_contours - 1:
                    show_progress_bar(idx + 1, total_contours, "Processing contours")
                
                if contour is None or len(contour) < 1:
                    continue

                # NO filtering by area or length - capture everything
                # NO simplification - preserve every pixel
                reshaped = contour.reshape(-1, 2)
                points: List[Tuple[float, float]] = [(float(x) + Config.PIXEL_CENTER_OFFSET, float(y) + Config.PIXEL_CENTER_OFFSET) for x, y in reshaped]

                # NO smoothing - preserve exact pixel positions
                if len(points) >= 1:
                    polylines.append(points)

            print()  # New line after progress bar
            log_message(f"Returning {len(polylines)} unfiltered polylines")
            
            # Chain adjacent polylines into continuous splines
            if Config.CHAIN_ADJACENT_CONTOURS and polylines:
                polylines = ImageProcessor._chain_adjacent_polylines(polylines, Config.CHAIN_MAX_DISTANCE)
                log_message(f"After chaining: {len(polylines)} continuous splines")
            
            # Sort polylines by proximity for optimal drawing order
            if polylines:
                print("Optimizing drawing order...")
                polylines = ImageProcessor._sort_polylines_by_proximity(polylines)
                log_message(f"Sorted {len(polylines)} polylines by proximity")
            
            return polylines

        except Exception as e:
            stop_animation()
            log_message(f"ERROR: Line extraction failed: {e}")
            log_message(traceback.format_exc(), silent=True)
            return []


# ============================================================================
# MAIN LOGIC
# ============================================================================

def main():
    """Main entry point of the application."""
    parser = argparse.ArgumentParser(description="AutoCAD Architect Pro - COM API Edition")
    parser.add_argument("--image", help="Path to an image to trace", default=None)
    parser.add_argument("--prompt", help="Text description to generate an image via Gemini/Vertex", default=None)
    args = parser.parse_args()

    print_header("AutoCAD Architect Pro - COM API Edition")

    image_file = args.image

    # Only call Gemini if a prompt/description is explicitly provided
    if args.prompt:
        log_message("Generating image from prompt via Gemini/Vertex...")
        generated = generate_image_from_prompt(args.prompt)
        if generated:
            image_file = generated
        else:
            log_message("ERROR: AI generation failed. Please select an image manually.")

    if not image_file:
        log_message("No image path provided. Opening file dialog for image selection...", silent=True)
        image_file = prompt_for_image_file()

    if not image_file:
        log_message("No image selected. Exiting without changes.")
        return

    if not os.path.exists(image_file):
        log_message(f"ERROR: Image file not found: {image_file}")
        return

    acad = AutoCADCOM()
    if not acad.connect():
        log_message("ERROR: Failed to connect to AutoCAD")
        return

    try:
        log_message(f"Processing image: {image_file}")
        lines = ImageProcessor.process_image(image_file)
        if not lines:
            log_message("WARNING: No lines detected in image")
        else:
            print(f"\nPreparing to draw {len(lines)} splines in AutoCAD...")
            log_message(f"Drawing {len(lines)} lines in AutoCAD")
            
            total_lines = len(lines)
            for idx, line_pts in enumerate(lines):
                # Show progress bar every 10 lines or at key milestones
                if idx % 10 == 0 or idx == total_lines - 1:
                    show_progress_bar(idx + 1, total_lines, "Drafting")
                
                if not line_pts or len(line_pts) < 2:
                    continue
                pts_float = [(float(p[0]), float(p[1])) for p in line_pts]
                # Always use splines for smooth curves
                acad.draw_spline(pts_float)
            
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
